using DDA.EnemyAI;

internal enum Ending { Wipe, Withdraw, Cleared, Draw }

internal readonly record struct Outcome(Ending End, bool Hunter, bool Downed, bool Found, int Deepest)
{
    internal double Score => Hunter ? (Downed ? 1 : 0) : End switch
    {
        Ending.Wipe => 1, Ending.Withdraw => 0.85, Ending.Cleared => -1, _ => 0
    };
}

internal sealed class Deck(int[][] graph)
{
    internal readonly int[][] Neighbors = graph;
    internal readonly int[,] Dist = MakeDistances(graph);
    internal readonly int[] Hubs = Enumerable.Range(0, graph.Length).Where(i => graph[i].Length >= 2).ToArray();
    private static int[,] MakeDistances(int[][] g)
    {
        int n = g.Length;
        var d = new int[n, n];
        for (int src = 0; src < n; src++)
        {
            for (int j = 0; j < n; j++) d[src, j] = n + 1;
            d[src, src] = 0;
            Queue<int> q = new();
            q.Enqueue(src);
            while (q.TryDequeue(out int at))
                foreach (int next in g[at])
                    if (d[src, next] > d[src, at] + 1)
                    {
                        d[src, next] = d[src, at] + 1;
                        q.Enqueue(next);
                    }
        }
        return d;
    }
    internal int Toward(int room, int dest)
    {
        foreach (int r in Neighbors[room]) if (Dist[r, dest] < Dist[room, dest]) return r;
        return room;
    }
}

internal sealed class Encounter
{
    internal const int Turns = 22;
    private readonly Deck deck;
    private readonly int home, entry, sideRoom, hideRoom, raiders, style, order;
    internal int OpponentStyle => style;
    private readonly bool hasBuddy, hunter, dispersed, missionRoster;
    private readonly int buddyRoom;
    private readonly double[,] rolls = new double[Turns, 12];

    internal Encounter(Deck deck, int seed, bool hunter, bool dispersed = false, bool missionRoster = false)
    {
        this.deck = deck;
        this.dispersed = dispersed;
        this.missionRoster = missionRoster;
        this.hunter = hunter;
        var rng = new Random(seed);
        home = deck.Hubs[rng.Next(deck.Hubs.Length)];
        int[] local = Enumerable.Range(0, deck.Neighbors.Length).Where(i => deck.Dist[home, i] is >= 1 and <= 4).ToArray();
        int[] outside = local.Where(i => deck.Dist[home, i] >= 2).ToArray();
        if (outside.Length == 0) outside = local;
        entry = outside[rng.Next(outside.Length)];
        sideRoom = local[rng.Next(local.Length)];
        hideRoom = local[rng.Next(local.Length)];
        raiders = 1 + rng.Next(2);
        style = rng.Next(4); // assault, noisy feint, quiet explorer, withdraw after a contest
        hasBuddy = rng.Next(2) == 0;
        order = rng.Next(1024);
        // Two distinct mission posts in the dispersed scenario, sometimes already covered locally.
        buddyRoom = dispersed && order % 4 != 0 ? sideRoom : home;
        for (int i = 0; i < Turns; i++)
            for (int j = 0; j < 12; j++) rolls[i, j] = rng.NextDouble();
    }

