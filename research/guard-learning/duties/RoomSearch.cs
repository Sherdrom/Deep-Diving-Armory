// A room-search experiment. Both a visit and a radio report are negative observations
// when the search continues. The hidden token and its motion are available only to the judge.
internal sealed class RoomSearch
{
    private readonly int[][] links;
    private readonly double[] mass, next;
    private readonly bool[] onPath;
    private readonly double movement, discount, reservation, peerResidual;
    private int lastStep, peerGoal = -1, peerStep = -10;

    internal RoomSearch(int[][] links, int[,] distance, int start, float[] weights)
    {
        this.links = links;
        mass = new double[links.Length];
        next = new double[links.Length];
        onPath = new bool[links.Length];
        static double Unit(float w) => 1 / (1 + Math.Exp(-w));
        movement = Unit(weights[0]);
        double radius = 1 + 5 * Unit(weights[1]);
        double far = Unit(weights[2]);
        discount = Unit(weights[3]);
        reservation = Unit(weights[4]);
        peerResidual = Unit(weights[5]);
        for (int room = 0; room < links.Length; room++)
        {
            int hops = distance[start,room];
            mass[room] = hops > 0 ? far + (1 - far) / (1 + Math.Exp(2 * (hops - radius))) : far;
        }
        mass[start] = 0;
    }

    private void Advance(int step)
    {
        while (lastStep < step)
        {
            Array.Clear(next);
            for (int room = 0; room < links.Length; room++)
            {
                if (links[room].Length == 0) continue;
                next[room] += mass[room] * (1 - movement);
                double flow = mass[room] * movement / links[room].Length;
                foreach (int neighbor in links[room]) next[neighbor] += flow;
            }
            Array.Copy(next,mass,mass.Length);
            lastStep++;
        }
    }

    internal void Visit(int room, int step)
    {
        Advance(step);
        mass[room] = 0;
    }

    internal void Receive(int room, int destination, int step)
    {
        Advance(step);
        mass[room] *= peerResidual;
        peerStep = step;
        peerGoal = destination;
    }

    // Count each room once per hypothetical walk. Returning through a corridor is legal.
    private double Value(int room, int depth)
    {
        bool repeated = onPath[room];
        double value = repeated ? 0 : mass[room];
        if (room == peerGoal && lastStep - peerStep <= 1) value *= 1 - reservation;
        if (depth > 1)
        {
            onPath[room] = true;
            double future = 0;
            foreach (int neighbor in links[room]) future = Math.Max(future,Value(neighbor,depth-1));
            value += discount * future;
            onPath[room] = repeated;
        }
        return value;
    }

    internal int Choose(int here, int salt)
    {
        int best = -1;
        double bestScore = double.NegativeInfinity;
        onPath[here] = true;
        foreach (int exit in links[here])
        {
            uint tie = unchecked(((uint)exit + 1) * 2654435761u ^ (uint)salt * 2246822519u);
            tie = unchecked((tie ^ (tie >> 16)) * 3266489917u);
            double score = Value(exit,4) + (tie & 0xffff) * 1e-13;
            if (score > bestScore) { bestScore = score; best = exit; }
        }
        onPath[here] = false;
        return best;
    }
}
