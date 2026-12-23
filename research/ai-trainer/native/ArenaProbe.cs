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
using HarmonyLib;
using Microsoft.Xna.Framework;
using File = System.IO.File;
using Path = System.IO.Path;
using TaskPool = Barotrauma.TaskPool;

static class ArenaProbe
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
    static Func<Item,bool> loaded, grenade, smokeGrenade;
    static Func<Hull,float> visibleRange;
    static Func<Character,int> tierOf;
    static Func<Character,double> readiness;
    static MethodInfo roleOf, loadedRound, ammunition;

    static Func<Item,bool> liveAmmo;
    static Func<Item,Item,bool> fits;
    static int Spares(Inventory inv, Item gun, int depth=0)
    {
        int count=0;
        foreach(var item in inv.AllItems.Distinct())
        {
            if(item.Removed || item.GetComponent<Barotrauma.Items.Components.RangedWeapon>()!=null) continue;
            if(!item.NonInteractable && liveAmmo(item) && fits(gun,item)) count++;
            else if(depth<3 && item.OwnInventory is { } bag && bag.Container.GetType().Name!="VirtualizedMagazine")
                count+=Spares(bag,gun,depth+1);
        }
        return count;
    }

    static int Rounds(Item gun) => (int)ammunition.Invoke(null,new object[]{gun,0});

    // Diagnostics only. A character crossing a dock can have a foreign hull
    // or no current hull. Keep the raw ID and the native patrol graph intact.
    static object Observation(Character actor)
    {
        var hull=actor.CurrentHull;
        var relative=actor.WorldPosition-Submarine.MainSub.WorldPosition;
        var health=actor.CharacterHealth;
        var loss=health.GetAllAfflictions().Where(a=>a.Strength>0 && !a.Prefab.IsBuff)
            .GroupBy(a=>a.Identifier.Value)
            .Select(g=>(key:g.Key, value:Math.Round(g.Sum(a=>a.GetVitalityDecrease(health)),3)))
            .Where(pair=>pair.value>0).ToDictionary(pair=>pair.key,pair=>pair.value);
        return new { id=actor.ID, x=relative.X, y=relative.Y, vitality=actor.Vitality, max=actor.MaxVitality,
            scope=hull==null ? "none" : hull.Submarine==Submarine.MainSub ? "main" : "external",
            hull=hull?.ID ?? 0, loss };
    }

    // Observe the original per-limb hit before the mod can block or scale it.
    // Do not consume a lazy enumerable or change any arguments or return values.
    static List<object> impacts;
    static void ObserveImpact(Character __instance, Limb hitLimb, Character attacker, IEnumerable<Affliction> afflictions,
                              float penetration, float damageMultiplier)
    {
        if(impacts==null || hitLimb==null || attacker==null || attacker==__instance ||
           afflictions is not ICollection<Affliction> affs) return;
        foreach(var aff in affs)
        {
            if(aff.Identifier.Value is not ("gunshotwound" or "lacerations")) continue;
            impacts.Add(new { target=__instance.ID, source=attacker.ID, limb=hitLimb.type.ToString(),
                simple=__instance.AnimController.SimplePhysicsEnabled, kind=aff.Identifier.Value,
                strength=aff.Strength, penetration, damageMultiplier });
        }
    }

    static object Firearm(Item gun, Character owner)
    {
        var projectile=(Barotrauma.Items.Components.Projectile)loadedRound.Invoke(null,new object[]{gun});
        var args=new object[]{gun,0};
        int rounds=(int)ammunition.Invoke(null,args);
        var magazine=projectile.Item.ParentInventory?.Owner as Item;
        string ammo=projectile.Item.Prefab.Identifier.Value;
        // VCE exposes a proxy projectile. As in DamageFallOff, read the top round before the shot.
        if(ammo.Equals("VCE_VirtualizedProjectile",StringComparison.OrdinalIgnoreCase))
        {
            var container=((ItemInventory)projectile.Item.ParentInventory).Container;
            var top=(Identifier)container.GetType().GetProperty("TopIdentifier",Flags).GetValue(container);
            Need(!top.IsEmpty,"empty virtual magazine");
            ammo=top.Value;
        }
        return new { id=gun.Prefab.Identifier.Value, ammo,
            magazine=magazine?.Prefab.Identifier.Value, rounds, capacity=(int)args[1],
            spares=Spares(owner.Inventory,gun),
            attachments=gun.OwnInventory?.AllItems.Where(i=>i!=magazine).Select(i=>i.Prefab.Identifier.Value).ToArray() };
    }

    static object Protection(Item outer)
    {
        if(outer==null) return null;
        object Layer(Item item) => item==null ? null : new {
            id=item.Prefab.Identifier.Value, condition=item.Condition,
            raised=item.GetComponent<Barotrauma.Items.Components.LightComponent>()?.IsOn==true
        };
        var inv=outer.OwnInventory;
        return new { shell=Layer(outer), plates=Enumerable.Range(0,3)
            .Select(i=>inv!=null && i<inv.Capacity ? Layer(inv.GetItemAt(i)) : null).ToArray() };
    }
    static Func<Character,Barotrauma.Items.Components.WifiComponent> radio;
    static int Medicine(Inventory inv, int depth=0) => inv.AllItems.Where(i=>!i.Removed && i.Condition>0 && !i.NonInteractable)
        .Sum(i=>(i.UseInHealthInterface ? 1 : 0) +
            (depth<2 && i.OwnInventory!=null && i.GetComponent<Barotrauma.Items.Components.RangedWeapon>()==null ?
                Medicine(i.OwnInventory,depth+1) : 0));
    static Action settings;
    static string Hash(string path) => Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(path))).ToLowerInvariant();
    static void Need(bool ok,string msg) { if(!ok) throw new InvalidOperationException(msg); }
    static Action<float>[] Hooks(string name)
    {
        var t=Engine.GetType("Barotrauma."+name,true);
        var get=Engine.GetType("Barotrauma.PluginData").GetMethod("GetHooks",Flags).MakeGenericMethod(t);
        return ((IEnumerable)get.Invoke(null,null)).Cast<Delegate>()
            .SelectMany(d=>d.GetInvocationList())
            .Select(d=>d.Method.CreateDelegate<Action<float>>(d.Target)).ToArray();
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
    static void Boot(JsonElement plan)
    {
        var message=DebugType.GetMethod("NewMessage",new[]{typeof(string),typeof(Color?),typeof(bool)});
        var error=DebugType.GetMethods().Single(m=>m.Name=="ThrowError" && m.GetParameters()[0].ParameterType==typeof(string));
        DebugConsoleCore.Init((s,c)=>message.Invoke(null,new object[]{s,c,false}),
            DebugType.GetMethod("Log",new[]{typeof(string)}).CreateDelegate<Action<string>>(),
            (s,e)=>error.Invoke(null,new object[]{s,e,null,null,false,false}));
        ((NamedEvent<ColoredText>)DebugType.GetField("MessageHandler",Flags).GetValue(null)).Register("arena-eval".ToIdentifier(), msg=>{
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
        if(plan.GetProperty("jobs").EnumerateArray().Any(j=>j.TryGetProperty("recordTraj",out var t) && t.GetBoolean()))
        {
            var damage=typeof(Character).GetMethods(Flags).Single(m=>m.Name=="DamageLimb" &&
                m.GetParameters().Length==14 && m.GetParameters()[2].ParameterType==typeof(IEnumerable<Affliction>));
            new Harmony("DDA.Research.ArenaObserver").Patch(damage,
                prefix:new HarmonyMethod(typeof(ArenaProbe),nameof(ObserveImpact)) { priority=Priority.First });
        }
        var tactics=ai.GetType("DDA.EnemyAI.GuardCombatTactics",true);
        liveAmmo=tactics.GetMethod("LiveAmmo",Flags).CreateDelegate<Func<Item,bool>>();
        fits=tactics.GetMethod("Fits",Flags).CreateDelegate<Func<Item,Item,bool>>();
        loadedRound=tactics.GetMethod("LoadedRound",Flags);
        ammunition=tactics.GetMethod("Ammunition",Flags);
        loaded=tactics.GetMethod("HasLoadedRound",Flags).CreateDelegate<Func<Item,bool>>();
        grenade=tactics.GetMethod("IsGrenadeWeapon",Flags).CreateDelegate<Func<Item,bool>>();
        tierOf=ai.GetType("DDA.EnemyAI.GuardSystem",true).GetMethod("TierOf",Flags).CreateDelegate<Func<Character,int>>();
        roleOf=ai.GetType("DDA.EnemyAI.GuardSystem",true).GetMethod("RoleOf",Flags);
        readiness=tactics.GetMethod("AmmoRatio",Flags).CreateDelegate<Func<Character,double>>();
        smokeGrenade=tactics.GetMethod("IsSmokeGrenade",Flags).CreateDelegate<Func<Item,bool>>();
        visibleRange=ai.GetType("DDA.EnemyAI.GuardSenses",true).GetMethod("VisibleRangeHull",Flags).CreateDelegate<Func<Hull,float>>();
        radio=ai.GetType("DDA.EnemyAI.GuardSystem",true).GetMethod("Radio",Flags)
            .CreateDelegate<Func<Character,Barotrauma.Items.Components.WifiComponent>>();
        GameMain.Server=new GameServer("ArenaProbe",0,0,false,Convert.ToHexString(RandomNumberGenerator.GetBytes(32)),false,1,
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
        lobby.LevelSeed="dda-arena-"+seed;
        Need(Rules.TryStartGame()==GameServer.TryStartGameResult.Success,"round not accepted");
        for(int i=0;!Rules.GameStarted;i++) { Need(i<240,"loading coroutine"); Pump(false); }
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

    static readonly (string Set, string Id, string Slot)[] CoSquad = [
        ("deep_co_elite","deep_co_leader_elite","leader"),
        ("deep_co","deep_co_sniper","sniper"),
        ("deep_co","deep_co_heavy","heavy"),
        ("deep_co","deep_co_grenadier","grenadier"),
        ("deep_co","deep_co_soldier","soldier"),
    ];
    static readonly (string Set, string Id, string Slot)[] SepSquad = [
        ("deep_separatists_hard","deep_separatist_leader_hard","leader"),
        ("deep_separatists_hard","deep_separatist_sniper_hard","sniper"),
        ("deep_separatists_hard","deep_separatist_heavy_hard","heavy"),
        ("deep_separatists_hard","deep_separatist_grenadier_hard","grenadier"),
        ("deep_separatists_hard","deep_separatist_soldier_hard","soldier"),
    ];

    static readonly (string Set, string Id, string Slot)[] GhostSquad = [
        ("deep_ghost","deep_ghost_leader","leader"),
        ("deep_ghost","deep_ghost_sniper","sniper"),
        ("deep_ghost","deep_ghost_Fearless_Vanguard","vanguard"),
        ("deep_ghost","deep_ghost_special_forces","specialist"),
        ("deep_ghost_elite","deep_ghost_hunter_elite","hunter"),
    ];
    static readonly (string Set, string Id, string Slot)[] GrizzlySquad = [
        ("deep_grizzlies","deep_grizzlies_leader","leader"),
        ("deep_grizzlies","deep_grizzlies_machinegun_fort","machinegun"),
        ("deep_grizzlies","deep_grizzlies_team_juggernaut","juggernaut"),
        ("deep_grizzlies","deep_grizzlies_heavy_gl","grenadier"),
        ("deep_grizzlies","deep_grizzlies_heavy_gunner","gunner"),
    ];
    static (string Set, string Id, string Slot)[] Squad(string faction) => faction switch {
        "co" => CoSquad, "sep" => SepSquad, "ghost" => GhostSquad, "grizzly" => GrizzlySquad,
        _ => throw new ArgumentException("Unknown arena faction")
    };

    static string OptString(JsonElement obj, string key) =>
        obj.TryGetProperty(key, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() : null;

    static void ApplyWeights(string team, string kind, string g1, string cmd)
    {
        if (string.IsNullOrEmpty(g1)) return;
        string c = string.IsNullOrEmpty(cmd) ? $"weights {team} {kind} {g1}" : $"weights {team} {kind} {g1} {cmd}";
        Command(c, "DDAWEIGHTS ok");
    }

    static void ApplyG2(string team, string g2)
    {
        if (string.IsNullOrEmpty(g2)) return;
        Command($"weights {team} g2 {g2}", "DDAWEIGHTS ok");
    }

    static void ApplyCombat(string team, string cmb)
    {
        if (string.IsNullOrEmpty(cmb)) return;
        Command($"weights {team} combat {cmb}", "DDAWEIGHTS ok");
    }

    static void ApplyTactics(string team, string tac)
    {
        if (string.IsNullOrEmpty(tac)) return;
        Command($"tactics {team} {tac}", "DDATACTICS ok");
    }

    // Stage-five referee only. Read the live model selected for each actor, not
    // just the filenames passed to the console, without making an AI decision.
    static object ReleaseAudit(JsonElement job, Character[] actors)
    {
        var guard=tierOf.Method.DeclaringType;
        var model=guard.GetMethod("GetCombatModel",Flags);
        var slot=guard.GetMethod("TeamSlot",Flags);
        object At(string key, int i) => ((Array)guard.GetField(key,Flags).GetValue(null)).GetValue(i);
        var origin=Submarine.MainSub.WorldPosition;
        return new {
            files=job.EnumerateObject().Where(k=>k.Name.StartsWith("team") &&
                k.Value.ValueKind==JsonValueKind.String && k.Value.GetString().EndsWith(".json"))
                .ToDictionary(k=>k.Name,k=>Hash(k.Value.GetString())),
            actors=actors.Select((c,i)=>{
                var side=(int)slot.Invoke(null,new object[]{c});
                var net=model.Invoke(null,new object[]{c});
                var gate=net.GetType().GetField("Movement",Flags).GetValue(net);
                var squad=Squad(job.GetProperty($"team{side}Faction").GetString())[i%5];
                return new {
                    id=c.ID, team=side, slot=squad.Slot, prefab=squad.Id,
                    x=c.WorldPosition.X-origin.X, y=c.WorldPosition.Y-origin.Y,
                    hull=c.CurrentHull?.ID, vitality=c.Vitality, active=!c.IsDead && !c.IsIncapacitated,
                    g1=At(side==0?"teamSectorPath":"teamHuntPath",side),
                    command=At("teamSectorCmdPath",side), space=At("teamG2Path",side),
                    tactics=At("teamTacticsOverride",side)!=null,
                    combat=ReferenceEquals(net,At("teamCombatOverride",side)),
                    window=gate==null ? 0 : (int)gate.GetType().GetField("window",Flags).GetValue(gate),
                    weights=gate==null ? null : (double[])gate.GetType().GetField("weights",Flags).GetValue(gate)
                };
            }).ToArray()
        };
    }

    static void Play(JsonElement job)
    {
        double start=Clock.Elapsed.TotalSeconds;
        string map=job.GetProperty("map").GetString();
        int seed=job.GetProperty("seed").GetInt32();
        int home=job.GetProperty("home").GetInt32();
        int target=job.GetProperty("target").GetInt32();
        int side=job.GetProperty("side").GetInt32();
        string f0=job.GetProperty("team0Faction").GetString();
        string f1=job.GetProperty("team1Faction").GetString();
        bool n0=job.GetProperty("team0Neural").GetBoolean();
        bool n1=job.GetProperty("team1Neural").GetBoolean();
        int maxFrames=job.TryGetProperty("maxFrames", out var mf) ? mf.GetInt32() : 7200;
        bool recordTraj=job.TryGetProperty("recordTraj", out var rt) && rt.GetBoolean();
        bool openingStats=job.TryGetProperty("openingStats", out var os) && os.GetBoolean();
        bool paired=job.TryGetProperty("pairedAudit",out var auditFlag) && auditFlag.GetBoolean();

        Load(map,seed);
        Command("sparring on","DDASPARRING on");
        Command("neural on","mode=on");
        Command($"neural team0 {(n0 ? "on" : "off")}", n0 ? "mode=on" : "mode=off");
        Command($"neural team1 {(n1 ? "on" : "off")}", n1 ? "mode=on" : "mode=off");
        ApplyWeights("team0", "sector", OptString(job, "team0G1"), OptString(job, "team0Cmd"));
        ApplyWeights("team1", "hunt", OptString(job, "team1G1"), null);
        ApplyWeights("team1", "sector", OptString(job, "team1SectorG1"), OptString(job, "team1Cmd"));
        ApplyG2("team0", OptString(job, "team0G2"));
        ApplyG2("team1", OptString(job, "team1G2"));
        ApplyCombat("team0", OptString(job, "team0Combat"));
        ApplyCombat("team1", OptString(job, "team1Combat"));
        ApplyTactics("team0", OptString(job, "team0Tactics"));
        ApplyTactics("team1", OptString(job, "team1Tactics"));

        var sq0 = Squad(f0);
        var sq1 = Squad(f1);
        var homeHull=(Hull)Entity.FindEntityByID((ushort)home);
        var targetHull=(Hull)Entity.FindEntityByID((ushort)target);
        int maxDx0 = Math.Max(20, Math.Min(90, homeHull.Rect.Width / 2 - 20));
        int maxDx1 = Math.Max(20, Math.Min(90, targetHull.Rect.Width / 2 - 20));
        int[] offsets0 = [0, -maxDx0/2, maxDx0/2, -maxDx0, maxDx0];
        int[] offsets1 = [0, -maxDx1/2, maxDx1/2, -maxDx1, maxDx1];

        for(int i=0;i<5;i++)
            Command($"spawn5 {sq0[i].Set} {sq0[i].Id} team0 {home} {side*offsets0[i]}","DDASPAWN5 queued");
        for(int i=0;i<5;i++)
            Command($"spawn5 {sq1[i].Set} {sq1[i].Id} team1 {target} {side*offsets1[i]}","DDASPAWN5 queued");

        var team0=new Character[5];
        var team1=new Character[5];
        var starts0=new Vector2[5];
        var starts1=new Vector2[5];
        for(int attempt=0;attempt<80;attempt++)
        {
            Step(1);
            for(int i=0;i<5;i++)
            {
                if(team0[i]==null)
                {
                    var line=Command($"roster {sq0[i].Id} 0").SingleOrDefault(s=>s.StartsWith("DDACAST id="));
                    if(line!=null)
                    {
                        team0[i]=(Character)Entity.FindEntityByID(ushort.Parse(Fields(line)["id"]));
                        starts0[i]=team0[i].WorldPosition-Submarine.MainSub.WorldPosition;
                        team0[i].AIController.Enabled=false;
                        team0[i].AnimController.Frozen=true;
                    }
                }
                if(team1[i]==null)
                {
                    var line=Command($"roster {sq1[i].Id} 1").SingleOrDefault(s=>s.StartsWith("DDACAST id="));
                    if(line!=null)
                    {
                        team1[i]=(Character)Entity.FindEntityByID(ushort.Parse(Fields(line)["id"]));
                        starts1[i]=team1[i].WorldPosition-Submarine.MainSub.WorldPosition;
                        team1[i].AIController.Enabled=false;
                        team1[i].AnimController.Frozen=true;
                    }
                }
            }
            if(team0.All(c=>c!=null) && team1.All(c=>c!=null)) break;
        }
        Need(team0.All(c=>c!=null) && team1.All(c=>c!=null),"5v5 roster spawn incomplete: "+
            string.Join(",",sq0.Where((_,i)=>team0[i]==null).Concat(sq1.Where((_,i)=>team1[i]==null)).Select(s=>s.Id)));
        Step(180);

        var all=team0.Concat(team1).ToArray();
        // NpcMagazineLoadout schedules sweeps through 5 s. Under load the last
        // Grizzly may still be waiting for its magazine at the usual 3 s mark.
        bool Ready(Character c) => c.Inventory.AllItems.Any(it=>!grenade(it) && loaded(it) &&
            it.GetComponent<Barotrauma.Items.Components.RangedWeapon>()!=null &&
            ((Barotrauma.Items.Components.Projectile)loadedRound.Invoke(null,new object[]{it})).Hitscan);
        for(int wait=0; wait<300 && !all.All(Ready); wait+=15) Step(15);
        var weapons=all.Select(c=>c.Inventory.AllItems.Where(item=>!grenade(item) && loaded(item)).Distinct().ToArray()).ToArray();
        var guns=weapons.Select(group=>group.Select(item=>item.Prefab.Identifier.Value).ToArray()).ToArray();
        Need(all.All(Ready),"5v5 fighter missing live firearm: "+JsonSerializer.Serialize(guns));
        // Capture the opening before releasing either team. Keep it separate from outcome frames.
        if (job.TryGetProperty("tier", out var tier))
            Need(all.All(c=>tierOf(c)==tier.GetInt32()),"unexpected arena NPC tier");
        var starts=starts0.Concat(starts1).ToArray();
        var origin=Submarine.MainSub.WorldPosition;
        var opening = recordTraj || openingStats ? new {
            units = all.Select((c,i) => new {
                id=c.ID, x=starts[i].X, y=starts[i].Y, facing=c.AnimController.Dir,
                tier=tierOf(c), role=roleOf.Invoke(null,new object[]{c}).ToString(), ammo=readiness(c),
                hiddenHeat=c.Params.HideInThermalGoggles,
                radioChannel=radio(c)?.Channel, medicine=Medicine(c.Inventory),
                frag=c.Inventory.AllItems.Count(it=>grenade(it) && !smokeGrenade(it)),
                smoke=c.Inventory.AllItems.Count(smokeGrenade),
                maxVitality=c.MaxVitality,
                // Passive stats can still be pending while the actor is frozen.
                talents=TalentPrefab.TalentPrefabs.Where(t=>c.HasTalent(t.Identifier))
                    .Select(t=>t.Identifier.Value).OrderBy(id=>id,StringComparer.Ordinal).ToArray(),
                firearms=weapons[i].Select(it=>Firearm(it,c)).ToArray(),
                suit=c.Inventory.GetItemInLimbSlot(InvSlotType.InnerClothes)?.Prefab.Identifier.Value,
                body=Protection(c.Inventory.GetItemInLimbSlot(InvSlotType.OuterClothes)),
                head=Protection(c.Inventory.GetItemInLimbSlot(InvSlotType.Head)),
                guns=guns[i], items=c.Inventory.AllItems.Select(it=>it.Prefab.Identifier.Value).ToArray()
            }).ToArray(),
            hulls=Hull.HullList.Where(h=>h.Submarine==Submarine.MainSub && !h.Removed).Select(h=>new {
                id=h.ID, x=h.WorldPosition.X-origin.X, y=h.WorldPosition.Y-origin.Y,
                width=h.Rect.Width, height=h.Rect.Height, range=visibleRange(h)
            }).ToArray(),
            path = WayPoint.WayPointList.Where(w=>w.CurrentHull?.Submarine==Submarine.MainSub &&
                w.SpawnType==SpawnType.Path && !w.IsDisabled && !w.Removed).Select(w=>new {
                    id=w.ID, hull=w.CurrentHull.ID, x=w.WorldPosition.X-origin.X, y=w.WorldPosition.Y-origin.Y,
                    ladder=w.Ladders!=null, gap=w.ConnectedGap!=null,
                    links=w.linkedTo.OfType<WayPoint>().Select(n=>n.ID).ToArray()
                }).ToArray()
        } : null;

        for(int i=0;i<5;i++)
        {
            team0[i].AnimController.Frozen=false;
            team0[i].TeleportTo(Submarine.MainSub.WorldPosition+starts0[i]);
            team0[i].AIController.Enabled=true;
            team1[i].AnimController.Frozen=false;
            team1[i].TeleportTo(Submarine.MainSub.WorldPosition+starts1[i]);
            team1[i].AIController.Enabled=true;
        }

        // Team0: Wave 1 Sector Commander + 4 neural specialist ordinaries (all 5 share weights with independent GRU(64)).
        Command($"duty {team0[0].ID} outpost station","station=Outpost");
        for(int i=1;i<5;i++) Command($"duty {team0[i].ID} ordinary station","station=Ordinary");
        // Team1: All 5 attackers run independent Hunter neural brains (shared weights, independent GRU(64) & role features).
        for(int i=0;i<5;i++) Command($"duty {team1[i].ID} hunter station","station=Hunter");
        Command("combat registered","DDACOMBAT registered");
        foreach(var c in all) Command($"breach {c.ID} on","DDABREACH on");

        var release=paired ? ReleaseAudit(job,all) : null;
        if(paired) File.WriteAllText("opening.json",JsonSerializer.Serialize(new { job, opening, release }));
        int? firstRemnant=null;
        int?[] firstTeamSight=new int?[2], firstTeamDown=new int?[2];
        int frames=0;
        int? firstSight=null, firstDown=null;
        string winner="timeout";
        var trajFrames=new List<object>();
        impacts=recordTraj ? new List<object>() : null;
        while(frames<maxFrames)
        {
            Pump(true);
            frames++;
            if(openingStats && (firstSight==null || (paired && firstTeamSight.Contains(null))) && frames%15==0)
            {
                var snapshot=Command("arenastate").Where(s=>s.StartsWith("DDAARENA ")).ToArray();
                Need((firstSight!=null || snapshot.Length>0) && snapshot.All(s=>s.Contains(" eng=")), "missing sight telemetry");
                if(snapshot.Any(s=>s.Contains(" eng=1 "))) firstSight??=frames;
                if(paired)
                    for(int s=0;s<2;s++)
                        if(snapshot.Any(x=>x.Contains($" team={s} ") && x.Contains(" eng=1 "))) firstTeamSight[s]??=frames;
            }
            if(recordTraj && frames%30==0)
            {
                var snap=Command("arenastate").Where(s=>s.StartsWith("DDAARENA ")).Select(Fields).ToArray();
                // Referee telemetry only. Positive deltas include reloads and are not shots.
                var rounds=weapons.Select(group=>group.Select(Rounds).ToArray()).ToArray();
                var observations=all.Where(c=>!c.Removed).Select(Observation).ToArray();
                trajFrames.Add(new { t=Math.Round(frames/60d,2), units=snap, rounds, observations, impacts=impacts.ToArray() });
                impacts.Clear();
            }
            int alive0=team0.Count(c=>!c.IsDead && !c.IsIncapacitated);
            int alive1=team1.Count(c=>!c.IsDead && !c.IsIncapacitated);
            if(firstDown==null && alive0+alive1<10) firstDown=frames;
            if(paired)
            {
                if(alive0<5) firstTeamDown[0]??=frames;
                if(alive1<5) firstTeamDown[1]??=frames;
                if(Math.Min(alive0,alive1) is 1 or 2) firstRemnant??=frames;
            }
            if(alive1==0) { winner="team0"; break; }
            if(alive0==0) { winner="team1"; break; }
        }
        impacts=null;
        int finalAlive0=team0.Count(c=>!c.IsDead && !c.IsIncapacitated);
        int finalAlive1=team1.Count(c=>!c.IsDead && !c.IsIncapacitated);
        var rolesAlive0=Enumerable.Range(0,5).Where(i=>!team0[i].IsDead && !team0[i].IsIncapacitated).Select(i=>sq0[i].Slot).ToArray();
        var rolesAlive1=Enumerable.Range(0,5).Where(i=>!team1[i].IsDead && !team1[i].IsIncapacitated).Select(i=>sq1[i].Slot).ToArray();
        var nLine0=Command("neural team0 status","DDANEURAL").First(s=>s.StartsWith("DDANEURAL"));
        var nLine1=Command("neural team1 status","DDANEURAL").First(s=>s.StartsWith("DDANEURAL"));
        var nf0=Fields(nLine0);
        var nf1=Fields(nLine1);
        var ending=paired ? all.Select(c=>new { id=c.ID,dead=c.IsDead,incapacitated=c.IsIncapacitated }).ToArray() : null;
        Clear();

        var row=new {
            job, winner, frames, seconds=frames/60d,
            alive0=finalAlive0, alive1=finalAlive1,
            rolesAlive0, rolesAlive1,
            neural0=nf0, neural1=nf1,
            wall=Clock.Elapsed.TotalSeconds-start
        };
        var result=paired
            ? JsonSerializer.Serialize(new { row.job, row.winner, row.frames, row.seconds, row.alive0, row.alive1,
                row.rolesAlive0, row.rolesAlive1, row.neural0, row.neural1, row.wall, opening, firstSight, firstDown,
                release, ending, firstTeamSight, firstTeamDown, firstRemnant })
            : openingStats
            ? JsonSerializer.Serialize(new { row.job, row.winner, row.frames, row.seconds, row.alive0, row.alive1,
                row.rolesAlive0, row.rolesAlive1, row.neural0, row.neural1, row.wall, opening, firstSight, firstDown })
            : JsonSerializer.Serialize(row);
        File.AppendAllText("results.jsonl",result+"\n");
        if(recordTraj)
        {
            var traj=new { job, opening, winner, seconds=frames/60d, alive0=finalAlive0, alive1=finalAlive1, frames=trajFrames };
            File.AppendAllText("trajectories.jsonl",JsonSerializer.Serialize(traj)+"\n");
        }
    }
    static int Main()
    {
        try
        {
            using var doc=JsonDocument.Parse(File.ReadAllBytes("jobs.json"));
            Boot(doc.RootElement);
            File.WriteAllText("ready","ok");
            var jobs=doc.RootElement.GetProperty("jobs");
            if(doc.RootElement.TryGetProperty("dispatch",out var dispatch) && dispatch.GetBoolean())
            {
                // Only the parent assigns jobs. Each worker sees indices in its own sandbox.
                while(true)
                {
                    while(!File.Exists("next")) Thread.Sleep(10);
                    int index=int.Parse(File.ReadAllText("next"));
                    File.Delete("next");
                    if(index<0) break;
                    Play(jobs[index]);
                }
            }
            else foreach(var job in jobs.EnumerateArray()) Play(job);
            return 0;
        }
        catch(Exception e) { Console.Error.WriteLine(e); return 1; }
    }
}