    internal Outcome Run(DutyAction[]? table)
    {
        // Room-token game only. Encounters use fixed game dice, independent of the network.
        Span<int> players = stackalloc int[2] { entry, sideRoom };
        Span<int> down = stackalloc int[2] { 0, 0 };
        Span<bool> left = stackalloc bool[2] { false, false };
        Span<bool> guardReady = stackalloc bool[2] { false, false }, buddyReady = stackalloc bool[2] { false, false };
        Span<int> visits = stackalloc int[deck.Neighbors.Length];
        visits.Fill(-1);
        int guard = home, cue = -1, age = 99, coveredUntil = -1, lastLoss = -1, losses = 0;
        int guardHp = 2, buddyHp = hasBuddy ? 2 : 0, allDownTicks = 0, deep = 0;
        bool found = false, downed = false, hadContact = false, report = false;
        // A mission's requirekill list is distinct from all friendly combatants:
        // reinforcements may protect a designated resident in a different room.
        int residentRoom = sideRoom == home ? hideRoom : sideRoom;
        int residentHp = missionRoster && !hunter ? 3 : 0;
        bool guardRequired = !missionRoster || hunter || order % 3 == 0;
        bool buddyRequired = !missionRoster || hunter || (hasBuddy && order % 3 == 1);
        Span<bool> residentReady = stackalloc bool[2] { false, false };
        for (int t = 0; t < Turns; t++)
        {
            visits[guard] = t;
            age++;
            if (guard == home) coveredUntil = buddyHp > 0 && buddyRoom == home ? t + 3 : -1;
            int seen = -1, heard = -1;
            bool heardReport = false;

            for (int p = 0; p < raiders; p++)
            {
                if (left[p] || down[p] > 0) continue;
                if (guardHp <= 0) continue;
                if (players[p] == guard) seen = players[p];
                else if (deck.Dist[guard, players[p]] == 1 && rolls[t, p] < (style == 2 ? 0.12 : 0.7))
                    { heard = players[p]; heardReport = false; }
                else if (residentHp > 0 && players[p] == residentRoom && t % 2 == 0)
                { heard = residentRoom; heardReport = true; }
                else if (buddyHp > 0 && players[p] == buddyRoom && t % 2 == 0)
                { heard = buddyRoom; heardReport = true; }
            }
            if (hadContact && seen < 0)
            {
                losses = lastLoss == cue ? Math.Min(3, losses + 1) : 1;
                lastLoss = cue;
            }
            hadContact = seen >= 0;
            if (seen >= 0) { found = true; cue = seen; age = 0; report = false; }
            else if (heard >= 0) { cue = heard; age = 0; report = heardReport; }
            bool fresh = age < 4;
            var obs = new DutyObservation(hunter, fresh, cue == home, guard == home, coveredUntil >= t, losses >= 2, dispersed && report, guard == cue);
            if (guardHp > 0 && !hadContact)
            {
                // Rule counterpart: ordinary patrol when idle, return on expiry and hold for repeated lures/allies.
                DutyAction act = table != null ? table[obs.Key & (table.Length - 1)] :
                    fresh ? (obs.Repeated || obs.PostCovered ? DutyAction.Anchor : DutyAction.Follow) :
                    (cue >= 0 && guard != home ? DutyAction.Anchor : DutyAction.Patrol);
                if (missionRoster && hunter && !fresh && act == DutyAction.Anchor) act = DutyAction.Patrol;
                if (act == DutyAction.Anchor) guard = deck.Toward(guard, home);
                else if (act == DutyAction.Follow && fresh) guard = deck.Toward(guard, cue);
                else
                {
                    int[] neighbors = deck.Neighbors[guard];
                    int best = -1, last = int.MaxValue;
                    for (int j = 0; j < neighbors.Length; j++)
                    {
                        int room = neighbors[(j + order) % neighbors.Length];
                        if (visits[room] < last) { best = room; last = visits[room]; }
                    }
                    if (best >= 0) guard = best;
                }
            }
            for (int p = 0; p < raiders; p++)
            {
                if (left[p] || down[p] > 0) continue;
                int at = players[p];
                bool localGuard = guardHp > 0 && at == guard, localBuddy = buddyHp > 0 && at == buddyRoom;
                bool localResident = residentHp > 0 && at == residentRoom;
                bool contest = (localGuard && guardReady[p]) || (localBuddy && buddyReady[p]) || (localResident && residentReady[p]);
                residentReady[p] = localResident;
                guardReady[p] = localGuard; buddyReady[p] = localBuddy;
                if (localGuard) found = true;
                if (contest)
                {

                    if (rolls[t, 2+p] < ((localGuard && (localBuddy || localResident)) || (localBuddy && localResident) ? 0.59 : 0.34))
                    { down[p] = 1; downed = true; continue; }
                    if (rolls[t, 4+p] < 0.46)
                    {
                        if (localResident && (!localGuard || (order + t + p) % 2 == 0)) residentHp--;
                        else if (localGuard) guardHp--; else buddyHp--;
                    }
                }
                int other = 1 - p;
                if (raiders == 2 && down[other] > 0 && !left[other] && players[other] == at && rolls[t, 6+p] < 0.35)
                    down[other] = 0;
                bool withdraw = (style == 3 && found && t >= 3) || (style == 1 && t >= 12);
                if (withdraw && at == entry) { left[p] = true; continue; }
                int targetPost = dispersed && hasBuddy && buddyHp > 0 && (guardHp <= 0 || ((order+p) % 2 == 0 && t < 12))
                    ? buddyRoom : home;
                if (residentHp > 0) targetPost = residentRoom;
                int dest = withdraw ? entry : style switch
                {
                    0 => targetPost,
                    1 => t % 6 < 3 ? sideRoom : entry,
                    2 => t < 9 ? hideRoom : targetPost,
                    _ => p == 0 ? targetPost : sideRoom
                };
                if (rolls[t, 8+p] < 0.72) players[p] = deck.Toward(at, dest);
                deep = Math.Max(deep, players[p] == home ? 2 : players[p] != entry ? 1 : 0);
            }
            if ((!guardRequired || guardHp <= 0) && (!buddyRequired || buddyHp <= 0) && residentHp <= 0) return new(Ending.Cleared, hunter, downed, found, deep);
            for (int p = 0; p < raiders; p++)
                if (down[p] > 0 && rolls[t, 10+p] < 0.08) down[p] = 0; // short in-game recovery window
            bool active = false, withdrew = false;
            for (int p = 0; p < raiders; p++)
            { active |= !left[p] && down[p] == 0; withdrew |= left[p]; }
            if (!active && withdrew) return new(Ending.Withdraw, hunter, downed, found, deep);
            allDownTicks = !active ? allDownTicks + 1 : 0;
            if (allDownTicks >= 2) return new(Ending.Wipe, hunter, downed, found, deep);
        }
        return new(Ending.Draw, hunter, downed, found, deep);
    }
}
