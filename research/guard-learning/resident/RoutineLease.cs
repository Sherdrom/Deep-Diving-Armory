using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Text.Json.Serialization;

// Each index is allocated once in this round. Neither the index nor the hot-path
// component cache keeps a game object alive. Entity IDs can be reused mid-round.
sealed class RoundItems
{
    sealed class Row
    {
        internal readonly int Index;
        internal WeakReference[] Last=Array.Empty<WeakReference>();
        internal Row(int index)=>Index=index;
    }
    readonly ConditionalWeakTable<object,Row> items=new(), parts=new();
    readonly List<WeakReference> map=new(), components=new();
    readonly List<int> owners=new();
    readonly WeakReference session, spawner;
    readonly int round, start;
    int next, births;
    bool closed;
    internal sealed record Snapshot(int Round,int Start,int Pumps,int Births,int Items,
        WeakReference[] Map,WeakReference[] Components,int[] Owners);

    internal RoundItems(int round,int start,object session,object spawner) {
        if(round<0 || start<0 || session==null || spawner==null)throw new InvalidOperationException("item scope");
        this.round=round;
        this.start=next=start;
        this.session=new(session);
        this.spawner=new(spawner);
    }

    void Check(object current,object source) {
        if(closed || current==null || source==null || !ReferenceEquals(current,session.Target) ||
           !ReferenceEquals(source,spawner.Target))throw new InvalidOperationException("item scope changed");
    }

    internal void Frame(int world,object current,object source) {
        Check(current,source);
        if(world!=next)throw new InvalidOperationException("item watch clock");
        next++;
    }

    internal void Observe<T>(object item,List<T> list,Func<T,object> parent) where T:class {
        if(closed || next==start)throw new InvalidOperationException("inactive item watch");
        if(!items.TryGetValue(item,out var row)) {
            items.Add(item,row=new Row(map.Count));
            map.Add(new(item));
        }
        // Most lists stay unchanged. Compare actual instances even at unchanged length.
        if(row.Last.Length!=list.Count)row.Last=new WeakReference[list.Count];
        for(int i=0;i<list.Count;i++) {
            var c=list[i];
            if(c==null || !ReferenceEquals(parent(c),item))throw new InvalidOperationException("component parent");
            if(ReferenceEquals(row.Last[i]?.Target,c))continue;
            if(!parts.TryGetValue(c,out var p)) {
                parts.Add(c,p=new Row(components.Count));
                components.Add(new(c));
                owners.Add(row.Index);
            }
            if(owners[p.Index]!=row.Index)throw new InvalidOperationException("component migrated");
            row.Last[i]=components[p.Index];
        }
    }

    // Only a native spawn event from this round's exact spawner can close a
    // between-frame gap. A removal record or a queued action is never a birth.
    internal void Birth<T>(object source,object item,List<T> list,Func<T,object> parent) where T:class {
        if(source==null || !ReferenceEquals(source,spawner.Target))throw new InvalidOperationException("foreign birth");
        int before=map.Count;
        Observe(item,list,parent);
        births+=map.Count-before;
    }

    internal Snapshot Seal(int index,int world,object current,object source,IEnumerable<object> entities) {
        Check(current,source);
        if(round!=index || next==start || next-1!=world)throw new InvalidOperationException("item watch boundary");
        closed=true;
        int count=map.Count;
        // Append the non-item map witnesses, preserving existing item slots.
        foreach(var e in entities) {
            if(e==null || items.TryGetValue(e,out _))continue;
            items.Add(e,new Row(map.Count));
            map.Add(new(e));
        }
        return new(round,start,world-start,births,count,map.ToArray(),components.ToArray(),owners.ToArray());
    }
}

// No scheduler tick, invocation, global clear, field writes or string-based cancellation.
// Resolve the actual IEnumerator -> Action -> captured owner, validate the whole batch,
// then stop by handle while the scheduler's own lock is held.
static class RoutineLease
{
    const BindingFlags Field = BindingFlags.Public|BindingFlags.NonPublic|BindingFlags.Instance;
    internal sealed record Binding(int handle,string kind,int character,int controller,int manager,
                                   int item,Guid module,int method) {
        [JsonIgnore(Condition=JsonIgnoreCondition.WhenWritingNull)]
        public int? component {get;init;}
        [JsonIgnore(Condition=JsonIgnoreCondition.WhenWritingNull)]
        public int? phase {get;init;}
        [JsonIgnore(Condition=JsonIgnoreCondition.WhenWritingNull)]
        public int? transformed {get;init;}
    }
    internal sealed record Ticket(int handle,int component,int item,Guid module,int method) {
        [JsonIgnore(Condition=JsonIgnoreCondition.WhenWritingNull)]
        public Binding binding {get;init;}
    }
    internal sealed record Report(int round,int before,int pending,int pass,Ticket[] owners,
                                  int stopped,int after,string refusal) {
        [JsonIgnore(Condition=JsonIgnoreCondition.WhenWritingNull)]
        public object detail {get;init;}
    }

