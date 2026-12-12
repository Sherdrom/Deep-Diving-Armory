using System.Runtime.CompilerServices;
using System.Text.Json;

internal static partial class RouteTraining
{
    private static readonly ConditionalWeakTable<int[][], ItineraryMap> ItinerariesByGraph = new();

    private static readonly int[] OneStep = [1,1,1];
    private readonly record struct PlanRun(int Found, int Announced, int Kept);

    private static int FindWithPlans(Case c, float[] weights, int reportLength) =>
        RunPlans(c, weights, reportLength, OneStep).Found;

    private static PlanRun RunPlans(Case c, float[] weights, int reportLength, int[] duration, bool observeFullRun = false)
    {
        int count = c.Duo ? 2 : 1;
        int[] rooms = [c.Start, c.Start], cursor = [0,0], remaining = [0,0], promised = [-1,-1];
        bool[] heard = [false,false];
        int[][] plans = [[], []];
        var map = ItinerariesByGraph.GetValue(c.Map.Links, links => new ItineraryMap(links));
        var patrols = new ItineraryPatrol[count];
        for (int i = 0; i < count; i++)
            patrols[i] = new(map, c.Map.Distance, c.Start, unchecked(c.Salt + i * 1009), weights);

        int found = c.Token.Length, announced = 0, kept = 0;
        for (int step = 0; step < c.Token.Length; step++)
        {
            for (int i = 0; i < count; i++)
            {
                if (rooms[i] == c.Token[step] && found == c.Token.Length)
                {
                    found = step;
                    if (!observeFullRun) return new(found, announced, kept);
                }
                patrols[i].Visit(rooms[i], step);
                if (remaining[i] == 0)
                {
                    plans[i] = patrols[i].Plan(rooms[i], step);
                    cursor[i] = 0;
                    remaining[i] = Math.Min(plans[i].Length, duration[heard[i] ? i+1 : 0]);
                }
                if (promised[i] >= 0)
                {
                    announced++;
                    if (remaining[i] > 0 && plans[i][cursor[i]] == promised[i]) kept++;
                }
                promised[i] = -1;
                if (count == 2 && c.Radio && reportLength > 0)
                {
                    var message = cursor[i] == 0 ? plans[i] : plans[i][cursor[i]..];
                    patrols[1-i].Receive(rooms[i], message, reportLength, step);
                    heard[1-i] = true;
                    if (reportLength >= 2 && message.Length >= 2) promised[i] = message[1];
                }
            }
            for (int i = 0; i < count; i++)
            {
                if (remaining[i] == 0) continue;
                rooms[i] = plans[i][cursor[i]++];
                remaining[i]--;
            }
        }
        return new(found, announced, kept);
    }

    private static double Discovery(Case[] cases, float[] weights, Move[]? clock) =>
        cases.Average(c =>
        {
            int found = clock == null ? FindWithPlans(c, weights, ItineraryMap.Steps)
                : TimedSearch(c, clock, true, weights, ItineraryMap.Steps);
            return found < c.Token.Length ? 1 - .01 * found : 0;
        });

    private static void FitPlans(Dictionary<string,Dictionary<string,int[][]>> maps, string path,
        Move[]? clock = null, Move[]? slow = null)
    {
        if (File.Exists(path)) throw new IOException("Use a new candidate model path.");
        double Score(Case[] cases, float[] weights)
        {
            double first = Discovery(cases, weights, clock);
            return slow == null ? first : (first + Discovery(cases, weights, slow))/2;
        }
        var random = new Random(clock == null ? 17409 : slow == null ? 18169 : 18624);
        var validation = clock == null ? Cases(maps["validation"], 774051, 160, mixRanges:true)
            : Cases(maps["validation"], slow == null ? 1816901 : 1862401, 1024, mixRanges:true);
        var selected = new[] { new float[slow == null ? 6 : 7] };
        var best = selected[0];
        double maximum = Score(validation, best);
        for (int generation = 0; generation < 8; generation++)
        {
            var train = clock == null ? Cases(maps["train"], 1747200 + generation * 31, 56, mixRanges:true)
                : Cases(maps["train"], (slow == null ? 1817000 : 1862500) + generation * 31, 256, mixRanges:true);
            var population = new float[24][];
            for (int i = 0; i < population.Length; i++)
            {
                var parent = selected[i % selected.Length];
                var w = new float[parent.Length];
                for (int j = 0; j < w.Length; j++)
                    w[j] = i < selected.Length ? parent[j] : i >= 20 ? (float)(6 * random.NextDouble() - 3)
                        : parent[j] + (float)((random.NextDouble() * 2 - 1) * (generation == 0 ? 3 : 1));
                population[i] = w;
            }
            var scores = new double[population.Length];
            Parallel.For(0, population.Length, new ParallelOptions { MaxDegreeOfParallelism = 4 },
                i => scores[i] = Score(train, population[i]));
            selected = Enumerable.Range(0, population.Length).OrderByDescending(i => scores[i])
                .Take(4).Select(i => population[i]).ToArray();
            foreach (var candidate in selected)
            {
                double score = Score(validation, candidate);
                if (score > maximum) { maximum = score; best = candidate; }
            }
        }
        File.WriteAllText(path, JsonSerializer.Serialize(best) + "\n");
        Console.WriteLine($"Validation discounted discovery {maximum:F4}");
    }

    internal static void Itineraries(string operation, Dictionary<string,Dictionary<string,int[][]>> maps, string path)
    {
        if (operation == "itinerary-train") { FitPlans(maps, path); return; }
        using var resource = typeof(RouteTraining).Assembly.GetManifestResourceStream("ShippedPatrol")!;
        var shipped = JsonSerializer.Deserialize<float[]>(resource)!;
        var candidate = JsonSerializer.Deserialize<float[]>(File.ReadAllText(path));
        if (candidate is not { Length:6 } || !candidate.All(float.IsFinite))
            throw new InvalidDataException("Expected six finite itinerary weights.");

        var trials = maps["transfer"].Concat(maps["small"]).Concat(new[] {
            maps["test"].Single(p => p.Key == "deep_close_combat_4"),
            maps["confirmation"].Single(p => p.Key == "deep_meet_on_the_battleground") });
        foreach (var (name, graph) in trials)
        {
            var cases = Cases(new() { [name] = graph }, 1750513, 2048, mixRanges:true);
            foreach (var group in cases.GroupBy(c => (c.Duo,c.Radio,c.Broad)))
            {
                int[] counts = new int[32];
                foreach (var c in group)
                {
                    int full = FindWithPlans(c,candidate,ItineraryMap.Steps);
                    int next = FindWithPlans(c,candidate,1);
                    int mute = FindWithPlans(c,candidate,0);
                    if ((!c.Duo || !c.Radio) && (full != next || full != mute))
                        throw new InvalidDataException("Unsent messages affected the discovery time");
                    int limit = c.Token.Length;
                    int mask = (Find(c,null) < limit ? 1 : 0) | (Find(c,shipped) < limit ? 2 : 0)
                        | (full < limit ? 4 : 0) | (next < limit ? 8 : 0) | (mute < limit ? 16 : 0);
                    counts[mask]++;
                }
                Console.WriteLine(JsonSerializer.Serialize(new { name, duo=group.Key.Duo, radio=group.Key.Radio,
                    broad=group.Key.Broad, counts }));
            }
        }
    }
}
