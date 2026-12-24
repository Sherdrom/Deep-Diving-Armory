namespace DDA.EnemyAI;

internal enum PatrolStyle { Original, Coordinated, Survey, Learned }

internal sealed class HunterPatrol
{
    private readonly Character actor;
    private readonly Submarine? assignedBoat;
    private readonly Hull? homeHull;
    private readonly GuardPlace post;
    private readonly bool survey, learned, sector;
    private readonly int initialContext, sectorRadius;
    internal HunterPatrol(Character actor, PatrolStyle style, bool sector = false, int sectorRadius = 3)
    {
        this.actor = actor;
        this.sector = sector;
        this.sectorRadius = sectorRadius;
        homeHull = actor.CurrentHull;
        post = GuardPlace.At(actor.Submarine, actor.WorldPosition);
        assignedBoat = homeHull?.Submarine;
        initialContext = Context(actor);
        learned = style == PatrolStyle.Learned;
        survey = !sector && (style == PatrolStyle.Survey || style == PatrolStyle.Learned && traversal.Value[initialContext] > 0);
    }
    internal static int Context(Character actor)
    {
        bool ally = Character.CharacterList.Any(c => c != actor && c.CurrentHull == actor.CurrentHull &&
            GuardSystem.SameSquad(actor,c) && GuardSenses.CanSee(actor,c));
        return (actor.CurrentHull?.Rect.Width >= 700 ? 1 : 0) | (ally ? 2 : 0);
    }
    internal sealed class Map
    {
        internal readonly Hull[] Rooms;
        internal readonly WayPoint[] Goals;
        internal readonly Dictionary<Hull, WayPoint[]> FloorNodes;
        internal readonly Dictionary<Hull, int> Index;
        internal readonly int[][] Links;
        internal readonly int[,] Distance;
        internal readonly Lazy<GuardNeuralBrain.PointMap> Points;

        internal Map(Submarine sub)
        {
            var paths = WayPoint.WayPointList.Where(w => w.SpawnType == SpawnType.Path &&
                w.CurrentHull?.Submarine == sub).ToArray();
            FloorNodes = paths.GroupBy(w => w.CurrentHull!).ToDictionary(g => g.Key, g => g.ToArray());
            var nodes = paths.Where(w => !w.IsDisabled).ToArray();
            Points = new(() => new GuardNeuralBrain.PointMap(nodes));
            var byRoom = nodes.GroupBy(w => w.CurrentHull!).OrderBy(g => g.Key.ID).ToArray();
            Rooms = byRoom.Select(g => g.Key).ToArray();
            Goals = byRoom.Select(g => g
                .OrderBy(w => w.Ladders != null || w.Stairs != null || w.ConnectedGap != null)
                .ThenBy(w => Vector2.DistanceSquared(w.WorldPosition,g.Key.WorldPosition)).First()).ToArray();
            Index = Rooms.Select((h,i) => (h,i)).ToDictionary(p => p.h,p => p.i);
            var edges = Rooms.Select(_ => new HashSet<int>()).ToArray();
            foreach (var w in nodes)
            {
                int i = Index[w.CurrentHull];
                foreach (var link in w.linkedTo)
                {
                    if (link is not WayPoint { CurrentHull: { } h, SpawnType: SpawnType.Path, IsDisabled: false } ||
                        !Index.TryGetValue(h,out int j) || j == i) continue;
                    edges[i].Add(j);
                    edges[j].Add(i);
                }
            }
            Links = edges.Select(e => e.Order().ToArray()).ToArray();
            Distance = PatrolRoute.Distances(Links);
        }
    }

    private static readonly ConditionalWeakTable<Submarine,Map> maps = new();
    internal static ReadOnlySpan<WayPoint> FloorCandidates(Hull room) =>
        room.Submarine is { } sub && maps.GetValue(sub, static s => new Map(s)).FloorNodes.TryGetValue(room, out var nodes)
            ? nodes : ReadOnlySpan<WayPoint>.Empty;