    internal static string Resolve(object state,Type scheduler,out Action call,out object owner) {
        call=null;
        owner=null;
        Type type=state?.GetType();
        if(type==null || type.DeclaringType!=scheduler ||
           !type.Name.StartsWith("<DoInvokeAfter>",StringComparison.Ordinal) ||
           !type.IsDefined(typeof(CompilerGeneratedAttribute),false))
            return "unknown iterator";
        if(type.GetField("action",Field)?.GetValue(state) is not Action action ||
           action.GetInvocationList().Length!=1 || action.Target==null ||
           action.Method.Module!=scheduler.Module || action.Target.GetType().Module!=scheduler.Module)
            return "unknown callback";
        call=action;
        var target=call.Target;
        owner=target.GetType().IsDefined(typeof(CompilerGeneratedAttribute),false)
            ? target.GetType().GetField("<>4__this",Field)?.GetValue(target)
            : target;
        return "";
    }

    internal static Report Drain<T>(int round,List<T> queue,int pass,Type scheduler,
        WeakReference[] handles,RoundItems.Snapshot scope,
        Func<T,object> iterator,Func<object,object> removedItem,Action<T> stop,Func<T,bool> stopped,
        Func<int,T,Action,object,Binding> bound=null,Func<int,T,Binding> direct=null,
        Func<int,string> rejection=null)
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
            if(scope.Round!=round)return Result("foreign round");
            foreach(var h in list) {
                int slot=Locate(handles,h);
                if(slot<0 || owners.Any(o=>o.handle==slot))return Result("unknown handle");
                var state=iterator(h);
                var reason=Resolve(state,scheduler,out var call,out var owner);
                if(reason!="") {
                    var link=reason=="unknown iterator"?direct?.Invoke(slot,h):null;
                    bool husk=link?.kind=="husk";
                    if(link==null || link.handle!=slot || link.module!=scheduler.Module.ModuleVersionId ||
                       (husk ? link.character<0 || link.item!=-1 || link.component!=null ||
                               link.controller!=-1 || link.manager!=-1 || link.phase is not (>=0 and <=5) ||
                               link.transformed is not int other ||
                               (link.phase>=4 ? other<0 || other==link.character : other!=-1)
                             : link.item<0 || link.item>=scope.Items ||
                               (link.component is int part && (part<0 || part>=scope.Components.Length ||
                                scope.Owners[part]!=link.item))))
                        return Result(reason) with {detail=new {handle=slot,iterator=state?.GetType().FullName,
                            module=state?.GetType().Module.ModuleVersionId,stage=rejection?.Invoke(slot)}};
                    owners.Add(new(slot,link.component??-1,link.item,link.module,link.method){binding=link});
                    continue;
                }
                var target=call.Target;
                int component=Locate(scope.Components,owner);
                Report Refuse(string why)=>Result(why) with {detail=new {handle=slot,component,
                    module=call.Method.Module.ModuleVersionId,method=call.Method.MetadataToken,
                    captured=!ReferenceEquals(target,owner),resolved=owner!=null,
                    ownerType=owner?.GetType().MetadataToken,stage=rejection?.Invoke(slot)}};
                if(component<0) {
                    var b=bound?.Invoke(slot,h,call,owner);
                    if(b==null || b.handle!=slot || b.module!=call.Method.Module.ModuleVersionId ||
                       b.method!=call.Method.MetadataToken)return Refuse("unknown component");
                    owners.Add(new(slot,-1,b.item,b.module,b.method){binding=b});
                    continue;
                }
                int item=Locate(scope.Map,removedItem(owner));
                if(item<0 || item>=scope.Items)return Refuse("live or foreign item");
                if(scope.Owners[component]!=item)return Refuse("changed component owner");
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
