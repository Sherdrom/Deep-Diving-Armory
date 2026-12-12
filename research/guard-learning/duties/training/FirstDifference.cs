using System.Text.Json;

internal static partial class RouteTraining
{
    // Optional referee log. No marker or movement outcome is visible to the planner.
    private sealed class ChoiceLog(int tick = -1, int actor = -1)
    {
        internal readonly List<int[]> Rows = [];
        internal List<int>? Preview { get; init; }
        internal List<int[]?>? Estimates { get; init; }
        internal List<int>? PositionOnly { get; init; }
        internal Action<CoveragePatrol,int,int>? CompareOrders { get; init; }
        internal bool Intervene(int t, int i) => t==tick && i==actor;

        internal void Observe(int t, int i, int room, bool deciding, int[] plan)
            => Rows.Add([t,i,room,deciding ? 1 : 0,0,..plan]);

        internal void Delivered() => Rows[^1][4] = 1;

        internal int FirstDifference(ChoiceLog other)
        {
            if (Rows.Count!=other.Rows.Count) throw new InvalidDataException("Decision count changed");
            for (int j=0;j<Rows.Count;j++)
            {
                var a = Rows[j];
                var b = other.Rows[j];
                if (a.SequenceEqual(b)) continue;
                if (!a.Take(5).SequenceEqual(b.Take(5)) || a[3]!=1 || a[5]==b[5])
                    throw new InvalidDataException("Earlier history or plan changed before exit");
                return j;
            }
            return -1;
        }
    }

    private sealed record Walk(int[] trace, double score, int when);

    private static void Differences(KeyValuePair<string,int[][]>[] checks,
        Dictionary<string,Move[]> profiles, CoverageSetup setup, OpeningSchedule schedule, int[] draw)
    {
        var output = new List<string>[checks.Length];
        Parallel.For(0,checks.Length,new ParallelOptions { MaxDegreeOfParallelism=4 },i =>
        {
            var (name, graph) = checks[i];
            var policy = setup with { History=CompilePlan(graph,profiles) };
            var variant = policy with { Mode=CoverageMode.Conflict };
            var rows = output[i] = new();
            var pairs = SplitPairs(name,graph);
            foreach (string profile in Speeds)
            foreach (bool swapped in new[] {false,true})
            for (int index=0; index<pairs.Length; index++)
            {
                var start = schedule.Pairs[draw[index]];
                var c = pairs[index].split with { FirstTick=start[swapped?1:0], PartnerTick=start[swapped?0:1] };
                var judge = new MarkerReferee(c.Map,c.Start);
                Walk Run(CoverageSetup setup, int length, ChoiceLog? log)
                {
                    int[] trace = new int[2*NoMarker.Length];
                    int end = TimedSearch(c with {Token=NoMarker},profiles[profile],true,null,length,
                                          coverage:setup,positions:trace,audit:log);
                    if (end != c.Token.Length) throw new InvalidDataException("Early stop in full trace");
                    int t=0;
                    while (t<end && trace[2*t]!=c.Token[t] && trace[2*t+1]!=c.Token[t]) t++;
                    if (log != null && !log.Rows.Any(r=>log.Intervene(r[0],r[1])) &&
                        TimedSearch(c,profiles[profile],true,null,length,coverage:setup)!=t)
                        throw new InvalidDataException("Instrumented decisions changed discovery");
                    return new(trace, judge.Score(trace,2), t);
                }
                var oldLog = new ChoiceLog();
                var newLog = new ChoiceLog();
                var original = Run(policy,4,oldLog);
                var revised = Run(variant,4,newLog);
                var silent = Run(policy,0,null);
                int j = oldLog.FirstDifference(newLog);
                var single = original;
                if (j>=0)
                {
                    var first = oldLog.Rows[j];
                    var once = new ChoiceLog(first[0],first[1]);
                    single = Run(policy,4,once);
                    if (oldLog.FirstDifference(once)!=j || !once.Rows[j].SequenceEqual(newLog.Rows[j]))
                        throw new InvalidDataException("Single intervention changed another decision first");
                }
                else if (!original.trace.SequenceEqual(revised.trace))
                    throw new InvalidDataException("Different movements without a different exit");
                rows.Add(JsonSerializer.Serialize(new {
                    name,profile,swapped,index,radio=c.Radio,pair=draw[index],token=c.Token,
                    prefix=oldLog.Rows.Take(j+1),alternative=j<0 ? null : newLog.Rows[j][5..],
                    original,revised,silent,single
                }));
            }
        });
        foreach (var row in output.SelectMany(r=>r)) Console.WriteLine(row);
    }
}