    internal static int Hops(Hull from, Hull to)
    {
        if (from.Removed || to.Removed || from.Submarine == null || from.Submarine != to.Submarine) return -1;
        if (from == to) return 0;
        var map = maps.GetValue(from.Submarine, static s => new Map(s));
        if (!map.Index.TryGetValue(from, out int a) || !map.Index.TryGetValue(to, out int b)) return -1;
        int d = map.Distance[a, b];
        return d > 0 ? d : 99;
    }
    internal static Hull Overwatch(Character actor, Hull target)
    {
        if (actor.CurrentHull is not { } from || from.Submarine == null || target.Submarine != from.Submarine)
            return target;
        var map = maps.GetValue(from.Submarine, static s => new Map(s));
        if (!map.Index.TryGetValue(from,out int here) || !map.Index.TryGetValue(target,out int clue)) return target;
        int best = OverwatchIndex(map, here, clue, null, null, 0);
        return best < 0 ? target : map.Rooms[best];
    }

    internal static int OverwatchIndex(Map map, int here, int clue, bool[]? legal, double[]? retryAfter, double now)
    {
        int best = -1, distance = int.MaxValue;
        for (int i = 0; i < map.Rooms.Length; i++)
        {
            Hull room = map.Rooms[i];
            int hops = map.Distance[here,i];
            if (hops >= distance || i != here && (hops <= 0 || legal != null && !legal[i]) ||
                here != clue && map.Distance[here,clue] > 0 && hops >= map.Distance[here,clue] + map.Distance[i,clue] ||
                retryAfter != null && retryAfter[i] > now || room.Removed || room.FireCount > 0 ||
                room.LethalPressure > 0 || room.WaterPercentage > 40f ||
                map.Goals[i].IsDisabled || map.Goals[i].Removed ||
                !GuardCombatPolicy.Overwatch(map.Distance[i,clue], room.Rect.Width)) continue;
            best = i;
            distance = hops;
        }
        return best;
    }

    internal static Hull DryChoke(Character actor, Hull target, Hull home)
    {
        if (actor.CurrentHull is not { } from || from.Submarine == null || target.Submarine != from.Submarine)
            return home;
        var map = maps.GetValue(from.Submarine, static s => new Map(s));
        if (!map.Index.TryGetValue(from, out int here) || !map.Index.TryGetValue(target, out int clue))
            return home;
        int best = -1, bestClue = int.MaxValue, bestHere = int.MaxValue;
        for (int i = 0; i < map.Rooms.Length; i++)
        {
            Hull room = map.Rooms[i];
            int dc = map.Distance[i, clue];
            if (dc is < 1 or > 2 || room.Removed || room.FireCount > 0 || room.LethalPressure > 0 ||
                room.WaterPercentage > 35f || map.Goals[i].IsDisabled || map.Goals[i].Removed) continue;
            int dh = i == here ? 0 : map.Distance[here, i];
            if (dh == 0 && i != here) continue;
            if (dc < bestClue || dc == bestClue && dh < bestHere)
            {
                best = i;
                bestClue = dc;
                bestHere = dh;
            }
        }
        return best >= 0 ? map.Rooms[best] : home;
    }

    internal static bool LeadsTo(Hull from, Hull next, Hull goal)
    {
        if (from == goal || from.Submarine == null || next.Submarine != from.Submarine || goal.Submarine != from.Submarine) return false;
        var map = maps.GetValue(from.Submarine, s => new Map(s));
        if (!map.Index.TryGetValue(from,out int a) || !map.Index.TryGetValue(next,out int b) ||
            !map.Index.TryGetValue(goal,out int c) || map.Distance[a,b] != 1) return false;
        return b == c || map.Distance[b,c] > 0 && map.Distance[a,c] == map.Distance[b,c] + 1;
    }
    internal static float ArrivalSeconds(Hull from, Hull to)
    {
        if (from == to) return 0;
        if (from.Submarine == null || from.Submarine != to.Submarine) return float.PositiveInfinity;
        var layout = maps.GetValue(from.Submarine, s => new Map(s));
        if (!layout.Index.TryGetValue(from,out int a) || !layout.Index.TryGetValue(to,out int b)) return float.PositiveInfinity;
        int hops = layout.Distance[a,b];
        // Fitted to first sampled arrivals, with a 12-second observation window.
        return hops == 0 ? float.PositiveInfinity : Math.Min(12f,5.30615567f + 1.92549571f * hops);
    }

