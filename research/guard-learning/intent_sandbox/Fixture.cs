#if !INTENT_BCL || CLIENT || SERVER
#error The intent cache experiment requires the synthetic BCL surface
#endif
using System.IO;
using System.Reflection;
using System.Text.Json;
using static Resident;

namespace DDA.EnemyAI;

internal static class Fixture
{
    internal const string Game = "intentfixture";
    static readonly string Root = Environment.GetEnvironmentVariable("N8_RESEARCH_OUTPUT")!;
    internal static void Record(string name,object item) => File.AppendAllText(Path.Combine(Root,name+".jsonl"),
        JsonSerializer.Serialize(item)+"\n");
    static Action Hook(string type,string method) => typeof(PatrolBridge)
        .GetNestedType(type,BindingFlags.NonPublic)!.GetMethod(method,BindingFlags.NonPublic|BindingFlags.Static)!
        .CreateDelegate<Action>();

    static void Round(string name,string layout)
    {
        Directory.CreateDirectory(Root);
        var sub = new Submarine();
        var rooms = Enumerable.Range(1,layout is "arrive" or "forced" ? 2 : 9)
            .Select(i=>new Hull(10*i,sub)).ToArray();
        var points = rooms.Select(h=>new WayPoint(h)).ToArray();
        WayPoint.WayPointList.AddRange(points);
        for (int j=0;j<points.Length-(layout=="empty" ? 2 : 1);j++)
            points[j].linkedTo.Add(points[j+1]);
        var actors = new[]{new Character(31,layout=="empty"? rooms[^1] : rooms[0]),
            new Character(52,rooms[0])};
        Character.CharacterList.AddRange(actors);
        var routes = actors.Select(c=>new HunterPatrol(c,PatrolStyle.Coordinated)).ToArray();
        File.WriteAllText(Path.Combine(Root,Game+".registration"),JsonSerializer.Serialize(
            new {game=Game,opening="hand",geometry=layout}));
        PatrolBridge.Start(Game,actors);
        PatrolBridge.Arm("N",actors);
        int tick = 0;
        void Emit(string kind,object data) => Record("events",new {kind,game=Game,tick,data});
        var port = new Resident(Game,0,Emit);
        AppDomain.CurrentDomain.SetData("probe.life113",(Func<object,bool>)(o=>((Character)o).IsDead));
        var pre = Hook("Clock","Prefix");
        var post = Hook("Progress","Postfix");
        void Choose(int side)
        {
            var actor = actors[side];
            var route = routes[side];
            route.Observe(actor.CurrentHull,tick/60d);
            PatrolBridge.Observe(actor);
            PatrolBridge.Context(actor,CueKind.None,false,GuardAction.Guard,false);
            var target = route.Choose(tick/60d);
            if (target!=null)
                PatrolBridge.Seek(actor,target.ID,()=>Record("sink",new {frame=tick,seat="h"+side,goal=target.ID}));
        }

        // The only movement input is predetermined, independent of both choices and scores.
        for (tick=1;tick<=363;tick++)
        {
            pre();
            if (tick==2 && layout=="arrive") actors[0].CurrentHull=rooms[1];
            if (tick==2 && layout=="interrupt") PatrolBridge.Yield(actors[0],"policy_change");
            if (tick is 1 or 2 or 3 or 363) Choose(0);
            if (tick is 1 or 2) Choose(1);
            post();
        }
        tick=363;
        PatrolBridge.Stop(false);
        port.Detach(typeof(PatrolBridge),Emit);
        Character.CharacterList.Clear();
        WayPoint.WayPointList.Clear();
#if SANDBOX
        PatrolBridge.SandboxClosed();
#endif
        Directory.Move(Root,Path.Combine(Path.GetDirectoryName(Root)!,name));
    }

    static void Main(string[] args)
    {
        foreach (var row in File.ReadLines(args.Single()))
        {
            var fields = JsonSerializer.Deserialize<string[]>(row)!;
#if SANDBOX
            PatrolBridge.SandboxOpen(fields[2],fields[3],fields[4]);
#endif
            Round(fields[0],fields[1]);
        }
    }
}
