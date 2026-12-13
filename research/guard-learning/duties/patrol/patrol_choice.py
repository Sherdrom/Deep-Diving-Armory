"""Offline preflight by default. Only --live launches the pre-registered block."""
import gzip
from hashlib import sha256
import json
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import time
from xml.etree import ElementTree
from zipfile import ZipFile

from harness import maps
from patrol import action_smoke as smoke, route_native

D = smoke.D
PLAN = D/"studies/patrol-choice-protocol.md"
DESIGN = "eb6d071ef1e35979b2b93258042f886efd61d0d87b83f2ea1d30fa3df1dc8b49"
VERSION = "n9-horizontal-v1"
GROUPS = (17162,17163,17167,0)
TARGETS = {17162:(486,142),17163:(71,371),17167:(94,126)}
SEED = 9282204


def schedule():
    rng = random.Random(SEED)
    blocks = {}
    for group in GROUPS:
        labels = list("AABB")
        rng.shuffle(labels)
        blocks[group]="".join(labels)
    assert list(blocks.values())==["ABAB","BAAB","AABB","BABA"]
    for i in range(4):
        for group in (17162,17163,0,17167):
            labels = blocks[group]
            suffix = labels[i:]
            seed = group or 17162
            yield dict(group=group,seed=seed,tag=f"{'real' if group else 'sham'}-{i+1}-{seed}",
                       label=labels[i],mode=labels[i] if group else "N",version=VERSION,
                       randomSeed=SEED,mechanism="shuffle_AABB_without_replacement",
                       marginal=0.5,remainingA=suffix.count("A"),remaining=len(suffix),
                       conditional=suffix.count(labels[i])/len(suffix))


def geography():
    """Two independent sources for the authored graph. Never give the policy the fixture."""
    from patrol import waypoint_clock
    graphs = waypoint_clock.graphs()
    result = {}
    for seed in TARGETS:
        f = route_native.opening(seed)
        layout = f["layout"]
        graph, centres = graphs[layout]
        ids, nodes = maps.waypoints(layout,centered=True)
        edges = maps.rooms(layout,centered=True)
        authored = {ids[i]:sorted(ids[j] for j in links) for i,links in enumerate(edges)
                    if any(n[0]==i for n in nodes.values())}
        native = {h:set() for h,_,_ in graph.values() if h}
        for room,_,neighbors in graph.values():
            for next_id in neighbors:
                other = graph[next_id][0]
                if other and room and other!=room:
                    native[room].add(other)
                    native[other].add(room)
        assert authored=={k:sorted(v) for k,v in native.items()}
        with gzip.open(maps.ROOT/(layout+".sub")) as fh:
            rects={int(x.get("ID")):list(map(int,x.get("rect").split(",")))
                   for x in ElementTree.parse(fh).getroot().findall("Hull")}
        rooms=sorted(authored)
        start=f["home"]
        reachable={start}
        for _ in range(6):
            reachable.update(*(native[k] for k in list(reachable)))
        result[seed]=dict(fixture=f,rooms=rooms,edges=[[rooms.index(x) for x in authored[k]] for k in rooms],
                          x=[centres[k][0] for k in rooms],rects=rects,
                          legal=sorted(reachable-{start}),neighbors=authored[start])
    return result


def instrument(code,patch):
    for name in ("PatrolChoice.cs","ChoiceBridge.cs.in"):
        shutil.copyfile(D/"training"/name,code/name.removesuffix(".in"))
    patch("GuardSystem",'["stage","actions",var tag]', '["stage","actions",var tag,var arm]')
    patch("GuardSystem",'DebugConsole.NewMessage("DDAACTIONS "+tag);',
          'PatrolBridge.Arm(arm,party.ToArray());\n                DebugConsole.NewMessage("DDAACTIONS "+tag);')
    patch("PatrolBridge","static class PatrolBridge","static partial class PatrolBridge")
    patch("PatrolBridge","sampled=frame;", "sampled=frame; Sample();")
    patch("PatrolBridge","seats.Clear();","EndTrace(); seats.Clear();")
    patch("GuardController","PatrolBridge.Observe(guard);",
          "PatrolBridge.Context(guard,Cue,Visible!=null,Action,environmentalEmergency);\n        PatrolBridge.Observe(guard);")
    patch("GuardController","if (urgent || !ownPatrol) PatrolBridge.Yield",
          "if (urgent || !ownPatrol) PatrolBridge.Successor(guard,next,urgent);\n        if (urgent || !ownPatrol) PatrolBridge.Yield")
    patch("PatrolRoute","System.Action<int>? option","System.Action<int,double>? option")
    patch("PatrolRoute","option?.Invoke(room);","")
    patch("PatrolRoute","if (score > bestScore)","option?.Invoke(room,score);\n            if (score > bestScore)")
    patch("HunterPatrol","var legal = new List<int>();","var legal = new List<int>(); var scores = new List<double>();")
    patch("HunterPatrol","i => legal.Add(map.Rooms[i].ID));",'''(i,score) => { legal.Add(map.Rooms[i].ID); scores.Add(score); });
        int X(int i) => map.Rooms[i].Rect.X+map.Rooms[i].Rect.Width/2;
        var adjacent=map.Links[room].Select(i=>new PatrolChoice.Neighbor(map.Rooms[i].ID,X(i))).ToArray();
        int selected=PatrolBridge.Rank(actor,destination<0 ? 0 : map.Rooms[destination].ID,
            map.Rooms[room].ID,X(room),legal.ToArray(),scores,adjacent,received,previous);
        if (destination>=0 && selected!=map.Rooms[destination].ID)
            destination=Array.FindIndex(map.Rooms,h=>h.ID==selected);''')

