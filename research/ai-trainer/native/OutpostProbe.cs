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
        // 1 Outpost Elite + 2 Ordinary Garrison at sector home; 1 Team1 attacker at target room.
        Command($"fixture resident 0 {home} 0","DDAFIXTURE queued");
        Command($"fixture ordinary 0 {home} {-side*35}","DDAFIXTURE queued");
        Command($"fixture ordinary 0 {home} {side*35}","DDAFIXTURE queued");
        Command($"fixture entrant 0 {target} {side*40}","DDAFIXTURE queued");
        int[] Roster(string type)=>Command("roster "+type).Where(s=>s.StartsWith("DDACAST id="))
            .Select(s=>int.Parse(Fields(s)["id"])).Order().ToArray();
        int[] elites=null, ords=null, attackers=null;
        for(int i=0;i<20;i++)
        {
            Step(3);
            elites=Roster("deep_grizzlies_political_commissar_elite 0");
            ords=Roster("deep_grizzlies_political_commissar 0");
            attackers=Roster("deep_pirate_soldier 1");
            if(elites.Length==1 && ords.Length==2 && attackers.Length==1) break;
        }
        Need(elites.Length==1 && ords.Length==2 && attackers.Length==1,"outpost roster");
        var elite=(Character)Entity.FindEntityByID((ushort)elites[0]);
        var ord0=(Character)Entity.FindEntityByID((ushort)ords[0]);
        var ord1=(Character)Entity.FindEntityByID((ushort)ords[1]);
        var attacker=(Character)Entity.FindEntityByID((ushort)attackers[0]);
        var homeHull=(Hull)Entity.FindEntityByID((ushort)home);
        // Settle initial spawn & weapon draw.
        Step(15);
        Command($"duty {elite.ID} outpost station","station=Outpost");
        Command($"duty {ord0.ID} ordinary station","station=Ordinary");
        Command($"duty {ord1.ID} ordinary station","station=Ordinary");
        Command("combat registered","DDACOMBAT registered");
        Command($"breach {elite.ID} on","DDABREACH on");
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
        Clear();
        var row=new {
            job, win, outcome, frames, seconds=frames/60d,
            eliteAlive=!(elite.IsDead||elite.IsIncapacitated), defendersAlive,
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
