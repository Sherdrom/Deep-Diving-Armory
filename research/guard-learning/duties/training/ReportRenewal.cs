using System.Text.Json;

internal static partial class RouteTraining
{
    private static void CheckRenewal()
    {
        int[][] line = [[1],[0,2],[1]];
        var distances = DDA.EnemyAI.PatrolRoute.Distances(line);
        var setup = new CoverageSetup(new(.45,.3,.1,.6,.3),new ArrivalForecast([(1,true)]),
            Repeat:RepeatRule.OriginalAge);
        var actor = new CoveragePatrol(line,new(line),distances,0,1,setup);
        actor.Receive(0,[1,2],2,0);
        actor.Receive(0,[1,2],2,1);
        if (actor.TailAge(2)!=2) throw new InvalidDataException("Duplicate reset the first receipt");
        actor.Receive(0,[1,0],2,2);
        if (actor.TailAge(2)!=0 || !actor.SameFirst) throw new InvalidDataException("Revised plan counted as a duplicate");
        actor.Receive(0,[1,0],2,4);
        if (actor.TailAge(4)!=0 || actor.SameFirst) throw new InvalidDataException("Bridged a missed poll");
        actor.Receive(0,[1,2],1,5);
        actor.Receive(0,[1,0],1,6);
        if (actor.TailAge(6)!=1) throw new InvalidDataException("Undelivered suffix altered the clock");
        actor.Receive(2,[1,0],1,7);
        if (actor.TailAge(7)!=0 || actor.SameFirst) throw new InvalidDataException("Missed a room change");
    }

    private static void Renewal(Dictionary<string,int[][]> maps, Dictionary<string,Move[]> profiles,
                                CoverageSetup setup, OpeningSchedule schedule, int offset,
                                ArrivalForecast[] timing)
    {
        CheckRenewal();
        bool fitted = schedule.Delivery!=null;
        var layouts = maps.ToArray();
        var lines = new List<string>[layouts.Length];
        Parallel.For(0,layouts.Length,new ParallelOptions { MaxDegreeOfParallelism=4 },i =>
        {
            var (name,graph) = layouts[i];
            int seed = (fitted ? 2420101 : 2410101)+1000*(offset+i);
            var cases = Cases(new() { [name]=graph },seed,4096,mixRanges:true).Where(c=>c.Duo).ToArray();
            int[] draw = Enumerable.Range(0,cases.Length).Select(j=>j%16).ToArray();
            new Random(seed+2).Shuffle(draw);
            var partners = new Random(seed+1);
            var policy = setup with { History=CompilePlan(graph,profiles,includeLeaves:true),
                Mode=CoverageMode.Unvisited, Deadline=true, WaitHistory=true };
            CoverageSetup[] variants;
            if (schedule.Delivery is { } measured)
            {
                if (measured.Fresh.Length!=2 || measured.Repeat.Length!=2)
                    throw new InvalidDataException("Both measured stops required");
                CoverageSetup Estimate(int n) => policy with {
                    Order=new(schedule.Weights,timing,measured.Fresh[..n]),
                    RepeatedOrder=new(schedule.Weights,timing,measured.Repeat[..n]) };
                var head = Estimate(1);
                variants = [policy,policy,head,head,Estimate(2)];
            }
            else variants = [policy,policy,policy with { Repeat=RepeatRule.FirstOnly },
                             policy with { Repeat=RepeatRule.OriginalAge },
                             policy with { Repeat=RepeatRule.RequireRepeat }];
            var rows = lines[i] = new();
            for (int index=0;index<cases.Length;index++)
            {
                var trial = cases[index];
                var all = Reachable(graph,trial.Start);
                var forks = all.Where(k=>graph[k].Length>=2).ToArray();
                var pool = forks.Length==0 ? all : forks;
                int partner = pool[partners.Next(pool.Length)];
                var start = schedule.Pairs[draw[index]];
                var judge = new MarkerReferee(trial.Map,trial.Start);
                foreach (string profile in Speeds)
                foreach (bool swapped in new[] {false,true})
                {
                    var c = trial with { Partner=partner, FirstTick=start[swapped?1:0], PartnerTick=start[swapped?0:1] };
                    var full = new ChoiceLog { Preview=[] };
                    var next = new ChoiceLog();
                    Walk Run(int arm, int length, ChoiceLog? log=null)
                    {
                        int[] trace = new int[NoMarker.Length*2];
                        int end = TimedSearch(c with { Token=NoMarker },profiles[profile],true,null,length,
                                              coverage:variants[arm],positions:trace,audit:log);
                        if (end!=NoMarker.Length) throw new InvalidDataException("Early stop");
                        int t=0;
                        while (t<end && trace[2*t]!=c.Token[t] && trace[2*t+1]!=c.Token[t]) t++;
                        if (t!=TimedSearch(c,profiles[profile],true,null,length,coverage:variants[arm]))
                            throw new InvalidDataException("Marker changed the path");
                        return new(trace,judge.Score(trace,2,c.Broad,index%2==0),t);
                    }
                    var walks = new[] { Run(0,4,full), Run(1,1,next), Run(2,4), Run(3,fitted?1:4), Run(4,4) };
                    if (fitted && !Run(4,1).trace.SequenceEqual(walks[3].trace))
                        throw new InvalidDataException("Unheard second stop changed next-only travel");
                    if (full.Rows.Count!=next.Rows.Count) throw new InvalidDataException("Different decision clocks");
                    int first=-1, suffix=-1;
                    for (int j=0;j<full.Rows.Count;j++)
                    {
                        int[] a = full.Rows[j], b = next.Rows[j];
                        if (!a.Take(5).SequenceEqual(b.Take(5)) || a[3]==1 && full.Preview[j]!=b[5])
                            throw new InvalidDataException("First exit not explained by the delivered suffix");
                        if (a[5]!=b[5]) { first=j; break; }
                        if (suffix==-1 && !a.SequenceEqual(b)) suffix=j;
                    }
                    if (first==-1 && !walks[0].trace.SequenceEqual(walks[1].trace))
                        throw new InvalidDataException("Moved differently before choosing another exit");
                    rows.Add(JsonSerializer.Serialize(new { name,seed,index,profile,swapped,radio=c.Radio,
                        pair=draw[index],fallback=forks.Length==0,token=c.Token, log=full.Rows,
                        preview=full.Preview, first,suffix,walks }));
                }
            }
        });
        foreach (var line in lines.SelectMany(l=>l)) Console.WriteLine(line);
    }
}
