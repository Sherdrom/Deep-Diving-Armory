using System;
using System.Collections.Generic;
using System.Linq;

// Engine-independent part of the actual recorder. Object references are never serialized.
sealed class Life
{
    internal record State(int id,bool dead,bool down,bool captured,int lastattacker,int hull);
    internal record End(int slot,int id,int tick);
    readonly object[] actors;
    readonly int[] ids;
    readonly Action<string,object> emit;
    readonly Dictionary<int,(End key,State state)> deaths=new();
    readonly HashSet<int> removed=new();
    int frame=-1;
    bool ended;
    public static bool Allowed(bool sealedRule,bool sandbox,int clients,bool manager,bool normalBots,bool eligible)
        => sealedRule && sandbox && clients==0 && (!manager || normalBots && !eligible);
    static void Check(bool value,string reason) { if(!value) throw new InvalidOperationException(reason); }
    public Life(string episode,object[] actors,int[] ids,string mode,Action<string,object> emit) {
        Check(actors.Length==3 && ids.Length==3 && ids.Distinct().Count()==3 && ids.All(x=>x>0)
            && actors.All(x=>x!=null) && !ReferenceEquals(actors[0],actors[1]) &&
            !ReferenceEquals(actors[0],actors[2]) && !ReferenceEquals(actors[1],actors[2]),"roster");
        this.actors=actors.ToArray(); this.ids=ids.ToArray();this.emit=emit;
        emit("life_start",new {episode,ids,rule="n8-single-life/1",mode});
    }
    public bool Live(int i)=>!deaths.ContainsKey(i);
    public int[] Active=>Enumerable.Range(0,3).Where(Live).ToArray();
    public End[] Refs=>deaths.Values.Select(x=>x.key).OrderBy(x=>x.slot).ToArray();
    public void Death(int i,int t,object actor,object registered,State state,string cause,int? killer) {
        Check(!ended && i>=0 && i<3 && t==frame+1 && t>0 && Live(i) &&
            ReferenceEquals(actor,actors[i]) && ReferenceEquals(actor,registered) &&
            ids[i]==state.id && state.dead,"unconfirmed death");
        var key=new End(i,ids[i],t);
        deaths.Add(i,(key,state));
        emit("life_end",new {key,state,cause,killer,same=true});
    }
    public void CheckIdentity(int i,int t,object actor,object current,bool listed,bool gone,bool dead,bool unchanged) {
        Check(!ended && t==frame+1 && unchanged && ReferenceEquals(actor,actors[i]) && dead==!Live(i),"revival or unobserved death");
        if(gone) {
            Check(!Live(i) && current==null && !listed,"unproved disappearance");
            if(removed.Add(i)) emit("life_removed",new {key=deaths[i].key});
        } else Check(listed && !removed.Contains(i) && ReferenceEquals(actor,current),"identity reuse");
    }
    public void Request(int i,int tick,int seq) {
        Check(!ended && i>=0 && i<2 && Live(i) && tick==frame+1,"posthumous request");
        emit("life_request",new {slot=i,id=ids[i],seq});
    }
    public void Track(int t,Func<int,object> position) {
        Check(!ended && t==frame+1,"frame");
        frame=t;
        emit("life_motion",new {positions=Active.Select(position).ToArray(),refs=Refs});
    }
    public bool Poll(int t,string[] raw,Func<int,object> position,Func<int,State> read,
                     double round,double global,double physics,int bodies,int decisions,double load,double sim) {
        Check(!ended && t==frame && t%30==0 && t<=5400 && raw.Length==Active.Length,"clock");
        var live=Active.Select(read).ToArray();
        Check(live.All(x=>!x.dead) && live.Select(x=>x.id).SequenceEqual(Active.Select(i=>ids[i])),"live states");
        emit("life_sample",new {raw,positions=Active.Select(position).ToArray(),refs=Refs,round,global,physics,bodies});
        // Only last-attacker attribution comes from the terminal event. Never sample a corpse.
        var e=Live(2) ? live.Last() : deaths[2].state;
        bool win=(e.dead || e.down) && ids.Take(2).Contains(e.lastattacker);
        ended=win || e.dead || (!Live(0) && !Live(1)) || t==5400;
        if(ended) emit("life_endpoint",new {terminal=true,win,decisions,load,sim,states=live,refs=Refs});
        return ended;
    }
}
