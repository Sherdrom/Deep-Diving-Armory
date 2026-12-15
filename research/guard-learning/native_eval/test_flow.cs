// BCL-only harness. No game reference, deployment code or approval.
global using System;
global using System.Collections.Generic;
global using System.Linq;
using System.Reflection;
using System.Text;
using System.Text.Json;
using DDA.EnemyAI;

// Test the actual Follow.cs reflection boundary with deliberately tiny stand-ins.
namespace Barotrauma {
    static class Entity {
        internal static object FindEntityByID(ushort id)=>Probe.actors[Array.IndexOf(Probe.ids,(int)id)];
    }
}
namespace DDA.EnemyAI {
    enum DutyAction { Follow }
    class GuardDutyController {
        readonly DutyAction[] table=Enumerable.Repeat(DutyAction.Follow,64).ToArray();
        internal object Route=null,Relay=null;
        internal int decisions;
        internal DutyAction selected=DutyAction.Follow;
    }
    class GuardSystem {
        internal static readonly Dictionary<object,GuardSystem> guards=new();
        internal GuardDutyController Duty {get;}=new();
        internal object Station=>null;
    }
}

static partial class Probe {
    internal static int[] ids;
    internal static readonly object[] actors={new(),new(),new()};
    const BindingFlags Flags=BindingFlags.Instance|BindingFlags.Static|BindingFlags.NonPublic|BindingFlags.Public;
    static Type Guard=>typeof(GuardSystem);
    static object Field(Type t,string name)=>t.GetField(name,Flags).GetValue(null);
    static void Need(bool ok,string why)=>Resident.Check(ok,why);
    static readonly JsonSerializerOptions Options=new(){PropertyNamingPolicy=JsonNamingPolicy.CamelCase};
    static int tick;
    static void Emit(string kind,object data)=>Console.WriteLine(JsonSerializer.Serialize(new {kind,tick,data},Options));

