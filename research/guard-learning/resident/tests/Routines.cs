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
        var items=Weak(new[]{component.item});
        var components=Weak(new[]{component});
        var queue=new List<Handle>();
        Handle Make(Action call)=>new Handle{iterator=Scheduler.DoInvokeAfter(call).GetEnumerator()};
        for(int i=0;i<n;i++)queue.Add(Make(direct?component.Direct:component.Callback(i)));
        var handles=Weak(queue);
        switch(name) {
            case "foreign-last":queue[^1].iterator=Make(foreign.Callback(1)).iterator;break;
            case "foreign-item":component.item=foreign.item;break;
            case "active":component.removed=false;break;
            case "late":queue[^1]=Make(component.Direct);break;
            case "duplicate":queue[^1]=queue[0];break;
            case "iterator":queue[0].iterator=new object();break;
            case "multicast":queue[0].iterator=Make(component.Callback(1)+component.Callback(2)).iterator;break;
            case "lost":handles[^1].Target=null;break;
        }
        var r=RoutineLease.Drain(1,queue,name=="busy"?1:0,typeof(Scheduler),handles,components,items,h=>h.iterator,
            o=>((TestOwner)o).removed?((TestOwner)o).item:null,
            h=>{if(name!="stop-failure"){h.aborted=true;queue.Remove(h);}},h=>h.aborted);
        if(calls!=0 || r.refusal!=error || (error==""?(queue.Count!=0||r.stopped!=n):(queue.Count!=n||r.stopped!=0)))
            throw new Exception(name+" got "+r.refusal);
        Console.WriteLine(JsonSerializer.Serialize(new {name,result=r,executions=calls}));
        GC.KeepAlive(component);
        GC.KeepAlive(foreign);
        return new WeakReference(component);
    }

    static void Main() {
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
        Console.WriteLine(JsonSerializer.Serialize(new {status="PASS",cases=13,released=!watch.IsAlive,calls}));
    }
}
