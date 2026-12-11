using System.Text.Json;
using DDA.EnemyAI;

internal static class RouteTraining
{
    private sealed record Layout(int[][] Links, int[,] Distance);
    private sealed record Case(Layout Map, int Start, int[] Token, bool Duo, bool Radio, int Salt, bool Broad);
    private static int[] Reachable(int[][] links, int start)
    {
        var seen = new HashSet<int> { start };
        var queue = new Queue<int>();
        queue.Enqueue(start);
        while (queue.TryDequeue(out int at))
            foreach (int next in links[at])
                if (seen.Add(next)) queue.Enqueue(next);
        return seen.Where(room => room != start).Order().ToArray();
    }

    private static Case[] Cases(Dictionary<string,int[][]> maps, int seed, int perMap, bool mixRanges = false)
    {
        var rng = new Random(seed);
        var result = new List<Case>();
        foreach (var links in maps.Values)
        {
            var map = new Layout(links, PatrolRoute.Distances(links));
            var starts = Enumerable.Range(0,links.Length).Where(i => links[i].Length >= 2).ToArray();
            for (int i = 0; i < perMap; i++)
            {
                int start = starts[rng.Next(starts.Length)];
                var nearby = Enumerable.Range(0, links.Length).Where(k => map.Distance[start,k] is >= 1 and <= 4).ToArray();
                bool broad = mixRanges && i / 8 % 4 == 0;
                var pool = broad ? Reachable(links,start) : nearby;
                int[] token = new int[10];
                token[0] = pool[rng.Next(pool.Length)];
                for (int t = 1; t < token.Length; t++)
                {
                    int last = token[t-1];
                    token[t] = i % 2 == 0 && rng.NextDouble() < .3 ? links[last][rng.Next(links[last].Length)] : last;
                }
                result.Add(new(map, start, token, (i / 2) % 2 == 0, i % 5 != 0, rng.Next(), broad));
            }
        }
        return result.ToArray();
    }

    private static int Find(Case c, float[]? w, bool mute = false, bool branch = false)
    {
        var links = c.Map.Links;
        int n = links.Length, count = c.Duo ? 2 : 1;
        int[] rooms = [c.Start, c.Start], dest = [-1,-1];
        var memory = new[] { new PatrolRoute(n), new PatrolRoute(n) };
        var search = branch ? new[] { new BranchSearch(n,c.Start), new BranchSearch(n,c.Start) } : null;
        var visited = new int[2,n];
        for (int t = 0; t < c.Token.Length; t++)
        {
            for (int i = 0; i < count; i++)
            {
                int here = rooms[i], other = 1-i;
                if (here == c.Token[t]) return t;
                int salt = unchecked(c.Salt + i * 1009);
                memory[i].Visit(here,t*2);
                search?[i].Visit(here,t*2);
                visited[i,here] = t+1;
                if (dest[i] < 0 || dest[i] == here)
                {
                    if (search != null) dest[i] = search[i].Choose(here,links,c.Map.Distance,t*2,salt,w!);
                    else if (w != null) dest[i] = memory[i].Choose(here, links, c.Map.Distance, t*2,salt,w);
                    else
                    {
                        int best = links[here][0];
                        foreach (int next in links[here])
                            if (visited[i,next] < visited[i,best]) best = next;
                        dest[i] = best;
                    }
                }
                if (count == 2 && c.Radio && !mute)
                {
                    memory[other].Receive(here,dest[i],t*2);
                    search?[other].Receive(here,dest[i],t*2);
                }
            }
            for (int i = 0; i < count; i++)
            {
                int here = rooms[i], goal = dest[i];
                if (goal < 0 || here == goal) continue;
                int hops = c.Map.Distance[here,goal];
                foreach (int next in links[here])
                    if (next == goal || (c.Map.Distance[next,goal] > 0 && c.Map.Distance[next,goal] < hops))
                    { rooms[i] = next; break; }
            }
        }
        return c.Token.Length;
    }

