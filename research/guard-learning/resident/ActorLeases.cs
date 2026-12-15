using System;
using System.Collections.Generic;
using System.Reflection;
using System.Runtime.CompilerServices;
using Barotrauma;

// Observed during play. A callback is never used to enroll an owner. Only weak
// references and anonymous slot numbers survive the pre-EndGame capture.
sealed class ActorLeases
{
    const BindingFlags Field=BindingFlags.Instance|BindingFlags.NonPublic|BindingFlags.Public;
    readonly int round;
    readonly List<WeakReference> people=new(),controllers=new(),managers=new();
    readonly Dictionary<int,Proof> proofs=new();
    readonly Dictionary<int,string> refused=new();
    readonly ConditionalWeakTable<CoroutineHandle,Registration> registrations=new();
    sealed record Registration(WeakReference Manager,WeakReference Objective,WeakReference Controller);
    readonly ItemRoutines direct=new();
    sealed record Proof(RoutineLease.Binding Link,WeakReference Handle,WeakReference Call,
                        WeakReference Owner,WeakReference Objective);
    RoundItems.Snapshot items;
    internal WeakReference[] Characters {get;private set;}
    internal WeakReference[] Controllers {get;private set;}
    internal WeakReference[] Managers {get;private set;}
    internal readonly List<RoutineLease.Binding> Links=new();

    internal ActorLeases(int round)=>this.round=round;

    static int Slot(IReadOnlyList<WeakReference> list,object value) {
        if(value!=null)for(int i=0;i<list.Count;i++)
            if(ReferenceEquals(list[i].Target,value))return i;
        return -1;
    }
    static void Track(List<WeakReference> list,object value) {
        if(value!=null && Slot(list,value)<0)list.Add(new(value));
    }
    internal void Observe(Character c) {
        if(items!=null || c==null)throw new InvalidOperationException("actor watch boundary");
        Track(people,c);
        var ai=c.AIController;
        Track(controllers,ai);
        if(ai==null || !ReferenceEquals(ai.Character,c))return;
        if(ai is not HumanAIController human || human.ObjectiveManager is not {} manager)return;
        Track(managers,manager);
        // The action removes the registration one tick before the scheduler
        // drops the successful iterator. Keep only a weak identity witness.
        foreach(var pair in manager.DelayedObjectives) {
            if(pair.Value==null || registrations.TryGetValue(pair.Value,out _) ||
               !ReferenceEquals(pair.Key.character,c) || !ReferenceEquals(pair.Key.objectiveManager,manager))continue;
            registrations.Add(pair.Value,new(new(manager),new(pair.Key),new(human)));
        }
    }

    internal void Capture(RoundItems.Snapshot scope,WeakReference[] handles,params object[] services) {
        if(items!=null || scope.Round!=round)throw new InvalidOperationException("foreign actor watch");
        items=scope;
        foreach(var obj in services)Track(managers,obj);
        Characters=people.ToArray();
        Controllers=controllers.ToArray();
        Managers=managers.ToArray();
        for(int i=0;i<handles.Length;i++) {
            if(handles[i].Target is not CoroutineHandle h)continue;
            var reason=RoutineLease.Resolve(h.Coroutine,typeof(CoroutineManager),out var call,out var owner);
            if(reason!="") {
                if(reason=="unknown iterator" &&
                   direct.Capture(i,h,scope,Characters,out var native,out reason))Links.Add(native);
                else refused[i]=reason;
                continue;
            }
            var link=Identify(i,h,call,owner,false,out var objective);
            if(link==null)continue;
            proofs.Add(i,new(link,new(h),new(call),new(owner),objective==null?null:new(objective)));
            Links.Add(link);
        }
    }

    internal string Rejection(int slot)=>refused.GetValueOrDefault(slot,"no registration");

    internal RoutineLease.Binding Direct(int slot,CoroutineHandle h) {
        var now=direct.Released(slot,h,items,Characters,out var reason);
        if(now==null && !refused.ContainsKey(slot))refused[slot]=reason;
        return now;
    }

