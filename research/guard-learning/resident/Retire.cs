using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;
using Barotrauma;
using Barotrauma.Networking;

// One initialized native engine. No engine assembly is rewritten. All of this runs
// after the first terminal sample, before any subsequent job can be acknowledged.
static partial class Probe
{
    internal static readonly List<(int round, string kind, WeakReference[] refs)> Cohorts=new();

    [MethodImpl(MethodImplOptions.NoInlining)]
    static void WatchRound(int index, Resident manager) {
        void Watch(string kind, IEnumerable objects) {
            var items=objects.Cast<object>().Where(x=>x!=null).Distinct(ReferenceEqualityComparer.Instance);
            Cohorts.Add((index,kind,items.Select(x=>new WeakReference(x)).ToArray()));
        }
        Paths.BeginOwners();
        Watch("components",Item.ItemList.SelectMany(x=>x.Components));
        Watch("level",new object[]{Level.Loaded});
        Watch("bodies",GameMain.World.BodyList);
        Watch("map",MapEntity.MapEntityList);
        Watch("submarines",Submarine.Loaded);
        Watch("characters",Character.CharacterList.Concat(roster));
        Watch("ai",roster.Select(c=>c.AIController));
        Watch("bridge",new object[]{manager,life});
        Watch("managers",new object[]{GameMain.GameSession.GameMode,Rules.TraitorManager,Entity.Spawner});
        Watch("coroutines",Coroutines);
    }

