#if !GRAPH_BCL || SERVER || CLIENT
#error Only compile with the BCL world under check_graph.py
#endif
using System.IO;
using System.Reflection;
using System.Text.Json;
using DDA.Research.Intent;
using static Resident;
using DDA.EnemyAI;

// Dependencies of the archived selector. Never call Load, Pause, a game entrypoint or a real sampler service.
static class Trust
{
    public static string Role="L", GraphMode, Source="hot/1", Permit="", Plan="", Jobs="", Baseline="";
    public static string[] Job={"hand"}, Packets=new string[1], Deployed=new string[1];
}
static class Reads { public static object Read(FieldInfo f,object instance,string label)=>f.GetValue(instance); }
static class Probe
{
    public static void ObserveRank(string wire,int side,int origin) =>
        Hand.Record("evaluate",new {wire,side,origin});
}
namespace DDA.EnemyAI
{
    internal class HandoffPolicy { }
    internal class GuardHandoff
    {
        public GuardHandoff(Character actor,bool hunter,HandoffPolicy policy) {}
        public bool Inspecting=>false;
        public string Describe()=>"";
        public Vector2 Destination=>default;
        public GuardAction? Decide(Hull h,Hull home)=>null;
    }
    internal enum DutyAction { Patrol, Anchor, Follow }
    internal record DutyObservation(bool A,bool B,bool C,bool D,bool E,bool F,bool G,bool H) { internal int Key=>0; }
    internal record GuardPlace(Submarine Sub,Vector2 World)
    {
        public static GuardPlace At(Submarine s,Vector2 v)=>new(s,v);
    }
    internal static class GameMain
    {
        public static readonly Clock GameSession=new();
        internal class Clock { public double RoundDuration; }
    }
}

