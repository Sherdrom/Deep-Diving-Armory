using System;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Reflection;
using static Residual;
namespace DDA.EnemyAI;

// All world states in this executable are finite, hand-authored contract tests.
static class Fixture
{
    static string S(JsonElement v,string k)=>v.GetProperty(k).GetString()!;
    static Action Hook(string name,string method)=>typeof(PatrolBridge)
        .GetNestedType(name,BindingFlags.NonPublic)!.GetMethod(method,BindingFlags.NonPublic|BindingFlags.Static)!
        .CreateDelegate<Action>();
    static int Main()
    {
        byte[] bytes=File.ReadAllBytes("job.json");
        string jobHash=Hash(bytes);
        Check(FixtureTrust.Jobs.Contains(jobHash),"fixture release only");
        using var doc=JsonDocument.Parse(bytes);
        var job=doc.RootElement;
        string game=S(job,"episode"),pair=S(job,"pair"),arm=S(job,"arm");
        bool bare=arm=="bare";
        bool learn=arm=="L";
        Check(S(job,"scope")=="fixture-evaluation" && !job.GetProperty("trainable").GetBoolean() &&
              !job.GetProperty("authorized").GetBoolean() && (bare || learn || arm=="N"),"execution prohibited");
        string cwd=Directory.GetCurrentDirectory();
        Check(Environment.GetEnvironmentVariable("N8_RESEARCH_OUTPUT")==cwd,"isolated output");
        using var log=new StreamWriter(new FileStream("events.jsonl",FileMode.CreateNew,FileAccess.Write)){AutoFlush=true};
        int t=0,pid=Environment.ProcessId;
        void Emit(string kind,object data)=>log.WriteLine(JsonSerializer.Serialize(new {game,pid,tick=t,worlds=t,kind,data}));
        var sub=new Submarine();
        int[] ids={31,52,88};
        var rooms=new[]{19,40,71,85,101,121}.Select(i=>new Hull(i,sub)).ToArray();
        var nodes=rooms.Select(h=>new WayPoint(h)).ToArray();
        Check(WayPoint.WayPointList.Count==0 && Character.CharacterList.Count==0,"new process");
        WayPoint.WayPointList.AddRange(nodes);
        foreach(var node in nodes.Where(w=>w!=nodes[2])) nodes[2].linkedTo.Add(node);
        var a=ids.Select((id,i)=>new Character(id,rooms[i==2?1:2])).ToArray();
        Character.CharacterList.AddRange(a);
        var crew=a.Take(2).ToArray();
        var targets=new Hull?[2];
        var arrived=new Hull?[2];
        bool hit=false;
        var tick=Hook("Clock","Prefix");
        var post=Hook("Progress","Postfix");
        var routes=bare?null:crew.Select(c=>new HunterPatrol(c,PatrolStyle.Coordinated)).ToArray();
        var plain=bare?crew.Select(c=>new BareHunterPatrol(c,PatrolStyle.Coordinated)).ToArray():null;
        Emit("boot",new {jobHash,arm,fixture=true,assembly=Hash(File.ReadAllBytes(Assembly.GetExecutingAssembly().Location))});
        Check(learn==File.Exists("model.json") && learn==File.Exists("original.json"),"policy isolation");
        var model=learn?new Residual(File.ReadAllBytes("model.json"),FixtureTrust.Model):null;
        Emit("binding",new {source=S(job,"source"),model=model?.Digest,stream=job.GetProperty("stream")});
        if(!bare) {
            PatrolBridge.Start(game,crew);
            PatrolBridge.Arm("N",a);
        }
        Emit("stage",new {ids,rooms=a.Select(x=>x.CurrentHull.ID),round=0,global=0,physics=0});
        Check(Life.Allowed(true,true,0,true,true,false),"single life");
        var life=new Life(game,a,ids,"outside-crew",Emit);
        AppDomain.CurrentDomain.SetData("probe.life113",(Func<object,bool>)(c=>!life.Live(Array.IndexOf<object>(a,c))));
        void Decision(string kind,object value) {
            if(kind=="proposal") {
                var ticket=JsonSerializer.SerializeToElement(value).GetProperty("ticket");
                life.Request(S(ticket,"seat")=="h0"?0:1,t,ticket.GetProperty("seq").GetInt32());
            }
            Emit(kind,value);
        }
        var port=bare?null:new PairPort(game,pair,model,learn?File.ReadAllBytes("original.json"):null,Decision);
        void Visit(int i) {
            if(bare) plain![i].Observe(a[i].CurrentHull,t/60d);
            else { routes![i].Observe(a[i].CurrentHull,t/60d); PatrolBridge.Observe(a[i]); }
        }
        void Clear(int i) {
            if(bare) plain![i].Broadcast(false,t/60d);
            else routes![i].Broadcast(false,t/60d);
        }
        void Yield(int i) { if(!bare) PatrolBridge.Yield(a[i],"policy_change"); }
        void Choose(int i,bool seek=true) {
            Check(life.Live(i),"terminated seat");
            if(!bare) PatrolBridge.Context(a[i],CueKind.None,false,GuardAction.Guard,false);
            Hull target=(bare?plain![i].Choose(t/60d):routes![i].Choose(t/60d))!;
            targets[i]=target;
            Emit("returned",new {slot=i,origin=a[i].CurrentHull.ID,target=target.ID});
            if(!seek) return;
            void Dispatch() {
                arrived[i]=target;
                Emit("dispatched",new {slot=i,goal=target.ID});
            }
            if(bare) Dispatch(); else PatrolBridge.Seek(a[i],target.ID,Dispatch);
        }
        Life.State State(int i)=>new(ids[i],a[i].IsDead,i==2 && hit,false,i==2 && hit?ids[0]:0,a[i].CurrentHull.ID);
        object Position(int i)=>new {id=ids[i],x=a[i].WorldPosition.X,y=0,hull=a[i].CurrentHull.ID,path=0};
        object Sample(int i)=>new {position=Position(i),state=State(i),loss="0.000",removed=false};
        string Raw(int i) {
            var s=State(i);
            return $"DDARAID id={s.id} removed=False dead={s.dead} down={s.down} captured=False lastattacker={s.lastattacker} hull={s.hull} entrantVitalityLoss=0.000";
        }
        void Die(int i) {
            a[i].IsDead=true;
            life.Death(i,t,a[i],Character.CharacterList.Single(c=>c.ID==ids[i]),State(i),null,null);
        }
        for(;;t++) {
            Check(t<=5400,"no terminal");
            if(!bare && t>0) tick();
            if(pair!="zero") switch(t) {
                case 1: Visit(0); Visit(1); Choose(0); Choose(1); break;
                case 2: Choose(0); Yield(1); Choose(1); break;
                case 3:
                    // Move the fixture to the room passed to the real dispatch callback.
                    a[0].CurrentHull=arrived[0]!;
                    Visit(0); Choose(0); Yield(1); Clear(1); Choose(1); break;
                case 4: Clear(0); Choose(0); Yield(1); Clear(1); Choose(1,false); break;
                case 5: Yield(1); break;
                case 6: Yield(0); break;
                case 7: Die(0); break;
                case 8: Clear(1); Choose(1); break;
                case 9: Yield(1); break;
            }
            // Identical stimulus rule for both arms. The policy receives neither this test nor the future.
            if(t==20 && pair=="beta") a[2].CurrentHull=rooms[3];
            if(t==25 && pair!="zero") hit=pair=="both" || a[0].CurrentHull==a[2].CurrentHull;
            if(t==45 && !hit) Die(2);
            if(!bare && t>0) post();
            for(int i=0;i<3;i++) life.CheckIdentity(i,t,a[i],a[i],true,false,a[i].IsDead,true);
            life.Track(t,Position);
            if(t%30==0 && life.Poll(t,life.Active.Select(Raw).ToArray(),Sample,State,t/60d,t/60d,t/60d,
                                    3,port?.Count??0,0,0)) break;
        }
        if(!bare) PatrolBridge.Stop(false);
        Emit("done",new {jobHash,requests=port?.Count??0,modelCalls=port?.Cursor??0,trainable=false});
        return 0;
    }
}
