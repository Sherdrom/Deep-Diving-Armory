namespace DDA.EnemyAI;

// The room graph is authored map data. Only the actor's own visits and received messages update its memory.
internal sealed class PatrolRoute(int rooms)
{
    private readonly double[] own = Empty(rooms), peer = Empty(rooms), reserved = Empty(rooms);
    private static double[] Empty(int length) => Enumerable.Repeat(double.NegativeInfinity, length).ToArray();
    private readonly double[] actualVisits = Empty(rooms);
    internal void Visit(int room, double now) => own[room] = now;
    internal void Arrived(int room, double now) => actualVisits[room] = own[room] = now;
    internal (double? own,double? peer,double? claim)[] GraphVisits(double now)
    {
        double? AgeOf(double at) => double.IsNegativeInfinity(at) ? null : Math.Max(0,now-at);
        return Enumerable.Range(0,own.Length)
            .Select(i=>(AgeOf(actualVisits[i]),AgeOf(peer[i]),AgeOf(reserved[i]))).ToArray();
    }
    internal void Receive(int room, int destination, double now)
    {
        peer[room] = now;
        if (destination >= 0) reserved[destination] = now;
    }
    private static double Age(double last, double now) => Math.Clamp((now - last) / 24, 0, 1);

    // A shared linear output neuron ranks each candidate. A hash breaks exact ties independently per NPC.
    internal int Choose(int at, int[][] links, int[,] distance, double now, int salt, ReadOnlySpan<float> w, System.Action<int,double>? option=null, RouteCapture? capture=null)
    {
        int best = -1;
        double bestScore = double.NegativeInfinity;
        for (int room = 0; room < links.Length; room++)
        {
            int hops = distance[at, room];
            if (room == at || hops < 1 || hops > 6 || links[room].Length == 0) continue;

            double frontier = 0;
            foreach (int next in links[room]) frontier += Age(Math.Max(own[next], peer[next]), now);
            uint tie = unchecked(((uint)room + 1) * 2654435761u ^ (uint)salt * 2246822519u);
            tie = unchecked((tie ^ (tie >> 16)) * 3266489917u);
            double score = w[0] * Age(own[room], now) + w[1] * Age(peer[room], now)
                + w[2] * Math.Clamp((now - reserved[room]) / 5, 0, 1) + w[3] / hops
                + w[4] * frontier / links[room].Length + w[5] * Math.Min(links[room].Length, 5) / 5.0
                + (tie & 0xffff) * 1e-10;
            capture?.Add(room, new double[] {
                Age(own[room], now), Age(peer[room], now), Math.Clamp((now - reserved[room]) / 5, 0, 1),
                1.0 / hops, frontier / links[room].Length, Math.Min(links[room].Length, 5) / 5.0
            }, score);
            option?.Invoke(room,score);
            if (score > bestScore) { best = room; bestScore = score; }
        }
        return best;
    }

    internal static int[,] Distances(int[][] links)
    {
        int n = links.Length;
        var d = new int[n, n];
        var queue = new Queue<int>();
        for (int src = 0; src < n; src++)
        {
            queue.Enqueue(src);
            while (queue.TryDequeue(out int at))
            {
                if (d[src, at] == 6) continue;
                foreach (int next in links[at])
                {
                    if (next == src || d[src, next] != 0) continue;
                    d[src, next] = d[src, at] + 1;
                    queue.Enqueue(next);
                }
            }
        }
        return d;
    }
}
