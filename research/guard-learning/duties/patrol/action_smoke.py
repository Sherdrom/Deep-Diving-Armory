"""Isolated two-episode native smoke. Run from duties with -m patrol.action_smoke [--live]."""
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from xml.etree import ElementTree
from zipfile import ZipFile

from harness.action_rollout import assemble

D = Path(__file__).resolve().parents[1]
MOD = D.parents[2]
CODE = ".AssemblyCSharpSource/DDACsSource/SharedProject/SharedSource/EnemyAI"
SEEDS = (17162,17163)  # already observed N9 two-hunter development geometries
PORT = 32860


def stage(home):
    for name,digest in (("hunt-choices","0bf8331c5abfeb1a2310708f37f8204fe4d4ee4d8412b6da2d6baf35c61ae152"),
                        ("crew-opposition","896c6b612c45cc5cbe76f436da6ce0b35bfe583a0f621219a5b90afa9dc12c1c"),
                        ("station-survey","bea72e4a0536c6037add9b5ed37743b51c8273eabbaf8b810e98e5d35820e11b")):
        z = D/f"archives/{name}-native.zip"
        assert sha256(z.read_bytes()).hexdigest()==digest
        if name=="hunt-choices":
            with ZipFile(z) as frozen:
                for f in ("stage.py","prepare.py","build.sh"):
                    frozen.extract(f,home)
    subprocess.run([sys.executable,"-B",home/"stage.py"],cwd=MOD,check=True)


def instrument(home, out, extra=None):
    code = home/"source"/CODE
    assert code.resolve().is_relative_to(home) and home.parent==Path("/private/tmp")
    shutil.copyfile(D/"training/ActionExecutor.cs",code/"ActionExecutor.cs")
    bridge = (D/"training/PatrolBridge.cs.in").read_text()
    (code/"PatrolBridge.cs").write_text(bridge.replace("__OUTPUT__",str(out)))

    def patch(name,old,new):
        path = code/(name+".cs")
        src = path.read_text()
        if src.count(old)!=1:
            raise ValueError(f"Changed native seam in {name}: {old}")
        path.write_text(src.replace(old,new))

    patch("GuardSystem",'if (args is ["stage","begin"]', '''if (args is ["stage","actions",var tag] && stagedBots.TryGetValue(GameMain.GameSession,out var party))
            {
                PatrolBridge.Start(tag,party.Where(c=>(int)c.TeamID==0).OrderBy(c=>c.ID).ToArray());
                DebugConsole.NewMessage("DDAACTIONS "+tag);
                return;
            }
            if (args is ["stage","actionend"])
            {
                PatrolBridge.Stop(false);
                DebugConsole.NewMessage("DDAACTIONS ended");
                return;
            }
            if (args is ["stage","begin"]''')
    patch("GuardSystem","missionTable = null;\n        missionPatrol", "PatrolBridge.Stop(true);\n        missionTable = null;\n        missionPatrol")
    patch("PatrolRoute","ReadOnlySpan<float> w)", "ReadOnlySpan<float> w, System.Action<int>? option=null)")
    patch("PatrolRoute","double frontier = 0;", "option?.Invoke(room);\n            double frontier = 0;")
    patch("HunterPatrol",'''if (destination >= 0 && now >= deadline) memory!.Visit(destination,now);
        destination = memory!.Choose(room,map!.Links,map.Distance,now,actor.ID,weights);''',
    '''if (destination >= 0 && now >= deadline)
        {
            PatrolBridge.Expire(actor,map!.Rooms[destination].ID);
            memory!.Visit(destination,now);
        }
        var previous = PatrolBridge.BeforeDecision(actor);
        var legal = new List<int>();
        destination = memory!.Choose(room,map!.Links,map.Distance,now,actor.ID,weights,
            i => legal.Add(map.Rooms[i].ID));
        if (destination>=0) PatrolBridge.Decide(actor,map.Rooms[room].ID,map.Rooms[destination].ID,legal.ToArray(),previous);''')
    patch("GuardController","var movementDuty = Duty;", "PatrolBridge.Observe(guard);\n        var movementDuty = Duty;")
    patch("GuardController","if (next != Action)",'''bool ownPatrol = next == GuardAction.Patrol && movementDuty == Duty && Trial == null &&
            Duty?.Route?.Goal != null && Duty.Relay?.Inspecting != true && Station?.Busy != true &&
            Station?.Destination == null;
        if (urgent || !ownPatrol) PatrolBridge.Yield(guard,urgent ? "safety" : Visible != null ? "contact" :
            Station?.Busy == true || Station?.Destination != null ? "station" : "policy_change");
        if (next != Action)''')
    seek = '''if (ai.SteeringManager is IndoorsSteeringManager indoors)
            {
                indoors.SteeringSeek(sim, 1f, startNodeFilter: indoors.IsStartNodeOnCharactersSide,
                    checkVisiblity: false);
            }
            else { ai.SteeringManager.SteeringSeek(sim); }'''
    patch("GuardController",seek,'''void NativeSeek()
            {
                '''+seek+'''
            }
            if (ownPatrol && Duty!.Route!.Goal == destination)
                PatrolBridge.Seek(guard,patrolGoal,NativeSeek);
            else NativeSeek();''')
    if extra:
        extra(code,patch)
    subprocess.run(["bash",home/"build.sh",MOD.parent/"Vanilla-Components-Expanded","action"],cwd=MOD,check=True)

