// Research candidate. A visit or a received patrol report is the only source of room history.
internal sealed class BranchSearch(int rooms, int origin)
{
    private readonly double[] own = Empty(rooms), peer = Empty(rooms), reserved = Empty(rooms);
    private static double[] Empty(int n) => Enumerable.Repeat(double.NegativeInfinity, n).ToArray();
    private static double Age(double last, double now) => Math.Clamp((now - last) / 24, 0, 1);
    private static readonly double[] discount = [0, 1, .75, .5625, .421875, .31640625, .2373046875];

    internal void Visit(int room, double now) => own[room] = now;

    internal void Receive(int room, int destination, double now)
    {
        peer[room] = now;
        if (destination >= 0) reserved[destination] = now;
    }

    internal int Choose(int here, int[][] links, int[,] distance, double now, int salt, float[] weights)
    {
        int best = -1;
        double highest = double.NegativeInfinity;
        foreach (int exit in links[here])
        {
            double first = 0, second = 0;
            for (int room = 0; room < rooms; room++)
            {
                int hops = distance[here,room];
                if (hops < 2 || distance[exit,room] != hops - 1) continue;
                double freshness = Age(Math.Max(own[room],peer[room]),now);
                double value = discount[hops] * freshness;
                if (value > first) { second = first; first = value; }
                else if (value > second) second = value;
            }
            int fromStart = distance[origin,exit];
            if (exit != origin && fromStart == 0) fromStart = 7;
            uint tie = unchecked(((uint)exit + 1) * 2654435761u ^ (uint)salt * 2246822519u);
            tie = unchecked((tie ^ (tie >> 16)) * 3266489917u);
            double ownAge = Age(own[exit],now), peerAge = Age(peer[exit],now);
            double score = weights[0] * ownAge + weights[1] * peerAge
                + weights[2] * Math.Clamp((now - reserved[exit]) / 5, 0, 1)
                + weights[3] * first + weights[4] * second
                + weights[5] * Math.Min(ownAge,peerAge) / (1 + fromStart)
                + (tie & 0xffff) * 1e-10;
            if (score > highest) { best = exit; highest = score; }
        }
        return best;
    }
}