def preflight(home,seeds=TARGETS):
    from harness.action_rollout import assemble
    from itertools import permutations
    from fractions import Fraction
    from math import prod
    assert sha256(PLAN.read_bytes()).hexdigest()==DESIGN
    for order in set(permutations("AABB")):
        assert prod(Fraction(order[i:].count(k),4-i) for i,k in enumerate(order))==Fraction(1,6)
    jobs=list(schedule())
    assert len(set(j["tag"] for j in jobs))==len(jobs)==16
    old=Path.home()/"Library/Application Support/Deep-Diving-Armory/ResearchArchives/action-feedback-20261213-01uai2uz.zip"
    assert sha256(old.read_bytes()).hexdigest()=="cf483391b0f838aa027d3d16deab2ae9f873c30e4a7ae3443764e88a67701003"
    with ZipFile(old) as z:
        def load(name): return list(map(json.loads,z.read(name+".jsonl").splitlines()))
        raw = load("actions")
        episodes=assemble(load("episodes"),raw)
        assert len(episodes)==2 and all(t.complete for t in episodes)
        refs={r["seed"]:r for r in load("referee")}
    with ZipFile(D/"archives/crew-opposition-native.zip") as z:
        refs[17167],=[r for r in map(json.loads,z.read("hunt.jsonl").splitlines())
                      if r["seed"]==17167 and r["arm"]=="station"]
    cases=[]
    for seed,g in geography().items():
        if seed not in seeds: continue
        ref=refs[seed]
        assert ref["fixture"]==g["fixture"] and all(" N9 " in x for x in ref["actors"])
        old_first=[r for r in raw if r["episode"].endswith("-"+str(seed)) and r["actor"]=="h0" and r["seq"]==1]
        if seed!=17167:
            first,=old_first
            assert first["legal"]==g["legal"] and first["previousSeq"] is None and first["origin"]==ref["fixture"]["home"]
        cases.append(dict(seed=seed,home=ref["fixture"]["home"],salt=ref["hunters"][0],
                          expected=old_first[0]["target"] if old_first else 0,
                          left=TARGETS[seed][0],right=TARGETS[seed][1],
                          **{k:g[k] for k in ("rooms","legal","x","edges")}))
    root=home/"offline"
    root.mkdir()
    (root/"trial.csproj").write_text("""<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>
    <OutputType>Exe</OutputType><TargetFramework>net8.0</TargetFramework><ImplicitUsings>enable</ImplicitUsings>
    <Nullable>enable</Nullable><NuGetAudit>false</NuGetAudit></PropertyGroup></Project>""")
    (root/"cases.json").write_text(json.dumps(cases))
    shutil.copyfile(D/"route-v6.json",root/"weights.json")
    shutil.copyfile(D/"tests/PatrolChoice.cs.in",root/"Program.cs")
    for n in ("PatrolChoice.cs","PatrolRoute.cs"):
        shutil.copyfile(home/"source"/smoke.CODE/n,root/n)
    subprocess.run(["dotnet","build","-c","Release","--disable-build-servers","-v:q"],cwd=root,check=True)
    subprocess.run(["dotnet","--roll-forward","Major","bin/Release/net8.0/trial.dll"],cwd=root,check=True)
    ranked=smoke.lines(root/"ranked.jsonl")
    assert len(ranked)==len(seeds)
    print("First decisions",[(r["Seed"],r["original"],r["Left"],r["Right"],len(r["legal"])) for r in ranked],flush=True)
    return ranked


def run(live,study=None,prefix="dda-choice."):
    study=study or sys.modules[__name__]
    smoke.lifecycle()
    with tempfile.TemporaryDirectory(prefix="dda-action.",dir="/private/tmp") as work:
        home=Path(work)
        out=Path(tempfile.mkdtemp(prefix=prefix,dir="/private/tmp")) if live else home
        print("Output",out,flush=True)
        smoke.stage(home)
        smoke.instrument(home,out,study.instrument)
        evidence=dict(protocol=study.DESIGN,ranked=study.preflight(home),jobs=list(study.schedule()),
                      build=sha256((home/"test/action-server.dll").read_bytes()).hexdigest())
        if not live: return
        (out/"design.json").write_text(json.dumps(evidence,indent=2)+"\n")
        protocol=study.protocol() if hasattr(study,"protocol") else study.PLAN.read_bytes()
        assert sha256(protocol).hexdigest()==study.DESIGN
        (out/"protocol.md").write_bytes(protocol)
        duties=smoke.prepare(home)
        start=time.monotonic()
        with (out/"launch.log").open("x") as log:
            proc=subprocess.run([sys.executable,"-B","-m",study.__spec__.name,"--worker",home,out],
                                cwd=duties,stdout=log,stderr=subprocess.STDOUT)
    seconds=time.monotonic()-start
    smoke.record(out/"wall.jsonl",dict(includingCleanup=seconds,status=proc.returncode))
    print("Wall including cleanup",seconds,flush=True)
    proc.check_returncode()


if __name__=="__main__":
    if not __debug__: raise ValueError("Checks must be enabled")
    if sys.argv[1:2]==["--worker"]:
        smoke.collect(*map(Path,sys.argv[2:]),trial=list(schedule()))
    elif sys.argv[1:] in ([],["--live"]):
        run(bool(sys.argv[1:]))
    else: raise ValueError("Expected --live or no argument")