    // Snapshot handles by reference before EndGame. Unknown work stays untouched and blocks reuse.
    static void RetireCallbacks() {
        var handles=Cohorts.Last(x=>x.kind=="coroutines");
        WeakReference[] SameRound(string k)=>Cohorts.Single(x=>x.round==handles.round && x.kind==k).refs;
        var queue=(List<CoroutineHandle>)Coroutines;
        var pass=(List<CoroutineHandle>)Field(typeof(CoroutineManager),"coroutinePass");
        var report=RoutineLease.Drain(handles.round,queue,pass.Count,typeof(CoroutineManager),handles.refs,
            SameRound("components"),SameRound("map"),h=>h.Coroutine,
            target=>target is Barotrauma.Items.Components.ItemComponent component && component.Item is {Removed:true}
                    ? component.Item : null,CoroutineManager.StopCoroutines,h=>h.AbortRequested);
        Emit("retired_callbacks",report);
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    static void Census(string phase) {
        var rows=Cohorts.Select(x=>new {x.round,x.kind,total=x.refs.Length,alive=x.refs.Count(r=>r.IsAlive)}).ToArray();
        Emit("cohorts",new {phase,rows});
        if(rows.Any(x=>x.alive>0) || Old.Any(x=>x.IsAlive)) {
            if(phase=="clear") {
                // Separate diagnostic. Its only inputs for old targets are weak references.
                // Discard the discovery stack before rechecking the path.
                Emit("root_report",Paths.Investigate(Old, Cohorts, bridge));
            } else throw new InvalidOperationException("dirty admission");
        }
    }

    // A late change can enter the server queue after the last MapEntity update.
    // The native removed-item branch does not send or advance any active state.
    static object DrainRemovedItems() {
        var pending=(List<Item>)Field(typeof(Item),"itemsWithPendingConditionUpdates");
        var tracked=Cohorts.Last(x=>x.kind=="map");
        var slots=new List<int>();
        foreach(var item in pending) {
            int slot=Array.FindIndex(tracked.refs,w=>ReferenceEquals(w.Target,item));
            Need(item!=null && item.Removed && slot>=0 && !slots.Contains(slot),"unowned condition update");
            slots.Add(slot);
        }
        Need(GameMain.NetworkMember==Rules && !Rules.GameStarted && Entity.EntityCount==0 &&
             Rules.ConnectedClients.Count==0,"active condition queue");
        int before=pending.Count;
        if(before>0) Item.UpdatePendingConditionUpdates(0f);
        Need(pending.Count==0,"pending condition update");
        return new {tracked.round,before,slots,removed=slots.Count,after=pending.Count};
    }

    static void Retire(Type hunter,Submarine[] subs) {
        var session=GameMain.GameSession;
        var oldWorld=GameMain.World;
        var spawner=Entity.Spawner;
        var traitor=Rules.TraitorManager;
        var manager=Rules.EntityEventManager;
        var worldBodies=oldWorld.BodyList.ToHashSet(ReferenceEqualityComparer.Instance);
        var maps=Field(hunter,"maps");
        var staged=Field(Guard,"stagedBots");
        Need(!(bool)staged.GetType().GetMethod("Remove",new[]{typeof(GameSession)}).Invoke(staged,new object[]{session}),"unreleased stage");
        Guard.GetMethod("Clear",Flags).Invoke(null,null);
        int cached=subs.Count(s=>(bool)maps.GetType().GetMethod("Remove",new[]{typeof(Submarine)}).Invoke(maps,new object[]{s}));
        Rules.EndGame();
        var pending=Counts();
        bool held=ReferenceEquals(session,GameMain.GameSession);
        bool owned=ReferenceEquals(manager,Rules.EntityEventManager);
        bool stale=traitor!=null && ReferenceEquals(traitor,Rules.TraitorManager);
        Need(!Rules.GameStarted && !session.IsRunning && Entity.EntityCount==0 && Level.Loaded==null &&
             Field(typeof(GameMain),"world")==null && subs.All(x=>x.Removed) && Rules.ConnectedClients.Count==0 &&
             owned && (held || GameMain.GameSession==null) && (stale || Rules.TraitorManager==null) &&
             (Entity.Spawner==null || ReferenceEquals(spawner,Entity.Spawner)), "unowned shutdown");
        // GameServer.EndGame clears before Submarine.Unload. Removing entities can enqueue more.
        Emit("native_end",new {pending,held,owned,stale,
             target=held && ReferenceEquals(Old[^6].Target,GameMain.GameSession),
             world=ReferenceEquals(Old[^5].Target,oldWorld)});
        RetireCallbacks();
        manager.Clear();
        if(stale)typeof(GameServer).GetField("traitorManager",Flags).SetValue(Rules,null);
        if(held)GameMain.GameSession=null;
        if(Entity.Spawner!=null)Entity.Spawner=null;
        // A server-only sandbox has no menu transition to call the shared round cleanup.
        MapEntity.CleanUpStaticReferences();
        AchievementManager.CleanUpStaticReferences();
        // Clear the last raycast only for our detached physics world.
        var lastPick=typeof(Submarine).GetField("lastPickedFixture",Flags);
        var fixture=(FarseerPhysics.Dynamics.Fixture)lastPick.GetValue(null);
        bool picked=fixture!=null && fixture.Body!=null && worldBodies.Contains(fixture.Body);
        if(picked) lastPick.SetValue(null,null);
        DropScratch();
        var conditions=DrainRemovedItems();
        var borders=(HashSet<Submarine>)Field(typeof(Submarine),"checkSubmarineBorders");
        int borderCount=borders.RemoveWhere(s=>s.Removed && subs.Any(x=>ReferenceEquals(x,s)));
        var upgraded=(HashSet<Submarine>)Field(Engine.GetType("Barotrauma.UpgradeManager",true),"upgradedSubs");
        int detached=upgraded.RemoveWhere(s=>s.Removed && subs.Any(x=>ReferenceEquals(x,s)));
        var mains=(Submarine[])Field(typeof(Submarine),"MainSubs");
        for(int i=0;i<mains.Length;i++)
            if(mains[i] is {} sub && sub.Removed && subs.Any(s=>ReferenceEquals(s,sub))) mains[i]=null;
        CrossThread.ProcessTasks();
        removedSubscriptions=Subscriptions(roster);
        Emit("unloaded",new {pending,conditions,cached,detached,picked,borderCount,
             unsubscribed=removedSubscriptions,removed=subs.Count(s=>s.Removed)});
    }
}