    internal static Hull? NextSweepRoom(Hull post, Dictionary<Hull,double> attempts)
    {
        var layout = maps.GetValue(post.Submarine, s => new Map(s));
        if (!layout.Index.TryGetValue(post,out int start)) return null;
        return Enumerable.Range(0, layout.Rooms.Length)
            .Where(i => layout.Distance[start,i] is 1 or 2 && !layout.Rooms[i].Removed)
            .OrderBy(i => attempts.GetValueOrDefault(layout.Rooms[i],double.NegativeInfinity))
            .ThenByDescending(i => layout.Distance[start,i]).ThenBy(i => layout.Rooms[i].ID)
            .Select(i => layout.Rooms[i]).FirstOrDefault();
    }
    internal static Hull? NextRoundRoom(Hull start, Hull post, Dictionary<Hull,double> attempts)
    {
        var layout = maps.GetValue(start.Submarine, s => new Map(s));
        if (!layout.Index.TryGetValue(start,out int here)) return null;
        return layout.Links[here].Select(i => layout.Rooms[i]).Where(h => h != post && !h.Removed)
            .OrderBy(h => attempts.GetValueOrDefault(h,double.NegativeInfinity))
            .ThenBy(h => Vector2.DistanceSquared(h.WorldPosition,start.WorldPosition)).FirstOrDefault();
    }
    private static readonly float[] weights = LoadWeights("DDA.HunterPatrolWeights",6);
    private static readonly Lazy<float[]> traversal = new(() => LoadWeights("DDA.HunterTraversalWeights",4));
    private static float[] LoadWeights(string name,int length)
    {
        using var stream = typeof(HunterPatrol).Assembly.GetManifestResourceStream(name);
        using var reader = new System.IO.StreamReader(stream ?? throw new InvalidOperationException("Missing hunter route model"));
        var w = System.Text.Json.JsonSerializer.Deserialize<float[]>(reader.ReadToEnd());
        return w != null && w.Length == length && w.All(float.IsFinite) ? w : throw new InvalidOperationException($"Invalid model {name}");
    }
    private Map? map;
    private PatrolRoute? memory;
    private Submarine? sub;
    private int room = -1, destination = -1, received, broadcasts, lastRoom = -1, lastDest = -1;
    private double deadline, nextBroadcast;
    private double DeadlineSpan => 5.4 + (actor.ID * 37 % 11) * 0.18;
    private bool initialSurvey = true;
    private double surveyUntil;
    private int surveys;
    internal bool CanPlan => room >= 0 && (!sector || Brain != null);
    internal GuardNeuralBrain? Brain { get; private set; }
    internal Hull? CurrentGoalHull => destination >= 0 && map != null ? map.Rooms[destination] : null;
    internal int Directive => Brain?.Directive ?? -1;
    internal bool RunInTransit => CanPlan && (survey || Brain is { Run: true, Issued: true } &&
        destination >= 0 && destination != room && GameMain.GameSession.RoundDuration < deadline);

    internal void ResetNeural()
    {
        if (!learned) return;
        Brain = null;
        destination = lastDest = -1;
        deadline = nextBroadcast = 0;
    }

    internal bool MayThrottle(Hull? goal, double now) => Brain is { Replan: false } &&
        destination >= 0 && now < deadline && map!.Rooms[destination] == goal;

    internal bool HearWhileMoving(Hull? goal, double duration) =>
        Brain is { Issued: true } && duration is >= 0 and < 0.28 &&
        MayThrottle(goal, GameMain.GameSession.RoundDuration) && !Brain.Blocked;

    internal int ClueIndex(Hull? clue) => Brain != null && room >= 0 && clue is { Removed: false } &&
        map!.Index.TryGetValue(clue, out int i) && map.Distance[room, i] is >= 1 and <= 6 &&
        map.Links[i].Length > 0 ? i : -1;
    internal Vector2? Goal => destination >= 0 ? (Brain?.Point ?? map!.Goals[destination]).WorldPosition : null;
    internal string Describe() => $" route={(survey ? 7 : 6)} context={initialContext} received={received} sent={broadcasts} surveys={surveys}";

