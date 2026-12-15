using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;

// No scheduler tick, invocation, global clear, field writes or string-based cancellation.
// Resolve the actual IEnumerator -> Action -> captured owner, validate the whole batch,
// then stop by handle while the scheduler's own lock is held.
static class RoutineLease
{
    const BindingFlags Field = BindingFlags.Public|BindingFlags.NonPublic|BindingFlags.Instance;
    internal sealed record Ticket(int handle,int component,int item,Guid module,int method);
    internal sealed record Report(int round,int before,int pending,int pass,Ticket[] owners,
                                  int stopped,int after,string refusal);

    internal static Report Drain<T>(int round,List<T> queue,int pass,Type scheduler,
        WeakReference[] handles,WeakReference[] components,WeakReference[] items,
        Func<T,object> iterator,Func<object,object> removedItem,Action<T> stop,Func<T,bool> stopped)
        where T:class
    {
        lock(queue) {
            var list=queue.ToArray();
            var owners=new List<Ticket>();
            int done=0;
            int Locate(WeakReference[] all,object obj) =>
                obj==null ? -1 : Array.FindIndex(all,w=>ReferenceEquals(w.Target,obj));
            Report Result(string refusal)=>new(round,handles.Length,list.Length,pass,owners.ToArray(),
                                               done,queue.Count,refusal);
            if(pass!=0)return Result("scheduler active");
            foreach(var h in list) {
                int slot=Locate(handles,h);
                if(slot<0 || owners.Any(o=>o.handle==slot))return Result("unknown handle");
                var state=iterator(h);
                Type type=state?.GetType();
                if(type==null || type.DeclaringType!=scheduler ||
                   !type.Name.StartsWith("<DoInvokeAfter>",StringComparison.Ordinal) ||
                   !type.IsDefined(typeof(CompilerGeneratedAttribute),false))
                    return Result("unknown iterator");
                if(type.GetField("action",Field)?.GetValue(state) is not Action call ||
                   call.GetInvocationList().Length!=1 || call.Target==null ||
                   call.Method.Module!=scheduler.Module || call.Target.GetType().Module!=scheduler.Module)
                    return Result("unknown callback");
                var target=call.Target;
                // Compiler captures this directly, or in the display class alongside locals.
                var owner=target.GetType().IsDefined(typeof(CompilerGeneratedAttribute),false)
                    ? target.GetType().GetField("<>4__this",Field)?.GetValue(target)
                    : target;
                int component=Locate(components,owner);
                if(component<0)return Result("unknown component");
                int item=Locate(items,removedItem(owner));
                if(item<0)return Result("live or foreign item");
                owners.Add(new(slot,component,item,call.Method.Module.ModuleVersionId,call.Method.MetadataToken));
            }
            foreach(var h in list) {
                stop(h);
                if(!stopped(h) || queue.Any(q=>ReferenceEquals(q,h)))return Result("stop failed");
                done++;
            }
            return Result(queue.Count==0?"":"queue changed");
        }
    }
}
