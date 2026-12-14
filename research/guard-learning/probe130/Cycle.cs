using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using System.Diagnostics;

// Shared by the BCL flow and the next private native adapter. A failed transition is terminal.
sealed class Cycle {
    readonly string[] jobs;
    int admitted;
    bool waiting,closed;
    public Cycle(JsonElement list) {
        jobs=list.EnumerateArray().Select(j=>j.GetProperty("episode").GetString()).ToArray();
        Resident.Check(jobs.Length is 1 or 2 && jobs.All(x=>!string.IsNullOrWhiteSpace(x)) &&
                       jobs.Distinct().Count()==jobs.Length,"finite job set");
    }
    internal int Count=>jobs.Length;
    internal void Enter(int index,string game,int tick,Type bridge,List<WeakReference> old,int subscribers) {
        Resident.Check(!closed && !waiting && index==admitted && index<jobs.Length && jobs[index]==game &&
            tick==0 && subscribers==0 && old.Count==6*index && !old.Any(x=>x.IsAlive),"dirty entry");
        Resident.Tables(bridge,true);
        waiting=true;
    }
    internal void Finish(int index,string game,int decisions,List<WeakReference> old,int subscribers,
                         Action<string,object> emit) {
        Resident.Check(waiting && !closed && index==admitted && jobs[index]==game &&
                       old.Count==6*(index+1),"witness count");
        closed=true;
        var alive=old.Select(x=>x.IsAlive).ToArray();
        var proof=Identity.Report(Catalog.Roots);
        var watch=Stopwatch.StartNew();
        object trace=alive.Any(x=>x)?Paths.Trace(old.ToArray(),Identity.Roots(Catalog.Roots)):null;
        bool[] after=old.Select(x=>x.IsAlive).ToArray();
        var mem=Resident.Memory();
        emit("retention",new {index,alive,after,subscribers,proof,trace,mem,seconds=watch.Elapsed.TotalSeconds});
        // Publish the complete prefix even on a leak. A parent can inspect it but must not acknowledge it.
        Resident.Pause(index,game,decisions,emit);
        Resident.Check(subscribers==0 && !alive.Any(x=>x) && !after.Any(x=>x),"release on dirty boundary");
        admitted++;
        waiting=false;
        closed=admitted==jobs.Length;
    }
    internal void Complete() => Resident.Check(closed && !waiting && admitted==jobs.Length,"incomplete cycle");
}