    private static double Score(Case[] cases, float[] weights, bool branch) =>
        cases.Average(c => { int time = Find(c,weights,branch:branch); return time == c.Token.Length ? 0 : 1 - .04*time; });

    internal static void Run(string command, Dictionary<string,Dictionary<string,int[][]>> maps, string path)
    {
        bool branch = command.StartsWith("search-",StringComparison.Ordinal);
        if (command == "search-test")
        {
            using var resource = typeof(RouteTraining).Assembly.GetManifestResourceStream("ShippedPatrol")!;
            var shipped = JsonSerializer.Deserialize<float[]>(resource)!;
            var candidate = JsonSerializer.Deserialize<float[]>(File.ReadAllText(path))!;
            foreach (var (name,graph) in maps["transfer"])
            {
                var cases = Cases(new() { [name] = graph }, 1911043, 2048, mixRanges:true);
                foreach (var group in cases.GroupBy(c => (c.Duo,c.Broad)))
                {
                    var counts = new int[8];
                    foreach (var c in group)
                    {
                        int mask = (Find(c,null) < c.Token.Length ? 1 : 0)
                            | (Find(c,shipped) < c.Token.Length ? 2 : 0)
                            | (Find(c,candidate,branch:true) < c.Token.Length ? 4 : 0);
                        counts[mask]++;
                    }
                    Console.WriteLine(JsonSerializer.Serialize(new {name,duo=group.Key.Duo,broad=group.Key.Broad,counts}));
                }
            }
            return;
        }
        if (command == "route-test")
        {
            var w = JsonSerializer.Deserialize<float[]>(File.ReadAllText(path))!;
            foreach (var (name, graph) in maps["transfer"])
            {
                var cases = Cases(new() { [name] = graph }, 3181991, 2048);
                foreach (bool duo in new[] {false,true})
                {
                    var group = cases.Where(c => c.Duo == duo).ToArray();
                    bool Found(Case c, float[]? policy, bool mute = false) => Find(c,policy,mute) < c.Token.Length;
                    int better=0,worse=0;
                    foreach (var c in group)
                    {
                        bool ours=Found(c,w), old=Found(c,null);
                        if (ours && !old) better++;
                        if (!ours && old) worse++;
                    }
                    Console.WriteLine(JsonSerializer.Serialize(new {name,duo,n=group.Length,
                        model=group.Count(c=>Found(c,w)), v5=group.Count(c=>Found(c,null)),
                        muted=group.Count(c=>Found(c,w,true)), better,worse}));
                }
            }
            return;
        }
        if (File.Exists(path)) throw new IOException("Use a new candidate model path.");
        var valid = Cases(maps["validation"], 256122, 240,branch);
        var rng = new Random(99407);
        var elite = new List<float[]>();
        double bestScore = -1;
        float[] best = [];
        for (int gen = 0; gen < 12; gen++)
        {
            var train = Cases(maps["train"], 148900+gen*37, 64,branch);
            var candidates = new List<(float[] W,double Merit)>();
            for (int k = 0; k < 36; k++)
            {
                var w = new float[6];
                for (int j = 0; j < w.Length; j++)
                    w[j] = (elite.Count != 0 && k < 30 ? elite[k%elite.Count][j] : 0) +
                        (float)((rng.NextDouble()*2-1)*(gen == 0 || k >= 30 ? 3 : .75));
                candidates.Add((w,Score(train,w,branch)));
            }
            elite = candidates.OrderByDescending(x=>x.Merit).Take(6).Select(x=>x.W).ToList();
            foreach (var w in elite)
            {
                double score = Score(valid,w,branch);
                if (score > bestScore) { bestScore = score; best = w; }
            }
        }
        File.WriteAllText(path,JsonSerializer.Serialize(best)+"\n");
        Console.WriteLine($"Validation discounted discovery {bestScore:F4}");
    }
}
