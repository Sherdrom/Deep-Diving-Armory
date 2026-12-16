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
[assembly: AssemblyVersion("1.15.38.1")]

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
