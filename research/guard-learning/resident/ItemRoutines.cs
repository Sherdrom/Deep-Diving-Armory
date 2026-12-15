using System;
using System.Collections.Generic;
using System.Reflection;
using System.Runtime.CompilerServices;
using Barotrauma;
using Barotrauma.Items.Components;

// Native iterators are not Invoke(Action) closures. Only recognize exact state
// machines of the loaded engine. Never advance an iterator to determine ownership.
sealed class ItemRoutines
{
    const BindingFlags Fields=BindingFlags.NonPublic|BindingFlags.Public|BindingFlags.Instance;
    sealed record Proof(RoutineLease.Binding Link, WeakReference Handle, WeakReference State,
                        WeakReference Extra, bool Finished, WeakReference Display, WeakReference Status);
    readonly Dictionary<int,Proof> pending=new();

    internal bool Capture(int slot,CoroutineHandle h,RoundItems.Snapshot scope,WeakReference[] actors,
                          out RoutineLease.Binding link,out string reason) {
        link=Identify(slot,h,scope,actors,false,out var extra,out var display,out reason);
        if(link==null)return false;
        pending.Add(slot,new(link,new(h),new(h.Coroutine),new(extra),
                             ReferenceEquals(h.Coroutine.Current,CoroutineStatus.Success),
                             new(display),new(h.Coroutine.Current)));
        return true;
    }

    internal RoutineLease.Binding Released(int slot,CoroutineHandle h,RoundItems.Snapshot scope,
                                          WeakReference[] actors,out string reason) {
        reason="iterator changed";
        if(!pending.TryGetValue(slot,out var proof) || !ReferenceEquals(h,proof.Handle.Target) ||
           !ReferenceEquals(h.Coroutine,proof.State.Target) ||
           proof.Finished!=ReferenceEquals(h.Coroutine.Current,CoroutineStatus.Success))return null;
        var link=Identify(slot,h,scope,actors,true,out var extra,out var display,out reason);
        if(link==null)return null;
        reason="iterator binding changed";
        return link==proof.Link && ReferenceEquals(extra,proof.Extra.Target) &&
               ReferenceEquals(display,proof.Display.Target) &&
               ReferenceEquals(h.Coroutine.Current,proof.Status.Target)?link:null;
    }

    static RoutineLease.Binding Identify(int slot,CoroutineHandle h,RoundItems.Snapshot scope,
                                          WeakReference[] actors,bool unloaded,out object extra,out object display,
                                          out string reason) {
        extra=display=null;
        reason="unrecognized state machine";
        var state=h.Coroutine;
        if(state==null || h.AbortRequested || h.Exception!=null)return null;
        var t=state.GetType();
        var host=t.DeclaringType;
        if(host==null || t.Module!=typeof(CoroutineManager).Module ||
           !t.IsDefined(typeof(CompilerGeneratedAttribute),false))return null;
        if(host.FullName=="Barotrauma.AfflictionHusk")
            return Husk(slot,h,actors,unloaded,out extra,out display,out reason);
        bool signal=host==typeof(Item), pick=host==typeof(Pickable);
        // Both signal component types are internal in DedicatedServer.
        if(!signal && !pick && host!=typeof(LightComponent) && host!=typeof(ItemLabel) &&
           host.FullName!="Barotrauma.Items.Components.ConnectionSelectorComponent" &&
           host.FullName!="Barotrauma.Items.Components.MemoryComponent")return null;
        var method=host.GetMethod(signal?"DelaySignal":pick?"WaitForPick":"SendStateAfterDelay",Fields);
        if(method?.GetCustomAttribute<IteratorStateMachineAttribute>()?.StateMachineType!=t)return null;
        var self=t.GetField("<>4__this",Fields)?.GetValue(state);
        int character=-1;
        int? part=null;
        Item item;
        reason="unowned item iterator";
        if(signal) {
            if(self is not Item origin ||
               t.GetField("connection",Fields)?.GetValue(state) is not Connection connection ||
               !ReferenceEquals(connection.Item,origin))return null;
            extra=connection;
            item=origin;
        } else {
            if(self is not ItemComponent c || c.Item==null)return null;
            item=c.Item;
            part=Array.FindIndex(scope.Components,w=>ReferenceEquals(w.Target,c));
            if(part<0)return null;
            var field=host.GetField(pick?"pickingCoroutine":"sendStateCoroutine",Fields);
            if(field==null)return null;
            var ticket=field.GetValue(c);
            // SendStateAfterDelay drops its field on its last yield. A newly
            // installed handle must never inherit the old iterator's proof.
            if(!ReferenceEquals(ticket,h) &&
               (pick || ticket!=null || !ReferenceEquals(state.Current,CoroutineStatus.Success)))return null;
            if(pick) {
                if(t.GetField("picker",Fields)?.GetValue(state) is not Character who ||
                   (unloaded && !who.Removed))return null;
                character=Array.FindIndex(actors,w=>ReferenceEquals(w.Target,who));
                if(character<0)return null;
                extra=who;
            }
        }
        reason="live or foreign iterator owner";
        int index=Array.FindIndex(scope.Map,w=>ReferenceEquals(w.Target,item));
        if(index<0 || index>=scope.Items || (part is int n && scope.Owners[n]!=index) ||
           (unloaded && !item.Removed))return null;
        var move=t.GetMethod("MoveNext",Fields);
        if(move==null || move.DeclaringType!=t)return null;
        reason="";
        return new(slot,signal?"signal":pick?"pick":"state",character,-1,-1,index,
                   t.Module.ModuleVersionId,move.MetadataToken){component=part};
    }

