using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Threading;
using Barotrauma;
using Barotrauma.Debugging;
using Barotrauma.Networking;
using Microsoft.Xna.Framework;
using File = System.IO.File;
using Directory = System.IO.Directory;
using Path = System.IO.Path;
using TaskPool = Barotrauma.TaskPool;
[assembly: AssemblyVersion("1.15.38.1")]

static class Probe
{
    const float Dt=1f/60;
    const BindingFlags Flags=BindingFlags.NonPublic|BindingFlags.Public|BindingFlags.Instance|BindingFlags.Static;
    static readonly Assembly Engine=typeof(GameMain).Assembly;
    static readonly Stopwatch Clock=Stopwatch.StartNew();
    static readonly string Output=Environment.GetEnvironmentVariable("N8_RESEARCH_OUTPUT");
    static readonly List<string> Lines=new();
    static readonly List<string> Errors=new();
    static readonly List<WeakReference> Old=new();
    static readonly FieldInfo Peer=typeof(GameServer).GetField("serverPeer",Flags);
    static readonly FieldInfo Started=typeof(GameServer).GetField("started",Flags);
    static GameServer Rules => GameMain.Server;
    static int worlds, tick, limit, decisions;
    static string game="";
    static bool dev;
    static double Now => Clock.Elapsed.TotalSeconds;
    static double deadline;
    static Action<float>[] pre,post;
    static Action settings;
    static Type bridge;
    static string Hash(string path) => Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(path))).ToLowerInvariant();
    static string Digest(string value) => Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(value))).ToLowerInvariant();
    static void Need(bool ok,string msg) { if(!ok) throw new InvalidOperationException(msg); }
    static void Emit(string kind,object data) => File.AppendAllText(Path.Combine(Output,"events.jsonl"),
        JsonSerializer.Serialize(new {kind,game,pid=Environment.ProcessId,wall=Now,worlds,tick,data})+"\n");
    static Action<float>[] Hooks(string name)
    {
        var t=Engine.GetType("Barotrauma."+name,true);
        var get=Engine.GetType("Barotrauma.PluginData").GetMethod("GetHooks",Flags).MakeGenericMethod(t);
        return ((IEnumerable)get.Invoke(null,null)).Cast<Delegate>().Select(d=>{
            Emit("hook",new {name,method=d.Method.DeclaringType.FullName+"."+d.Method.Name});
            return new Action<float>(dt=>d.DynamicInvoke(dt));
        }).ToArray();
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
             !Rules.ServerSettings.IsPublic && !Rules.ServerSettings.EnableUPnP &&
             !Rules.ServerSettings.RequireAuthentication && !Rules.ServerSettings.AutoRestart,"isolation");
        Need(Now<deadline,"deadline");
    }
    static void Boot()
    {
        deadline=180;
        Emit("boot",new {exe=Environment.ProcessPath,version=Engine.GetName().Version.ToString(),engine=Engine.Location,
            sha=Hash(Engine.Location),entry=Hash(Assembly.GetEntryAssembly().Location),runtime=Environment.Version.ToString()});
        var message=DebugType.GetMethod("NewMessage",new[]{typeof(string),typeof(Color?),typeof(bool)});
        var error=DebugType.GetMethods().Single(m=>m.Name=="ThrowError" && m.GetParameters()[0].ParameterType==typeof(string));
        DebugConsoleCore.Init((s,c)=>message.Invoke(null,new object[]{s,c,false}),
            DebugType.GetMethod("Log",new[]{typeof(string)}).CreateDelegate<Action<string>>(),
            (s,e)=>error.Invoke(null,new object[]{s,e,null,null,false,false}));
        ((NamedEvent<ColoredText>)DebugType.GetField("MessageHandler",Flags).GetValue(null)).Register("probe108".ToIdentifier(), msg=>{
            if (msg.IsError) { lock(Errors) Errors.Add(msg.Text); Console.Error.WriteLine(msg.Text); }
            if (msg.Text.StartsWith("DDA",StringComparison.Ordinal) || msg.Text.StartsWith("id=",StringComparison.Ordinal)) Lines.Add(msg.Text);
        });
        // Engine's no-Steam constructor branch. No owner credentials or pipes. Never call Run/StartServer.
        var app=new GameMain(new[]{"-ownerkey"});
        app.Init();
        pre=Hooks("PluginOnPreUpdateDelegate");
        post=Hooks("PluginOnPostUpdateDelegate");
        settings=Engine.GetType("Barotrauma.Plugins.SettingsService").GetMethod("Update",Flags).CreateDelegate<Action>();
        var mods=AppDomain.CurrentDomain.GetAssemblies().Where(a=>!a.IsDynamic && a.Location.Contains("/LocalMods/"))
            .Select(a=>new {path=a.Location,sha=Hash(a.Location)}).ToArray();
        Emit("content",new {mods,packages=ContentPackageManager.EnabledPackages.All.Select(p=>p.Name).ToArray(),
             errors=Errors.Select(Digest).ToArray(),elapsed=Now});
        var ai=AppDomain.CurrentDomain.GetAssemblies().Single(a=>a.GetType("DDA.EnemyAI.GuardSystem")!=null);
        bridge=ai.GetType("DDA.EnemyAI.PatrolBridge",true);
        Need(!mods.Any(m=>m.path.Contains("BarotraumaMCP")) && mods.Any(m=>m.path.Contains("VanillaComponentsExpanded")),"plugin roster");
        GameMain.Server=new GameServer("Probe",0,0,false,Convert.ToHexString(RandomNumberGenerator.GetBytes(32)),false,1,
                                      Option<int>.None(),Option<P2PEndpoint>.None());
        Offline();
        GameMain.NetLobbyScreen.Select();
        GameMain.NetLobbyScreen.RandomizeSettings();
        GameMain.NetLobbyScreen.SelectedShuttle=SubmarineInfo.SavedSubmarines.First(s=>s.Name==Rules.ServerSettings.SelectedShuttle);
        AppDomain.CurrentDomain.SetData("probe.evaluate",(Func<string,double[],int>)EvaluateN);
        Emit("ready",new {elapsed=Now,peer=Peer.GetValue(Rules),started=Started.GetValue(Rules),steam=SteamActive(),
            clients=Rules.ConnectedClients.Count,settings=Hash("serversettings.xml"),errors=Errors.Select(Digest).ToArray()});
        Need(Errors.Count==0,"initialization errors");
    }
    // Synchronous baseline caller. The incumbent exposes scores only for mode N.
    static int EvaluateN(string observation,double[] scores)
    {
        using var doc=JsonDocument.Parse(observation);
        var rows=doc.RootElement.GetProperty("rows");
        Need(doc.RootElement.GetProperty("version").GetString()=="route-descriptor/1" && rows.GetArrayLength()==scores.Length &&
             rows.EnumerateArray().All(r=>r.GetProperty("values").GetArrayLength()==6) && scores.All(double.IsFinite),"descriptor");
        int index=scores.Length==0 ? -1 : Array.IndexOf(scores,scores.Max());
        Emit("choice",new {n=++decisions,input=Digest(observation),count=scores.Length,index,
            target=index<0?0:rows[index].GetProperty("id").GetInt32()});
        return index;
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
            Need(worlds<limit && Rules.GameStarted && GameMain.GameSession.IsRunning &&
                 !GameMain.GameSession.GameMode.Paused && Screen.Selected==GameMain.GameScreen,"world gate");
            worlds++;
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
        if(!cmd.StartsWith("raidstate")) Emit("command",new {cmd,answer});
        return answer;
    }
    static Dictionary<string,string> Fields(string line) =>
        Regex.Matches(line,@"(\w+)=([^\s]+)").ToDictionary(m=>m.Groups[1].Value,m=>m.Groups[2].Value);
    static void Reset(JsonElement job)
    {
        Offline();
        Dead.Clear(); Gone.Clear();
        tick=decisions=0;
        game=job.GetProperty("episode").GetString();
        var start=job.GetProperty("start");
        string sub=start.GetProperty("sub_path").GetString(),seed=start.GetProperty("level_seed").GetString();
        Need(Hash(sub)==job.GetProperty("sub").GetString() && Hash(bridge.Assembly.Location)==job.GetProperty("build").GetString(),"source");
        Need(!Rules.GameStarted && GameMain.GameSession==null && Character.CharacterList.Count==0 &&
             Submarine.Loaded.Count==0 && Level.Loaded==null && Item.ItemList.Count==0,"dirty world");
        var lobby=GameMain.NetLobbyScreen;
        lobby.SelectedSub=new SubmarineInfo(Path.GetFullPath(sub));
        lobby.SelectedModeIdentifier=GameModePreset.Sandbox.Identifier;
        lobby.LevelSeed=seed;
        Emit("load",new {sub,seed,elapsed=Now,global=Timing.TotalTime});
        Need(Rules.TryStartGame()==GameServer.TryStartGameResult.Success,"round not accepted");
        for(int i=0;!Rules.GameStarted;i++) { Need(i<120,"loading coroutine"); Pump(false); }
        Need(GameMain.GameSession.IsRunning && GameMain.GameSession.RoundDuration==0 && GameMain.GameSession.GameMode.Preset==GameModePreset.Sandbox &&
             Level.Loaded.Seed==seed && Submarine.MainSub.Info.Name==job.GetProperty("fixture").GetProperty("layout").GetString(),"level identity");
        GC.Collect(); GC.WaitForPendingFinalizers(); GC.Collect();
        Emit("loaded",new {old=Old.Select(x=>x.IsAlive).ToArray(),level=Level.Loaded.Seed,sub=Submarine.MainSub.Info.Name,entities=Entity.EntityCount,
            bodies=GameMain.World.BodyList.Count,ways=WayPoint.WayPointList.Count,round=GameMain.GameSession.RoundDuration,
            difficulty=Rules.ServerSettings.SelectedLevelDifficulty,random=(int)typeof(GameServer).GetField("roundStartSeed",Flags).GetValue(Rules)});
        Command("enablecheats");
        Command("stage begin","DDASTAGE begun");
    }
    static int[] Stage(JsonElement job)
    {
        var f=job.GetProperty("fixture");
        int V(string k)=>f.GetProperty(k).GetInt32();
        int home=V("home"),side=V("side"),target=V("target");
        foreach(int offset in new[]{70,30}) Command($"fixture hunter {V("hunterKit")} {home} {-side*offset}","DDAFIXTURE queued");
        Command($"fixture crewkit {V("entrantKit")} {target} {100*side}","DDAFIXTURE queued");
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
        bool Ready() {
            var sample=Observe(ids,true);
            Need(sample.All(s=>s.dead==false && s.down==false && s.captured==false && s.lastattacker==0),"early event");
            return sample.Select(s=>s.hull.Value).SequenceEqual(new[]{home,home,target});
        }
        for(int i=0;!Ready();i++) {Need(i<11,"initial rooms");Step(1);}
        Step(180);
        Dictionary<string,string>[] profile;
        for(int i=0;;i++) {
            profile=Command("stage status","DDASTAGED").Where(s=>s.StartsWith("DDASTAGED")).Select(Fields)
                .OrderBy(d=>int.Parse(d["id"])).ToArray();
            if(profile.Length==3 && profile.All(d=>d["live"]=="True" && d["body"]=="True" && d["held"]=="True" && int.Parse(d["inGun"])>0)) break;
            Need(i<50 && (!dev || worlds+6<=limit),"profile not ready");
            Step(6);
        }
        Need(Ready() && profile.Length==3,"placement");
        for(int i=0;i<3;i++) {
            Need(int.Parse(profile[i]["id"])==ids[i] && job.GetProperty("profile")[i].EnumerateObject().All(p=>
                 profile[i][p.Name]==p.Value.GetString()),"profile "+i);
        }
        File.WriteAllText(Path.Combine(Output,game+".registration"),JsonSerializer.Serialize(new {
            game,geometry=job.GetProperty("geometry"),opening=job.GetProperty("opening")}));
        Command("stage actions "+game+" N","DDAACTIONS "+game);
        Command("stage release 3","DDASTAGE released 3");
        Command($"spararena {ids[2]} awayactive","ship=Team2 offensive=True");
        foreach(int id in ids.Take(2)) Command($"duty {id} auto adaptive","role=hunter");
        Command("combat registered","DDACOMBAT registered");
        foreach(int id in ids.Take(2)) {
            Command($"duty {id} hunter station","station=Hunter");
            Command($"breach {id} on","DDABREACH on");
            var status=string.Join(" ",Command(id.ToString())).Split('|')[0]+" "+string.Join(" ",Command($"duty {id}"))+" ";
            Need(new[]{$"id={id} N8 "," station=Hunter "," route=6 "," executor=registered "," barrier=None "}.All(status.Contains),"role "+status);
        }
        var stale=Old.Select(x=>x.Target).Where(x=>x!=null).ToArray();
        Need(!stale.Any(x=>ReferenceEquals(x,GameMain.GameSession) || ReferenceEquals(x,GameMain.World) ||
                 (x is Entity e && (!e.Removed || ReferenceEquals(e,Entity.FindEntityByID(e.ID))))),"old entity active");
        Emit("stage",new {ids,profile,inactive=stale.Length,round=GameMain.GameSession.RoundDuration,global=Timing.TotalTime,physics=GameMain.GameScreen.GameTime});
        return ids;
    }
    static readonly HashSet<int> Dead=new(),Gone=new();
    record State(int id,bool removed,bool? dead,bool? down,bool? captured,int? lastattacker,int? hull);
    static State[] Observe(int[] ids,bool setup)
    {
        var raw=Command("raidstate "+string.Join(" ",ids)).Where(s=>s.StartsWith("DDARAID ")).ToArray();
        var actors=ids.Select(id=>Entity.FindEntityByID((ushort)id) as Character).ToArray();
        Emit(setup?"placement":"sample",new {raw,round=GameMain.GameSession.RoundDuration,global=Timing.TotalTime,
            physics=GameMain.GameScreen.GameTime,bodies=GameMain.World.BodyList.Count,positions=actors.Select(c=>c==null?null:
              new {id=c.ID,x=c.WorldPosition.X-Submarine.MainSub.WorldPosition.X,y=c.WorldPosition.Y-Submarine.MainSub.WorldPosition.Y,
                  hull=c.CurrentHull?.ID??0,ai=c.AIController?.GetType().Name,steering=c.AIController?.SteeringManager?.GetType().Name,
                  path=(c.AIController?.SteeringManager as IndoorsSteeringManager)?.CurrentPath?.Nodes.Count,
                  health=c.Vitality,dead=c.IsDead,down=c.IsIncapacitated,last=c.LastAttacker?.ID??0}).ToArray()});
        Need(raw.Length==3,"incomplete state");
        return actors.Select((c,i)=>{
            int id=ids[i];
            if(c==null) {
                Need(i<2 && !setup && Dead.Contains(id) && raw[i]==$"DDARAID id={id} removed=True","unknown removal");
                Gone.Add(id);
                return new State(id,true,null,null,null,null,null);
            }
            Need(c.ID==id && !Gone.Contains(id) && (!Dead.Contains(id) || c.IsDead),"identity reuse");
            if(c.IsDead) Dead.Add(id);
            return new State(id,c.Removed,c.IsDead,c.IsIncapacitated,c.LockHands && c.Submarine==Submarine.MainSub,
                c.LastAttacker?.ID??0,c.CurrentHull?.ID??0);
        }).ToArray();
    }
    static void Play(JsonElement job)
    {
        double before=Now;
        deadline=game==""?180:Now+180;
        Reset(job);
        int[] ids=Stage(job);
        Offline();
        deadline=dev?180:895;
        var watch=new[]{new WeakReference(GameMain.GameSession),new WeakReference(GameMain.World),new WeakReference(Submarine.MainSub)}
            .Concat(ids.Select(id=>new WeakReference(Entity.FindEntityByID((ushort)id)))).ToArray();
        double start=Now;
        int cap=dev?Math.Min(90,(limit-worlds)/30*30):5400;
        for(tick=0;;) {
            var s=Observe(ids,false);
            bool win=(s[2].dead.Value||s[2].down.Value) && ids.Take(2).Contains(s[2].lastattacker.Value);
            bool End(bool missing)=>win || s[2].dead.Value || ((s[0].dead??missing)&&(s[1].dead??missing)) || tick==5400;
            Need(Gone.Count<2 && End(false)==End(true),"ambiguous endpoint");
            bool terminal=End(false);
            if(terminal || tick==cap) {
                Emit("endpoint",new {terminal,win,decisions,load=start-before,sim=Now-start,elapsed=Now,states=s});
                break;
            }
            for(int i=0;i<30;i++) {tick++; Step(1);}
        }
        Command("stage actionend","DDAACTIONS ended");
        Old.AddRange(watch);
    }
    static IList Coroutines => (IList)typeof(CoroutineManager).GetField("Coroutines",Flags).GetValue(null);
    // Engine scratch buffers hold last-frame objects beyond Submarine.Unload.
    // Never touch live collections or content/prefab definitions.
    static void DropScratch()
    {
        Need(!Rules.GameStarted && Entity.EntityCount==0 && GameMain.GameSession==null,"live world");
        AchievementManager.CleanUpStaticReferences();
        MapEntity.CleanUpStaticReferences();
        var sizes=new Dictionary<string,int>();
        foreach(string field in new[]{
            "Submarine.checkSubmarineBorders","AchievementManager.cachedDistances",
            "Gap.checkedHulls","Item.itemsWithPendingConditionUpdates","HumanAIController.matchingItems",
            "CharacterHealth.afflictionsToUpdate","CharacterHealth.afflictionsToRemove","StatusEffect.intervalsToRemove",
            "LevelTrigger.triggerersToRemove","LevelObjectManager.objectsInRange","Items.Components.Turret.projectiles",
            "Items.Components.PowerTransfer.recipientsToRefresh","Items.Components.RepairTool.currentTargets",
            "Items.Components.Holdable.tempOverlappingItems","Items.Components.RepairTool.hitBodies"}) {
            int dot=field.LastIndexOf('.');
            var t=Engine.GetType("Barotrauma."+field[..dot],true);
            var v=t.GetField(field[(dot+1)..],Flags).GetValue(null);
            if(v==null) continue;
            sizes[field]=(int)v.GetType().GetProperty("Count").GetValue(v);
            v.GetType().GetMethod("Clear",Type.EmptyTypes).Invoke(v,null);
        }
        typeof(Submarine).GetField("lastPickedFixture",Flags).SetValue(null,null);
        Emit("scratch",sizes);
    }
    // Bounded development-only inspection. No traversal through weak references, no object dumps.
    static void Retainers()
    {
        var work=new Queue<(object item,string route,int depth)>();
        var seen=new HashSet<object>(ReferenceEqualityComparer.Instance);
        var paths=new HashSet<string>();
        bool Accept(Type t)=>!t.IsPrimitive && !t.IsEnum && t!=typeof(string) && t!=typeof(Identifier) &&
            !t.IsPointer && !t.IsByRefLike && !t.Name.StartsWith("WeakReference") &&
            !t.Name.StartsWith("ConditionalWeakTable") && (t.IsArray || t.Assembly==Engine ||
            (t.Namespace??"").StartsWith("System.Collections") || (t.Namespace??"").StartsWith("FarseerPhysics") ||
            t.Name.StartsWith("ValueTuple") || t.Assembly==bridge.Assembly);
        void Add(object x,string path,int depth) {
            if(x==null || seen.Count>=350000 || depth>22 || !Accept(x.GetType()) || !seen.Add(x)) return;
            if(x is Entity || x.GetType().FullName=="FarseerPhysics.Dynamics.World") {
                paths.Add(path+"->"+x.GetType().Name); return;
            }
            work.Enqueue((x,path,depth));
        }
        foreach(var t in Engine.GetTypes().Where(t=>t.Namespace?.StartsWith("Barotrauma")==true &&
            !t.ContainsGenericParameters && !t.Name.StartsWith("<") &&
            (t.Name.EndsWith("Prefab") || "GameMain Hull Item AITarget CharacterHealth Submarine MapEntity StatusEffect AchievementManager LevelObjectManager HumanAIController PowerTransfer Powered ItemComponent LightComponent Door Holdable RepairTool Turret Character Ragdoll PhysicsBody NPCSet".Split(' ').Contains(t.Name))))
            foreach(var f in t.GetFields(Flags|BindingFlags.DeclaredOnly))
                if(f.IsStatic && !f.IsLiteral && Accept(f.FieldType)) Add(f.GetValue(null),t.Name+"."+f.Name,0);
        var cache=new Dictionary<Type,FieldInfo[]>();
        while(work.TryDequeue(out var row)) {
            var (x,path,depth)=row;
            if(x is Array a){
                if(!a.GetType().GetElementType().IsPrimitive) foreach(var obj in a) Add(obj,path+"[]",depth+1);
                continue;
            }
            for(Type t=x.GetType();t!=null && t!=typeof(object);t=t.BaseType){
                if(!cache.TryGetValue(t,out var fields))
                    cache[t]=fields=t.GetFields(Flags|BindingFlags.DeclaredOnly).Where(f=>!f.IsStatic &&
                         (Accept(f.FieldType) || f.FieldType.IsInterface || f.FieldType==typeof(object))).ToArray();
                foreach(var f in fields) Add(f.GetValue(x),path+"."+f.Name,depth+1);
            }
        }
        Emit("retainers",new {count=seen.Count,paths=paths.Order().Take(60).ToArray()});
    }
    static void Clear()
    {
        var begin=Now;
        Rules.EndGame();
        // Unload removes entities after EndGame's last event flush.
        int pending=Rules.EntityEventManager.Events.Count;
        Rules.EntityEventManager.Clear();
        // This manager stores the removed Level. StartGame creates a new one for each sandbox.
        typeof(GameServer).GetField("traitorManager",Flags).SetValue(Rules,null);
        GameMain.GameSession=null;
        Entity.Spawner=null;
        foreach(CoroutineHandle h in Coroutines.Cast<CoroutineHandle>().ToArray()) CoroutineManager.StopCoroutines(h);
        CoroutineManager.Update(false,Dt);
        CrossThread.ProcessTasks();
        DropScratch();
        if(dev) Retainers();
        GC.Collect(); GC.WaitForPendingFinalizers(); GC.Collect();
        int seats=((IDictionary)bridge.GetField("seats",Flags).GetValue(null)).Count;
        Emit("clear",new {pending,seconds=Now-begin,entities=Entity.EntityCount,items=Item.ItemList.Count,characters=Character.CharacterList.Count,
            subs=Submarine.Loaded.Count,level=Level.Loaded!=null,bodies=PhysicsBody.ActiveBodyList.Count,coroutines=Coroutines.Count,
            events=Rules.EntityEventManager.Events.Count,seats,old=Old.Select(x=>x.IsAlive).ToArray(),bytes=GC.GetTotalMemory(false),
            errors=Errors.Select(Digest).ToArray(),started=Started.GetValue(Rules),peer=Peer.GetValue(Rules),clients=Rules.ConnectedClients.Count});
        Need(!Rules.GameStarted && Level.Loaded==null && Character.CharacterList.Count==0 && Entity.EntityCount==0 &&
             Item.ItemList.Count==0 && Submarine.Loaded.Count==0 && seats==0 && PhysicsBody.ActiveBodyList.Count==0 &&
             Rules.EntityEventManager.Events.Count==0 && Coroutines.Count==0 && Errors.Count==0,"residual state");
        Offline();
    }
    static int Main(string[] args)
    {
        try {
            Need(args.Length==1 && new[]{"dev1","dev2","formal","repeat"}.Contains(args[0]),"run mode");
            dev=args[0].StartsWith("dev"); limit=dev?300:2*(5400+536);
            using var doc=JsonDocument.Parse(File.ReadAllBytes("jobs.json"));
            Boot();
            foreach(var job in doc.RootElement.EnumerateArray()) {
                if(dev && (job.GetProperty("seed").GetInt32()==27255)!=(args[0]=="dev1")) continue;
                Play(job);
                Clear();
            }
            if(args[0]=="dev1") {
                // Exercise reload without a second match or action trace. Count every warm-up step.
                deadline=180;
                Reset(doc.RootElement[1]);
                Step(Math.Min(5,limit-worlds));
                GC.Collect(); GC.WaitForPendingFinalizers(); GC.Collect();
                Emit("reload",new {old=Old.Select(x=>x.IsAlive).ToArray()});
                Clear();
            }
            GC.Collect(); GC.WaitForPendingFinalizers(); GC.Collect();
            Emit("done",new {dev,elapsed=Now,worlds,old=Old.Select(x=>x.IsAlive).ToArray()});
            return 0;
        } catch(Exception e) {
            Console.Error.WriteLine(e);
            Emit("fault",new {error=e.GetType().Name,detail=e.Message.Split('\n')[0],stack=e.StackTrace});
            return 1;
        }
    }
}