    internal static void Tape(JsonElement job,int index) {
        var game=job.GetProperty("episode").GetString();
        var rooms=job.GetProperty("rooms").Deserialize<int[]>();
        // The entrant may precede or lie between the hunters in entity-ID order.
        int n=500+100*index+(game.EndsWith("-b-"+index+"-"+Trust.Role)?10:0);
        ids=new[]{n+2,n+8,index==0?n:n+5};
        var profile=job.GetProperty("profile").Deserialize<Dictionary<string,string>[]>();
        for(int i=0;i<3;i++)profile[i]["id"]=ids[i].ToString();
        profile=profile.OrderBy(d=>int.Parse(d["id"]))/* Ordering from projected Stage */.ToArray();
        Need(profile.Select(d=>int.Parse(d["id"])).SequenceEqual(ids),"profile ordering");
        Life life=null;
        void Publish(string k,object d) {
            if(k=="proposal") {
                var ticket=JsonSerializer.SerializeToElement(d).GetProperty("ticket");
                life.Request(ticket.GetProperty("seat").GetString()=="h0"?0:1,tick,ticket.GetProperty("seq").GetInt32());
            }
            Emit(k,d);
        }
        var r=new Resident(job,index,Publish);
        var choose=(Func<string,string,int,int,int,int,int[],double[],int>)AppDomain.CurrentDomain.GetData("probe.evaluate");
        int origin=rooms[0],other=rooms[2],middle=origin==377?368:377;
        int[] legal=new[]{other,middle}.Order().ToArray();
        int[] nodes=legal.Append(origin).Order().ToArray();
        int hub=origin==377?middle:origin;
        int[][] links=nodes.Select(x=>nodes.Where(y=>x!=y && (y==hub || x==hub))
                                       .Select(y=>Array.IndexOf(nodes,y)).ToArray()).ToArray();
        Emit("graph",new {ids=nodes,links,weights=Trust.Baseline});
        if(Trust.Role=="F")foreach(int i in new[]{0,1}) {
            GuardSystem.guards.Add(actors[i],new());
            CheckFollow(ids[i],true);
        }
        Emit("stage",new {ids,profile,round=0,global=0,physics=0});
        void Eligible()=>Emit("eligibility",new {declared=true,sandbox=true,clients=0,manager=false,
            bots="Normal",member=false,mode="no-manager"});
        Eligible();
        life=new Life(game,actors,ids,"no-manager",Emit);
        void Raw(string channel,object value)=>Emit("row",new {channel,value});
        Raw("starts",new {episode=game,ids=ids.Take(2),initial=rooms.Select(h=>new[]{0,0,0,h,1})});
        var ex=new[]{new ActionExecutor(game,"h0"),new ActionExecutor(game,"h1")};
        int[] calls={0,0};
        void Drain(ActionExecutor x) {
            while(x.Feedback is {} result) { Raw("actions",result); x.Acknowledge(result.Seq); }
        }
        void Rank(int i,bool deadline) {
            var x=ex[i];
            string seat="h"+i;
            int call=++calls[i],seq=x.Count+1;
            Raw("enter",new {seat,call,origin});
            if(deadline) { x.Expire(tick,x.Active,x.Target); Drain(x); }
            var previous=x.BeforeDecision;
            Raw("before",new {seat,previous});
            var context=new {game,seat,seq,call,origin,legal,frame=tick,
                opening=job.GetProperty("opening"),geometry=job.GetProperty("geometry")};
            var rows=legal.Select(id=>new {id,values=new double[]{0,0,0,
                origin==hub || id==hub?1:0.5,0,links[Array.IndexOf(nodes,id)].Length/5.0}}).ToArray();
            var wire=JsonSerializer.Serialize(new {context,packet=new {version="route-descriptor/1",rows}});
            Raw("route_inputs",new {wire,binding=Resident.Hash(Encoding.UTF8.GetBytes(wire))});
            var scores=rows.Select(row=>{
                int k=Array.IndexOf(nodes,row.id);
                uint hash=unchecked((uint)(k+1)*2654435761u ^ (uint)ids[i]*2246822519u);
                double tie=(unchecked((hash^(hash>>16))*3266489917u)&0xffff)*1e-10;
                return (double)(2.0971134f/(int)(1/row.values[3]))+(-2.6637294f*links[k].Length)/5.0+tie;
            }).ToArray();
            int original=legal[Array.IndexOf(scores,scores.Max())];
            int goal=legal[choose(wire,seat,seq,tick,origin,original,legal,scores)];
            Raw("ranks",new {episode=game,seat,seq,frame=tick,id=ids[i],room=origin,legal,scores,original,
                previousSeq=previous?.Seq,pick=new {actual=goal,status=Trust.Role=="L"?"external":i==0?"sham":"peer"}});
            x.Decide(tick,seq,origin,goal,legal,previous);
            Raw("execution",new {seat,seq,origin,goal,legal});
            Raw("return",new {seat,call,target=goal});
            Raw("seek_enter",new {seat,active=seq,goal,origin});
            var scope=new {seat,seq,goal};
            Need(x.Dispatch(tick,seq,goal,()=>{Raw("callback",scope);Raw("callback_return",scope);}),"dispatch");
            Raw("seek_return",scope);
        }
        object Pos(int i)=>new {id=ids[i],hull=rooms[i],x=tick,y=0,path=1};
        Life.State State(int i)=>new(ids[i],!life.Live(i),false,false,0,rooms[i]);
        int first=index,second=1-index;
        for(tick=0;tick<=60;tick++) {
            if(Trust.Role!="F") {
                if(tick==1)Rank(first,false);
                if(tick==2)Rank(first,true);
                if(tick==31)Rank(second,false);
                if(tick==32) {
                    ex[second].Interrupt(tick,ex[second].Active,"policy_change");
                    Drain(ex[second]);
                    Rank(second,false);
                }
            }
            if(tick==3 || tick==33) {
                int i=tick==3?first:second;
                life.Death(i,tick,actors[i],actors[i],State(i) with {dead=true},null,null);
                ex[i].Interrupt(tick,ex[i].Active,"actor_dead");
                Drain(ex[i]);
            }
            if(tick!=0) {
                Eligible();
                for(int i=0;i<3;i++) {
                    bool gone=i==first && tick>=4;
                    life.CheckIdentity(i,tick,actors[i],gone?null:actors[i],!gone,gone,!life.Live(i),true);
                }
            }
            life.Track(tick,Pos);
            if(tick%30!=0)continue;
            if(Trust.Role=="F")foreach(int i in life.Active.Where(i=>i<2)) {
                GuardSystem.guards[actors[i]].Duty.decisions=tick/30;
                CheckFollow(ids[i],false);
            }
            var raw=life.Active.Select(i=>$"DDARAID id={ids[i]} hull={rooms[i]} dead=False down=False captured=False lastattacker=0 removed=False entrantVitalityLoss=0").ToArray();
            bool end=life.Poll(tick,raw,i=>new {position=Pos(i),state=State(i),loss=0,removed=false},
                             State,tick/60.0,tick/60.0,tick/60.0,1,r.Count,1,1);
            Need(end==(tick==60),"terminal");
        }
        tick=60;
        Raw("closure",new {episode=game,end=tick,sampled=tick,counts=new {h0=ex[0].Count,h1=ex[1].Count},lost=false,fallbacks=0});
        Raw("senses",new {episode=game,observations=Array.Empty<int>()});
        Raw("positions",new {episode=game,positions=Array.Empty<int>()});
        Emit("round_end",new {cursor=Trust.Role=="L"?r.Count:0});
    }
}