def lifecycle(test="ActionExecutor"):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"test.csproj").write_text("""<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>
        <OutputType>Exe</OutputType><TargetFramework>net8.0</TargetFramework><ImplicitUsings>enable</ImplicitUsings>
        <Nullable>enable</Nullable><NuGetAudit>false</NuGetAudit></PropertyGroup></Project>""")
        shutil.copyfile(D/"training/ActionExecutor.cs",root/"ActionExecutor.cs")
        if test!="ActionExecutor":
            shutil.copyfile(D/f"training/{test}.cs",root/f"{test}.cs")
        shutil.copyfile(D/f"tests/{test}.cs.in",root/"Program.cs")
        subprocess.run(["dotnet","build","--disable-build-servers","-c","Release","-v:q"],cwd=root,check=True)
        subprocess.run(["dotnet","--roll-forward","Major","bin/Release/net8.0/test.dll"],cwd=root,check=True)


def prepare(home):
    subprocess.run([sys.executable,"-B",home/"prepare.py"],cwd=MOD,check=True)
    settings = home/"game/serversettings.xml"
    tree = ElementTree.parse(settings)
    tree.getroot().attrib.update(port=str(PORT),queryport=str(PORT+1),password=secrets.token_hex(18))
    tree.write(settings,encoding="utf-8",xml_declaration=True)
    mod = home/"game/LocalMods/Deep-Diving-Armory"
    dll = mod/"bin/Mac/Server/Deep-Diving-ArmoryServer.dll"
    assert dll.resolve().is_relative_to(home) and not dll.samefile(MOD/dll.relative_to(mod))
    shutil.copyfile(home/"test/action-server.dll",dll)
    return mod/"research/guard-learning/duties"


def lines(path):
    return [json.loads(s) for s in path.read_bytes().splitlines()]


def record(path, value):
    with path.open("a",encoding="utf-8") as stream:
        print(json.dumps(value,allow_nan=False),file=stream)


def check(out, final=False):
    rows = lines(out/"actions.jsonl")
    teams = lines(out/"episodes.jsonl")
    closures = lines(out/"closure.jsonl")
    assert teams and len(teams)==len(closures)
    assert all("previousSeq" in r and "requests" in r for r in rows)
    assemble(teams, rows)
    for t,c in zip(teams,closures):
        assert t["actors"]==["h0","h1"]
        assert t["episode"]==c["episode"] and t["end"]==c["end"]==c["sampled"] and t["counts"]==c["counts"]
        assert t["truncated"]==(t["won"] is None) and (t["truncated"] or not (c["lost"] or c["fallbacks"]))
    if final:
        # Independent 30-frame referee snapshots are corroboration only. A short visit may be missed.
        records = lines(out/"referee.jsonl")
        assert len(records)==len(teams)
        hits = total = 0
        for t,ref in zip(teams,records):
            f=ref["fixture"]
            assert t["layout"]==f"{f['layout']}:{f['home']}:{f['target']}" and t["episode"].endswith("-"+str(ref["seed"]))
            assert t["end"]==ref["at90"]["ticks"] and (t["truncated"] or t["won"]==ref["at90"]["win"])
            for r in rows:
                if r["episode"]!=t["episode"] or r["outcome"]!="completed": continue
                poll=(r["end"]+29)//30*30
                snapshot=next(x for x in reversed(ref["movement"]) if x[0]<=poll)
                hits+=snapshot[1+t["actors"].index(r["actor"])]==r["target"]
                total+=1
        print("Next-poll confirmations",hits,"of",total)
    return len(rows)


def load_hunt(home):
    sys.path[:0]=[str(home/"test/crew"),str(home/"test/imports")]
    sys.argv.insert(1,str(D))
    import hunt
    assert hunt.MOD==MOD
    return hunt


