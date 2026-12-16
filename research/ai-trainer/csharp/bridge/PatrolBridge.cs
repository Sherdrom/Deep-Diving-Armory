using System.IO;
using System.Text.Json;
namespace DDA.EnemyAI;

// Compiled exclusively into the scratch server. Only two released fixture characters are enrolled.
internal static partial class PatrolBridge
{
    private static readonly Dictionary<Character,ActionExecutor> seats = new();
    private static readonly JsonSerializerOptions json = new() { PropertyNamingPolicy = JsonNamingPolicy.CamelCase };
    private static string episode = "";
    private static int frame, sampled, fallbacks;
    private static readonly string root = System.Environment.GetEnvironmentVariable("N8_RESEARCH_OUTPUT") ?? "";
    private static void Write<T>(string name, T value) { Mirror(name,value); File.AppendAllText(Path.Combine(root,name+".jsonl"),JsonSerializer.Serialize(value,json)+"\n"); }

    internal static void Start(string key, Character[] crew)
    {
        if (seats.Count!=0 || crew.Length!=2 || crew.Any(c=>!c.IsBot || c.IsDead)) throw new InvalidOperationException();
        var observer = TakeIntent(key);
        episode = key;
        if (!System.IO.Path.IsPathFullyQualified(root)) throw new InvalidOperationException("N8 output not bound");
        Register();
        frame = sampled = fallbacks = 0;
        for (int i=0;i<crew.Length;i++) seats.Add(crew[i],new(key,"h"+i));
        intent = observer;
    }

    // GameScreen can be skipped while MCP is paused. GameSession.Update runs once inside each world step.
    [HarmonyPatch(typeof(GameSession),nameof(GameSession.Update))]
    private static class Clock
    {
        private static void Prefix() { if (seats.Count!=0) frame++; }
    }

    [HarmonyPatch(typeof(GameScreen),nameof(GameScreen.Update))]
    private static class Progress
    {
        private static void Postfix()
        {
            if (seats.Count==0 || frame==sampled) return;
            sampled=frame; Sample();
            foreach (var c in seats.Keys) Observe(c);
        }
    }

    private static void Drain(ActionExecutor ex)
    {
        while (ex.Feedback is { } result)
        {
            Write("actions",result);
            ex.Acknowledge(result.Seq);
        }
    }

    internal static void Observe(Character c)
    {
        if (seats.ContainsKey(c)) intent?.ObserveLife(c);
        if (!seats.TryGetValue(c,out var ex) || ex.Active==0) return;
        if (c.Removed) ex.Close(frame,true);
        else if (c.IsDead || c.IsIncapacitated)
            ex.Interrupt(frame,ex.Active,c.IsDead ? "actor_dead" : "incapacitated");
        else
        {
            var path = ((c.AIController as HumanAIController)?.SteeringManager as IndoorsSteeringManager)?.CurrentPath;
            ex.Observe(frame,ex.Active,c.CurrentHull?.ID ?? 0,
                path==null ? null : path.Unreachable ? false : path.Finished ? null : true);
        }
        Drain(ex);
    }

    internal static void Expire(Character c, int target)
    {
        if (!seats.TryGetValue(c,out var ex)) return;
        ex.Expire(frame,ex.Active,target);
        Drain(ex);
    }

    internal static ActionResult? BeforeDecision(Character c) =>
        seats.TryGetValue(c,out var ex) ? Seen(c,ex.BeforeDecision) : null;

    internal static void Decide(Character c, int from, int to, int[] legal, ActionResult? previous)
    {
        if (!seats.TryGetValue(c,out var ex)) return;
        ex.Decide(frame,ex.Count+1,from,to,legal,previous); Opened(c,ex,from,legal);
        Drain(ex);
    }

    internal static void Yield(Character c, string reason)
    {
        if (!seats.TryGetValue(c,out var ex)) return;
        LiveIntent.EndGraph(c,reason);
        LiveIntent.DropPoint(c,"yield");
        if (reason != "policy_change") LiveIntent.Forget(c);
        ex.Interrupt(frame,ex.Active,reason);
        Drain(ex);
    }

    internal static void Seek(Character c, int goal, System.Action native)
    {
        if (!seats.TryGetValue(c,out var ex)) { native(); return; }
        if (GraphActing(c) && !LiveIntent.CanSeek(c,ex,goal)) return;
        if (ex.Active==0 && LiveIntent.FinalSeek(c,goal,native)) return;
        Mirror("seek_enter",new {seat=Who(c),active=ex.Active,goal,origin=c.CurrentHull?.ID ?? 0});
        // A safety override may release the movement slot while native code keeps its cached plan.
        // Its resumption is a new execution, with no new legal ranking to report.
        if (ex.Ready && c.CurrentHull is { } h && h.ID!=goal && goal>0)
            { ex.Decide(frame,ex.Count+1,h.ID,goal,null); Opened(c,ex,h.ID,null); }
        if (ex.Active==0 || ex.Target!=goal)
        {
            fallbacks++;
            Yield(c,"other_destination");
            native();
            return;
        }
        int id=ex.Active;
        if (!DispatchRecorded(c,ex,id,goal,native)) fallbacks++;
    }

    internal static void Stop(bool lost)
    {
        if (seats.Count==0) return;
        var counts = new Dictionary<string,int>();
        int i=0;
        foreach (var ex in seats.Values)
        {
            ex.Close(frame,lost);
            Drain(ex);
            counts.Add("h"+i++,ex.Count);
        }
        Write("closure",new {episode, end=frame, sampled, counts, lost, fallbacks});
        LiveIntent.CloseGraph(lost);
        LiveIntent.CloseModules();
        EndTrace(); seats.Clear(); StopIntent();
    }
}
