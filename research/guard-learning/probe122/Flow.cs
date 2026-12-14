using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Text.Json;
using static Resident;
namespace DDA.EnemyAI;

// BCL only. Repeat IDs, expire inside ChooseCore, then continue after a personal endpoint.
static class Flow
{
    static readonly Stopwatch watch=Stopwatch.StartNew();
    static readonly string root=Environment.GetEnvironmentVariable("N8_RESEARCH_OUTPUT");
    static int tick,worlds;
    static string game="";
    static void Emit(string kind,object data)=>File.AppendAllText(Path.Combine(root,"events.jsonl"),
        JsonSerializer.Serialize(new {kind,game,pid=Environment.ProcessId,wall=watch.Elapsed.TotalSeconds,worlds,tick,data})+"\n");
    static Action Hook(string t,string m)=>typeof(PatrolBridge).GetNestedType(t,BindingFlags.NonPublic)
        .GetMethod(m,BindingFlags.NonPublic|BindingFlags.Static).CreateDelegate<Action>();
    static void Boundary(string kind) {
        Collect();
        Check(!Character.CharacterList.Any() && !WayPoint.WayPointList.Any(),"fixture leak");
        Emit(kind+"_check",new {counts=new {actors=0},table=Tables(typeof(PatrolBridge),true),global=worlds/60d});
        Emit(kind,new {seconds=0,old=Array.Empty<bool>(),mem=Memory()});
    }
    static int Round(int index,JsonElement job) {
        game=job.GetProperty("episode").GetString();
        tick=0;
        Life life=null;
        void Publish(string kind,object data) {
            if(kind=="proposal") {
                var v=JsonSerializer.SerializeToElement(data).GetProperty("ticket");
                life.Request(v.GetProperty("seat").GetString()=="h0"?0:1,tick,v.GetProperty("seq").GetInt32());
            }
            Emit(kind,data);
        }
        var port=new Resident(job,index,Publish);
        File.WriteAllBytes(Path.Combine(root,game+".registration"),JsonSerializer.SerializeToUtf8Bytes(
            new {game,geometry=job.GetProperty("geometry"),opening=job.GetProperty("opening")}));
        var sub=new Submarine();
        int[] ids={31,52,88};
        var rooms=new[]{19,40,71,85,101,121}.Select(i=>new Hull(i,sub)).ToArray();
        var nodes=rooms.Select(h=>new WayPoint(h)).ToArray();
        WayPoint.WayPointList.AddRange(nodes);
        foreach(var n in nodes.Where(w=>w!=nodes[2])) nodes[2].linkedTo.Add(n);
        var a=ids.Select((id,i)=>new Character(id,rooms[i==2?1:2])).ToArray();
        Character.CharacterList.AddRange(a);
        var crew=a.Take(2).ToArray();
        var pre=Hook("Clock","Prefix");
        var post=Hook("Progress","Postfix");
        var routes=crew.Select(c=>new HunterPatrol(c,PatrolStyle.Coordinated)).ToArray();
        PatrolBridge.Start(game,crew);
        PatrolBridge.Arm("N",a);
        Emit("graph",Binding.Graph(typeof(HunterPatrol),sub,h=>((Hull)h).ID));
        Emit("stage",new {ids,round=0,global=worlds/60d,physics=worlds/60d});
        void Qualify()=>Emit("eligibility",new {declared=true,sandbox=true,clients=0,manager=true,bots="Normal",member=false,mode="outside-crew"});
        Qualify();
        life=new Life(game,a,ids,"outside-crew",Emit);
        AppDomain.CurrentDomain.SetData("probe.life113",(Func<object,bool>)(c=>!life.Live(Array.IndexOf<object>(a,c))));
        void Choose(int i) {
            Check(life.Live(i),"terminated seat");
            routes[i].Observe(a[i].CurrentHull,tick/60d);
            PatrolBridge.Observe(a[i]);
            PatrolBridge.Context(a[i],CueKind.None,false,GuardAction.Guard,false);
            Hull target=routes[i].Choose(tick/60d)!;
            Emit("returned",new {slot=i,origin=a[i].CurrentHull.ID,target=target.ID});
            PatrolBridge.Seek(a[i],target.ID,()=>Emit("dispatched",new {slot=i,goal=target.ID}));
        }
        Life.State State(int i)=>new(ids[i],a[i].IsDead,false,false,0,a[i].CurrentHull.ID);
        object Position(int i)=>new {id=ids[i],x=a[i].WorldPosition.X,y=0,hull=a[i].CurrentHull.ID,path=0};
        object Sample(int i)=>new {position=Position(i),state=State(i),loss="0.000",removed=false};
        string Raw(int i) {
            var s=State(i);
            return $"DDARAID id={s.id} removed=False dead={s.dead} down=False captured=False lastattacker=0 hull={s.hull} entrantVitalityLoss=0.000";
        }
        void Die(int i) {
            a[i].IsDead=true;
            life.Death(i,tick,a[i],a[i],State(i),null,null);
        }
        for(;;tick++,worlds++) {
            Check(tick<=390,"missing terminal");
            if(tick>0) pre();
            if(tick==1 || tick==2 || tick==362) { Choose(0); Choose(1); }
            if(tick==363) { PatrolBridge.Yield(a[0],"policy_change"); Die(0); }
            if(tick==364) Choose(1);
            if(tick==375) Die(2);
            if(tick>0) post();
            for(int i=0;i<3;i++) life.CheckIdentity(i,tick,a[i],a[i],true,false,a[i].IsDead,true);
            if(tick>0) Qualify();
            life.Track(tick,Position);
            if(tick%30==0 && life.Poll(tick,life.Active.Select(Raw).ToArray(),Sample,State,tick/60d,worlds/60d,worlds/60d,
                                    3,port.Count,0,0)) break;
        }
        Emit("before_clear",new {table=Tables(typeof(PatrolBridge),false),mem=Memory()});
        PatrolBridge.Stop(false);
        port.Detach(typeof(PatrolBridge),Emit);
        Character.CharacterList.Clear();
        WayPoint.WayPointList.Clear();
        Emit("isolated",new {table=Tables(typeof(PatrolBridge),true),counts=new {actors=0},global=worlds/60d});
        return port.Count;
    }
    static void Main() {
        using var doc=Load();
        Emit("boot",new {entry=Hash(File.ReadAllBytes(Assembly.GetExecutingAssembly().Location)),fixture=true});
        int requests=0;
        for(int i=0;i<2;i++) {
            if(i==1) Boundary("between");
            requests=Round(i,doc.RootElement[i]);
            Boundary("clear");
            Pause(i,game,requests,Emit);
        }
        Boundary("final");
        Emit("done",new {worlds,requests,updates=0,authorized=false,elapsed=watch.Elapsed.TotalSeconds});
    }
}