static class Hand
{
    static readonly string Root=Environment.GetEnvironmentVariable("N8_RESEARCH_OUTPUT")!;
    static readonly AppDomain App=AppDomain.CurrentDomain;
    static readonly BindingFlags Static=BindingFlags.Static|BindingFlags.NonPublic;
    internal static void Record(string kind,object data)=>Line("trace",JsonSerializer.Serialize(new{kind,data}));
    static void Line(string file,string line)=>File.AppendAllText(Path.Combine(Root,file+".jsonl"),line+"\n");
    static Action Hook(string t,string method)=>typeof(PatrolBridge).GetNestedType(t,BindingFlags.NonPublic)!
        .GetMethod(method,Static)!.CreateDelegate<Action>();
    static void Game(string layout,string mode)
    {
        string game="bcl_"+layout;
        Trust.GraphMode=mode;
        Directory.CreateDirectory(Root);
        File.Copy(game+".packet","packet0.json",true);
        Trust.Packets[0]=Hash(File.ReadAllBytes("packet0.json"));
        File.WriteAllText(Path.Combine(Root,game+".registration"),JsonSerializer.Serialize(
            new {game,opening="hand",geometry=layout}));
        var job=JsonSerializer.SerializeToElement(new {episode=game});
        Trust.Deployed[0]=Hash(System.Text.Encoding.UTF8.GetBytes(job.GetRawText()+"\n"));
        void Emit(string kind,object data)
        {
            Record(kind,data);
            Line("events",JsonSerializer.Serialize(new {kind,data}));
        }
        var port=new Resident(job,0,Emit);
        var sub=new Submarine();
        var rooms=Enumerable.Range(1,6).Select(i=>new Hull((ushort)(10*i),sub)).ToArray();
        var points=rooms.Select(h=>new WayPoint(h)).ToArray();
        WayPoint.WayPointList.AddRange(points);
        var alt=new WayPoint(rooms[1]) { ID=100, Offset=new(-200,0) };
        void Edge(WayPoint b)
        {
            points[0].linkedTo.Add(b);
            b.linkedTo.Add(points[0]);
        }
        points[1].Offset=new(190,0);
        Edge(points[1]);
        WayPoint.WayPointList.Add(alt);
        Edge(alt);
        if(layout is "multi" or "clue" or "stall" or "stall_clue" or "empty" or "memory")
            foreach(var w in points.Skip(2).Take(3)) Edge(w);
        var actors=new[]{new Character(31,layout=="empty"?rooms[5]:rooms[0]),new Character(52,rooms[0])};
        foreach(var c in actors) c.AIController=new HumanAIController();
        Character.CharacterList.AddRange(actors);
        var duty=actors.Select(c=>new GuardDutyController(c,true,
            new[]{layout=="clue"?DutyAction.Follow:DutyAction.Patrol},
            layout=="final"?PatrolStyle.Survey:PatrolStyle.Coordinated)).ToArray();
        var routes=duty.Select(d=>d.Route!).ToArray();
        void Install(string key,string file,string role,Action<string> emit)
        {
            var bytes=File.ReadAllBytes(file);
            App.SetData(key,Tuple.Create(bytes,Hash(bytes),role,emit));
        }
        Install(PatrolBridge.IntentKey,"high","resume",line=>Line("intent",line));
        Install(PatrolBridge.PointKey,"point","active",line=>Line("point",line));
#if GRAPH_PROJECTED
        if(mode!="off")
        {
            void Trace(string line)
            {
                using var row=JsonDocument.Parse(line);
                Record("graph",row.RootElement);
                Line("graph",line);
            }
            var accept=port.BindGraph(()=>actors.Select(c=>c.ID).ToArray(),mode,Trace);
            void Deliver(string line)
            {
                if(layout.StartsWith("bad") && line.Contains("\"kind\":\"rank_bind\""))
                {
                    var row=System.Text.Json.Nodes.JsonNode.Parse(line)!;
                    var d=row["data"]!;
                    switch(layout)
                    {
                        case "badMissing": return;
                        case "badActor": row["actor"]=52; break;
                        case "badSeat": row["seat"]="h1"; break;
                        case "badGame": row["game"]="old"; break;
                        case "badFrame": row["frame"]=9; break;
                        case "badCall": row["call"]=2; break;
                        case "badPrior": row["taskId"]=42; break;
                        case "badRank": d["rankCall"]=2; break;
                        case "badSeq": d["rankSeq"]=3; break;
                        case "badProposal": d["proposal"]=41; break;
                        case "badIndex": d["index"]=-1; break;
                        case "badDigest": d["binding"]=new string('0',64); break;
                        case "badDomain": d["legal"]![0]=99; break;
                        case "badSource": d["source"]="hot/1"; break;
                        case "badTwice": accept(line); break;
                    }
                    line=row.ToJsonString();
                }
                accept(line);
            }
            Install(PatrolBridge.GraphKey,"graph",mode,Deliver);
            if(layout=="badAnswer")
            {
                var eval=(Func<string,string,int,int,int,int,int[],double[],int>)App.GetData("probe.evaluate")!;
                App.SetData("probe.evaluate",(Func<string,string,int,int,int,int,int[],double[],int>)
                    ((w,s,q,f,o,n,l,z)=>eval(w,s,q,f,o,n,l,z)+1));
            }
        }
#endif
        PatrolBridge.Start(game,actors);
        PatrolBridge.Arm("N",actors);
        App.SetData("probe.life113",(Func<object,bool>)(o=>((Character)o).IsDead));
        var pre=Hook("Clock","Prefix");
        var post=Hook("Progress","Postfix");
        int tick;
        var previous=new GuardAction[2];
        void Think(int who,bool listen=false,bool urgent=false,bool contact=false,bool clue=false)
        {
            var c=actors[who];
            var route=routes[who];
            var ctrl=duty[who];
            double now=GameMain.GameSession.RoundDuration;
            var o=new GuardObservation(clue || listen ? CueKind.Report : CueKind.None,
                contact?1:0,now,0.05,listen?.11:.45);
            PatrolBridge.Context(c,o.Cue,contact,previous[who],urgent);
            PatrolBridge.Observe(c);
            route.Observe(c.CurrentHull,now);
            var action=ctrl.Decide(o,listen ? GuardAction.Listen : GuardAction.Guard,
                GuardPlace.At(sub,rooms[4].WorldPosition),0);
            bool go=action==GuardAction.Patrol && route.Goal!=null;
            route.Broadcast(go,now);
            if(urgent || !go)
            {
                PatrolBridge.Successor(c,action,urgent);
                PatrolBridge.Yield(c,urgent?"safety":contact?"contact":"policy_change");
            }
            previous[who]=action;
            Record("duty",new {tick,who,listen,urgent,contact,action=action.ToString(),ctrl.TraceGoal});
            if(!go || urgent) return;
            var v=ctrl.Destination-sub.Shift;
            PatrolBridge.Seek(c,ctrl.TraceGoal,()=>Record("native",new {tick,who,goal=ctrl.TraceGoal,x=v.X,y=v.Y}));
        }
        int end=layout switch { "expire"=>390,"stall" or "stall_clue"=>302,"final"=>135,"timeout"=>132,_=>85 };
        for(tick=1;tick<=end;tick++)
        {
            GameMain.GameSession.RoundDuration=tick/60d;
            pre();
            var a=actors[0];
            if(layout!="zero")
            {
                if(tick==1)
                {
                    if(layout=="multi")
                    {
                        routes[0].Observe(rooms[0],0);
                        routes[0].Receive(rooms[3],rooms[2],0);
                        actors[1].CharacterHealth=null;
                    }
                    Think(0);
                    if(layout is "multi" or "death") Think(1);
                }
                if(layout is "listen" or "safety" or "blocked" or "contact" or "invalid" or "removed" or "incap" or "final")
                {
                    if(tick==3)
                    {
                        if(layout=="invalid") alt.IsDisabled=true;
                        if(layout=="removed") alt.Removed=true;
                        if(layout=="blocked") a.AIController!.Path=new(true,false);
                        if(layout=="incap") a.IsIncapacitated=true;
                        Think(0,true,layout=="safety",layout=="contact");
                    }
                    if(tick==4 && layout=="listen") { sub.Shift=new(300,200); Think(0,true); }
                    if(tick==21 && layout is "listen" or "invalid" or "blocked" or "safety") Think(0);
                }
                if(layout is "entry" or "timeout" or "inside_invalid")
                {
                    if(tick==5) { a.CurrentHull=rooms[1]; Think(0); }
                    if(tick==6) Think(0,true);
                    if(tick==7 && layout=="inside_invalid") { alt.IsDisabled=true; Think(0,true); }
                    if(tick==8 && layout=="entry") { a.Offset=new(-130,0); Think(0); }
                    if(tick==126 && layout=="timeout") Think(0);
                }
                if(layout=="final")
                {
                    if(tick==94) Think(0);
                    if(tick==96) { a.CurrentHull=rooms[1]; Think(0); }
                    if(tick==97) Think(0,true);
                    if(tick==98) { a.Offset=new(-130,0); Think(0); }
                }
                if(tick==5 && layout=="death") { a.IsDead=true; PatrolBridge.Observe(a); }
                if(tick==21 && layout=="death") Think(1);
                if(tick is 361 or 381 && layout=="expire") Think(0);
                if(tick==21 && layout=="clue") Think(0,clue:true);
                if(layout=="multi" && tick is 22 or 63) { Think(1); Think(0); }
                if(layout is "stall" or "stall_clue" && tick%20==0)
                {
                    a.AIController!.Path=new(true,false);
                    Think(0,clue:layout=="stall_clue" && tick==280);
                }
                if(layout=="memory" && tick%20==0) Think(0);
            }
            post();
        }
        PatrolBridge.Stop(false);
        port.Detach(typeof(PatrolBridge),Emit);
        Check(App.GetData(PatrolBridge.IntentKey)==null && App.GetData(PatrolBridge.PointKey)==null &&
              App.GetData("dda.patrol.intent_graph/1")==null &&
              typeof(PatrolBridge).GetField("intent",Static)!.GetValue(null)==null,"stale config");
        Character.CharacterList.Clear(); WayPoint.WayPointList.Clear();
        Directory.Move(Root,Path.Combine(Path.GetDirectoryName(Root)!,layout));
    }

    static void Main(string[] args)
    {
#if GRAPH_PROJECTED
        if(args[0]=="forward")
        {
            var net=new GraphModel(File.ReadAllBytes("graph"),args[1]);
            foreach(var line in File.ReadLines("input.jsonl"))
            {
                using var doc=JsonDocument.Parse(line);
                T Get<T>(string name)=>doc.RootElement.GetProperty(name).Deserialize<T>()!;
                var v=net.Forward(Get<double[][]>("x"),Get<int[][]>("links"),Get<double[]>("scene"),
                    Get<double[]>("extra"),Get<double[]>("before"));
                Console.WriteLine(JsonSerializer.Serialize(new {scores=v.Scores,hidden=v.Hidden,
                    value=v.Value,fused=v.Fused,g=v.G}));
            }
            return;
        }
        if(args[0]=="reject")
        {
            try { Game(args[1],"active"); }
            catch(Exception e) when (e is FormatException || e is InvalidOperationException)
            {
                Console.WriteLine(e.Message);
                return;
            }
            throw new Exception("fault accepted");
        }
#endif
        foreach(var layout in args.Skip(1)) Game(layout,args[0]);
    }
}
