using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Text.Json;
using Barotrauma;
using Barotrauma.Networking;

static partial class Probe
{
    static Type Guard=>bridge.Assembly.GetType("DDA.EnemyAI.GuardSystem",true);
    static object Field(Type type,string name,object target=null)=>type.GetField(name,Flags).GetValue(target);
    static int Subscriptions(Character[] actors) => actors?.Sum(c=>
        (Field(typeof(Character),"OnDeath",c) as Delegate)?.GetInvocationList()
          .Count(d=>d.Method==typeof(Probe).GetMethod(nameof(Death),Flags))??0)??0;

    // Read the raw world slot. GameMain.World would lazily allocate a new world.
    static Dictionary<string,int> Counts() {
        var mgr=Rules.EntityEventManager;
        var senses=bridge.Assembly.GetType("DDA.EnemyAI.GuardSenses",true);
        int Size(Type t,string name)=>((ICollection)Field(t,name)).Count;
        int Events(string k)=>((ICollection)Field(mgr.GetType(),k,mgr)).Count;
        return new() {
            ["session"]=GameMain.GameSession!=null?1:0, ["world"]=Field(typeof(GameMain),"world")!=null?1:0,
            ["level"]=Level.Loaded!=null?1:0, ["started"]=Rules.GameStarted?1:0,
            ["entities"]=Entity.EntityCount, ["items"]=Item.ItemList.Count, ["characters"]=Character.CharacterList.Count,
            ["subs"]=Submarine.Loaded.Count, ["bodies"]=PhysicsBody.ActiveBodyList.Count, ["ways"]=WayPoint.WayPointList.Count,
            ["events"]=Events("events"), ["unique"]=Events("uniqueEvents"), ["buffered"]=Events("bufferedEvents"),
            ["coroutines"]=Coroutines.Count, ["peer"]=Peer.GetValue(Rules)!=null?1:0, ["clients"]=Rules.ConnectedClients.Count,
            ["respawn"]=Rules.RespawnManager!=null?1:0, ["traitor"]=Field(typeof(GameServer),"traitorManager",Rules)!=null?1:0,
            ["guards"]=((IDictionary)Field(Guard,"guards")).Count, ["guardSession"]=Field(Guard,"session")!=null?1:0,
            ["subscribed"]=Subscriptions(roster), ["actors"]=roster?.Length??0, ["life"]=life!=null?1:0,
            ["rosterRefs"]=new object[]{identities,originalHumans,last,lifeIds,confirmedMode}.Count(x=>x!=null),
            ["lights"]=Size(senses,"lightRanges"), ["smoke"]=Size(senses,"smokeClouds"),
            ["pickBodies"]=Size(typeof(Submarine),"bodies"), ["distances"]=Size(typeof(Submarine),"bodyDist"),
            ["mains"]=((Submarine[])Field(typeof(Submarine),"MainSubs")).Count(s=>s!=null),
            ["patrolRecord"]=Field(Guard,"recording")!=null?1:0,
            ["previous"]=Dead.Count+Gone.Count, ["errors"]=Errors.Count
        };
    }
    static void Isolated(string phase) {
        Offline();
        var counts=Counts();
        Emit(phase,new {counts,table=Resident.Tables(bridge,true),global=Timing.TotalTime});
        Need(counts.All(x=>x.Value==0),"still active "+string.Join(",",counts.Where(x=>x.Value!=0).Select(x=>x.Key)));
    }
    static double clearing;
    [MethodImpl(MethodImplOptions.NoInlining)]
    static void Round(JsonElement job,int index) {
        game=job.GetProperty("episode").GetString();
        tick=decisions=0;
        limit=worlds+5936;
        Resident.Tables(bridge,true);
        var port=new Resident(job,index,Publish);
        Play(job);
        Need(port.Count==decisions && life!=null,"requests");
        clearing=Now;
        Old.AddRange(new object[]{GameMain.GameSession,GameMain.World,Submarine.MainSub,roster[0],roster[1],roster[2]}
            .Select(o=>new WeakReference(o??throw new InvalidOperationException("missing witness"))));
        var subs=Submarine.Loaded.ToArray();
        var hunter=bridge.Assembly.GetType("DDA.EnemyAI.HunterPatrol",true);
        var maps=Field(hunter,"maps");
        var table=Field(Guard,"stagedBots");
        Need(!(bool)table.GetType().GetMethod("Remove",new[]{typeof(GameSession)}).Invoke(table,new object[]{GameMain.GameSession}),"unreleased stage");
        Emit("before_clear",new {counts=Counts(),table=Resident.Tables(bridge,false),mem=Resident.Memory()});
        Command("stage actionend","DDAACTIONS ended");
        foreach(var actor in roster) actor.OnDeath-=Death;
        Need(Subscriptions(roster)==0,"death subscription");
        port.Detach(bridge,Emit);
        Guard.GetMethod("Clear",Flags).Invoke(null,null);
        int cached=subs.Count(s=>(bool)maps.GetType().GetMethod("Remove",new[]{typeof(Submarine)}).Invoke(maps,new object[]{s}));
        var world=GameMain.World;
        Rules.EndGame();
        var pending=Counts();
        Rules.EntityEventManager.Clear();
        typeof(GameServer).GetField("traitorManager",Flags).SetValue(Rules,null);
        GameMain.GameSession=null;
        Entity.Spawner=null;
        foreach(CoroutineHandle h in Coroutines.Cast<CoroutineHandle>().ToArray()) CoroutineManager.StopCoroutines(h);
        CoroutineManager.Update(false,Dt);
        CrossThread.ProcessTasks();
        DropScratch();
        // Only remove this round's unloaded submarines from the upgrade registry.
        var upgraded=(HashSet<Submarine>)Field(Engine.GetType("Barotrauma.UpgradeManager",true),"upgradedSubs");
        int detached=subs.Count(s=>s.Removed && upgraded.Remove(s));
        var mains=(Submarine[])Field(typeof(Submarine),"MainSubs");
        for(int i=0;i<mains.Length;i++) {
            var old=mains[i];
            if(old!=null && old.Removed && subs.Any(x=>ReferenceEquals(x,old))) mains[i]=null;
        }
        Need(!ReferenceEquals(world,Field(typeof(GameMain),"world")),"world not released");
        Emit("unloaded",new {pending,cached,detached,unsubscribed=Subscriptions(roster),removed=subs.Count(s=>s.Removed)});
        roster=originalHumans=null;
        life=null; lifeIds=null; identities=null; last=null; confirmedMode=null;
        Lines.Clear(); Dead.Clear(); Gone.Clear();
        Isolated("isolated");
    }

