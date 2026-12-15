using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Text.Json;
using Barotrauma;

namespace Barotrauma
{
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
    static int calls;
    sealed class Owner {
        public readonly object item=new();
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
        var tickets=subjects.Select((x,i)=>CoroutineManager.Invoke(x.Callback(i+1),1f)).ToArray();
        // Schedule a delay, but never run the delayed action.
        CoroutineManager.Update(false,1f/60f);
        Require(queue.Count==6 && calls==0 && tickets.All(CoroutineManager.IsCoroutineRunning));
        var h=Weak(tickets);
        var who=Weak(subjects);
        var items=Weak(subjects.Select(x=>x.item));
        RoutineLease.Report Drain(WeakReference[] owners)=>RoutineLease.Drain(round,queue,
            List("coroutinePass").Count,typeof(CoroutineManager),h,owners,items,
            x=>x.Coroutine,x=>((Owner)x).item,CoroutineManager.StopCoroutines,x=>x.AbortRequested);
        var incomplete=Drain(who.Take(5).ToArray());
        Require(incomplete.refusal=="unknown component" && incomplete.stopped==0 &&
                tickets.All(x=>!x.AbortRequested && CoroutineManager.IsCoroutineRunning(x)));
        var complete=Drain(who);
        Require(complete.stopped==6 && complete.refusal=="" && complete.after==0 &&
                tickets.All(x=>x.AbortRequested && !CoroutineManager.IsCoroutineRunning(x)));
        CoroutineManager.Update(false,2f);
        Require(calls==0 && queue.Count==0);
        Console.WriteLine(JsonSerializer.Serialize(new{round,incomplete,complete,calls}));
        GC.KeepAlive(subjects);
        return h.Concat(who).Concat(items).ToArray();
    }
    static void Main() {
        var witnesses=new List<WeakReference>();
        for(int i=0;i<2;i++) {
            witnesses.AddRange(Close(i));
            GC.Collect();GC.WaitForPendingFinalizers();GC.Collect();
            Require(!witnesses.Any(w=>w.IsAlive));
        }
        Console.WriteLine(JsonSerializer.Serialize(new{status="PASS",calls,count=witnesses.Count,
                                                       alive=witnesses.Count(w=>w.IsAlive)}));
    }
}
