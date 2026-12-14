using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Runtime.Loader;
using System.Runtime.CompilerServices;
using System.Linq;

static class Catalog {
    internal static bool Witnessed(string name,string type)=>false;
    internal static readonly Paths.Root[] Roots={
        new("owned","Twin","Twin.Cache","Root","no-cctor"),
        new("owned","Twin","Twin.Cache","Weak","no-cctor"),
        new("owned","Twin","Twin.Cache","Other","no-cctor"),
        new("owned","Twin","Twin.Dormant","Value","no-cctor"),
        new("missing","Absent","Missing.Type","Value","no-cctor")
    };
}

static class Exercise {
    sealed record Holder(object[] Slots);
    sealed class Listener {
        readonly object target;
        internal Listener(object value) {target=value;}
        internal void Notify()=>GC.KeepAlive(target);
    }
    internal static string Case=>Environment.GetEnvironmentVariable("CASE");
    // The application under test owns its two active plugin domains, not the scanner.
    static readonly List<(AssemblyLoadContext,Assembly)> owners=new();
    static Type active,other;
    static object hidden;
    static event Action Subscribed;
    internal static int Subscribers=>Subscribed?.GetInvocationList().Length??0;
    internal static void Subscribe()=>Subscribed+=Ping;
    static void Ping(){}
    internal static void Detach(int index) {
        if(Case!="subscription" || index!=0)Subscribed-=Ping;
    }
    static Type Twin(string file) {
        var context=new AssemblyLoadContext("duplicate-name",true);
        var image=context.LoadFromAssemblyPath(Path.GetFullPath(file));
        if(file=="a/Twin.dll")owners.Add((context,image));
        return image.GetType("Twin.Cache",true);
    }
    internal static void Setup(Action<string,object> emit) {
        active=Twin("a/Twin.dll");
        other=Twin("a/Twin.dll");
        var different=Twin("b/Twin.dll");
        var x=Identity.Bind(other,"inactive-peer",false);
        var y=Identity.Bind(different,"other-image",false);
        var n=Identity.Bind(active,"actual-cache",true);
        Resident.Check(x!=y && y!=n && x!=n && active!=other &&
            active.Module.ModuleVersionId==other.Module.ModuleVersionId &&
            active.Module.ModuleVersionId!=different.Module.ModuleVersionId &&
            ReferenceEquals(Identity.Resolve(n,"Twin"),active.Assembly) &&
            !ReferenceEquals(Identity.Resolve(x,"Twin"),active.Assembly) &&
            Identity.Resolve(-1,"Twin")==null && Identity.Resolve(n,"Renamed")==null,"identity");
        emit("twins",new {x,y,n,proof=Identity.Report(Catalog.Roots)});
        GC.KeepAlive(different);
    }
    [MethodImpl(MethodImplOptions.NoInlining)]
    internal static void Witness(int index,List<WeakReference> old,object session,object world,object sub,object[] actors) {
        object[] objects={session,world,sub,actors[0],actors[1],actors[2]};
        old.AddRange(objects.Select(t=>new WeakReference(t)));
        var weak=new ConditionalWeakTable<object,object>();
        weak.Add(new object(),world);
        active.GetField("Weak").SetValue(null,new object[]{new WeakReference(world),weak});
        other.GetField("Other").SetValue(null,new Holder(new object[]{new object(),new object()}));
        if(Case=="leak-first" && index==0 || Case=="leak-last" && index==1) {
            active.GetField("Root").SetValue(null,new Holder(new object[]{world,sub,actors[0],actors[1],actors[2]}));
        }
        if(Case=="delegate" && index==0)
            active.GetField("Root").SetValue(null,(Action)new Listener(actors[0]).Notify);
        if(Case=="unknown" && index==0)hidden=world;
    }
    internal static void Final(Action<string,object> emit) {
        Resident.Check((int)active.GetField("Starts").GetValue(null)==0,"initializer");
        emit("fixture_tail",new {subscribers=Subscribers});
    }
}
