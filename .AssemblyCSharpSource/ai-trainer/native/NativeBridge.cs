using System.Text.Json;
using DDA.Research.Intent;
using Barotrauma.Networking;
using System.Reflection;
using System.Reflection.Emit;

namespace DDA.EnemyAI;

// Compiled only in the disposable DDA copy, in place of the historical file taps and remote selector.
internal static partial class PatrolBridge
{
    private static readonly int[] chooseCalls = new int[2], routeCalls = new int[2];
    private static Character? recipient;
    private static string Who(Character c) => c == recipient ? "h0" : "h1";
    private static bool Ended113(Character c) => c.IsDead || c.Removed;
    private static readonly AppDomain Host = AppDomain.CurrentDomain;
    private static Counters counts = new();
    private static readonly Dictionary<Character,WayPoint> points = new();
    private static readonly HashSet<Character> sent = new();
    private static readonly Dictionary<string,int> reasons = new();
    private sealed class Counters
    {
        public int g1Decisions, newTasks, issuedTasks, moveCommands, preUrgentSkipped, sameFrameSafetyYield;
        public int reachedRoom, reachedPoint, unreachableSamples, pathSamples, resumed, finalCommands;
        public int blockedDecisions, blockedKeeps, failedSearches, blockedReplans;
        public int bothGoals, sameGoal, bothRooms, sameRoom, contactFrames, moduleEvents;
    }

    // GameServer.StartGame normally seeds the synced RNG with the current millisecond.
    // Replace only that value in the sandbox iterator, before the engine consumes it.
    [HarmonyPatch]
    private static class RoundSeed
    {
        private static MethodBase TargetMethod() =>
            AccessTools.EnumeratorMoveNext(AccessTools.Method(typeof(GameServer),"StartGame"));
        private static int Paired(int original) => Host.GetData("native.seed") is int seed ? seed : original;
        private static IEnumerable<CodeInstruction> Transpiler(IEnumerable<CodeInstruction> code)
        {
            var field=AccessTools.Field(typeof(GameServer),"roundStartSeed");
            int hits=0;
            foreach (var op in code)
            {
                if (op.StoresField(field))
                {
                    hits++;
                    yield return new CodeInstruction(OpCodes.Call, AccessTools.Method(typeof(RoundSeed),nameof(Paired)));
                }
                yield return op;
            }
            if (hits!=1) throw new InvalidOperationException("round seed store");
        }
    }

    private sealed partial class IntentRound
    {
        private readonly bool replan = Host.GetData("native.noReplan") is not true;
        internal IntentRound()
        {
            mode="native";
            sink=_=>{};
            if (Host.GetData("native.g1") is Tuple<byte[],string> model)
                graph=new Graph(new GraphModel(model.Item1,model.Item2),"active",sink);
            if (Host.GetData("native.g2") is byte[] weights)
            {
                Wire.Require(GraphActive,"G2 without G1");
                modules=new Modules(new ModuleModel(weights,ModuleModel.Pin),["active","active","active","active"],sink);
                steer=true;
            }
        }

        // Identical ordering to eval_sim: keep first, then legal, stable on exact ties.
        private static object? Greedy(double? keep,bool[] mask,double[] scores,out bool hold,out int index)
        {
            counts.g1Decisions++;
            double best=keep ?? double.NegativeInfinity;
            index=-1;
            for (int i=0;i<scores.Length;i++)
                if (mask[i] && scores[i]>best) { best=scores[i]; index=i; }
            hold=index<0 && keep.HasValue;
            return null;
        }

        internal int Bind(Character c,int original,int[] legal)
        {
            var r=Current(c);
            int goal=original;
            if (graph!=null)
            {
                var plan=r.Plan ?? throw new InvalidOperationException("rank without plan");
                Wire.Require(!plan.Keep && !plan.Bound && plan.Legal.SequenceEqual(legal) &&
                    (legal.Length==0 ? plan.Goal==null : legal[plan.Index]==plan.Goal),"native rank");
                plan.Bound=true;
                goal=plan.Goal ?? 0;
            }
            int call=++routeCalls[c==recipient?0:1], seq=seats[c].Count+1;
            Wire.Require(r.New==null && (goal==0 ? legal.Length==0 : legal.Contains(goal)),"rank domain");
            r.K=legal.Length;
            r.New=new Rank(frame,call,seq,goal==0 ? null : goal,$"{Who(c)}-{seq}",r.Applied);
            return goal;
        }

        internal int Events => moduleOrdinal;
        internal int Goal(Character c) => Owner(c).Mind.Task?.Goal ?? seats[c].Target;
    }

