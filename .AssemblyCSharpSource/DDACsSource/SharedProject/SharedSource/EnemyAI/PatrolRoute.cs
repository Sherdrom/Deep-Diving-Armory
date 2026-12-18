namespace DDA.EnemyAI;

// The room graph is authored map data. Only the actor's own visits and received messages update its memory.
internal sealed class PatrolRoute(int rooms)
{
    private readonly double[] own = Empty(rooms), peer = Empty(rooms), reserved = Empty(rooms);
    private static double[] Empty(int length) => Enumerable.Repeat(double.NegativeInfinity, length).ToArray();
    internal void Visit(int room, double now) => own[room] = now;
    // A timed-out v6 destination is an attempt, never a physical visit in G1.
    private readonly double[] arrivals = Empty(rooms);
    internal void Arrive(int room, double now) => arrivals[room] = own[room] = now;

    internal void WriteVisits(int room, double now, Span<double> node)
    {
        node[0] = Age(arrivals[room], now);
        node[1] = double.IsFinite(arrivals[room]) ? 1 : 0;
        node[2] = Age(peer[room], now);
        node[3] = double.IsFinite(peer[room]) ? 1 : 0;
        node[4] = Math.Clamp((now - reserved[room]) / 5, 0, 1);
        node[5] = double.IsFinite(reserved[room]) ? 1 : 0;
    }

    // Post-inference blindspot tie-breaker used ONLY when no fresh clue exists (zero weight/ABI change).
    // Breaks the 24s ownAge saturation loop so unvisited dead-end rooms get swept instead of A<->B<->C cycling.
    internal double ExplorationBonus(int room, double now)
    {
        bool selfVisited = double.IsFinite(arrivals[room]);
        bool peerVisited = double.IsFinite(peer[room]);
        if (!selfVisited && !peerVisited) return 0.45;
        double latest = Math.Max(arrivals[room], peer[room]);
        double stale = now - latest;
        if (!selfVisited || stale >= 45.0) return 0.28;
        if (stale >= 30.0) return 0.15;
        return 0.0;
    }

    // Keep wins ties. Prefer unblocked routes, or retry the oldest failure if all are blocked.
    // When temperature > 0 (e.g. N6-N7 tier gradient), sample deterministically via stackalloc softmax.
    internal static int Select(ReadOnlySpan<double> scores, ReadOnlySpan<bool> legal,
        ReadOnlySpan<double> retryAfter, int keep, double now, double temperature = 0.0, int salt = 0,
        PatrolRoute? explore = null, double exploreScale = 0.0)
    {
        bool useExplore = explore != null && exploreScale > 0.0;
        int best = keep;
        double earliest = keep < 0 ? double.PositiveInfinity : Math.Max(now, retryAfter[keep]);
        double maxScore = keep < 0 ? double.NegativeInfinity : scores[keep] + (useExplore ? explore!.ExplorationBonus(keep, now) * exploreScale : 0.0);
        for (int i = 0; i < legal.Length; i++)
        {
            if (!legal[i]) continue;
            double retry = Math.Max(now, retryAfter[i]);
            double sc = scores[i] + (useExplore ? explore!.ExplorationBonus(i, now) * exploreScale : 0.0);
            if (retry < earliest)
            {
                earliest = retry;
                best = i;
                maxScore = sc;
            }
            else if (retry == earliest && (best < 0 || sc > maxScore))
            {
                best = i;
                maxScore = sc;
            }
        }
        if (temperature <= 0.0 || best < 0) return best;
        double sum = 0.0;
        int eligibleCount = 0;
        for (int i = 0; i < legal.Length; i++)
        {
            if (!legal[i] && i != keep) continue;
            if (Math.Max(now, retryAfter[i]) != earliest) continue;
            double sc = scores[i] + (useExplore ? explore!.ExplorationBonus(i, now) * exploreScale : 0.0);
            sum += Math.Exp(Math.Clamp((sc - maxScore) / temperature, -30.0, 0.0));
            eligibleCount++;
        }
        if (eligibleCount <= 1 || sum <= 0.0) return best;
        uint h = unchecked((uint)salt * 2654435761u ^ (uint)(int)(now * 4.0) * 2246822519u ^ 0x9e3779b9u);
        h = unchecked((h ^ (h >> 16)) * 3266489917u);
        h ^= h >> 15;
        double draw = (h & 0x00ffffffu) / (double)0x01000000u * sum;
        double acc = 0.0;
        for (int i = 0; i < legal.Length; i++)
        {
            if (!legal[i] && i != keep) continue;
            if (Math.Max(now, retryAfter[i]) != earliest) continue;
            double sc = scores[i] + (useExplore ? explore!.ExplorationBonus(i, now) * exploreScale : 0.0);
            acc += Math.Exp(Math.Clamp((sc - maxScore) / temperature, -30.0, 0.0));
            if (acc >= draw) return i;
        }
        return best;
    }

    internal void Receive(int room, int destination, double now)
    {
        peer[room] = now;
        if (destination >= 0) reserved[destination] = now;
    }
    private static double Age(double last, double now) => Math.Clamp((now - last) / 24, 0, 1);

    // A shared linear output neuron ranks each candidate. A hash breaks exact ties independently per NPC.
    internal int Choose(int at, int[][] links, int[,] distance, double now, int salt, ReadOnlySpan<float> w)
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
