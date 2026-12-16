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

static class Probe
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
    static Type bridge;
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
    static readonly AppDomain Host=AppDomain.CurrentDomain;
    static void Boot(JsonElement plan)
    {
        var message=DebugType.GetMethod("NewMessage",new[]{typeof(string),typeof(Color?),typeof(bool)});
        var error=DebugType.GetMethods().Single(m=>m.Name=="ThrowError" && m.GetParameters()[0].ParameterType==typeof(string));
        DebugConsoleCore.Init((s,c)=>message.Invoke(null,new object[]{s,c,false}),
            DebugType.GetMethod("Log",new[]{typeof(string)}).CreateDelegate<Action<string>>(),
            (s,e)=>error.Invoke(null,new object[]{s,e,null,null,false,false}));
        ((NamedEvent<ColoredText>)DebugType.GetField("MessageHandler",Flags).GetValue(null)).Register("native-eval".ToIdentifier(), msg=>{
            // Unscored Farport access survey only. Record missing non-navigation items.
            if (loadingSurvey && msg.IsError && Regex.IsMatch(msg.Text,
                "^Error loading item - item prefab \"\" \\(identifier \"(deep_762x51_M61|deep_12shell_arrow|deep_slug_AP|ammoreload_machine)\"\\) not found\\.$"))
            { missingItem++; return; }
            if (loadingContract && msg.IsError && msg.Text=="Error loading item - item prefab \"\" (identifier \"ammoreload_machine\") not found." && missingItem++==0) return;
            if (msg.IsError) { lock(Errors) Errors.Add(msg.Text); Console.Error.WriteLine(msg.Text); }
            if (msg.Text.StartsWith("DDA",StringComparison.Ordinal) || msg.Text.StartsWith("id=",StringComparison.Ordinal)) Lines.Add(msg.Text);
        });
        // Engine's no-Steam constructor branch. No owner credentials or pipes. Never call Run/StartServer.
        var app=new GameMain(new[]{"-ownerkey"});
        app.Init();
        pre=Hooks("PluginOnPreUpdateDelegate");
        post=Hooks("PluginOnPostUpdateDelegate");
        settings=Engine.GetType("Barotrauma.Plugins.SettingsService").GetMethod("Update",Flags).CreateDelegate<Action>();
        var ai=AppDomain.CurrentDomain.GetAssemblies().Single(a=>a.GetType("DDA.EnemyAI.GuardSystem")!=null);
        bridge=ai.GetType("DDA.EnemyAI.PatrolBridge",true);
        Need(Engine.GetName().Version==Assembly.GetEntryAssembly().GetName().Version,"dedicated version mismatch");
        Need(Hash(ai.Location)==plan.GetProperty("dll").GetString(),"unexpected DDA build");
        GameMain.Server=new GameServer("Probe",0,0,false,Convert.ToHexString(RandomNumberGenerator.GetBytes(32)),false,1,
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
            Need(Rules.GameStarted && GameMain.GameSession.IsRunning &&
                 !GameMain.GameSession.GameMode.Paused && Screen.Selected==GameMain.GameScreen,"world gate");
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
    static void Step(int count)
    {
        for(int i=0;i<count;i++) Pump(true);
    }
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
    static readonly FieldInfo RoundSeed=typeof(GameServer).GetField("roundStartSeed",Flags);
    static bool loadingContract, loadingSurvey;
    static int missingItem;
    static void Load(string map,int seed)
    {
        Offline();
        Need(!Rules.GameStarted && GameMain.GameSession==null && Character.CharacterList.Count==0 &&
             Submarine.Loaded.Count==0 && Level.Loaded==null && Item.ItemList.Count==0,"dirty world");
        Host.SetData("native.seed",seed);
        Rand.SetLocalRandom(seed);
        var lobby=GameMain.NetLobbyScreen;
        lobby.SelectedSub=new SubmarineInfo(Path.GetFullPath($"LocalMods/Deep-Diving-Armory/sub/{map}.sub"));
        lobby.SelectedModeIdentifier=GameModePreset.Sandbox.Identifier;
        lobby.LevelSeed="dda-duty-"+seed;
        missingItem=0;
        loadingContract=map=="deep_contract_room";
        Need(Rules.TryStartGame()==GameServer.TryStartGameResult.Success,"round not accepted");
        for(int i=0;!Rules.GameStarted;i++) { Need(i<240,"loading coroutine"); Pump(false); }
        loadingContract=false;
        Need(GameMain.GameSession.IsRunning && GameMain.GameSession.RoundDuration==0 &&
             GameMain.GameSession.GameMode.Preset==GameModePreset.Sandbox &&
             Level.Loaded.Seed=="dda-duty-"+seed && Submarine.MainSub.Info.Name==map,"level identity");
        Need((int)RoundSeed.GetValue(Rules)==seed,"engine seed "+RoundSeed.GetValue(Rules));
        Rand.SetLocalRandom(seed);
        Rand.SetSyncedSeed(seed);
        Command("enablecheats");
        Command("stage begin","DDASTAGE begun");
    }
    static Character[] Stage(JsonElement job)
    {
        int V(string k)=>job.GetProperty(k).GetInt32();
        int home=V("home"),side=V("side"),target=V("target");
        foreach(int offset in new[]{70,30}) Command($"fixture hunter 0 {home} {-side*offset}","DDAFIXTURE queued");
        Command($"fixture crewkit {V("kit")} {target} {100*side}","DDAFIXTURE queued");
        int[] Roster(string type)=>Command("roster "+type).Where(s=>s.StartsWith("DDACAST id="))
            .Select(s=>int.Parse(Fields(s)["id"])).Order().ToArray();
        int[] ids=null;
        for(int i=0;i<15;i++) {
            Step(3);
            var h=Roster("deep_ghost_hunter_elite 0");
            var e=Roster("ddacrew 1");
            if(h.Length==2 && e.Length==1) {ids=h.Concat(e).ToArray();break;}
        }
        Need(ids!=null,"roster");
        var actors=ids.Select(id=>(Character)Entity.FindEntityByID((ushort)id)).ToArray();
        Step(180);
        for(int i=0;;i++)
        {
            var profile=Command("stage status","DDASTAGED").Where(s=>s.StartsWith("DDASTAGED")).Select(Fields).ToArray();
            if(profile.Length==3 && profile.All(d=>d["live"]=="True" && d["body"]=="True" &&
                d["held"]=="True" && int.Parse(d["inGun"])>0)) break;
            Need(i<50,"fixture not ready");
            Step(6);
        }
        var rooms=actors.Select(c=>(int)(c.CurrentHull?.ID??0)).ToArray();
        Need(rooms.SequenceEqual(new[]{home,home,target}) && actors.All(c=>c.LastAttacker==null),
            "opening mismatch "+string.Join(",",rooms));
        Host.SetData("native.metrics",null);
        Command("stage actions trial N","DDAACTIONS trial");
        Command("stage release 3","DDASTAGE released 3");
        Command($"spararena {ids[2]} awayactive","ship=Team2 offensive=True");
        foreach(int id in ids.Take(2)) Command($"duty {id} auto adaptive","role=hunter");
        Command("combat registered","DDACOMBAT registered");
        foreach(int id in ids.Take(2))
        {
            Command($"duty {id} hunter station","station=Hunter");
            Command($"breach {id} on","DDABREACH on");
            var status=string.Join(" ",Command(id.ToString()))+" "+string.Join(" ",Command($"duty {id}"))+" ";
            Need(new[]{$"id={id} N8 "," station=Hunter "," route=6 "," executor=registered "}.All(status.Contains),"role "+status);
        }
        return actors;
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
        int seats=((IDictionary)bridge.GetField("seats",Flags).GetValue(null)).Count;
        Need(!Rules.GameStarted && Level.Loaded==null && Character.CharacterList.Count==0 && Entity.EntityCount==0 &&
             Item.ItemList.Count==0 && Submarine.Loaded.Count==0 && seats==0 && PhysicsBody.ActiveBodyList.Count==0 &&
             Rules.EntityEventManager.Events.Count==0 && routines.Count==0 && Errors.Count==0,"residual state");
        Offline();
    }
    static void Play(JsonElement job,JsonElement plan)
    {
        double start=Clock.Elapsed.TotalSeconds;
        int seed=job.GetProperty("seed").GetInt32();
        var arm=job.GetProperty("arm").GetString();
        byte[] Model(string key)
        {
            Need(Hash(key+".json")==plan.GetProperty("models").GetProperty(key).GetString(),"wrong model");
            return File.ReadAllBytes(key+".json");
        }
        Host.SetData("native.noReplan",job.TryGetProperty("noReplan",out var off) && off.GetBoolean());
        Host.SetData("native.g1",arm=="handwritten" ? null :
            Tuple.Create(Model(arm),plan.GetProperty("models").GetProperty(arm).GetString()));
        Host.SetData("native.g2",job.GetProperty("g2").GetBoolean() ? Model("g2") : null);
        loadingSurvey=job.TryGetProperty("survey",out var probe) && probe.GetBoolean() &&
            job.GetProperty("map").GetString()=="deep_farport_shipyard-fl";
        Load(job.GetProperty("map").GetString(),seed);
        loadingSurvey=false;
        var a=Stage(job);
        var ids=a.Select(c=>(int)c.ID).ToArray();
        var positions=a.Select(c=>new[]{Math.Round(c.Position.X,1),Math.Round(c.Position.Y,1)}).ToArray();
        var prey=a[2];
        bool win=false;
        int frames=0;
        int? coLocated=null;
        string outcome="timeout";
        double ready=Clock.Elapsed.TotalSeconds, round=GameMain.GameSession.RoundDuration;
        // Short diagnostic windows are unscored and require their dedicated instrumentation.
        bool survey=job.TryGetProperty("survey",out var audit) && audit.GetBoolean();
        if (survey) Need(bridge.GetNestedType("TraceSearch",Flags)!=null,"missing path diagnostics");
        bool stress=job.TryGetProperty("safetyCheck",out var flag) && flag.GetBoolean();
        Need(stress==(bridge.GetNestedType("SafetyFixture",Flags)!=null),"wrong fixture assembly");
        if (stress) outcome="safetyCheck";
        if (survey) outcome="survey";
        while(frames<(stress ? 360 : survey ? 120 : 5400))
        {
            Pump(true);
            frames++;
            Need(!prey.Removed && (!a[0].Removed || a[0].IsDead) && (!a[1].Removed || a[1].IsDead),"unexpected removal");
            if (coLocated==null && prey.CurrentHull!=null &&
                (prey.CurrentHull==a[0].CurrentHull && !a[0].IsDead || prey.CurrentHull==a[1].CurrentHull && !a[1].IsDead))
                coLocated=frames;
            win=(prey.IsDead || prey.IsIncapacitated) && (prey.LastAttacker==a[0] || prey.LastAttacker==a[1]);
            if(win) { outcome="caught"; break; }
            if(prey.IsDead) { outcome="otherDeath"; break; }
            if(a[0].IsDead && a[1].IsDead) { outcome="huntersDead"; break; }
        }
        double end=Clock.Elapsed.TotalSeconds;
        Need(Math.Abs(GameMain.GameSession.RoundDuration-round-frames/60d)<0.02,"world clock drift");
        var last=a.Select(c=>new {dead=c.IsDead,down=c.IsIncapacitated,lastAttacker=c.LastAttacker?.ID,hull=c.CurrentHull?.ID}).ToArray();
        Command("stage actionend","DDAACTIONS ended");
        using var stats=JsonDocument.Parse((string)Host.GetData("native.metrics"));
        Need(stats.RootElement.GetProperty("frame").GetInt32()==frames,"bridge frame drift");
        Clear();
        var row=new {job,ids,positions,missingItem,win,outcome,frames,seconds=frames/60d,coLocated,last,
            metrics=stats.RootElement,simulationWall=end-ready,wall=Clock.Elapsed.TotalSeconds-start};
        File.AppendAllText("results.jsonl",JsonSerializer.Serialize(row)+"\n");
    }
    static int Main()
    {
        try
        {
            using var doc=JsonDocument.Parse(File.ReadAllBytes("jobs.json"));
            var plan=doc.RootElement;
            Boot(plan);
            File.WriteAllText("ready","ok");
            foreach(var job in plan.GetProperty("jobs").EnumerateArray())
            {
                Console.WriteLine(job);
                Play(job,plan);
            }
            return 0;
        }
        catch(Exception e) { Console.Error.WriteLine(e); return 1; }
    }
}
