using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Text.Json;
using Barotrauma;

namespace Barotrauma
{
    // Small object graph only. The scheduler and both production lease checkers
    // are compiled verbatim. No game assembly is loaded.
    class Character {
        public bool Removed;
        public AIController AIController;
        public CoroutineHandle ForceSay(int n)=>CoroutineManager.Invoke(()=>{NativeQueue.calls+=n;GC.KeepAlive(this);},1);
    }
    class Item {
        public bool Removed;
        public CoroutineHandle ForceSay(int n)=>CoroutineManager.Invoke(()=>{NativeQueue.calls+=n;GC.KeepAlive(this);},1);
    }
    class AIController { public Character Character; }
    class EnemyAIController:AIController {}
    class HumanAIController:AIController { public AIObjectiveManager ObjectiveManager; }
    class AIObjective {
        public Character character;
        public AIObjectiveManager objectiveManager;
    }
    class AIObjectiveManager {
        readonly Character character;
        public HumanAIController HumanAIController=>character.AIController as HumanAIController;
        public readonly Dictionary<AIObjective,CoroutineHandle> DelayedObjectives=new();
        public AIObjectiveManager(Character c) {
            character=c;
            c.AIController=new HumanAIController{Character=c,ObjectiveManager=this};
        }
        public CoroutineHandle AddObjective<T>(T objective,Action callback=null) where T:AIObjective {
            var handle=CoroutineManager.Invoke(()=>{
                DelayedObjectives.Remove(objective);
                NativeQueue.calls++;
                callback?.Invoke();
            },1);
            DelayedObjectives.Add(objective,handle);
            return handle;
        }
    }
    // Only the scheduler source is compiled. Fail if a diagnostic/UI branch is touched.
    static class DebugConsole
    {
        public static void NewMessage(string message)=>throw new InvalidOperationException("unexpected console");
        public static void ThrowError(string message)=>throw new InvalidOperationException("unexpected error");
        public static string CleanupStackTrace(this string value)=>throw new InvalidOperationException("unexpected exception");
    }
}
static class NativeQueue
{
    const BindingFlags Flags=BindingFlags.NonPublic|BindingFlags.Static;
    internal static int calls;
    sealed class Owner {
        public readonly object item=new();
        public bool removed;
        public Action Callback(int n)=>()=>{calls+=n;GC.KeepAlive(this);};
    }
    static List<CoroutineHandle> List(string name)=>
        (List<CoroutineHandle>)typeof(CoroutineManager).GetField(name,Flags).GetValue(null);
    static WeakReference[] Weak(IEnumerable<object> xs)=>xs.Select(x=>new WeakReference(x)).ToArray();
    static void Require(bool ok) { if(!ok)throw new InvalidOperationException("scheduler regression"); }