    // CreateAIHusk is an instance iterator, not a delayed item callback. Its
    // display class may retain a second character even after the source left play.
    static RoutineLease.Binding Husk(int slot,CoroutineHandle h,WeakReference[] actors,bool unloaded,
                                     out object owner,out object display,out string reason) {
        owner=display=null;
        reason="husk iterator identity";
        var state=h.Coroutine;
        var t=state.GetType();
        var host=t.DeclaringType;
        var method=host.GetMethod("CreateAIHusk",Fields,null,Type.EmptyTypes,null);
        var move=t.GetMethod("MoveNext",Fields);
        if(method?.GetCustomAttribute<IteratorStateMachineAttribute>()?.StateMachineType!=t ||
           move==null || move.DeclaringType!=t || !method.IsPrivate)return null;
        var client=t.GetField("<client>5__2",Fields);
        var closure=t.GetField("<>8__1",Fields);
        if(client==null || client.GetValue(state)!=null || closure==null ||
           t.GetField("<>1__state",Fields)?.GetValue(state) is not int phase || phase<0 || phase>5)return null;
        owner=t.GetField("<>4__this",Fields)?.GetValue(state);
        reason="husk source actor";
        if(owner?.GetType()!=host || host.GetField("character",Fields)?.GetValue(owner) is not Character source ||
           !source.IsDead || (unloaded && !source.Removed))return null;
        int original=Array.FindIndex(actors,w=>ReferenceEquals(w.Target,source));
        if(original<0)return null;
        int other=-1;
        display=closure.GetValue(state);
        reason="husk phase or closure";
        if(phase==0) {
            if(display!=null || state.Current!=null)return null;
        } else {
            var box=closure.FieldType;
            var field=box.GetField("husk",Fields);
            if(display?.GetType()!=box || box.DeclaringType!=host || field?.FieldType!=typeof(Character) ||
               !ReferenceEquals(box.GetField("<>4__this",Fields)?.GetValue(display),owner))return null;
            if(phase==4) {
                var wait=state.Current?.GetType();
                if(wait?.FullName!="Barotrauma.WaitForSeconds" || wait.Module!=t.Module ||
                   wait.GetField("TotalTime",Fields)?.GetValue(state.Current) is not 5f ||
                   wait.GetField("ignorePause",Fields)?.GetValue(state.Current) is not false)return null;
            } else if(!ReferenceEquals(state.Current,CoroutineStatus.Success))return null;
            var value=field.GetValue(display);
            reason="husk transformed actor";
            if(phase<4) {
                if(value!=null)return null;
            } else {
                if(value is not Character spawned || ReferenceEquals(spawned,source) ||
                   (unloaded && !spawned.Removed))return null;
                other=Array.FindIndex(actors,w=>ReferenceEquals(w.Target,spawned));
                if(other<0)return null;
            }
        }
        reason="";
        return new(slot,"husk",original,-1,-1,-1,t.Module.ModuleVersionId,move.MetadataToken)
               {phase=phase,transformed=other};
    }
}
