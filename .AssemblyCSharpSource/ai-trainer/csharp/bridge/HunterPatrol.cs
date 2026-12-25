namespace DDA.EnemyAI;

internal enum PatrolStyle { Original, Coordinated, Survey, Learned }

internal sealed class HunterPatrol
{
    private readonly Character actor;
    private readonly Submarine? assignedBoat;
    private readonly bool survey;
    private readonly int initialContext;
    internal HunterPatrol(Character actor, PatrolStyle style)
    {
        this.actor = actor;
        assignedBoat = actor.CurrentHull?.Submarine;
        initialContext = Context(actor);
        survey = style == PatrolStyle.Survey || style == PatrolStyle.Learned && traversal.Value[initialContext] > 0;
    }
    internal static int Context(Character actor)
    {
        bool ally = Character.CharacterList.Any(c => c != actor && c.CurrentHull == actor.CurrentHull &&
            GuardSystem.SameSquad(actor,c) && GuardSenses.CanSee(actor,c));
        return (actor.CurrentHull?.Rect.Width >= 700 ? 1 : 0) | (ally ? 2 : 0);
    }
    private sealed class Map
    {
        internal readonly Hull[] Rooms;
        internal readonly WayPoint[] Goals;
        internal readonly Dictionary<Hull, int> Index;
        internal readonly int[][] Links;
        internal readonly int[,] Distance;

