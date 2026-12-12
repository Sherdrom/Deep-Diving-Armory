using System.Text.Json;

internal static partial class RouteTraining
{
    // Marginalize the first choice, not the rest of the patrol. In particular a
    // failed leg uses up that choice and all later ties use the original order.
    private static void FirstFork(Dictionary<string,Dictionary<string,int[][]>> maps,
                                  Dictionary<string,Move[]> profiles, string path)
    {
        CheckOrder();
        using var original = typeof(RouteTraining).Assembly.GetManifestResourceStream("ShippedPatrol")!;
        var shipped = JsonSerializer.Deserialize<float[]>(original)!;
        if (!shipped.SequenceEqual(JsonSerializer.Deserialize<float[]>(File.ReadAllBytes(path))!))
            throw new InvalidDataException("Expected the shipped patrol weights");
        var checks = ForkMaps(maps);
        var output = new List<string>[checks.Length];
        Parallel.For(0, checks.Length, new ParallelOptions { MaxDegreeOfParallelism=4 }, i =>
        {
            var (name, graph) = checks[i];
            var cases = Cases(new() { [name]=graph }, 2200301, 2048, mixRanges:true);
            var rows = output[i] = new();
            foreach (string profile in Speeds)
            foreach (var group in cases.GroupBy(c => c.Duo))
            {
                bool duo = group.Key;
                var clock = profiles[profile];
                double[] hits = new double[4], expected = new double[4];
                int branches = 0;
                foreach (var c in group)
                {
                    var judge = new MarkerReferee(c.Map,c.Start);
                    var exits = graph[c.Start];
                    int actors = duo ? 2 : 1;
                    var trace = new int[actors*NoMarker.Length];
                    void Add(int arm, double weight, int when, double probability)
                    {
                        if (when < c.Token.Length) hits[arm] += weight;
                        expected[arm] += weight*probability;
                    }
                    var hand = Measure(c,judge,clock,true,null);
                    var release = Measure(c,judge,clock,true,null,released:shipped);
                    Add(0,1,hand.When,hand.Probability);
                    Add(1,1,release.When,release.Probability);
                    int combinations = duo ? exits.Length*exits.Length : exits.Length;
                    int distinct = duo ? exits.Length*(exits.Length-1) : exits.Length;
                    if (distinct <= 0) throw new InvalidDataException("No opening choice");
                    // Iterate all ordered pairs. Each actor gets the same kth travel
                    // and diversion draw across branches. No extra RNG consumption.
                    for (int j=0; j<combinations; j++)
                    {
                        int[] first = [exits[j%exits.Length], exits[j/exits.Length]];
                        int finish = TimedSearch(c with { Token=NoMarker },clock,true,null,
                                                 positions:trace,firstExits:first);
                        if (finish != c.Token.Length) throw new InvalidDataException("Short trace");
                        int when = TimedSearch(c,clock,true,null,firstExits:first);
                        int observed = 0;
                        while (observed<finish && !trace.AsSpan(actors*observed,actors).Contains(c.Token[observed]))
                            observed++;
                        double score = judge.Score(trace,actors);
                        if (observed != when || (j==0 && (when!=hand.When || score!=hand.Probability)))
                            throw new InvalidDataException("Divergent discovery or hand reference");
                        Add(2,1.0/combinations,when,score);
                        if (!duo || first[0]!=first[1]) Add(3,1.0/distinct,when,score);
                        branches++;
                    }
                }
                rows.Add(JsonSerializer.Serialize(new { name, profile, duo, n=group.Count(), branches, hits, expected }));
            }
        });
        foreach (string row in output.SelectMany(r => r)) Console.WriteLine(row);
    }

    private static KeyValuePair<string,int[][]>[] ForkMaps(Dictionary<string,Dictionary<string,int[][]>> maps)
        => maps["replication"].Concat(maps["audit"].Where(p => p.Key is "Dugong" or "deep_contract_room"))
            .Concat(maps["test"].Where(p => p.Key == "deep_close_combat_4"))
            .Concat(maps["confirmation"].Where(p => p.Key == "deep_meet_on_the_battleground")).ToArray();

    private static (Case same, Case split)[] SplitPairs(string name, int[][] graph)
    {
        var random = new Random(2200401);
        return Cases(new() { [name]=graph },2200301,2048,mixRanges:true).Where(c => c.Duo).Select(c =>
        {
            var pool = Reachable(graph,c.Start).Where(k => graph[k].Length>=2).ToArray();
            if (pool.Length==0) throw new InvalidDataException("No separate start");
            return (same:c, split:c with { Partner=pool[random.Next(pool.Length)] });
        }).ToArray();
    }

    private static void CompareOrigins(Dictionary<string,Dictionary<string,int[][]>> maps,
                                       Dictionary<string,Move[]> profiles, CoverageSetup setup, float[] shipped)
    {
        var checks = ForkMaps(maps);
        var output = new List<string>[checks.Length];
        Parallel.For(0, checks.Length, new ParallelOptions { MaxDegreeOfParallelism=4 }, i =>
        {
            var (name, graph) = checks[i];
            var regular = setup with { History=CompilePlan(graph,profiles) };
            var recheck = regular with { Recheck=true };
            var pairs = SplitPairs(name, graph);
            var rows = output[i] = new();
            foreach (var profile in Speeds)
            foreach (var group in pairs.GroupBy(pair => pair.same.Radio))
            foreach (bool apart in new[] {false,true})
            {
                int[] joint = new int[64];
                double[] expected = new double[6];
                int initial = 0;
                var departure = new Departure();
                foreach (var pair in group)
                {
                    var c = apart ? pair.split : pair.same;
                    var judge = new MarkerReferee(c.Map,c.Start);
                    Observation Run(CoverageSetup? policy, int length=4, float[]? weights=null, Departure? log=null)
                        => Measure(c,judge,profiles[profile],true,policy,length,weights,log);
                    Observation[] scores = [Run(null), Run(null,weights:shipped), Run(recheck,log:departure),
                                             Run(recheck,1), Run(regular), Run(recheck,0)];
                    bool present = c.Token[0]==c.Start || c.Token[0]==c.Partner;
                    if (scores.Any(o => (o.When==0) != present))
                        throw new InvalidDataException("Unpaired discovery at start");
                    if (present) initial++;
                    int mask = 0;
                    for (int arm=0; arm<scores.Length; arm++)
                    {
                        if (scores[arm].When<c.Token.Length) mask |= 1<<arm;
                        expected[arm] += scores[arm].Probability;
                    }
                    joint[mask]++;
                }
                rows.Add(JsonSerializer.Serialize(new { name, profile, radio=group.Key, apart, initial, joint,
                                                        expected, departure.Received, departure.Changed }));
            }
        });
        foreach (string row in output.SelectMany(r => r)) Console.WriteLine(row);
    }
}
