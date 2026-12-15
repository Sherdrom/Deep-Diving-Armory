using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;
using Barotrauma;
using Barotrauma.Networking;

// Only weak identity sampling runs during play. Retirement starts after the first
// terminal sample and finishes before any subsequent job can be acknowledged.
static partial class Probe
{
    internal static readonly List<(int round, string kind, WeakReference[] refs)> Cohorts=new();
    static RoundItems itemWatch;
    static ActorLeases actorWatch;

    static void BeginItems() {
        Need(itemWatch==null && actorWatch==null && Old.Count%6==0,"previous ownership watch");
        itemWatch=new RoundItems(Old.Count/6,worlds,GameMain.GameSession,Entity.Spawner);
        actorWatch=new ActorLeases(Old.Count/6);
        WatchItems();
    }

    // Sample before staging and after each complete world pump. No event handler
    // registration or changes to the engine's update order.
    static void WatchItems() {
        itemWatch.Frame(worlds,GameMain.GameSession,Entity.Spawner);
        ObserveItems();
    }

    static void ObserveItems() {
        foreach(var actor in Character.CharacterList)actorWatch.Observe(actor);
        foreach(var item in Item.ItemList)
            itemWatch.Observe(item,item.Components,static c=>c.Item);
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    static RoundItems.Snapshot WatchRound(int index, Resident manager) {
        void Watch(string kind, IEnumerable objects) {
            var items=objects.Cast<object>().Where(x=>x!=null).Distinct(ReferenceEqualityComparer.Instance);
            Cohorts.Add((index,kind,items.Select(x=>new WeakReference(x)).ToArray()));
        }
        Paths.BeginOwners();
        ObserveItems();
        // EndGame clears this per-round native log. Read it once, before teardown.
        foreach(var actor in roster)actorWatch.Observe(actor);
        foreach(var e in Rules.EntityEventManager.UniqueEvents) {
            if(e.Data is not EntitySpawner.SpawnEntity birth)continue;
            if(birth.Entity is Item item)
                itemWatch.Birth(e.Entity,item,item.Components,static c=>c.Item);
            else if(birth.Entity is Character actor) {
                Need(ReferenceEquals(e.Entity,Entity.Spawner),"foreign character birth");
                actorWatch.Observe(actor);
            }
        }
        var scope=itemWatch.Seal(index,worlds,GameMain.GameSession,Entity.Spawner,MapEntity.MapEntityList);
        itemWatch=null;
        Cohorts.Add((index,"components",scope.Components));
        Watch("level",new object[]{Level.Loaded});
        Watch("bodies",GameMain.World.BodyList);
        Cohorts.Add((index,"map",scope.Map));
        Watch("submarines",Submarine.Loaded);
        var queue=Coroutines;
        WeakReference[] handles;
        lock(queue) {
            handles=queue.Cast<object>().Select(h=>new WeakReference(h)).ToArray();
            actorWatch.Capture(scope,handles,GameMain.GameSession.GameMode,Rules.TraitorManager,Entity.Spawner);
        }
        Cohorts.Add((index,"characters",actorWatch.Characters));
        Cohorts.Add((index,"ai",actorWatch.Controllers));
        Watch("bridge",new object[]{manager,life});
        Cohorts.Add((index,"managers",actorWatch.Managers));
        Cohorts.Add((index,"coroutines",handles));
        return scope;
    }

    // Snapshot handles by reference before EndGame. Unknown work stays untouched and blocks reuse.
    static void RetireCallbacks(RoundItems.Snapshot scope,ActorLeases actors) {
        var handles=Cohorts.Last(x=>x.kind=="coroutines");
        WeakReference[] SameRound(string k)=>Cohorts.Single(x=>x.round==handles.round && x.kind==k).refs;
        var queue=(List<CoroutineHandle>)Coroutines;
        var pass=(List<CoroutineHandle>)Field(typeof(CoroutineManager),"coroutinePass");
        Need(ReferenceEquals(scope.Components,SameRound("components")) &&
             ReferenceEquals(actors.Characters,SameRound("characters")) &&
             ReferenceEquals(actors.Controllers,SameRound("ai")) &&
             ReferenceEquals(actors.Managers,SameRound("managers")) &&
             ReferenceEquals(scope.Map,SameRound("map")),"foreign callback witnesses");
        RoutineLease.Report report;
        RoutineLease.Binding Direct(int slot,CoroutineHandle h) {
            var link=actors.Direct(slot,h);
            // Only this server image has had its CreateAIHusk yield sites checked.
            if(link?.kind=="husk" && (link.module!=new Guid("367c218b-7f67-4b55-b3bb-d522f824b6d7") ||
               link.method!=100686146))return null;
            return link;
        }
        lock(queue)report=RoutineLease.Drain(handles.round,queue,pass.Count,typeof(CoroutineManager),handles.refs,
            scope,h=>h.Coroutine,
            target=>target is Barotrauma.Items.Components.ItemComponent component && component.Item is {Removed:true}
                    ? component.Item : null,CoroutineManager.StopCoroutines,h=>h.AbortRequested,
            actors.Released,Direct,actors.Rejection);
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
    static object DrainRemovedItems(RoundItems.Snapshot scope) {
        var pending=(List<Item>)Field(typeof(Item),"itemsWithPendingConditionUpdates");
        var tracked=Cohorts.Last(x=>x.kind=="map");
        Need(tracked.round==scope.Round && ReferenceEquals(tracked.refs,scope.Map),"condition witnesses");
        var slots=new List<int>();
        foreach(var item in pending) {
            int slot=Array.FindIndex(tracked.refs,w=>ReferenceEquals(w.Target,item));
            Need(item!=null && item.Removed && slot>=0 && slot<scope.Items && !slots.Contains(slot),"unowned condition update");
            slots.Add(slot);
        }
        Need(GameMain.NetworkMember==Rules && !Rules.GameStarted && Entity.EntityCount==0 &&
             Rules.ConnectedClients.Count==0,"active condition queue");
        int before=pending.Count;
        if(before>0) Item.UpdatePendingConditionUpdates(0f);
        Need(pending.Count==0,"pending condition update");
        return new {tracked.round,before,slots,removed=slots.Count,after=pending.Count};
    }

    static void Retire(Type hunter,Submarine[] subs,RoundItems.Snapshot scope) {
        var actors=actorWatch;
        actorWatch=null;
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
        Emit("native_end",new {pending,held,owned,stale,bindings=actors.Links,
             tracking=new {round=scope.Round,start=scope.Start,pumps=scope.Pumps,items=scope.Items,
                           births=scope.Births,components=scope.Components.Length},
             target=held && ReferenceEquals(Old[^6].Target,GameMain.GameSession),
             world=ReferenceEquals(Old[^5].Target,oldWorld)});
        RetireCallbacks(scope,actors);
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
        var conditions=DrainRemovedItems(scope);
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
