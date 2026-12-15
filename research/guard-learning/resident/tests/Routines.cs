using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using System.Runtime.CompilerServices;

static class Cases
{
    static int calls;
    sealed class Handle
    {
        internal object iterator;
        internal bool aborted;
    }
    sealed class TestOwner
    {
        internal object item=new();
        internal bool removed=true;
        internal Action Callback(int n)=>()=>{calls+=n;GC.KeepAlive(this);};
        internal void Direct()=>calls++;
    }
    static class Scheduler
    {
        internal static IEnumerable<int> DoInvokeAfter(Action action) {
            yield return 0;
            action();
        }
    }
    static WeakReference[] Weak(IEnumerable<object> xs)=>xs.Select(x=>new WeakReference(x)).ToArray();
    [MethodImpl(MethodImplOptions.NoInlining)]
    static WeakReference Trial(string name,int n,string error,bool direct=false) {
        var component=new TestOwner();
        var foreign=new TestOwner();
        object session=new(),spawner=new();
        object persistent=new(),nonItem=new();
        var watch=new RoundItems(1,700,session,spawner);
        watch.Frame(700,session,spawner);
        watch.Observe(persistent,new List<TestOwner>(),x=>x.item);
        watch.Frame(701,session,spawner);
        var active=new List<TestOwner>{component};
        if(name!="between-frames")watch.Observe(component.item,active,x=>x.item);
        if(name=="changed-owner")watch.Observe(foreign.item,new List<TestOwner>{foreign},x=>x.item);
        if(name=="replace") {
            foreign.item=component.item;
            active[0]=foreign;
            watch.Observe(component.item,active,x=>x.item);
        }
        active.Clear();
        watch.Frame(702,session,spawner);
        if(name=="between-frames")watch.Birth(spawner,component.item,new List<TestOwner>{component},x=>x.item);
        var scope=watch.Seal(1,702,session,spawner,new[]{persistent,nonItem});
        if(scope.Pumps!=2 || scope.Births!=(name=="between-frames"?1:0) ||
           scope.Map.Length!=scope.Items+1 || scope.Components.Length!=(name=="replace" || name=="changed-owner"?2:1))
            throw new Exception("wrong witnesses");
        var queue=new List<Handle>();
        Handle Make(Action call)=>new Handle{iterator=Scheduler.DoInvokeAfter(call).GetEnumerator()};
        for(int i=0;i<n;i++)queue.Add(Make(direct?component.Direct:component.Callback(i)));
        var handles=Weak(queue);
        switch(name) {
            case "foreign-last":queue[^1].iterator=Make(foreign.Callback(1)).iterator;break;
            case "foreign-item":component.item=foreign.item;break;
            case "changed-owner":component.item=foreign.item;break;
            case "map-only":component.item=nonItem;break;
            case "lost-part":scope.Components[0].Target=null;break;
            case "lost-item":scope.Map[scope.Owners[0]].Target=null;break;
            case "active":component.removed=false;break;
            case "late":queue[^1]=Make(component.Direct);break;
            case "duplicate":queue[^1]=queue[0];break;
            case "iterator":queue[0].iterator=new object();break;
            case "multicast":queue[0].iterator=Make(component.Callback(1)+component.Callback(2)).iterator;break;
            case "lost":handles[^1].Target=null;break;
        }
        var r=RoutineLease.Drain(name=="previous"?2:1,queue,name=="busy"?1:0,typeof(Scheduler),handles,scope,h=>h.iterator,
            o=>((TestOwner)o).removed?((TestOwner)o).item:null,
            h=>{if(name!="stop-failure"){h.aborted=true;queue.Remove(h);}},h=>h.aborted);
        if(calls!=0 || r.refusal!=error || (error==""?(queue.Count!=0||r.stopped!=n):(queue.Count!=n||r.stopped!=0)))
            throw new Exception(name+" got "+r.refusal);
        if(error=="unknown component" && r.detail==null)throw new Exception("missing rejection detail");
        Console.WriteLine(JsonSerializer.Serialize(new {name,result=r,executions=calls,
            tracking=new {round=scope.Round,start=scope.Start,pumps=scope.Pumps,items=scope.Items,
                          births=scope.Births,components=scope.Components.Length}}));
        GC.KeepAlive(component);
        GC.KeepAlive(foreign);
        GC.KeepAlive(persistent);
        GC.KeepAlive(nonItem);
        return new WeakReference(component);
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    static WeakReference[] Transient(RoundItems watch) {
        var transient=new TestOwner();
        watch.Observe(transient.item,new List<TestOwner>{transient},x=>x.item);
        return Weak(new[]{transient.item,transient});
    }

    static void Boundaries() {
        object session=new(),spawner=new();
        var w=new RoundItems(2,80,session,spawner);
        void Reject(Action f) {
            try {f();} catch(InvalidOperationException) {return;}
            throw new Exception("accepted invalid watch");
        }
        Reject(()=>w.Frame(80,new object(),spawner));
        Reject(()=>w.Frame(80,session,new object()));
        w.Frame(80,session,spawner);
        Reject(()=>w.Frame(82,session,spawner));
        Reject(()=>w.Frame(80,session,spawner));
        var witnesses=Transient(w);
        GC.Collect();GC.WaitForPendingFinalizers();GC.Collect();
        if(witnesses.Any(x=>x.IsAlive))throw new Exception("live tracker retained transient");
        var c=new TestOwner();
        var parts=new List<TestOwner>{c};
        Reject(()=>w.Birth(new object(),c.item,parts,x=>x.item));
        Reject(()=>w.Observe(new object(),parts,x=>x.item));
        w.Frame(81,session,spawner);
        w.Observe(c.item,parts,x=>x.item);
        w.Birth(spawner,c.item,parts,x=>x.item);
        Reject(()=>w.Seal(1,81,session,spawner,Array.Empty<object>()));
        Reject(()=>w.Seal(2,82,session,spawner,Array.Empty<object>()));
        var s=w.Seal(2,81,session,spawner,new[]{c.item,c.item});
        if(s.Births!=0 || s.Components.Length!=2 || s.Map.Length!=s.Items ||
           s.Components[0].IsAlive || !ReferenceEquals(s.Components[1].Target,c))
            throw new Exception("wrong union");
        Reject(()=>w.Frame(82,session,spawner));
        Reject(()=>w.Observe(c.item,parts,x=>x.item));
        Reject(()=>w.Seal(2,81,session,spawner,Array.Empty<object>()));
        GC.KeepAlive(w);
    }

    static void Main() {
        Boundaries();
        var watch=Trial("six",6,"");
        GC.Collect();GC.WaitForPendingFinalizers();GC.Collect();
        if(watch.IsAlive)throw new Exception("fixture retained");
        Trial("empty",0,"");
        Trial("direct",1,"",true);
        Trial("foreign-last",6,"unknown component");
        Trial("foreign-item",6,"live or foreign item");
        Trial("active",6,"live or foreign item");
        Trial("late",6,"unknown handle");
        Trial("duplicate",6,"unknown handle");
        Trial("lost",6,"unknown handle");
        Trial("iterator",1,"unknown iterator");
        Trial("multicast",1,"unknown callback");
        Trial("busy",6,"scheduler active");
        Trial("stop-failure",1,"stop failed");
        Trial("between-frames",6,"");
        Trial("replace",6,"");
        Trial("changed-owner",6,"changed component owner");
        Trial("previous",6,"foreign round");
        Trial("lost-part",6,"unknown component");
        Trial("lost-item",6,"live or foreign item");
        Trial("map-only",6,"live or foreign item");
        Console.WriteLine(JsonSerializer.Serialize(new {status="PASS",cases=20,released=!watch.IsAlive,calls}));
    }
}
