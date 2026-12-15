#if !INTENT_BCL || SERVER || CLIENT
#error Handwritten BCL fixture only
#endif
using System.IO;
using System.Reflection;
using System.Text.Json;
using static Resident;

namespace DDA.EnemyAI;

internal static class GateFixture
{
    static readonly string Root = Environment.GetEnvironmentVariable("N8_RESEARCH_OUTPUT")!;
    static void Record(string key,object data) =>
        File.AppendAllText(Path.Combine(Root,key+".jsonl"),JsonSerializer.Serialize(data)+"\n");
    static Action Clock(string type,string method) => typeof(PatrolBridge)
        .GetNestedType(type,BindingFlags.NonPublic)!.GetMethod(method,BindingFlags.NonPublic|BindingFlags.Static)!
        .CreateDelegate<Action>();
#if INTENT_GATE
    static void Bind(string model,string mode,string sha)
    {
        void Side(string line)
        {
            Check(!line.Contains('\n') && !line.Contains('\r'),"line framing");
            using var mirror = JsonDocument.Parse(File.ReadLines(Path.Combine(Root,"runtime.jsonl")).Last());
            Check(mirror.RootElement.GetProperty("channel").GetString()=="return","early side row");
            File.AppendAllText(Path.Combine(Root,"intent.jsonl"),line+"\n");
        }
        var bytes = File.ReadAllBytes(model);
        AppDomain.CurrentDomain.SetData(PatrolBridge.IntentKey,
            Tuple.Create(bytes,sha,mode,(Action<string>)Side));
    }

    static void Released()
    {
        Check(AppDomain.CurrentDomain.GetData(PatrolBridge.IntentKey)==null &&
            typeof(PatrolBridge).GetField("intent",BindingFlags.NonPublic|BindingFlags.Static)!
                .GetValue(null)==null,"live intent after stop");
    }

    static void Rejections(Character[] actors)
    {
        void Reject(string reason)
        {
            try { PatrolBridge.Start("invalid",actors); }
            catch (Exception e) when ((e is FormatException || e is InvalidOperationException) &&
                                     e.Message.Contains(reason))
            { Released(); return; }
            throw new Exception("accepted "+reason);
        }
        Reject("configuration");
        Bind("accept","other",Hash(File.ReadAllBytes("accept")));
        Reject("configuration");
        Bind("accept","active",new string('0',64));
        Reject("model SHA");
        Bind("absent","active",Hash(File.ReadAllBytes("absent")));
        Reject("missing reconsider");
    }
#endif

    static void Round(int ix,string game,string layout,string head,string mode,string pin)
    {
        Directory.CreateDirectory(Root);
        var sub = new Submarine();
        var rooms = Enumerable.Range(1,6).Select(i=>new Hull(10*i,sub)).ToArray();
        var points = rooms.Select(h=>new WayPoint(h)).ToArray();
        WayPoint.WayPointList.AddRange(points);
        // A fixed four-leaf star and an isolated room. Two rooms in the arrival/forced cases.
        for (int i=1;i<=(layout is "arrive" or "forced" ? 1 : 4);i++)
            points[0].linkedTo.Add(points[i]);
        var actors = new[]{new Character(31,layout=="empty" ? rooms[^1] : rooms[0]),new Character(52,rooms[0])};
        Character.CharacterList.AddRange(actors);
        var routes=actors.Select(c=>new HunterPatrol(c,PatrolStyle.Coordinated)).ToArray();
        File.WriteAllText(Path.Combine(Root,game+".registration"),JsonSerializer.Serialize(
            new {game,opening="hand",geometry=layout}));
#if INTENT_GATE
        if(ix==0) Rejections(actors);
        Bind(head,mode,pin);
#endif
        PatrolBridge.Start(game,actors);
#if INTENT_GATE
        Check(AppDomain.CurrentDomain.GetData(PatrolBridge.IntentKey)==null,"not consumed at Start");
#endif
        PatrolBridge.Arm("N",actors);
        int tick=0;
        void Emit(string kind,object data) => Record("events",new {kind,game,tick,data});
        var port = new Resident(game,ix,Emit);
        AppDomain.CurrentDomain.SetData("probe.life113",(Func<object,bool>)(o=>((Character)o).IsDead));
        var pre=Clock("Clock","Prefix");
        var post=Clock("Progress","Postfix");
        void Choose(int side)
        {
            var c=actors[side];
            var route=routes[side];
            route.Observe(c.CurrentHull,tick/60d);
            PatrolBridge.Observe(c);
            PatrolBridge.Context(c,CueKind.None,false,GuardAction.Guard,false);
            var target=route.Choose(tick/60d);
            if(target==null || (layout=="late" && tick==1)) return;
            void Seek() => PatrolBridge.Seek(c,target.ID,
                ()=>Record("sink",new {frame=tick,seat="h"+side,goal=target.ID}));
            Seek();
            if(layout=="reject" && tick==1) Seek(); // real duplicate-dispatch denial
        }

        int end=layout=="expire" ? 361 : 123;
        for(tick=1;tick<=end;tick++)
        {
            pre();
            if(layout=="duo")
            {
                if(tick is 1 or 60 or 61 or 62 or 121 or 122) Choose(0);
                if(tick is 63 or 121 or 123) Choose(1);
            }
            else if(layout=="contrast")
            {
                // Two independent eligible seats at the same instant. Only h1 changes origin.
                if(tick==61) actors[1].CurrentHull=rooms[2];
                if(tick is 1 or 61 or 62) { Choose(0); Choose(1); }
            }
            else if(layout=="expire")
            {
                if(tick is 1 or 361) Choose(0);
            }
            else if(layout=="death")
            {
                if(tick==1) { Choose(0); Choose(1); }
                if(tick==55) { actors[0].IsDead=true; PatrolBridge.Observe(actors[0]); }
#if INTENT_GATE
                if(tick==56)
                {
                    bool caught=false;
                    try { routes[0].Choose(tick/60d); }
                    catch(FormatException e) when (e.Message.EndsWith("intent entry")) { caught=true; }
                    Check(caught,"posthumous choice");
                }
#endif
                if(tick==61) Choose(1);
            }
            else if(layout=="noroom")
            {
                if(tick==1)
                {
                    actors[0].CurrentHull=null!;
                    routes[0].Observe(null,tick/60d);
                    Check(routes[0].Choose(tick/60d)==null,"no hull");
                    actors[0].CurrentHull=rooms[0];
                }
                if(tick==61) Choose(0);
            }
            else if(layout!="zero")
            {
                if(tick==61)
                {
                    if(layout=="interrupt") PatrolBridge.Yield(actors[0],"policy_change");
                    if(layout=="arrive") actors[0].CurrentHull=rooms[1];
                    if(layout=="isolated") actors[0].CurrentHull=rooms[^1];
                }
                if(tick is 1 or 61 or 62) Choose(0);
            }
            post();
        }
        tick=end;
        PatrolBridge.Stop(false);
        port.Detach(typeof(PatrolBridge),Emit);
#if INTENT_GATE
        Released();
#endif
        Character.CharacterList.Clear();
        WayPoint.WayPointList.Clear();
        Directory.Move(Root,Path.Combine(Path.GetDirectoryName(Root)!,game));
    }

    static void Main(string[] args)
    {
        int i=0;
        foreach(var line in File.ReadLines(args.Single()))
        {
            var c=JsonSerializer.Deserialize<string[]>(line)!;
            Round(i++,c[0],c[1],c[2],c[3],c[4]);
        }
    }
}
