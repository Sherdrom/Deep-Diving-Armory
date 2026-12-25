using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Threading;
using Barotrauma;
using Barotrauma.Debugging;
using Barotrauma.Networking;
using Microsoft.Xna.Framework;
using File = System.IO.File;
using Path = System.IO.Path;
using TaskPool = Barotrauma.TaskPool;

static class OutpostProbe
{
    const float Dt=1f/60;
    const BindingFlags Flags=BindingFlags.NonPublic|BindingFlags.Public|BindingFlags.Instance|BindingFlags.Static;
    static readonly Assembly Engine=typeof(GameMain).Assembly;
    static readonly Stopwatch Clock=Stopwatch.StartNew();
    static readonly List<string> Lines=new();
    static readonly List<string> Errors=new();
    static readonly FieldInfo Peer=typeof(GameServer).GetField("serverPeer",Flags);
    static readonly FieldInfo Started=typeof(GameServer).GetField("started",Flags);
    static GameServer Rules => GameMain.Server;
    static Action<float>[] pre,post;
    static Func<Item,bool> loaded, grenade;
    static Action settings;
    static string Hash(string path) => Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(path))).ToLowerInvariant();
    static void Need(bool ok,string msg) { if(!ok) throw new InvalidOperationException(msg); }
    static Action<float>[] Hooks(string name)
    {
        var t=Engine.GetType("Barotrauma."+name,true);
        var get=Engine.GetType("Barotrauma.PluginData").GetMethod("GetHooks",Flags).MakeGenericMethod(t);
        return ((IEnumerable)get.Invoke(null,null)).Cast<Delegate>()
            .Select(d=>new Action<float>(dt=>d.DynamicInvoke(dt))).ToArray();
    }
    static readonly Type DebugType=Engine.GetType("Barotrauma.DebugConsole",true);
    static readonly Func<bool> SteamActive=Engine.GetType("Barotrauma.Steam.SteamManager",true)
        .GetProperty("IsInitialized",Flags).GetMethod.CreateDelegate<Func<bool>>();
    static readonly Action<string> Execute=DebugType.GetMethod("ExecuteCommand",Flags).CreateDelegate<Action<string>>();
    static readonly Action DebugUpdate=DebugType.GetMethod("Update",Flags).CreateDelegate<Action>();
    static void Offline()
    {
        Need(Thread.CurrentThread==GameMain.MainThread && !SteamActive() &&
             Peer.GetValue(Rules)==null && !(bool)Started.GetValue(Rules) && Rules.ConnectedClients.Count==0 &&
             Rules.ServerSettings.HasPassword && !Rules.ServerSettings.IsPublic && !Rules.ServerSettings.EnableUPnP &&
             !Rules.ServerSettings.RequireAuthentication && !Rules.ServerSettings.AutoRestart,"isolation");
    }
    static bool loadingContract;
    static int missingItem;
    static void Boot(JsonElement plan)
    {
        var message=DebugType.GetMethod("NewMessage",new[]{typeof(string),typeof(Color?),typeof(bool)});
        var error=DebugType.GetMethods().Single(m=>m.Name=="ThrowError" && m.GetParameters()[0].ParameterType==typeof(string));
        DebugConsoleCore.Init((s,c)=>message.Invoke(null,new object[]{s,c,false}),
            DebugType.GetMethod("Log",new[]{typeof(string)}).CreateDelegate<Action<string>>(),
            (s,e)=>error.Invoke(null,new object[]{s,e,null,null,false,false}));
        ((NamedEvent<ColoredText>)DebugType.GetField("MessageHandler",Flags).GetValue(null)).Register("outpost-eval".ToIdentifier(), msg=>{
            if (loadingContract && msg.IsError && msg.Text=="Error loading item - item prefab \"\" (identifier \"ammoreload_machine\") not found." && missingItem++==0) return;
            if (msg.IsError) { lock(Errors) Errors.Add(msg.Text); Console.Error.WriteLine(msg.Text); }
            if (msg.Text.StartsWith("DDA",StringComparison.Ordinal) || msg.Text.StartsWith("id=",StringComparison.Ordinal)) Lines.Add(msg.Text);
        });
        var app=new GameMain(new[]{"-ownerkey"});
        app.Init();
        pre=Hooks("PluginOnPreUpdateDelegate");
        post=Hooks("PluginOnPostUpdateDelegate");
        settings=Engine.GetType("Barotrauma.Plugins.SettingsService").GetMethod("Update",Flags).CreateDelegate<Action>();
        var ai=AppDomain.CurrentDomain.GetAssemblies().Single(a=>a.GetType("DDA.EnemyAI.GuardSystem")!=null);
        Need(Hash(ai.Location)==plan.GetProperty("dll").GetString(),"unexpected DDA build");
        var tactics=ai.GetType("DDA.EnemyAI.GuardCombatTactics",true);
        loaded=tactics.GetMethod("HasLoadedRound",Flags).CreateDelegate<Func<Item,bool>>();
        grenade=tactics.GetMethod("IsGrenadeWeapon",Flags).CreateDelegate<Func<Item,bool>>();
        GameMain.Server=new GameServer("OutpostProbe",0,0,false,Convert.ToHexString(RandomNumberGenerator.GetBytes(32)),false,1,
                                      Option<int>.None(),Option<P2PEndpoint>.None());
        Offline();
        GameMain.NetLobbyScreen.Select();
        GameMain.NetLobbyScreen.RandomizeSettings();
        Rules.ServerSettings.SelectedLevelDifficulty=20f;
        GameMain.NetLobbyScreen.SelectedShuttle=SubmarineInfo.SavedSubmarines.First(s=>s.Name==Rules.ServerSettings.SelectedShuttle);
        Need(Errors.Count==0,"initialization errors");
    }
    static void Pump(bool world)
    {
        Offline();
        CrossThread.ProcessTasks();
        foreach(var hook in pre) hook(Dt);
        Timing.TotalTime+=Timing.Step;
        Timing.TotalTimeUnpaused+=Timing.Step;
        DebugUpdate();
        if(world) {
            GameMain.GameScreen.Update(Dt);
            Rules.RespawnManager?.Update(Dt);
            Rules.EntityEventManager.Update((List<Client>)Rules.ConnectedClients);
            Rules.TraitorManager?.Update(Dt);
            Rules.Voting.Update(Dt);
        }
        settings();
        TaskPool.Update();
        CoroutineManager.Update(false,Dt);
        foreach(var hook in post) hook(Dt);
        Offline();
        lock(Errors) if(Errors.Count>0) throw new Exception(Errors[0]);
    }
    static void Step(int count) { for(int i=0;i<count;i++) Pump(true); }
    static string[] Command(string cmd,string want=null)
    {
        Offline();
        Lines.Clear();
        Execute(cmd=="enablecheats"?cmd:"ddaai "+cmd);
        var answer=Lines.ToArray();
        if(want!=null) Need(answer.Any(s=>s.Contains(want)),cmd+" failed: "+string.Join("/",answer));
        return answer;
    }
    static Dictionary<string,string> Fields(string line) =>
        Regex.Matches(line,@"(\w+)=([^\s]+)").ToDictionary(m=>m.Groups[1].Value,m=>m.Groups[2].Value);
    static void Load(string map,int seed)
    {
        Offline();
        Rand.SetLocalRandom(seed);
        var lobby=GameMain.NetLobbyScreen;
        lobby.SelectedSub=new SubmarineInfo(Path.GetFullPath($"LocalMods/Deep-Diving-Armory/sub/{map}.sub"));
        lobby.SelectedModeIdentifier=GameModePreset.Sandbox.Identifier;
        lobby.LevelSeed="dda-outpost-"+seed;
        missingItem=0;
        loadingContract=map=="deep_contract_room";
        Need(Rules.TryStartGame()==GameServer.TryStartGameResult.Success,"round not accepted");
        for(int i=0;!Rules.GameStarted;i++) { Need(i<240,"loading coroutine"); Pump(false); }
        loadingContract=false;
        Rand.SetLocalRandom(seed);
        Rand.SetSyncedSeed(seed);
        Command("enablecheats");
    }
    static void Clear()
    {
        Rules.EndGame();
        Rules.EntityEventManager.Clear();
        typeof(GameServer).GetField("traitorManager",Flags).SetValue(Rules,null);
        GameMain.GameSession=null;
        Entity.Spawner=null;
        var routines=(IList)typeof(CoroutineManager).GetField("Coroutines",Flags).GetValue(null);
        foreach(var h in routines.Cast<CoroutineHandle>().ToArray()) CoroutineManager.StopCoroutines(h);
        CoroutineManager.Update(false,Dt);
        CrossThread.ProcessTasks();
        Need(!Rules.GameStarted && Level.Loaded==null && Character.CharacterList.Count==0 && Errors.Count==0,"residual state");
        Offline();
    }
    static void Play(JsonElement job)
    {
        double start=Clock.Elapsed.TotalSeconds;
        string map=job.GetProperty("map").GetString();
        int seed=job.GetProperty("seed").GetInt32();
        string arm=job.GetProperty("arm").GetString();
        int home=job.GetProperty("home").GetInt32();
        int target=job.GetProperty("target").GetInt32();
        int side=job.GetProperty("side").GetInt32();
        Load(map,seed);
        Command(arm=="neural" ? "neural on" : "neural off", arm=="neural" ? "mode=on" : "mode=off");
        // Keep both arms on the same kits. Ordinary troops must share the commander's faction.
        bool mixed=job.GetProperty("mixed").GetBoolean();
        string[] slots=mixed ? ["sep_leader","sep_sniper","sep_striker","co_entrant"] : ["resident","sniper","ordinary","entrant"];
        string[] prefabs=mixed
            ? ["deep_separatist_leader_hard","deep_separatist_sniper_moderate","deep_separatist_striker_moderate","deep_co_soldier"]
            : ["deep_co_leader_elite","deep_co_sniper","deep_co_soldier","deep_separatist_soldier_hard"];
        int[] offsets=[0,-side*35,side*35,side*40];
        for(int i=0;i<4;i++)
            Command($"fixture {slots[i]} 0 {(i==3?target:home)} {offsets[i]}","DDAFIXTURE queued");
        var roster=new Character[4];
        var starts=new Vector2[4];
        var tiers=new int[4];
        for(int attempt=0;attempt<60;attempt++)
        {
            Step(1);
            for(int i=0;i<4;i++)
            {
                if(roster[i]!=null) continue;
                var line=Command($"roster {prefabs[i]} {(i==3?1:0)}").SingleOrDefault(s=>s.StartsWith("DDACAST id="));
                if(line==null) continue;
                var fields=Fields(line);
                roster[i]=(Character)Entity.FindEntityByID(ushort.Parse(fields["id"]));
                tiers[i]=int.Parse(fields["tier"]);
                Need(roster[i].AIController is HumanAIController { Enabled:true },"inactive AI");
                starts[i]=roster[i].WorldPosition-Submarine.MainSub.WorldPosition;
                roster[i].AIController.Enabled=false;
                roster[i].AnimController.Frozen=true;
            }
            if(roster.All(c=>c!=null)) break;
        }
        Need(roster.All(c=>c!=null) && tiers.SequenceEqual(mixed ? new[]{7,6,6,7} : new[]{7,7,7,7}),"N6-N7 roster");
        var elite=roster[0];
        var ord0=roster[1];
        var ord1=roster[2];
        var attacker=roster[3];
        var homeHull=(Hull)Entity.FindEntityByID((ushort)home);
        // Hold both sides for the same spawn window. Otherwise native AI can discard an empty
        // magazine before the NPC loadout hook and VCE projectile spawn queue have both completed.
        Step(180);
        var guns=roster.Select(c=>c.Inventory.AllItems.Where(item=>!grenade(item) && loaded(item))
            .Select(item=>item.Prefab.Identifier.Value).ToArray()).ToArray();
        Need(guns.All(g=>g.Length>0),"kit 0 has no live firearm: "+JsonSerializer.Serialize(guns));
        for(int i=0;i<4;i++)
        {
            roster[i].AnimController.Frozen=false;
            roster[i].TeleportTo(Submarine.MainSub.WorldPosition+starts[i]);
            roster[i].AIController.Enabled=true;
        }
        Need(roster.All(c=>!c.IsIncapacitated && c.LastAttacker==null) &&
             roster.Take(3).All(c=>c.CurrentHull?.ID==home) && attacker.CurrentHull?.ID==target,
             $"opening mismatch {map} {seed} {home}/{target}: "+string.Join(",",
                 roster.Select(c=>$"{c.ID} hull={c.CurrentHull?.ID} attacker={c.LastAttacker?.ID} down={c.IsIncapacitated}")));
        Command($"duty {elite.ID} outpost station","station=Outpost");
        Command($"duty {ord0.ID} ordinary station","station=Ordinary");
        Command($"duty {ord1.ID} ordinary station","station=Ordinary");
        Command("combat registered","DDACOMBAT registered");
        foreach(var defender in roster.Take(3)) Command($"breach {defender.ID} on","DDABREACH on");
        if (job.TryGetProperty("peace",out var scenario))
        {
            Peace(job,scenario.GetString(),roster.Take(3).ToArray(),attacker);
            Clear();
            return;
        }
        // Give the Team1 attacker an assault objective toward the outpost home room (native AI handles combat when spotting defenders).
        if (attacker.AIController is HumanAIController attackerAi)
        {
            var assault=new AIObjectiveGoTo(homeHull,attacker,attackerAi.ObjectiveManager,repeat:true);
            attackerAi.ObjectiveManager.AddObjective(assault);
        }
        int frames=0, eliteAwayFrames=0, ordAwayFrames=0, sameRoomFrames=0;
        bool win=false;
        string outcome="timeout";
        while(frames<5400)
        {
            Pump(true);
            frames++;
            if(!elite.IsDead && !elite.IsIncapacitated && elite.CurrentHull!=null && elite.CurrentHull.ID!=home) eliteAwayFrames++;
            if((!ord0.IsDead && ord0.CurrentHull!=null && ord0.CurrentHull.ID!=home) ||
               (!ord1.IsDead && ord1.CurrentHull!=null && ord1.CurrentHull.ID!=home)) ordAwayFrames++;
            if(!elite.IsDead && elite.CurrentHull!=null &&
               ((!ord0.IsDead && ord0.CurrentHull==elite.CurrentHull) || (!ord1.IsDead && ord1.CurrentHull==elite.CurrentHull)))
                sameRoomFrames++;
            bool attackerDown=attacker.IsDead || attacker.IsIncapacitated;
            bool eliteDown=elite.IsDead || elite.IsIncapacitated;
            bool allDefendersDown=eliteDown && (ord0.IsDead||ord0.IsIncapacitated) && (ord1.IsDead||ord1.IsIncapacitated);
            if(attackerDown) { win=true; outcome="repelled"; break; }
            if(allDefendersDown) { win=false; outcome="squadWiped"; break; }
        }
        var neuralLine=Command("neural status","DDANEURAL").First(s=>s.StartsWith("DDANEURAL"));
        var neuralFields=Fields(neuralLine);
        int defendersAlive=(elite.IsDead||elite.IsIncapacitated?0:1)+(ord0.IsDead||ord0.IsIncapacitated?0:1)+(ord1.IsDead||ord1.IsIncapacitated?0:1);
        bool eliteAlive=!(elite.IsDead||elite.IsIncapacitated);
        Clear();
        var row=new {
            job, prefabs, tiers, guns, missingItem, win, outcome, frames, seconds=frames/60d,
            eliteAlive, defendersAlive,
            eliteAwayFrames, ordAwayFrames, sameRoomFrames,
            neural=neuralFields,
            wall=Clock.Elapsed.TotalSeconds-start
        };
        File.AppendAllText("results.jsonl",JsonSerializer.Serialize(row)+"\n");
    }
    // Exercise production code, including the vanilla objective manager. No sparring mode.
    static void Peace(JsonElement job, string scenario, Character[] team, Character attacker)
    {
        var system=AppDomain.CurrentDomain.GetAssemblies().Select(a=>a.GetType("DDA.EnemyAI.GuardSystem")).Single(t=>t!=null);
        var guards=(IDictionary)system.GetField("guards",Flags).GetValue(null);
        object Get(object x,string name) => x.GetType().GetProperty(name,Flags)?.GetValue(x)
            ?? x.GetType().GetField(name,Flags)?.GetValue(x);
        object Call(object x,string name,params object[] args) => x.GetType().GetMethod(name,Flags).Invoke(x,args);
        AIObjectiveManager Manager(Character c) => ((HumanAIController)c.AIController).ObjectiveManager;
        bool IntruderOrder(Character c) => Manager(c).CurrentOrders.Any(o=>o.Objective is AIObjectiveFightIntruders);
        bool Sees(Character c) => Get(guards[c],"Visible")==attacker;
        var lead=team[0];
        var openingPosition=lead.WorldPosition;
        var canSee=system.Assembly.GetType("DDA.EnemyAI.GuardSenses").GetMethod("CanSee",Flags);
        bool hidden=scenario!="gone";
        typeof(Submarine).GetProperty("TeamID",Flags).SetValue(Submarine.MainSub,CharacterTeamType.None);
        // Match AbandonedOutpostMission.InitCharacter (requirekill) and its retry order.
        foreach (var c in team)
        {
            var m=Manager(c);
            if (m.GetObjective<AIObjectiveFightIntruders>()==null) m.AddObjective(new AIObjectiveFightIntruders(c,m));
        }
        attacker.TeleportTo(lead.WorldPosition+new Vector2(-15,0));
        var saw=new HashSet<Character>();
        for (int f=0;f<65;f++)
        {
            Pump(true);
            foreach (var c in team.Where(Sees)) saw.Add(c);
        }
        if (scenario=="retry") foreach (var c in team)
        {
            var order=OrderPrefab.Prefabs["fightintruders"].CreateInstance(OrderPrefab.OrderTargetType.Entity,c)
                .WithManualPriority(CharacterInfo.HighestManualOrderPriority);
            c.SetOrder(order,true,false);
            Need(IntruderOrder(c),"retry order missing");
        }
        if (hidden)
        {
            attacker.AIController.Enabled=false;
            attacker.KeepEnabledRegardlessOfDistanceFromPlayers=true;
            attacker.AnimController.Frozen=true;
            attacker.Enabled=true;
            var far=WayPoint.WayPointList.Where(w=>w.Submarine==Submarine.MainSub && w.CurrentHull!=null &&
                w.SpawnType==SpawnType.Path && !w.IsDisabled && w.Ladders==null)
                .OrderByDescending(w=>Vector2.DistanceSquared(lead.WorldPosition,w.WorldPosition)).First();
            attacker.TeleportTo(far.WorldPosition+new Vector2(0,10));
        }
        else Entity.Spawner.AddEntityToRemoveQueue(attacker);

        var samples=new List<object>();
        for (int f=0;f<=135*60;f++)
        {
            // Reproduce the lower platform trap in deep_close_combat_4 after the sweep.
            if (scenario=="gone" && f==65*60)
            {
                var lower=WayPoint.WayPointList.Single(w=>w.Submarine==Submarine.MainSub && w.ID==3);
                Need(lower.CurrentHull?.ID==155,"airlock fixture changed");
                team[2].TeleportTo(lower.WorldPosition);
            }
            Pump(true);
            if (f%30!=0) continue;
            if (hidden) Need(attacker.Enabled && !attacker.Removed && !attacker.IsIncapacitated,"lost live intruder");
            else if (f>60) Need(attacker.Removed,"intruder not removed");
            foreach (var c in team)
            {
                var g=guards[c];
                var m=Manager(c);
                var route=Get(Get(g,"Duty"),"Route");
                int last=(int)Get(route,"lastRoom");
                var radio=last<0?null:((IList)Get(Get(route,"map"),"Rooms"))[last] as Hull;
                var idle=m.GetObjective<AIObjectiveIdle>();
                var path=Get(Get(c.AIController,"SteeringManager"),"CurrentPath");
                samples.Add(new { f,c.ID,behavior=idle?.Behavior.ToString(),room=c.CurrentHull?.ID,
                    x=Math.Round(c.Position.X),y=Math.Round(c.Position.Y),climbing=c.IsClimbing,
                    moving=c.AnimController.TargetMovement.Length(),target=(Get(idle,"currentTarget") as Hull)?.ID,
                    unreachable=path==null?null:Get(path,"Unreachable"),ladder=c.SelectedSecondaryItem?.ID,
                    radio=radio?.ID,sent=Get(route,"broadcasts"),alert=Get(g,"IsAlert"),action=Get(g,"Action").ToString(),
                    visible=Sees(c),objective=m.CurrentObjective?.GetType().Name,order=IntruderOrder(c),
                    fight=m.GetObjective<AIObjectiveFightIntruders>()!=null });
            }
        }
        // Directly check that a native move order isn't diverted onto the adjacent hatch ladder.
        var crossing=new List<object>();
        if (scenario=="gone")
        {
            var c=team[1];
            var m=Manager(c);
            if (c.IsClimbing) c.StopClimbing();
            var from=WayPoint.WayPointList.Single(w=>w.Submarine==Submarine.MainSub && w.ID==14);
            c.TeleportTo(from.WorldPosition);
            Need(c.CurrentHull?.ID==154,"bilge fixture changed");
            var above=(Hull)Entity.FindEntityByID(114);
            m.SetForcedOrder(new AIObjectiveGoTo(above,c,m,repeat:true));
            for (int f=0;f<900;f++)
            {
                Pump(true);
                if (f%6==0 || c.CurrentHull==above)
                    crossing.Add(new { f,room=c.CurrentHull?.ID,ladder=c.SelectedSecondaryItem?.ID,
                        x=Math.Round(c.Position.X),y=Math.Round(c.Position.Y),objective=m.CurrentObjective?.GetType().Name });
                if (c.CurrentHull==above) break;
            }
            m.ClearForcedOrder();
        }
        // Inject a single emergency priority and check that vanilla can run it.
        var manager=Manager(lead);
        var saved=manager.CurrentObjective;
        var safety=manager.GetObjective<AIObjectiveFindSafety>();
        var current=typeof(AIObjectiveManager).GetProperty("CurrentObjective",Flags);
        float priority=safety.Priority;
        safety.Priority=100;
        current.SetValue(manager,safety);
        bool yielded=(bool)Call(guards[lead],"Tick",manager,0f) && manager.CurrentObjective==safety;
        safety.Priority=priority;
        current.SetValue(manager,saved);
        // A late job objective must disappear without displacing an unrelated forced order.
        var move=new AIObjectiveGoTo(lead.CurrentHull,lead,manager,repeat:true);
        manager.SetForcedOrder(move);
        manager.AddObjective(new AIObjectiveFightIntruders(lead,manager));
        Call(guards[lead],"Tick",manager,0f);
        bool retained=manager.ForcedOrder==move && manager.GetObjective<AIObjectiveFightIntruders>()==null;
        manager.ClearForcedOrder();
        int reacquired=-1;
        var contact=new List<object>();
        if (hidden)
        {
            // Return the pair to the same unobstructed opening. Patrol endpoints can be
            // opposite sides of a door, or on a moving ladder. Record the actual sight ray.
            if (lead.IsClimbing) lead.StopClimbing();
            lead.TeleportTo(openingPosition);
            // The disabled attacker keeps its old movement input unless explicitly cleared.
            attacker.AnimController.TargetMovement=Vector2.Zero;
            attacker.AnimController.Collider.LinearVelocity=Vector2.Zero;
            attacker.TeleportTo(openingPosition+new Vector2(35*lead.AnimController.Dir,0));
            for (int f=1;f<=120;f++)
            {
                Pump(true);
                string action=Get(guards[lead],"Action").ToString();
                bool sight=(bool)canSee.Invoke(null,new object[]{lead,attacker,false});
                contact.Add(new { f,sight,visible=Sees(lead),action,down=attacker.IsIncapacitated,
                    distance=Vector2.Distance(lead.WorldPosition,attacker.WorldPosition) });
                if (Sees(lead) && action is "Aim" or "Engage") { reacquired=f; break; }
            }
        }
        // Backdate only a motionless trip's progress, then immediately repeat the same order.
        var duty=Get(guards[lead],"Station");
        var other=WayPoint.WayPointList.First(w=>w.Submarine==Submarine.MainSub &&
            w.CurrentHull!=null && w.CurrentHull!=lead.CurrentHull && !(bool)Call(duty,"IsRoomBlocked",w.CurrentHull)).CurrentHull;
        Call(duty,"Go",other);
        duty.GetType().GetField("progressAt",Flags).SetValue(duty,(double)GameMain.GameSession.RoundDuration-4);
        Call(duty,"Go",other);
        bool blocked=(bool)Call(duty,"IsRoomBlocked",other) && Call(duty,"Go",other).ToString()=="Hold" &&
            Get(duty,"Destination")==null;
        var row=new { job,opening=saw.Count,defendersAlive=team.Count(c=>!c.IsIncapacitated),yielded,retained,reacquired,contact,crossing,blocked,samples };
        File.AppendAllText("results.jsonl",JsonSerializer.Serialize(row)+"\n");
    }
    static int Main()
    {
        try
        {
            using var doc=JsonDocument.Parse(File.ReadAllBytes("jobs.json"));
            Boot(doc.RootElement);
            File.WriteAllText("ready","ok");
            foreach(var job in doc.RootElement.GetProperty("jobs").EnumerateArray()) Play(job);
            return 0;
        }
        catch(Exception e) { Console.Error.WriteLine(e); return 1; }
    }
}
