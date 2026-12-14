using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.Loader;
using System.Text.Json;

static class Store {
    public static object Anchor;
    public static object Sleeping;
    static Store() { Sleeping=null; }
}
static class Plain { public static object Slot; }
sealed class Branch { public object link; }
sealed class World {}
static class Catalog {
    internal static readonly Paths.Root[] Roots={
        new("test","Fixture","Store","Anchor","observed"),
        new("test","Fixture","Store","Sleeping","observed"),
        new("test","Fixture","Plain","Slot","no-cctor")
    };
}
static partial class Resident {
    internal static void Check(bool ok,string msg) { if(!ok)throw new InvalidOperationException(msg); }
    internal static void Tables(Type bridge,bool empty) { Check(bridge==typeof(Store)&&empty,"entry"); }
    // Synthetic counters only. Do not sample any process.
    internal static object Memory()=>new {heap=GC.GetTotalMemory(false),rss=1,gen2=GC.CollectionCount(2)};
    internal static void Pause(int index,string episode,int requests,Action<string,object> emit) =>
        emit("round_end",new {index,episode,requests,cursor=0,updates=0,authorized=false});
}
static class Fixture {
    static string mode;
    static void Emit(string kind,object data) => Console.WriteLine(JsonSerializer.Serialize(
        new {kind,game="fixture-"+mode,pid=134,worlds=1,tick=1,wall=1,data}));
    internal static void BeforeReplay() { if(mode=="cut")Store.Anchor=null; }
    [MethodImpl(MethodImplOptions.NoInlining)]
    static List<WeakReference> Set() {
        var target=new World();
        Store.Anchor=new Branch{link=new object[]{target}};
        Plain.Slot=null;
        var f=typeof(Store).GetField("Anchor");
        if(mode!="shadow") Reads.Read(f,null,"fixture.read");
        if(mode=="stale")Reads.Begin(0); // Explicitly invalidate epoch 1 before the epoch 0 boundary.
        if(mode=="empty")Store.Anchor=null;
        return new(){new(null),new(target),new(null),new(null),new(null),new(null)};
    }
    static void Main(string[] args) {
        mode=args[0];
        Reads.Begin(mode=="stale"?1:0);
        var alc=new AssemblyLoadContext("copy",true);
        using var stream=File.OpenRead(typeof(Store).Assembly.Location);
        var twin=alc.LoadFromStream(stream).GetType("Store",true);
        Identity.Bind(twin,"other instance",false);
        Reads.Read(twin.GetField("Anchor"),null,"twin.read");
        Identity.Bind(typeof(Store),"actual fixture");
        var game="fixture-"+mode;
        using var jobs=JsonDocument.Parse(JsonSerializer.Serialize(new[]{new {episode=game}}));
        var cycle=new Cycle(jobs.RootElement);
        cycle.Enter(0,game,0,typeof(Store),new(),0);
        var old=Set();
        Reads.Attach(typeof(Store));
        Resident.Collect();
        Emit("clear",new {old=old.ConvertAll(x=>x.IsAlive),mem=Resident.Memory()});
        try {
            cycle.Finish(0,game,0,old,0,Emit);
            cycle.Complete();
            Emit("result",new {released=true});
        } catch(InvalidOperationException e) when(e.Message=="release on dirty boundary") {
            Emit("result",new {released=false});
        }
        GC.KeepAlive(twin);
        GC.KeepAlive(alc);
    }
}