    private static void Register()
    {
        Array.Clear(chooseCalls);
        Array.Clear(routeCalls);
        points.Clear();
        reasons.Clear();
        sent.Clear();
        counts=new Counters();
    }
    internal static void Arm(string arm,Character[] party)
    {
        Wire.Require(arm=="N" && party.Length==3,"fixture");
        recipient=seats.Keys.First();
    }
    static partial void SurveyOnce(Character c);
    static partial void TraceActor(Character? actor);
    static partial void ReadPaths(ref object? paths);
    private static void EndTrace()
    {
        counts.moduleEvents=LiveIntent.Events;
        object? paths=null;
        ReadPaths(ref paths);
        Host.SetData("native.metrics",JsonSerializer.Serialize(new {frame,counts,reasons,fallbacks,paths},
            new JsonSerializerOptions {IncludeFields=true}));
        recipient=null;
        points.Clear();
        sent.Clear();
    }

    internal static void SkipUrgent(Character c)
    {
        if (seats.ContainsKey(c)) counts.preUrgentSkipped++;
    }
    internal static void Sense(Character c,GuardObservation obs)
    {
        if (seats.ContainsKey(c) && obs.Contact!=0) counts.contactFrames++;
    }
    internal static void Context(Character c,CueKind cue,bool contact,GuardAction old,bool emergency)
    {
        if (GraphEnabled(c)) LiveIntent.ContextGraph(c,contact,emergency);
    }
    internal static void Successor(Character c,GuardAction next,bool safety) { }
    internal static void EnterChoose(Character c)
    {
        if (!seats.TryGetValue(c,out var ex)) return;
        LiveIntent.Enter(c,ex);
        chooseCalls[c==recipient?0:1]++;
    }
    internal static void ExitChoose(Character c,Hull? result)
    {
        if (seats.TryGetValue(c,out var ex)) LiveIntent.Complete(c,ex,result?.ID);
    }
    internal static void RouteInput(Character c,int origin,int[] legal,RouteCapture capture,Func<int,int> mapId) { }
    internal static int Rank(Character c,int original,int room,int x,int[] legal,List<double> scores,
        PatrolChoice.Neighbor[] adjacent,int received,ActionResult? previous) =>
        seats.ContainsKey(c) ? LiveIntent.Bind(c,original,legal) : original;
    private static ActionResult? Seen(Character c,ActionResult? previous)
    {
        LiveIntent.GraphReceipt(c,previous);
        return previous;
    }
    private static void Opened(Character c,ActionExecutor ex,int origin,int[]? legal) =>
        LiveIntent.Opened(c,ex,legal);
    private static bool DispatchRecorded(Character c,ActionExecutor ex,int id,int goal,System.Action native)
    {
        var steering=(c.AIController as HumanAIController)?.SteeringManager as IndoorsSteeringManager;
        var previous=steering?.CurrentPath;
        TraceActor(c);
        bool sent=ex.Dispatch(frame,id,goal,native);
        TraceActor(null);
        if (sent && GraphActing(c) && steering?.CurrentPath is {} path && !ReferenceEquals(path,previous))
            LiveIntent.SearchResult(c,goal,path.Unreachable);
        LiveIntent.Dispatched(c,id,goal,sent);
        if (sent) { PatrolBridge.sent.Add(c); LiveIntent.PointSent(c,id,goal); }
        LiveIntent.GraphSeek(c,id,goal,false,sent);
        if (sent) LiveIntent.LadderOpportunity(c,id,goal);
        return sent;
    }

    // Count closed ranked actions once, including unfinished tasks on the terminal frame.
    private static void Receipt(ActionResult r)
    {
        if (r.Legal==null) { counts.resumed++; return; }
        counts.newTasks++;
        if (r.Issued.HasValue) counts.issuedTasks++;
        if (r.Start==r.End && r.Reason=="safety") counts.sameFrameSafetyYield++;
        if (r.Outcome=="completed") counts.reachedRoom++;
        counts.unreachableSamples+=r.Unreachable;
        counts.pathSamples+=r.Samples;
        reasons[r.Reason]=reasons.GetValueOrDefault(r.Reason)+1;
    }
    private static void Sample()
    {
        var a=recipient!;
        SurveyOnce(a);
        var b=seats.Keys.Last();
        if (a.IsDead || b.IsDead || a.Removed || b.Removed) return;
        if (a.CurrentHull!=null && b.CurrentHull!=null)
        {
            counts.bothRooms++;
            if (a.CurrentHull==b.CurrentHull) counts.sameRoom++;
        }
        int ga=LiveIntent.Goal(a), gb=LiveIntent.Goal(b);
        if (ga>0 && gb>0)
        {
            counts.bothGoals++;
            if (ga==gb) counts.sameGoal++;
        }
    }
    private static void CheckPoint(Character c,ActionExecutor ex)
    {
        if (!sent.Contains(c) || !points.TryGetValue(c,out var w) || c.Removed || c.IsIncapacitated || w.Removed) return;
        if (c.CurrentHull==w.CurrentHull && Vector2.DistanceSquared(c.WorldPosition,w.WorldPosition)<=PointHead.Radius*PointHead.Radius)
        {
            counts.reachedPoint++;
            points.Remove(c);
        }
    }
}