    // Diagnostic only. No object contents, properties, uninitialized plugin types or weak tables.
    [MethodImpl(MethodImplOptions.NoInlining)]
    static void Scan() {
        var queue=new Queue<(object v,string path,int depth)>();
        var seen=new HashSet<object>(ReferenceEqualityComparer.Instance);
        var targets=Old.Select(w=>w.Target).ToArray();
        var paths=new SortedDictionary<int,string>();
        int skipped=0,roots=0;
        void Visit(object v,string name,int depth) {
            if(v==null || v is string or Type or MemberInfo or WeakReference) return;
            var t=v.GetType();
            if(t.IsPrimitive || t.IsEnum || t.IsPointer || t.IsByRefLike || t.Name.StartsWith("ConditionalWeakTable")
                || t.Name.StartsWith("WeakReference") || t==typeof(Identifier)) return;
            if(depth>28 || seen.Count>=200000) { skipped++; return; }
            if(!seen.Add(v)) return;
            for(int i=0;i<targets.Length;i++) if(ReferenceEquals(v,targets[i])) paths[i]=name;
            if(t.Assembly==Engine || t.Assembly==bridge.Assembly || t.IsArray || v is Delegate ||
                (t.Namespace??"").StartsWith("FarseerPhysics") || (t.Namespace??"").StartsWith("System.Collections"))
                queue.Enqueue((v,name,depth));
        }
        foreach(Type t in new[]{typeof(GameMain),typeof(GameServer),typeof(Character),typeof(Submarine),
            typeof(PhysicsBody),typeof(GameScreen),typeof(Item),typeof(Hull),typeof(Ragdoll),typeof(MapEntity),
            typeof(Level),typeof(HumanAIController),typeof(AITarget),typeof(StatusEffect),typeof(CharacterHealth),
            typeof(CoroutineManager),typeof(Probe),Guard,bridge,Engine.GetType("Barotrauma.UpgradeManager",true)}) {
            foreach(var f in t.GetFields(Flags|BindingFlags.DeclaredOnly))
                if(f.IsStatic && !f.IsLiteral && !f.FieldType.IsPointer && !f.FieldType.IsByRefLike) {
                    roots++; Visit(f.GetValue(null),t.Name+"."+f.Name,0);
                }
        }
        while(queue.TryDequeue(out var item)) {
            var (v,path,depth)=item;
            if(v is Array a) {
                if(!a.GetType().GetElementType().IsPrimitive)
                    foreach(var x in a) Visit(x,path+"[]",depth+1);
            } else if(v is Delegate d) {
                foreach(var x in d.GetInvocationList()) Visit(x.Target,path+".Target",depth+1);
            } else {
                for(Type t=v.GetType();t!=null && t!=typeof(object);t=t.BaseType)
                    foreach(var f in t.GetFields(Flags|BindingFlags.DeclaredOnly))
                        if(!f.IsStatic && !f.FieldType.IsPrimitive && !f.FieldType.IsPointer && !f.FieldType.IsByRefLike)
                            Visit(f.GetValue(v),path+"."+f.Name,depth+1);
            }
        }
        Emit("scan",new {roots,nodes=seen.Count,skipped,paths});
        Need(paths.Count==0,"known strong path into old round");
    }
    static void Boundary(string kind) {
        Resident.Collect();
        Isolated(kind+"_check");
        Emit(kind,new {seconds=Now-clearing,old=Old.Select(x=>x.IsAlive).ToArray(),mem=Resident.Memory()});
    }
    static void RunBatch() {
        using var doc=Resident.Load();
        Boot("");
        for(int i=0;i<2;i++) {
            if(i==1) Boundary("between");
            Round(doc.RootElement[i],i);
            Boundary("clear");
            Scan();
            Resident.Pause(i,game,decisions,Emit);
        }
        Boundary("final");
        Emit("done",new {worlds,requests=decisions,updates=0,authorized=false,elapsed=Now});
    }
}
