using System.Text.Json;

internal static partial class RouteTraining
{
    private sealed record Durations(int[] Selected, int[] Comparison);
    private sealed record DurationScore(int[] Duration, int Found, int FoundSteps);
    private static DurationScore RateDuration(Case[] cases, float[] weights, int[] duration)
    {
        int found = 0, steps = 0;
        foreach (var c in cases)
        {
            int when = RunPlans(c,weights,ItineraryMap.Steps,duration).Found;
            if (when == c.Token.Length) continue;
            found++;
            steps += when;
        }
        return new(duration, found, steps);
    }

    private static DurationScore[] RankDurations(Case[] cases, float[] weights, int[][] durations)
    {
        var scores = new DurationScore[durations.Length];
        Parallel.For(0, durations.Length, new ParallelOptions { MaxDegreeOfParallelism = 4 },
            i => scores[i] = RateDuration(cases,weights,durations[i]));
        return scores.OrderByDescending(s => s.Found).ThenBy(s => s.FoundSteps).ThenBy(s => s.Duration.Sum())
            .ThenBy(s => s.Duration[0]).ThenBy(s => s.Duration[1]).ThenBy(s => s.Duration[2]).ToArray();
    }

    internal static void Commitments(string operation, Dictionary<string,Dictionary<string,int[][]>> maps, string path)
    {
        using var routeResource = typeof(RouteTraining).Assembly.GetManifestResourceStream("FrozenItinerary")!;
        var weights = JsonSerializer.Deserialize<float[]>(routeResource)!;
        if (operation == "itinerary-duration-train")
        {
            if (File.Exists(path)) throw new IOException("Use a new candidate model path.");
            var values = Enumerable.Range(1,4);
            var durations = (from a in values from b in values from c in values select new[] { a,b,c }).ToArray();
            var train = Cases(maps["train"], 1761292, 512, mixRanges:true);
            var valid = Cases(maps["validation"], 1762282, 512, mixRanges:true);
            var ranked = RankDurations(train,weights,durations);
            var finalists = ranked.Take(8).Select(s => s.Duration).ToList();
            if (!finalists.Any(x => x.SequenceEqual(OneStep))) finalists.Add(OneStep);
            var validation = RankDurations(valid,weights,finalists.ToArray());
            var winner = validation[0];
            var comparison = validation.First(s => !s.Duration.SequenceEqual(OneStep));
            File.WriteAllText(path, JsonSerializer.Serialize(new Durations(winner.Duration,comparison.Duration)) + "\n");
            Console.WriteLine(JsonSerializer.Serialize(new { train=ranked.First(s => s.Duration.SequenceEqual(winner.Duration)),
                validation=winner, alternate=comparison, alternateTrain=ranked.First(s => s.Duration.SequenceEqual(comparison.Duration)), trainBase=ranked.First(s => s.Duration.SequenceEqual(OneStep)),
                validationBase=RateDuration(valid,weights,OneStep) }));
            return;
        }
        var frozen = JsonSerializer.Deserialize<Durations>(File.ReadAllText(path));
        static bool Valid(int[]? p) => p is { Length:3 } && p.All(n => n >= 1 && n <= ItineraryMap.Steps);
        if (frozen == null || !Valid(frozen.Selected) || !Valid(frozen.Comparison))
            throw new InvalidDataException("Expected three patrol durations of one to four steps.");
        var duration = frozen.Selected.SequenceEqual(OneStep) ? frozen.Comparison : frozen.Selected;
        using var released = typeof(RouteTraining).Assembly.GetManifestResourceStream("ShippedPatrol")!;
        var shipped = JsonSerializer.Deserialize<float[]>(released)!;
        var mapsToCheck = maps["replication"].Concat(maps["audit"].Where(p => p.Key is "Dugong" or "deep_contract_room"));
        foreach (var (name, graph) in mapsToCheck)
        {
            var cases = Cases(new() { [name] = graph }, 1764195, 2048, mixRanges:true);
            foreach (var group in cases.GroupBy(c => (c.Duo,c.Radio,c.Broad)))
            {
                int[] counts = new int[64];
                int announced = 0, kept = 0, oldAnnounced = 0, oldKept = 0;
                foreach (var c in group)
                {
                    var full = RunPlans(c,weights,ItineraryMap.Steps,duration,observeFullRun:true);
                    var old = RunPlans(c,weights,ItineraryMap.Steps,OneStep,observeFullRun:true);
                    int next = RunPlans(c,weights,1,duration).Found;
                    int mute = RunPlans(c,weights,0,duration).Found;
                    if ((!c.Duo || !c.Radio) && (full.Found != next || full.Found != mute || full.Announced != 0))
                        throw new InvalidDataException("An unsent plan influenced the simulated patrol");
                    announced += full.Announced;
                    kept += full.Kept;
                    oldAnnounced += old.Announced;
                    oldKept += old.Kept;
                    int end = c.Token.Length;
                    int mask = (Find(c,null) < end ? 1 : 0) | (Find(c,shipped) < end ? 2 : 0)
                        | (full.Found < end ? 4 : 0) | (next < end ? 8 : 0)
                        | (mute < end ? 16 : 0) | (old.Found < end ? 32 : 0);
                    counts[mask]++;
                }
                Console.WriteLine(JsonSerializer.Serialize(new { name, duo=group.Key.Duo, radio=group.Key.Radio,
                    broad=group.Key.Broad, counts, announced, kept, oldAnnounced, oldKept }));
            }
        }
    }
}
