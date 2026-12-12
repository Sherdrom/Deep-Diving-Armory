using System.Text.Json;

internal static partial class RouteTraining
{
    // The single-use arm gets the latest actual report at the first fork,
    // then returns to the original one-stop estimator for both actors.
    private sealed record PeerTrial(int at,int[]? estimate,Walk before,Walk once,
        List<int[]> initial,List<int[]> changed);

    private static IEnumerable<(Case trial,int slot,bool fallback,int index)> PeerStarts(
        string name,int[][] graph,int seed)
    {
        var cases=Cases(new() { [name]=graph },seed,4096,mixRanges:true).Where(c=>c.Duo).ToArray();
        int[] draw=Enumerable.Range(0,cases.Length).Select(j=>j%16).ToArray();
        new Random(seed+2).Shuffle(draw);
        var partners=new Random(seed+1);
        for (int index=0;index<cases.Length;index++)
        {
            var trial=cases[index];
            var all=Reachable(graph,trial.Start);
            var forks=all.Where(k=>graph[k].Length>=2).ToArray();
            var pool=forks.Length==0 ? all : forks;
            yield return (trial with {Partner=pool[partners.Next(pool.Length)]},draw[index],forks.Length==0,index);
        }
    }

    private static void ComparePeerDeadlines(Dictionary<string,Dictionary<string,int[][]>> maps,
        Dictionary<string,Move[]> profiles,CoverageSetup setup,OpeningSchedule schedule,ArrivalForecast[] timing)
    {
        PairForecast.Check();
        var jobs=new[]{"train","validation"}.SelectMany(split=>maps[split].Select(
            g=>(split,name:g.Key,graph:g.Value))).ToArray();
        var lines=new List<string>[jobs.Length];
        Parallel.For(0,jobs.Length,new ParallelOptions {MaxDegreeOfParallelism=4},i =>
        {
            var (split,name,graph)=jobs[i];
            var prior=ContinuePolicy(setup with {History=CompilePlan(graph,profiles,includeLeaves:true,
                contactCredit:.1*schedule.ContactCredit)},schedule,timing,12);
            var policy=OpeningPolicy(prior,new(graph,prior.Weights.Mobility,timing),0)
                with {Opening=new(0,1)};
            var reader=policy with {Opening=new(0,1,InferPeer:true)};
            // Keep the original Renewal policy and placement stream as a paired control.
            var control=setup with { History=CompilePlan(graph,profiles,includeLeaves:true),
                Mode=CoverageMode.Unvisited, Deadline=true, WaitHistory=true };
            int seed=2410101+i*1000;
            var rows=lines[i]=new();
            foreach (var (trial,slot,fallback,index) in PeerStarts(name,graph,seed))
            {
                var start=schedule.Pairs[slot];
                var judge=new MarkerReferee(trial.Map,trial.Start);
                foreach (string profile in Speeds)
                foreach (bool swapped in new[]{false,true})
                {
                    var c=trial with { FirstTick=start[swapped?1:0],PartnerTick=start[swapped?0:1] };
                    Walk Run(CoverageSetup model,int length,ChoiceLog? log=null,(int,int)? show=null)
                    {
                        var paths=new List<int[]>();
                        var result=Measure(c,judge,profiles[profile],true,model,length,blind:paths,audit:log,showAt:show);
                        return new(paths[0],judge.Score(paths[0],2,c.Broad,index%2==0),result.When);
                    }
                    var old=Run(control,4);
                    var full=new ChoiceLog();
                    var actual=Run(policy,4,full);
                    PeerTrial? Switch(CoverageSetup model)
                    {
                        var log=new ChoiceLog {Estimates=[]};
                        var before=Run(model,1,log);
                        int at=log.FirstDifference(full);
                        if (at<0)
                        {
                            if (!before.trace.AsSpan().SequenceEqual(actual.trace))
                                throw new InvalidDataException("Travel changed without an exit change");
                            return null;
                        }
                        int[] row=log.Rows[at];
                        var other=new ChoiceLog();
                        var once=Run(model,1,other,(row[0],row[1]));
                        if (log.FirstDifference(other)!=at || !full.Rows[at].SequenceEqual(other.Rows[at]))
                            throw new InvalidDataException("Single report failed to reproduce the fork");
                        return new(at,log.Estimates[at],before,once,log.Rows,other.Rows);
                    }
                    var head=Switch(policy);
                    var inferred=Switch(reader);
                    bool changed=head!=null || inferred!=null;
                    rows.Add(JsonSerializer.Serialize(new {split,name,index,profile,swapped,radio=c.Radio,
                        pair=slot,fallback,token=c.Token,original=new {old.when,old.score},
                        actual,head,inferred,log=changed ? full.Rows : null}));
                }
            }
        });
        foreach (string line in lines.SelectMany(x=>x)) Console.WriteLine(line);
    }
}

