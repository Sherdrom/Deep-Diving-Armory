// Short plans on Barotrauma's hull graph. Both patrols can revise their plans on arrival.
internal sealed class ItineraryMap
{
    internal const int Steps = 4;
    internal readonly int[][][] Walks;
    internal ItineraryMap(int[][] links)
    {
        Walks = new int[links.Length][][];
        var path = new int[Steps];
        for (int start = 0; start < links.Length; start++)
        {
            var walks = new List<int[]>();
            void Extend(int room, int depth)
            {
                if (depth == Steps) { walks.Add((int[])path.Clone()); return; }
                foreach (int next in links[room])
                {
                    path[depth] = next;
                    Extend(next, depth + 1);
                }
            }
            Extend(start, 0);
            Walks[start] = walks.ToArray();
        }
    }
}

internal sealed class ItineraryPatrol
{
    private readonly ItineraryMap map;
    private readonly int[] lastVisit, lastReport;
    private readonly double[] prior, value;
    private readonly double revisitTime, reportCredit, intentCredit, discount;
    private readonly int salt;
    private int[] intent = [];
    private int intentLength, issued = -10;

    internal ItineraryPatrol(ItineraryMap map, int[,] distances, int origin, int salt, float[] weights)
    {
        this.map = map;
        this.salt = salt;
        int count = map.Walks.Length;
        lastVisit = Enumerable.Repeat(-1000, count).ToArray();
        lastReport = Enumerable.Repeat(-1000, count).ToArray();
        prior = new double[count];
        value = new double[count];
        static double Unit(float x) => 1 / (1 + Math.Exp(-x));
        double radius = 1 + 5 * Unit(weights[0]), remote = Unit(weights[1]);
        revisitTime = 2 + 22 * Unit(weights[2]);
        reportCredit = Unit(weights[3]);
        intentCredit = Unit(weights[4]);
        discount = .3 + .7 * Unit(weights[5]);
        for (int room = 0; room < count; room++)
        {
            int hops = distances[origin, room];
            if (room != origin && hops == 0) hops = 7;
            prior[room] = remote + (1 - remote) / (1 + Math.Exp(2 * (hops - radius)));
        }
    }

    internal void Receive(int peerRoom, int[] plan, int count, int step)
    {
        lastReport[peerRoom] = step;
        issued = step;
        intent = plan;
        intentLength = Math.Min(count, plan.Length);
    }

    internal void Visit(int here, int step) => lastVisit[here] = step;

    internal int[] Plan(int here, int step)
    {
        for (int room = 0; room < value.Length; room++)
        {
            double ownAge = Math.Min(1, (step - lastVisit[room]) / revisitTime);
            double peerAge = Math.Min(1, (step - lastReport[room]) / revisitTime);
            value[room] = prior[room] * Math.Min(ownAge, 1 - reportCredit * (1 - peerAge));
        }
        int age = step - issued;
        if (age < 2)
        {
            // A report is a plan, not evidence that the sender reached any of these rooms.
            for (int i = intentLength - 1; i >= age; i--)
            {
                int room = intent[i];
                if (Array.IndexOf(intent, room, age, i - age) >= 0) continue;
                value[room] *= 1 - intentCredit / (1 + .25 * (i - age) + .5 * age);
            }
        }
        int[] best = [];
        double highest = double.NegativeInfinity;
        uint tieBest = 0;
        foreach (int[] path in map.Walks[here])
        {
            double score = 0, factor = 1;
            uint tie = unchecked((uint)salt);
            for (int i = 0; i < path.Length; i++)
            {
                if (path[i] != here && Array.IndexOf(path, path[i], 0, i) < 0)
                    score += factor * value[path[i]];
                factor *= discount;
                tie = unchecked((tie ^ ((uint)path[i] + 1)) * 16777619u);
            }
            if (score > highest || score == highest && tie > tieBest)
            {
                highest = score;
                tieBest = tie;
                best = path;
            }
        }
        return best;
    }
}
