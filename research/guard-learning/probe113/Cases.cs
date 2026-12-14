using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;

static class Cases {
    static void Run(string name) {
        int tick=0;
        string game="test-"+name;
        int[] ids={7,8,9};
        var actors=ids.Select(_=>new object()).ToArray();
        var dead=new HashSet<int>();
        int decisions=0;
        void Emit(string kind,object data) {
            Console.WriteLine(JsonSerializer.Serialize(new {kind,data,pid=1,game,tick,worlds=tick+180}));
        }
        if(name=="fallback") {
            if(Life.Allowed(false,true,0,false,true,false) || Life.Allowed(true,true,0,true,true,true) ||
               Life.Allowed(true,true,0,true,false,false)) throw new Exception("unsafe mode");
            Emit("strict",new {}); return;
        }
        Emit("stage",new {ids,round=0,global=0,physics=0});
        var l=new Life(game,actors,ids,"outside-crew",Emit);
        Life.State State(int i)=>new(ids[i],dead.Contains(i),dead.Contains(i) || (name=="down" && i==0 && tick>=15)
            || (i==2 && tick>=90 && name!="long" && name!="clock"),false,
            i==2 && tick>=40 ? 7:0,10+i);
        void Kill(int i) {
            dead.Add(i);
            l.Death(i,tick,actors[i],name=="wrong"?new object():actors[i],
                State(i),i==0?"Affliction":null,i==0?9:null);
        }
        void Request(int i) {
            l.Request(i,tick,1);
            var ticket=new {seat="h"+i,seq=1,frame=tick,game};
            Emit("neural",new {ticket}); Emit("choice",new {ticket}); decisions++;
        }
        object Pos(int i) {
            if(dead.Contains(i)) throw new Exception("dead sampled");
            return new {id=ids[i],hull=10+i,x=tick,y=0};
        }
        object Sample(int i)=>new {position=Pos(i),state=State(i),loss="0",removed=false};
        string Raw(int i) {
            var s=State(i);
            return $"DDARAID id={s.id} removed=False dead=False down={s.down} captured=False hull={s.hull} lastattacker={s.lastattacker} entrantVitalityLoss=0";
        }
        for(;tick<=5400;tick++) {
            if(tick==3) Request(0);
            if(tick==9 && name!="down" && name!="entrant" && name!="clock" && name!="reset" && name!="missing") Kill(0);
            if(tick==10 && name=="duplicate") Kill(0);
            if(tick==10 && name=="late") Request(0);
            if(tick==33 && name=="both") Kill(1);
            if(tick==41 && name=="entrant") Kill(2);
            if(tick==42 && name!="both") Request(1);
            if(tick==10 && name=="revive") dead.Remove(0);
            for(int i=0;i<3;i++) {
                bool gone=i==0 && ((tick>=1701 && name=="long") || (tick==11 && name=="missing"));
                bool swap=i==0 && tick==11 && name=="reuse";
                l.CheckIdentity(i,tick,actors[i],gone?null:swap?new object():actors[i],!gone,gone,dead.Contains(i),
                    !(i==0 && tick==11 && name=="respawn"));
            }
            l.Track(tick,Pos);
            if(tick%30==0 && l.Poll(tick,l.Active.Select(Raw).ToArray(),Sample,State,tick/60d,tick/60d,tick/60d,
                                      1,decisions,1,1)) break;
        }
    }
    static void Main() {
        foreach(var k in "long reset both entrant down clock fallback missing wrong revive reuse respawn duplicate late".Split(' ')) {
            try { Run(k); }
            catch(InvalidOperationException e) {
                Console.WriteLine(JsonSerializer.Serialize(new {game="test-"+k,kind="rejected",reason=e.Message}));
            }
        }
    }
}