    internal void Receive(Hull from, Hull? goal, double time)
    {
        if (map == null || !map.Index.TryGetValue(from,out int i)) return;
        memory!.Receive(i, goal != null && map.Index.TryGetValue(goal,out int j) ? j : -1,time);
        received++;
    }

    internal void Observe(Hull? hull, double now, StationDuty? station)
    {
        if (hull?.Submarine is not { } boat || boat != assignedBoat)
        {
            Brain?.Cancel();
            room = destination = -1;
            return;
        }
        if (boat != sub)
        {
            sub = boat;
            map = maps.GetValue(boat,s => new Map(s));
            memory = new PatrolRoute(map.Rooms.Length);
            room = destination = lastRoom = lastDest = -1;
        }
        if (!map!.Index.TryGetValue(hull,out int here))
        {
            Brain?.Cancel();
            room = destination = -1;
            return;
        }
        if (learned && Brain == null && GuardSystem.NeuralEnabledFor(actor) && GuardSystem.Authority)
        {
            var model = GuardSystem.GetModel(actor, sector);
            if (model != null)
            {
                int homeIdx = sector && homeHull != null && map.Index.TryGetValue(homeHull, out int hi) ? hi : (sector ? here : -1);
                Brain = new(actor, map, model, post, homeIdx, sectorRadius);
            }
        }
        if (Brain != null && !Brain.Observe(here, destination, now, here != room, station)) destination = -1;
        if (here != room && destination >= 0) deadline = now + DeadlineSpan;
        room = here;
        memory!.Arrive(room,now);
    }

    internal void Broadcast(bool patrolling, double now)
    {
        if (!patrolling)
        {
            Brain?.Cancel();
            destination = -1;
            // Vanilla can cross rooms while the planner is asleep. Never refresh the last
            // observed room's timestamp from an old plan, even on the same submarine.
            if (map == null || actor.CurrentHull is not { } here || here.Submarine != assignedBoat ||
                !map.Index.TryGetValue(here, out int actual))
            {
                lastRoom = room = -1;
                return;
            }
            room = actual;
            memory!.Arrive(room, now);
        }
        if (room < 0 || now < nextBroadcast && room == lastRoom && destination == lastDest) return;
        nextBroadcast = now+1;
        lastRoom = room;
        lastDest = destination;
        broadcasts += GuardSystem.ReportPatrol(actor,map!.Rooms[room],
            destination < 0 || destination != room && Brain is { Reserve: false } ? null : map.Rooms[destination],now);
    }

    internal Hull? Choose(double now, int clue, GuardObservation observation, StationDuty? station = null, bool expandedSearch = false)
    {
        if (room < 0) return null;
        if (Brain != null)
        {
            destination = Brain.Choose(room, destination, memory!, now, deadline, clue, observation, station, expandedSearch);
            if (Brain.Started) deadline = now + DeadlineSpan;
            return destination < 0 ? null : map!.Rooms[destination];
        }
        if (destination >= 0 && (destination != room || survey && !AtWaypoint()) && now < deadline)
            return map!.Rooms[destination];
        if (destination >= 0 && now >= deadline) memory!.Visit(destination,now);
        destination = memory!.Choose(room,map!.Links,map.Distance,now,actor.ID,weights);
        deadline = now + DeadlineSpan;
        return destination < 0 ? null : map.Rooms[destination];
    }

    private bool AtWaypoint()
    {
        if (destination < 0 || destination != room) return false;
        Vector2 delta = map!.Goals[destination].WorldPosition - actor.WorldPosition;
        return Math.Abs(delta.X) <= 110 && Math.Abs(delta.Y) <= 160;
    }

    internal bool Survey(double now)
    {
        if (!survey || room < 0) return false;
        if (now < surveyUntil) return true;
        if (!initialSurvey && !AtWaypoint()) return false;
        initialSurvey = false;
        destination = -1;
        surveyUntil = now + 1.5;
        surveys++;
        return true;
    }
}