def collect(home,out,trial=None,limits=None,configure=None):
    assert MOD==home/"game/LocalMods/Deep-Diving-Armory" and Path.cwd()==D
    assert home.parent==out.parent==Path("/private/tmp") and home.name.startswith("dda-action.")
    assert not (out/"episodes.jsonl").exists() and not (out/"actions.jsonl").exists()
    hunt=load_hunt(home)
    if configure: configure(hunt)
    a = ElementTree.parse(home/"game/serversettings.xml").getroot().attrib
    assert a["IsPublic"]==a["RequireAuthentication"]=="False" and a["enableupnp"]=="false" and a["password"]
    assert int(a["port"])==PORT and int(a["queryport"])==PORT+1
    for number in (PORT,PORT+1,PORT+2):
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM if number==PORT+2 else socket.SOCK_DGRAM) as sock:
            sock.bind(("0.0.0.0",number))
    os.environ.update(BAROTRAUMA_MCP_SERVER_PORT=str(PORT+2),BAROTRAUMA_MCP_SERVER_URL=f"http://127.0.0.1:{PORT+2}")
    dll = (MOD/"bin/Mac/Server/Deep-Diving-ArmoryServer.dll").read_bytes()
    assert dll==(home/"test/action-server.dll").read_bytes()
    hunt.wing.BUILD=sha256(dll).hexdigest()
    model=json.loads((home/"test/crew/weights.json").read_text())

    dispatch_end,step_end=limits or ((330,385) if trial else (155,220))
    class Server(hunt.TrialServer):
        active = False
        def command(self,c):
            if trial and c=="ddaai stage status" and not self.settled:
                for _ in range(3):
                    self.step(60)
                self.settled=True
            if c.startswith("ddaai stage release "):
                assert not self.active and c=="ddaai stage release 3"
                ack=super().command("ddaai stage actions "+self.episode+self.arm)
                assert ack.strip()=="DDAACTIONS "+self.episode,ack
                self.active=True
                self.frames=0
            return super().command(c)

        def step(self,n):
            if time.monotonic()-start>=step_end:
                raise TimeoutError("Shutdown reserve reached")
            super().step(n)
            if self.active:
                self.frames+=n

        def call(self,name,**args):
            if name=="end_round" and self.active:
                self.active=False
                try:
                    assert self.health()["clientCount"]==0
                    assert self.command("ddaai stage actionend").strip()=="DDAACTIONS ended"
                finally:
                    super().call(name,**args)
                return
            return super().call(name,**args)

    (out/"actions.jsonl").touch(exist_ok=False)
    start=time.monotonic()
    m=Server(MOD.parent/"BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
    owned=False
    try:
        assert not m.call("game_status").get("running")
        m.call("launch_game",wait_ready_seconds=60)
        owned=True
        m.wait_empty_lobby()
        print("Empty lobby",m.health()["pid"],hunt.wing.BUILD,flush=True)
        jobs = trial or [dict(seed=s,tag=str(s),mode="") for s in SEEDS]
        for job in jobs:
            if time.monotonic()-start>=dispatch_end: break
            m.wait_empty_lobby()
            seed=job["seed"]
            m.settled=False
            m.arm=" "+job["mode"] if trial else ""
            m.episode=f"{out.name}-{job['tag']}"
            f=hunt.opening(seed)
            assert f["hunters"]==2
            layout=f"{f['layout']}:{f['home']}:{f['target']}"
            print("Dispatch",m.episode,layout,time.monotonic()-start,flush=True)
            won=None
            try:
                r=hunt.play(m,seed,"station",model)
                record(out/"referee.jsonl",r)
                assert m.frames==r["at90"]["ticks"]
                won=hunt.verify(json.loads(json.dumps(r)),model,seeds=[j["seed"] for j in jobs])
                if "tier" in job:
                    assert all(f" N{job['tier']} " in a for a in r["actors"])
            finally:
                end=lines(out/"closure.jsonl")[-1]
                assert end["episode"]==m.episode and end["end"]==end["sampled"]==m.frames
                complete=won is not None and not end["lost"] and not end["fallbacks"]
                record(out/"episodes.jsonl",dict(episode=m.episode,layout=layout,actors=["h0","h1"],
                        end=m.frames,won=won if complete else None,truncated=not complete,counts=end["counts"]))
                print("End",end,"actions",check(out),flush=True)
            assert complete
    finally:
        hunt.close(m,owned)
        print("Wall",time.monotonic()-start,flush=True)


def main():
    if not __debug__: raise ValueError("Checks must be enabled")
    if sys.argv[1:2]==["--worker"]:
        return collect(*map(Path,sys.argv[2:]))
    if sys.argv[1:2]==["--check"]:
        print("Closed actions",check(Path(sys.argv[2]),final=True))
        return
    if sys.argv[1:] not in ([],["--live"]): raise ValueError("Use --live or --check DIRECTORY")
    lifecycle()
    if len(sys.argv)==1: return
    out=Path(tempfile.mkdtemp(prefix="dda-episodes.",dir="/private/tmp"))
    print("Evidence",out,flush=True)
    with tempfile.TemporaryDirectory(prefix="dda-action.",dir="/private/tmp") as work:
        home=Path(work)
        stage(home)
        instrument(home,out)
        duties=prepare(home)
        subprocess.run([sys.executable,"-B","-m","patrol.action_smoke","--worker",home,out],cwd=duties,check=True)


if __name__=="__main__":
    main()
