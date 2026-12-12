using System.Text.Json;

internal static partial class RouteTraining
{
    // Branch only at previously recorded forks. Trial selection belongs to the
    // referee. Neither the case index nor any future outcome enters the policy.
    private sealed record SignalWalk(Walk walk,List<int[]> log,List<int> clipped);

    private static void CompareSignals(Dictionary<string,Dictionary<string,int[][]>> maps,
        Dictionary<string,Move[]> profiles,CoverageSetup setup,OpeningSchedule schedule,ArrivalForecast[] timing)
    {
        PairForecast.Check();
        var jobs=new[]{"train","validation"}.SelectMany(split=>maps[split]).ToArray();
        var probes=schedule.SignalCases;
        if (probes==null || probes.Length==0 || probes.Any(p=>p.Length!=8 ||
            p[0]<0 || p[0]>=jobs.Length || p[1] is <0 or >=2048 || p[2] is <0 or >1 ||
            p[3] is <0 or >1 || p[4] is <0 or >1 || p[5] is <0 or >=20 || p[6] is <=0 or >1080 ||
            p[7] is <0 or >1))
            throw new InvalidDataException("Expected valid paired trial indices");
        var lines=new string[probes.Length];
        Parallel.For(0,jobs.Length,new ParallelOptions {MaxDegreeOfParallelism=4},i =>
        {
            var (name,graph)=jobs[i];
            var prior=ContinuePolicy(setup with {History=CompilePlan(graph,profiles,includeLeaves:true,
                contactCredit:.1*schedule.ContactCredit)},schedule,timing,12);
            var head=OpeningPolicy(prior,new(graph,prior.Weights.Mobility,timing),0) with {Opening=new(0,1)};
            var reader=head with {Opening=new(0,1,InferPeer:true)};
            var starts=PeerStarts(name,graph,2410101+i*1000).ToArray();
            for (int j=0;j<probes.Length;j++)
            {
                int[] key=probes[j];
                if (key[0]!=i) continue;
                var (trial,slot,_,index)=starts[key[1]];
                var pair=schedule.Pairs[slot];
                var c=trial with {FirstTick=pair[key[3]],PartnerTick=pair[1-key[3]]};
                var judge=new MarkerReferee(c.Map,c.Start);
                var clock=profiles[Speeds[key[2]]];
                var model=key[4]==0 ? head : reader;
                int at=key[5];
                var leg=(key[6],key[7]);
                SignalWalk Run(bool change)
                {
                    var log=new ChoiceLog {PositionOnly=[]};
                    var traces=new List<int[]>();
                    var result=Measure(c,judge,clock,true,model,1,blind:traces,audit:log,
                        showAt:change ? leg : null,holdExit:leg);
                    int[] start=log.Rows[at];
                    if ((start[0],start[1])!=leg || start[3]!=1)
                        throw new InvalidDataException("Missed the archived decision");
                    var walk=new Walk(traces[0],judge.Score(traces[0],2,c.Broad,index%2==0),result.When);
                    return new(walk,log.Rows,log.PositionOnly);
                }
                var stay=Run(false);
                var turn=Run(true);
                if (stay.log[at][5]==turn.log[at][5] || !stay.clipped.SequenceEqual(turn.clipped))
                    throw new InvalidDataException("Unpaired exit or position-only delivery");
                lines[j]=JsonSerializer.Serialize(new {key,name,slot,token=c.Token,stay,turn});
            }
        });
        foreach (string row in lines) Console.WriteLine(row);
    }
}