    // Re-read the exact registration after unload, before stopping ANY handle.
    // In particular, do not clear DelayedObjectives or run its optional callback.
    internal RoutineLease.Binding Released(int slot,CoroutineHandle h,Action call,object owner) {
        if(!proofs.TryGetValue(slot,out var p))return null;
        refused[slot]="changed registration";
        if(!ReferenceEquals(p.Handle.Target,h) || !ReferenceEquals(p.Call.Target,call) ||
           !ReferenceEquals(p.Owner.Target,owner))return null;
        var now=Identify(slot,h,call,owner,true,out var objective);
        return now!=null && now==p.Link && ReferenceEquals(p.Objective?.Target,objective)?now:null;
    }

    RoutineLease.Binding Identify(int slot,CoroutineHandle h,Action call,object owner,bool unloaded,
                                  out AIObjective objective) {
        objective=null;
        var t=call.Target.GetType();
        if(call.Method.DeclaringType!=t || h.AbortRequested || h.Exception!=null)return null;
        var method=call.Method.Name;
        string kind;
        int character=-1,controller=-1,manager=-1,item=-1;
        Character c;
        if(owner is AIObjectiveManager m && t.DeclaringType==typeof(AIObjectiveManager) &&
           method=="<AddObjective>b__0") {
            refused[slot]="objective actor or controller";
            if(t.GetField("objective",Field)?.GetValue(call.Target) is not AIObjective obj ||
               !ReferenceEquals(obj.objectiveManager,m) || obj.character is not {} actor ||
               actor.AIController is not HumanAIController human ||
               !ReferenceEquals(human.Character,actor) || !ReferenceEquals(human.ObjectiveManager,m) ||
               !ReferenceEquals(m.HumanAIController,human))return null;
            // Match both sides by reference, never by objective type or value equality.
            refused[slot]="objective handle mismatch";
            int matches=0;
            foreach(var pair in m.DelayedObjectives) {
                bool byHandle=ReferenceEquals(pair.Value,h),byObjective=ReferenceEquals(pair.Key,obj);
                if(byHandle!=byObjective)return null;
                if(!byHandle)continue;
                matches++;
            }
            controller=Slot(Controllers,human);
            manager=Slot(Managers,m);
            if(controller<0 || manager<0)return null;
            if(ReferenceEquals(h.Coroutine.Current,CoroutineStatus.Success)) {
                refused[slot]="completed objective without prior registration";
                if(matches!=0 || !registrations.TryGetValue(h,out var seen) ||
                   !ReferenceEquals(seen.Manager.Target,m) || !ReferenceEquals(seen.Controller.Target,human) ||
                   !ReferenceEquals(seen.Objective.Target,obj))return null;
                kind="objectiveDone";
            } else {
                refused[slot]="missing pending objective";
                if(matches!=1)return null;
                kind="objective";
            }
            objective=obj;
            c=actor;
        } else if(owner is Character speaker && t.DeclaringType==typeof(Character) &&
                  method=="<ForceSay>b__0") {
            kind="character";
            c=speaker;
        } else if(owner is EnemyAIController enemy && t==typeof(EnemyAIController) &&
                  method=="<Update>b__147_2" && ReferenceEquals(t.GetField("disableTailCoroutine",Field)?.GetValue(enemy),h)) {
            kind="controller";
            c=enemy.Character;
            controller=Slot(Controllers,enemy);
            if(controller<0 || c==null || !ReferenceEquals(c.AIController,enemy))return null;
        } else if(owner is Item objItem && t.DeclaringType==typeof(Item) &&
                  (method=="<ForceSay>b__0" || (method=="<ReadPropertyChange>b__1" &&
                   ReferenceEquals(typeof(Item).GetField("logPropertyChangeCoroutine",Field)?.GetValue(objItem),h)))) {
            item=Slot(items.Map,objItem);
            if(item<0 || item>=items.Items || (unloaded && !objItem.Removed))return null;
            kind="item";
            c=null;
        } else return null;
        if(item<0) {
            refused[slot]="unknown or live actor";
            character=Slot(Characters,c);
            if(character<0 || (unloaded && !c.Removed))return null;
        }
        refused.Remove(slot);
        return new(slot,kind,character,controller,manager,item,call.Method.Module.ModuleVersionId,call.Method.MetadataToken);
    }
}