    [MethodImpl(MethodImplOptions.NoInlining)]
    static WeakReference[] Close(int round) {
        var queue=List("Coroutines");
        Require(queue.Count==0);
        var subjects=Enumerable.Range(1,6).Select(_=>new Owner()).ToArray();
        object session=new(),spawner=new();
        int start=round*500;
        var partial=new RoundItems(round,start,session,spawner);
        var full=new RoundItems(round,start,session,spawner);
        foreach(var w in new[]{partial,full}) {
            w.Frame(start,session,spawner);
            w.Frame(start+1,session,spawner);
            foreach(var c in subjects.Take(5))w.Observe(c.item,new List<Owner>{c},o=>o.item);
        }
        var tickets=subjects.Select((x,i)=>CoroutineManager.Invoke(x.Callback(i+1),1f)).ToArray();
        // Schedule a delay, but never run the delayed action.
        CoroutineManager.Update(false,1f/60f);
        Require(queue.Count==6 && calls==0 && tickets.All(CoroutineManager.IsCoroutineRunning));
        var h=Weak(tickets);
        var who=Weak(subjects);
        var items=Weak(subjects.Select(x=>x.item));
        foreach(var c in subjects)c.removed=true;
        foreach(var w in new[]{partial,full})w.Frame(start+2,session,spawner);
        // Final lists contain none of the six owners. One native birth is the
        // only additional proof for the last component.
        full.Birth(spawner,subjects[^1].item,new List<Owner>{subjects[^1]},o=>o.item);
        RoutineLease.Report Drain(RoundItems watch)=>RoutineLease.Drain(round,queue,
            List("coroutinePass").Count,typeof(CoroutineManager),h,
            watch.Seal(round,start+2,session,spawner,Array.Empty<object>()),
            x=>x.Coroutine,x=>x is Owner o && o.removed?o.item:null,CoroutineManager.StopCoroutines,x=>x.AbortRequested);
        var incomplete=Drain(partial);
        Require(incomplete.refusal=="unknown component" && incomplete.stopped==0 &&
                incomplete.owners.Length==5 && incomplete.detail!=null &&
                tickets.All(x=>!x.AbortRequested && CoroutineManager.IsCoroutineRunning(x)));
        var complete=Drain(full);
        Require(complete.stopped==6 && complete.refusal=="" && complete.after==0 &&
                complete.owners.Select((o,i)=>o.component==i && o.item==i && o.handle==i).All(ok=>ok) &&
                tickets.All(x=>x.AbortRequested && !CoroutineManager.IsCoroutineRunning(x)));
        CoroutineManager.Update(false,2f);
        Require(calls==0 && queue.Count==0);
        Console.WriteLine(JsonSerializer.Serialize(new{round,incomplete,complete,calls}));
        GC.KeepAlive(subjects);
        return h.Concat(who).Concat(items).ToArray();
    }
    [MethodImpl(MethodImplOptions.NoInlining)]
    static WeakReference[] Mixed(int round) {
        var queue=List("Coroutines");
        Require(queue.Count==0);
        var c=new Character();
        var m=new AIObjectiveManager(c);
        var ai=c.AIController;
        var item=new Item();
        var part=new Owner();
        var objectives=Enumerable.Range(0,3).Select(i=>new AIObjective{character=c,objectiveManager=m}).ToArray();
        object session=new(),spawner=new();
        var watch=new RoundItems(round,20,session,spawner);
        var leases=new ActorLeases(round);
        leases.Observe(c);
        watch.Frame(20,session,spawner);
        watch.Observe(part.item,new List<Owner>{part},o=>o.item);
        watch.Observe(item,new List<Owner>(),o=>o.item);
        var tickets=new[]{CoroutineManager.Invoke(part.Callback(1),1),m.AddObjective(objectives[0]),
            c.ForceSay(1),item.ForceSay(1),m.AddObjective(objectives[1]),m.AddObjective(objectives[2],()=>calls++)};
        CoroutineManager.Update(false,1f/60f);
        watch.Frame(21,session,spawner);
        var scope=watch.Seal(round,21,session,spawner,Array.Empty<object>());
        var h=Weak(tickets);
        var foreign=new ActorLeases(round);
        foreign.Observe(new Character());
        foreign.Capture(scope,h);
        var unbound=new ActorLeases(round);
        unbound.Observe(c);
        m.DelayedObjectives.Remove(objectives[0]);
        unbound.Capture(scope,h);
        m.DelayedObjectives.Add(objectives[0],tickets[1]);
        leases.Capture(scope,h);
        Require(leases.Links.Count==5 && leases.Links[0].kind=="objective");
        part.removed=item.Removed=true;
        RoutineLease.Report Drain(ActorLeases a)=>RoutineLease.Drain(round,queue,
            List("coroutinePass").Count,typeof(CoroutineManager),h,scope,
            x=>x.Coroutine,x=>x is Owner o && o.removed?o.item:null,
            CoroutineManager.StopCoroutines,x=>x.AbortRequested,a.Released);
        void Deny(ActorLeases a,int before) {
            var no=Drain(a);
            Require(no.refusal!="" && no.stopped==0 && no.after==6 && no.owners.Length==before &&
                    tickets.All(x=>!x.AbortRequested && CoroutineManager.IsCoroutineRunning(x)));
        }
        Deny(leases,1); // live character
        c.Removed=true;
        Deny(foreign,1);
        Deny(unbound,1); // a late registration cannot backfill the pre-EndGame proof
        c.AIController=new HumanAIController{Character=c,ObjectiveManager=m};
        Deny(leases,1);
        c.AIController=ai;
        m.DelayedObjectives[objectives[2]]=tickets[4];
        Deny(leases,4); // duplicate registration, entire prefix untouched
        m.DelayedObjectives[objectives[2]]=tickets[5];
        objectives[2].character=new Character{Removed=true};
        Deny(leases,5);
        objectives[2].character=c;
        m.DelayedObjectives.Remove(objectives[2]);
        Deny(leases,5);
        m.DelayedObjectives.Add(objectives[2],tickets[5]);
        item.Removed=false;
        Deny(leases,3);
        item.Removed=true;
        var complete=Drain(leases);
        Require(complete.stopped==6 && complete.refusal=="" && complete.after==0 &&
                tickets.All(x=>x.AbortRequested && !CoroutineManager.IsCoroutineRunning(x)) &&
                m.DelayedObjectives.Count==3 && calls==0);
        CoroutineManager.Update(false,2);
        Require(calls==0 && queue.Count==0);
        Console.WriteLine(JsonSerializer.Serialize(new {round,mixed=complete,bindings=leases.Links,calls}));
        return h.Concat(leases.Characters).Concat(leases.Controllers).Concat(leases.Managers)
            .Concat(scope.Map).Concat(scope.Components).Concat(Weak(objectives)).ToArray();
    }

    static void Main() {
        var witnesses=new List<WeakReference>();
        for(int i=0;i<2;i++) {
            witnesses.AddRange(Close(i));
            witnesses.AddRange(Mixed(i));
            GC.Collect();GC.WaitForPendingFinalizers();GC.Collect();
            Require(!witnesses.Any(w=>w.IsAlive));
        }
        Console.WriteLine(JsonSerializer.Serialize(new{status="PASS",calls,count=witnesses.Count,
                                                       alive=witnesses.Count(w=>w.IsAlive)}));
    }
}