        internal Map(Submarine sub)
        {
            var nodes = WayPoint.WayPointList.Where(w => !w.IsDisabled && w.SpawnType == SpawnType.Path &&
                w.CurrentHull?.Submarine == sub).ToArray();
            var byRoom = nodes.GroupBy(w => w.CurrentHull!).OrderBy(g => g.Key.ID).ToArray();
            Rooms = byRoom.Select(g => g.Key).ToArray();
            Goals = byRoom.Select(g => g
                .OrderBy(w => w.Ladders != null || w.ConnectedGap != null)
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
    private bool initialSurvey = true;
    private double surveyUntil;
    private int surveys;
    internal bool CanPlan => room >= 0;

    internal bool MayThrottle(Hull? goal,double now) =>
        PatrolBridge.GraphContinuing(actor,goal,now,deadline);

    internal bool HearWhileMoving(double now,bool patrol,Hull? dutyGoal,double age,double duration)
    {
        if (!PatrolBridge.GraphEnabled(actor) || room<0) return false;
        var goal = destination<0 ? null : map!.Rooms[destination];
        bool valid = patrol && goal!=null && !goal.Removed && goal==dutyGoal &&
            actor.CurrentHull==map!.Rooms[room] && goal.Submarine==actor.Submarine &&
            (room==destination || map.Distance[room,destination] is >=1 and <=6);
        return PatrolBridge.GraphListen(actor,goal?.ID??0,now,deadline,valid,age,duration);
    }

    internal bool NoteClue(Hull? clue,double age,double duration,bool confirmed,bool covered)
    {
        if (!PatrolBridge.GraphEnabled(actor) || room<0) return false;
        int? id = clue is { Removed:false } && map!.Index.TryGetValue(clue,out int target) &&
            target!=room && map.Distance[room,target] is >=1 and <=6 && map.Links[target].Length>0
            ? clue.ID : null;
        return PatrolBridge.GraphClue(actor,id,age,duration,confirmed,covered);
    }
    internal bool RunInTransit => PatrolBridge.TransitRun(actor,
        destination>=0 && CanPlan ? map!.Rooms[destination] : null,deadline,survey && CanPlan);
    internal Vector2? Goal => destination >= 0 ? PatrolBridge.PositionFor(actor,map!.Rooms[destination],map.Goals[destination]) : null;
    internal string Describe() => $" route={(survey ? 7 : 6)} context={initialContext} received={received} sent={broadcasts} surveys={surveys}";

    internal void Receive(Hull from, Hull? goal, double time)
    {
        if (map == null || !map.Index.TryGetValue(from,out int i)) return;
        memory!.Receive(i, goal != null && map.Index.TryGetValue(goal,out int j) ? j : -1,time);
        PatrolBridge.ReceivedRoute(actor,from,
            goal!=null && map.Index.ContainsKey(goal) ? goal : null,time);
        received++;
    }

    internal void Observe(Hull? hull, double now)
    {
        if (hull?.Submarine is not { } boat || boat != assignedBoat) { room = destination = -1; return; }
        if (boat != sub)
        {
            sub = boat;
            map = maps.GetValue(boat,s => new Map(s));
            memory = new PatrolRoute(map.Rooms.Length);
            room = destination = lastRoom = lastDest = -1;
        }
        if (!map!.Index.TryGetValue(hull,out int here)) { room = destination = -1; return; }
        if (here != room && destination >= 0) deadline = now + 6;
        room = here;
        memory!.Arrived(room,now);
    }

    internal void Broadcast(bool patrolling, double now)
    {
        if (!patrolling) destination = -1;
        if (room < 0 || now < nextBroadcast && room == lastRoom && destination == lastDest) return;
        nextBroadcast = now+1;
        lastRoom = room;
        lastDest = destination;
        broadcasts += PatrolBridge.ReportRoute(actor,map!.Rooms[room],destination < 0 ? null : map.Rooms[destination],now,deadline);
    }

    internal Hull? Choose(double now)
    {
        PatrolBridge.EnterChoose(actor);
        var result=ChooseCore(now);
        PatrolBridge.ExitChoose(actor,result);
        return result;
    }

    private Hull? ChooseCore(double now)
    {
        if (room < 0)
        {
            PatrolBridge.OriginalIntent(actor,"no_room",null);
            return null;
        }
        int keep = PatrolBridge.AfterListen(actor,destination < 0,map!.Rooms,room,
            map.Distance,map.Links,now < deadline);
        if (keep >= 0) destination = keep;
        bool cachedPlan = destination >= 0 && (destination != room || PatrolBridge.FinishInside(actor,map!.Rooms[destination]) || survey && !PatrolBridge.GraphActing(actor) && !AtWaypoint()) && now < deadline;
        PatrolBridge.Preview(actor,map!.Rooms,map.Goals,room,map.Links,map.Distance,
            memory!,now,deadline,destination,cachedPlan);
        if (cachedPlan)
        {
            var cached = map!.Rooms[destination];
            if (!PatrolBridge.RenewIntent(actor,cached,map.Rooms,room,map.Distance,map.Links)) return cached;
        }
        else PatrolBridge.OriginalIntent(actor,destination < 0 ? "no_goal" : now >= deadline ? "expired" : "arrived",
            destination < 0 ? null : (int?)map!.Rooms[destination].ID);
        if (destination >= 0 && now >= deadline)
        {
            PatrolBridge.Expire(actor,map!.Rooms[destination].ID);
            memory!.Visit(destination,now);
        }
        var previous = PatrolBridge.BeforeDecision(actor);
        var capture = new RouteCapture(); var legal = new List<int>(); var scores = new List<double>();
        destination = memory!.Choose(room,map!.Links,map.Distance,now,actor.ID,weights,
            (i,score) => { legal.Add(map.Rooms[i].ID); scores.Add(score); },capture);
        int X(int i) => map.Rooms[i].Rect.X+map.Rooms[i].Rect.Width/2;
        var adjacent=map.Links[room].Select(i=>new PatrolChoice.Neighbor(map.Rooms[i].ID,X(i))).ToArray();
        PatrolBridge.RouteInput(actor, map.Rooms[room].ID, legal.ToArray(), capture, i=>map.Rooms[i].ID);
        int selected=PatrolBridge.Rank(actor,destination<0 ? 0 : map.Rooms[destination].ID,
            map.Rooms[room].ID,X(room),legal.ToArray(),scores,adjacent,received,previous);
        if (destination>=0 && selected!=map.Rooms[destination].ID) {
            if (!legal.Contains(selected)) throw new InvalidOperationException("Illegal route");
            destination=Array.FindIndex(map.Rooms,h=>h.ID==selected);
            if (destination<0) throw new InvalidOperationException("Missing route");
        }
        if (destination>=0) PatrolBridge.Decide(actor,map.Rooms[room].ID,map.Rooms[destination].ID,legal.ToArray(),previous);
        if (destination>=0) PatrolBridge.NewPoint(actor,map.Rooms[destination],map.Goals[destination]);
        deadline = now+6;
        return destination < 0 ? null : map.Rooms[destination];
    }

    private bool AtWaypoint()
    {
        if (destination < 0 || destination != room) return false;
        Vector2 delta = PatrolBridge.PositionFor(actor,map!.Rooms[destination],map.Goals[destination]) - actor.WorldPosition;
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
