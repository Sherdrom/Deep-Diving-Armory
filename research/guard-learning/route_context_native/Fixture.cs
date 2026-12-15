global using DDA.EnemyAI;
// BCL only. The world surface is LinkProbe, not the game. The original eight DDA units
// provide Choose, RouteInput, the original wire, Rank, dispatch, callbacks and closures.
using System.IO;
using System.Reflection;
using System.Text.Json;


namespace Barotrauma
{
    static class Entity
    {
        internal static object FindEntityByID(ushort id) => Character.CharacterList.Single(c => c.ID == id);
    }
}
namespace DDA.EnemyAI
{
    sealed class DutyHolder(HunterPatrol route) { internal readonly HunterPatrol Route = route; }
    sealed class GuardHolder(HunterPatrol route) { internal DutyHolder Duty { get; } = new(route); }
}

static class Reads
{
    internal static object Read(FieldInfo f,object o,string where) => f.GetValue(o);
}

static partial class Probe
{
    static readonly string Output = Environment.GetEnvironmentVariable("N8_RESEARCH_OUTPUT");
    const BindingFlags Flags = BindingFlags.Instance | BindingFlags.Static | BindingFlags.NonPublic | BindingFlags.Public;
    static readonly Type Guard = typeof(GuardSystem), bridge = typeof(PatrolBridge);
    static object Field(Type t,string name,object obj=null) => t.GetField(name,Flags).GetValue(obj);
    static void Need(bool ok,string why) => Resident.Check(ok,why);
    static void Offline() {}
    static int tick, decisions;
    static string game;
    static Character[] roster;
    static Life life;
    static string mode;
    static void Emit(string kind,object data)
    {
        File.AppendAllText(Path.Combine(Output,"events.jsonl"),
            JsonSerializer.Serialize(new {kind,game,tick,worlds=tick+200,pid=Environment.ProcessId,data})+"\n");
    }
    // PUBLISH

    static Action Hook(string t,string m) => bridge.GetNestedType(t,BindingFlags.NonPublic)
        .GetMethod(m,Flags).CreateDelegate<Action>();

    static void Scenario(JsonElement job,int index,TextWriter sink)
    {
        var ids = new[]{31,52,88};
        var boat = Submarine.MainSub = new Submarine();
        int from = job.GetProperty("rooms")[0].GetInt32(), to = job.GetProperty("rooms")[2].GetInt32();
        var rooms = new[]{from,to,410,420,430,440,450,460,470}.Select(i=>new Hull(i,boat)).ToArray();
        var points = rooms.Select(h=>new WayPoint(h)).ToArray();
        WayPoint.WayPointList.AddRange(points);
        for (int i=0;i<(index==0?8:7);i++) points[i].linkedTo.Add(points[i+1]);
        roster = ids.Select((n,i)=>new Character(n,rooms[i==2?1:0])).ToArray();
        Character.CharacterList.AddRange(roster);
        var crew = roster.Take(2).ToArray();
        var routes = crew.Select(c=>new HunterPatrol(c,PatrolStyle.Coordinated)).ToArray();
        for (int i=0;i<2;i++) GuardSystem.guards.Add(crew[i],new GuardHolder(routes[i]));
        File.WriteAllText(Path.Combine(Output,game+".registration"),JsonSerializer.Serialize(
            new {game,opening=job.GetProperty("opening"),geometry=job.GetProperty("geometry")}));
        PatrolBridge.Start(game,crew);
        PatrolBridge.Arm("N",roster);
        var graph = Binding.Graph(typeof(HunterPatrol),boat,h=>((Hull)h).ID);
        Emit("graph",graph);
        Emit("stage",new {ids,round=0,global=0,physics=0});
        void Eligible() => Emit("eligibility",new {declared=true,sandbox=true,clients=0,manager=false,
                                                   bots="Normal",member=false,mode="no-manager"});
        Eligible();
        life = new Life(game,roster,ids,"no-manager",Emit);
        AppDomain.CurrentDomain.SetData("probe.life113",(Func<object,bool>)(c=>!life.Live(Array.IndexOf<object>(roster,c))));
        // OPEN
        if (mode=="far") points[7].linkedTo.Clear();
        if (mode=="owner") GuardSystem.guards[crew[0]]=new GuardHolder(routes[1]);
        var pre=Hook("Clock","Prefix");
        var post=Hook("Progress","Postfix");
        void Choose(int i)
        {
            var c = roster[i];
            routes[i].Observe(c.CurrentHull,tick/60d);
            PatrolBridge.Observe(c);
            PatrolBridge.Context(c,CueKind.None,false,GuardAction.Guard,false);
            var target=routes[i].Choose(tick/60d);
            if(target!=null) PatrolBridge.Seek(c,target.ID,()=>{});
        }
        Life.State State(int i)=>new(ids[i],roster[i].IsDead,false,false,0,roster[i].CurrentHull.ID);
        object Pos(int i)=>new {id=ids[i],hull=roster[i].CurrentHull.ID,x=tick,y=0,path=1};
        void Die(int i)
        {
            roster[i].IsDead=true;
            life.Death(i,tick,roster[i],roster[i],State(i),null,null);
        }
        for (;;tick++)
        {
            Need(tick<=390,"endpoint");
            if(tick>0) pre();
            if(tick==1 && index==1) roster[0].CurrentHull=rooms[8];
            if(tick==1) { Choose(0); Choose(1); }
            if(tick==2) { PatrolBridge.Yield(roster[1],"policy_change"); Choose(0); Choose(1); }
            if(tick==3) Die(0);
            if(tick==362) Choose(1);
            if(tick==375) Die(2);
            if(tick>0) { post(); Eligible(); }
            life.Track(tick,Pos);
            if(tick%30!=0) continue;
            var raw=life.Active.Select(i=>$"DDARAID id={ids[i]} hull={roster[i].CurrentHull.ID} dead=False down=False captured=False lastattacker=0 removed=False entrantVitalityLoss=0").ToArray();
            if(life.Poll(tick,raw,i=>new {position=Pos(i),state=State(i),loss=0,removed=false},State,
                         tick/60d,tick/60d,tick/60d,1,decisions,1,1)) break;
        }
    }

    static void Round(JsonElement job,int index)
    {
        game=job.GetProperty("episode").GetString();
        decisions=tick=0;
        var port=new Resident(job,index,Publish);
        // ROUND
        Need(port.Count==decisions,"count");
        Emit("before_clear",new {});
        PatrolBridge.Stop(false);
        port.Detach(bridge,Emit);
        Character.CharacterList.Clear();
        WayPoint.WayPointList.Clear();
        GuardSystem.guards.Clear();
        roster=null;
        life=null;
        Submarine.MainSub=null;
        Emit("round_end",new {cursor=decisions});
    }
    static void Main(string[] args)
    {
        mode=args.Single();
        using var jobs=Resident.Load();
        try {
            Round(jobs.RootElement[0],0);
            Need(mode=="pair","expected rejection");
            Round(jobs.RootElement[1],1);
        }
        catch(FormatException e) when(mode=="far" && e.Message=="graph changed" && decisions==0) {}
        catch(InvalidOperationException e) when(mode=="owner" && e.Message=="route owner" && decisions==0) {}
        Need(AppDomain.CurrentDomain.GetData("route.capture.reach6/1")==null,"capture not detached");
    }
}
