using System.Text.Json;

internal static partial class RouteTraining
{
    // Referee-only comparison of received prefixes on the original radio cohort.
    private static void CheckPrefix(Dictionary<string,int[][]> maps,Dictionary<string,Move[]> profiles,
        CoverageSetup setup,OpeningSchedule schedule,ArrivalForecast[] timing)
    {
        const int seed=2170301;
        var layouts = maps.ToArray();
        var output = new List<string>[layouts.Length];
        Parallel.For(0,layouts.Length,new ParallelOptions {MaxDegreeOfParallelism=4},i =>
        {
            var (name,graph) = layouts[i];
            var prior = setup with {History=CompilePlan(graph,profiles,contactCredit:.1*schedule.ContactCredit)};
            var policy = ContinuePolicy(prior,schedule,timing,12);
            var cases = Cases(new() { [name]=graph },seed,2048,mixRanges:true).Where(c=>c.Duo).ToArray();
            var markers = Markers(graph,cases,i,seed);
            var rows = output[i] = new();
            foreach (string profile in Speeds)
            {
                var clock = profiles[profile];
                var draws = Enumerable.Range(0,4).Select(_=>new int[2*Draws]).ToArray();
                var classes = Enumerable.Range(0,4).Select(_=>new int[16]).ToArray();
                var expected = new double[4];
                var conditional = Enumerable.Range(0,4).Select(_=>new double[4]).ToArray();
                int[] changed = new int[3];
                for (int j=0;j<cases.Length;j++)
                {
                    var c = cases[j];
                    if (!c.Radio) continue;
                    var judge = new MarkerReferee(c.Map,c.Start);
                    bool mobile = j%2==0;
                    int group = (c.Broad ? 2 : 0)+(mobile ? 1 : 0);
                    int[][] paths = new int[4][];
                    int mask = 0;
                    for (int k=0;k<4;k++)
                    {
                        int[] trace = paths[k] = new int[2*NoMarker.Length];
                        if (TimedSearch(c with {Token=NoMarker},clock,true,null,k+1,coverage:policy,
                            positions:trace)!=NoMarker.Length) throw new InvalidDataException("Incomplete path");
                        int t=0;
                        while (t<NoMarker.Length && trace[2*t]!=c.Token[t] && trace[2*t+1]!=c.Token[t]) t++;
                        if (t!=TimedSearch(c,clock,true,null,k+1,coverage:policy))
                            throw new InvalidDataException("Marker changed a prefix decision");
                        if (t<NoMarker.Length) mask |= 1<<k;
                        if (k>0 && !trace.SequenceEqual(paths[k-1])) changed[k-1]++;
                        expected[k] += judge.Score(trace,2);
                        conditional[group][k] += judge.Score(trace,2,c.Broad,mobile);
                    }
                    classes[group][mask]++;
                    for (int sample=0;sample<Draws*2;sample++)
                    {
                        int hits = Discover(paths,markers[j].AsSpan(sample*NoMarker.Length,NoMarker.Length));
                        for (int k=0;k<4;k++) draws[k][sample] += (hits>>k)&1;
                    }
                }
                rows.Add(JsonSerializer.Serialize(new {name,profile,classes,expected,conditional,changed,draws}));
            }
        });
        foreach (var row in output.SelectMany(g=>g)) Console.WriteLine(row);
    }
}