internal static partial class RouteTraining
{
    // Fresh openings. Fit no arrival model on the diagnostic first-fork records.
    private static void ComparePeerWindows(Dictionary<string,Dictionary<string,int[][]>> maps,
        Dictionary<string,Move[]> profiles,CoverageSetup setup,OpeningSchedule schedule,ArrivalForecast[] timing)
    {
        PairForecast.Check();
        bool feedback=schedule.Choice is "peer-response-train" or "peer-response-validation";
        bool train=schedule.Choice is "peer-window-train" or "peer-response-train";
        if (train ? schedule.Variant!=null : schedule.Variant is not (1 or 2 or 3))
            throw new InvalidDataException("Expected one selected validation rule");
        string split=train ? "train" : "validation";
        int[] ids=train ? [0,-1,-2,1,2,3] : [0,-1,-2,schedule.Variant!.Value];
        // Three one-stop shadows infer the second stop instead of receiving it.
        if (feedback) ids=[..ids,..ids.Where(n=>n>0).Select(n=>-2-n)];
        var jobs=maps[split].ToArray();
        var lines=new List<string>[jobs.Length];
        Parallel.For(0,jobs.Length,new ParallelOptions {MaxDegreeOfParallelism=4},i =>
        {
            var (name,graph)=jobs[i];
            var prior=ContinuePolicy(setup with {History=CompilePlan(graph,profiles,includeLeaves:true,
                contactCredit:.1*schedule.ContactCredit)},schedule,timing,12);
            var policy=OpeningPolicy(prior,new(graph,prior.Weights.Mobility,timing),0)
                with {Opening=new(0,1)};
            double[] shares=[0,.25,.5,1];
            var models=ids.Select(id=>id switch {
                -2=>policy with {Opening=new(0,1,InferPeer:true)},
                -1 or 0=>policy,
                _ when feedback=>policy with {Opening=new(0,1,InferPeer:id<0,
                    ResponseShare:shares[id<0 ? -id-2 : id])},
                _=>policy with {Joint=new(graph,prior.Weights.Mobility,timing,
                    untilArrival:(id&1)!=0,protectNearby:(id&2)!=0)}
            }).ToArray();
            int seed=(feedback ? 2690101 : 2680101)+1000*(train ? i : i+maps["train"].Count);
            var cases=PeerStarts(name,graph,seed).Where(x=>x.trial.Radio).ToArray();
            var rows=lines[i]=new();
            foreach (string profile in Speeds)
            foreach (bool swapped in new[]{false,true})
            {
                int[] joint=new int[1<<ids.Length],paths=new int[ids.Length],pairs=new int[16];
                double[] expected=new double[ids.Length],mixed=new double[ids.Length];
                foreach (var (trial,slot,_,index) in cases)
                {
                    pairs[slot]++;
                    var start=schedule.Pairs[slot];
                    var c=trial with {FirstTick=start[swapped?1:0],PartnerTick=start[swapped?0:1]};
                    var judge=new MarkerReferee(c.Map,c.Start);
                    var traces=new List<int[]>();
                    int mask=0;
                    for (int j=0;j<ids.Length;j++)
                    {
                        var score=Measure(c,judge,profiles[profile],true,models[j],ids[j]<0 ? 1 : 4,blind:traces);
                        expected[j]+=judge.Score(traces[j],2,c.Broad,index%2==0);
                        mixed[j]+=score.Probability;
                        if (score.When<NoMarker.Length) mask|=1<<j;
                        if (j>1 && !traces[j].AsSpan().SequenceEqual(traces[1])) paths[j]++;
                        if (ids[j]>0)
                        {
                            int[] head=new int[20];
                            TimedSearch(c with {Token=NoMarker},profiles[profile],true,null,1,
                                coverage:models[j],positions:head);
                            if (!head.AsSpan().SequenceEqual(traces[1]))
                                throw new InvalidDataException("Undelivered stop affected a one-stop patrol");
                            if (feedback)
                            {
                                TimedSearch(c with {Token=NoMarker},profiles[profile],true,null,2,
                                    coverage:models[j],positions:head);
                                if (!head.AsSpan().SequenceEqual(traces[j]))
                                    throw new InvalidDataException("Unnecessary third or fourth stop");
                            }
                        }
                    }
                    if (!traces[0].AsSpan().SequenceEqual(traces[1])) paths[0]++;
                    joint[mask]++;
                }
                rows.Add(JsonSerializer.Serialize(new {split,name,seed,profile,swapped,ids,pairs,
                    n=cases.Length,joint,paths,expected,mixed}));
            }
        });
        foreach (string line in lines.SelectMany(x=>x)) Console.WriteLine(line);
    }
}
