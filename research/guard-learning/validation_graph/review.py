"""G1 verifier. Modes never launch a game or update a model. See README.md."""
import argparse
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from challenge import checks, counterfactuals, vectors
from host import compile_run, verify_host
from legacy import ARCHIVE, digest
from reference import check_spec, forward, match, model, require, same, strict
from stream import index_runtime, follow

MODEL="2bec95e1b172dfed03bc45cfe7858a90d8e2e991ee47c984982516fa40942688"
ARCH="1b2919e0150b420b500c4faf80de7e8e47be9b3fd46d97f9e3e56d027302cccd"
DESIGN="2f644dd4d252f4cc386be78b1aaac775237dd40588804347f3262ab152c76e0c"
SOURCE=HERE.parent/"intent_graph"
TRAINING="6c56865e1a6525a2f913f8c9e7a404e8ab293718c831e90a75c0ca91c5ece864"
GRAPH_MODEL="f821a45fa1c7b5f3629594e1fe33ad2a7b1b353e6647f104208a4fc43e2d4f00"
CASES="listen safety blocked contact incap invalid removed entry inside_invalid timeout final expire death multi clue stall stall_clue empty zero memory".split()


def provenance(path):
    data=path.read_bytes()
    require(digest(data)==TRAINING,"training source")
    with ZipFile(BytesIO(data)) as z:
        receipt=strict(z.read("receipt.json"))
        pins=receipt["sha256"]
        require(len(z.namelist())==len(pins)+1 and set(z.namelist())==set(pins)|{"receipt.json"},
                "training members")
        for member,pin in pins.items():
            require(digest(z.read(member))==pin,"training member "+member)
        for f in ("model.json","architecture.json","network.py","initialize.py","requirements.txt",
                  "TRAINING.md","test_training.py"):
            require((SOURCE/f).read_bytes()==z.read(f),"trained source "+f)
        require(receipt["model"]==MODEL and not receipt["native"] and receipt["cut"]==317 and
                receipt["steps"]==960 and receipt["status"]=="REPRODUCED","training receipt")
        for name,index in (("partial",317),("full",960)):
            fit=strict(z.read(name+"/fit.json"))
            require(fit["steps"]==index and fit["params"]==62482 and
                    fit["sha256"]==pins["model.json" if name=="full" else "partial/model.json"] and
                    fit["checkpoint"]==pins[name+"/checkpoint.pt"] and
                    all(pins[k]==v for k,v in fit["source"].items()),"training chain")
    return TRAINING


def csharp_forward(tmp,raw,w,probes):
    frozen=(SOURCE/"GraphModel.cs").read_bytes()
    require(digest(frozen)==GRAPH_MODEL,"compiled graph source")
    code=frozen.decode()
    source="using System;using System.Linq;using System.Text;using System.Text.Json;using System.Security.Cryptography;\n"+code
    (tmp/"model.json").write_bytes(raw)
    rows=[]
    expected=[]
    for ob,old in probes:
        y=forward(w,ob,old)
        expected.append(y)
        rows.append(dict(x=ob["x"],links=ob["links"],scene=ob["scene"],extra=y["extra"],old=old))
    out=compile_run(tmp,{"GraphModel.cs":source,"Vectors.cs":(HERE/"Vectors.cs").read_text()},
                    rows,["model.json",MODEL])
    require(len(out)==len(expected),"forward count")
    error=0.
    for (ob,_),target,line in zip(probes,expected,out):
        candidate=strict(line)
        for key in ("after","nodes","scores","value","fused"):
            error=max(error,match(candidate[key],target["allScores" if key=="scores" else key],key))
        options=[] if ob["goal"] is None else [(candidate["scores"][ob["goal"]],None)]
        for j,t in enumerate(ob["legal"]):
            if ob["mask"][j]:
                options.append((candidate["scores"][ob["ids"].index(t)],j))
        selected=max(options,key=lambda pair:pair[0])[1] if options else -1
        require(same(selected,target["index"]),"cross-language actor")
    return dict(cases=len(probes),maxAbs=error)


def by_file(z,mode,name):
    prefix=f"evidence/{mode}/{name}/"
    return {p[len(prefix):]:z.read(p) for p in z.namelist() if p.startswith(prefix) and not p.endswith("/")}


def entries(files,name):
    return list(map(strict,files.get(name+".jsonl",b"").splitlines()))


def one(w,case,mode,files):
    graph,trace,runtime=[entries(files,key) for key in ("graph","trace","runtime")]
    game="bcl_"+case
    actors={"h0":31,"h1":52}
    require(all(r["episode"]==game for r in runtime),"runtime episode")
    require(all(g["seat"] in actors for g in graph),"unknown seat")
    require(same([t["data"] for t in trace if t["kind"]=="graph"],graph),"trace journal")
    calls,seen=index_runtime(runtime,game,actors)
    counts=Counter()
    worst=max(follow(w,game,s,actor,mode,[g for g in graph if g["seat"]==s],
                   calls,seen,counts) for s,actor in actors.items())
    # Cross-channel order is anchored to the actual selector, not the order of two file flushes.
    active=mode=="active"
    ranks=[r["data"] for r in runtime if r["channel"]=="route_inputs"]
    decisions=[e["data"] for e in entries(files,"events") if e["kind"]=="choice"]
    requests=[e["data"] for e in trace if e["kind"]=="evaluate"]
    require([r["wire"] for r in ranks]==[q["wire"] for q in requests],"wire changed at selector")
    physical=Counter((e["data"]["tick"],"h"+str(e["data"]["who"]),e["data"]["goal"])
                     for e in trace if e["kind"]=="native")
    seeks=Counter((g["frame"],g["seat"],g["data"]["goal"]) for g in graph
                  if g["kind"] in ("seek","unbound_seek") and g["data"]["sent"])
    require(physical==seeks, "steering")
    counts["steeringCallbacks"]=sum(physical.values())
    points=[p for p in entries(files,"point") if p["kind"]=="choice"]
    commits=[g for g in graph if g["kind"]=="commit"]
    require(len(commits)==len(points), "points")
    for g,p in zip(commits,points):
        t=g["data"]["task"]
        require(same([g[k] for k in ("game","actor","seat","frame","seq")],
                     [p[k] for k in ("game","actor","seat","frame","seq")]) and
                same([t["binding"],t["goal"],t["original"],t["point"]],
                     [p["data"]["binding"],p["goal"],p["data"]["original"],p["data"]["selected"]]),
                "point binding")
    # In these hand-built fixtures all representative rooms in the rank domain are available.
    # Do not use this simplification on live dynamically removed rooms.
    for g in graph:
        if g["kind"]=="observation":
            d=g["data"]
            expected=[not d["canKeep"] or (d["dest"]!=d["at"] and d["ids"][d["dest"]]!=room)
                      for room in d["legal"]]
            require(same(expected,d["mask"]),"fixture mask")
    phases=[]
    for row in trace:
        k=row["kind"]
        if k=="graph" and row["data"]["kind"]=="rank_bind":
            phases.append("bind")
        if k in ("evaluate","proposal","choice"):
            phases.append(k)
        if k=="proposal":
            require((row["data"]["sample"] is None)==active,"draw authority")
    require(phases==((["bind"] if active else [])+["evaluate","proposal","choice"])*len(ranks) and
            len(decisions)==len(ranks),"dispatch order")
    require(same([r["data"] for r in trace if r["kind"]=="choice"],decisions),"choice journal")
    for no,(rank,reply) in enumerate(zip(ranks,decisions),1):
        c=strict(rank["wire"])["context"]
        t={k:c[k] for k in ("game","seat","seq","frame","call")}
        t["binding"]=rank["binding"]
        require(reply["n"]==no and same(t,reply["ticket"]) and
                (reply["source"]=="graph")==active,"selector identity")
        legal=c["legal"]
        require(type(reply["index"]) is int and (0<=reply["index"]<len(legal) if legal else reply["index"]==-1)
                and reply["target"]==(legal[reply["index"]] if legal else 0),"selector target")
        require(reply["target"]==next(a["rank"] for a in calls.values() if a.get("binding")==rank["binding"]),
                "recorded result")
    counts["parentDraws"]=0 if active else len(ranks)
    return counts,worst


def mutate(w,files):
    """Change one source fact at a time. Mirror the modified journal in trace to avoid trivial failures."""
    tests={}
    for name,kind,key in (("memory","observation","before"),("late receipt","observation","delivered"),
                          ("region","observation","extra"),("node","observation","x"),
                          ("scene","observation","scene"),("hidden","proposal","after"),
                          ("score","proposal","scores"),("fusion","proposal","fused"),("critic","proposal","value"),
                          ("stale proposal","rank_bind","proposal"),("wrong recipient","rank_bind","actor"),
                          ("source","rank_bind","source"),("order","rank_bind","legal"),
                          ("wrong choice","proposal","goal"),("deadline","commit","task")):
        cells=entries(files,"trace")
        entry=next(e["data"] for e in cells if e["kind"]=="graph" and e["data"]["kind"]==kind)
        d=entry["data"]
        if key=="actor": entry[key]+=1
        elif key=="x": d[key][0][0]+=.25
        elif key=="delivered": d[key]=971
        elif key=="source": d[key]="parent"
        elif key=="legal": d[key].reverse()
        elif key=="task": d[key]["deadline"]+=10.
        elif isinstance(d[key],list): d[key][0]+=.25
        else: d[key]+=1
        def encode(seq):
            return b"".join(json.dumps(x).encode()+b"\n" for x in seq)
        changed=dict(files)
        changed["trace.jsonl"]=encode(cells)
        changed["graph.jsonl"]=encode(t["data"] for t in cells if t["kind"]=="graph")
        try:
            one(w,"multi","active",changed)
        except ValueError as exc:
            tests[name]=str(exc)
        else:
            raise ValueError("accepted mutation "+name)
    return tests


def artifact(w,path,pin):
    b=path.read_bytes()
    require(digest(b)==pin,"engineering package")
    totals={"active":Counter(),"shadow":Counter()}
    error=0.
    with ZipFile(BytesIO(b)) as z:
        require(len(z.namelist())==len(set(z.namelist())),"duplicate member")
        report=strict(z.read("evidence/report.json"))
        require(report["model"]==MODEL and report["engineStarts"]==0 and report["status"]=="BCL_ONLY","BCL scope")
        required=set("GraphModel.cs GraphNavigation.cs GraphTasks.cs GraphBinding.cs project.py build.py Fixture.cs check_graph.py architecture.json model.json DESIGN.md".split())
        require(set(report["source"])==required, "source list")
        for name in sorted(required):
            require(digest((SOURCE/name).read_bytes())==report["source"][name],"drift "+name)
        for case in CASES:
            original=by_file(z,"original",case)
            for mode in ("off","shadow","active"):
                group=by_file(z,mode,case)
                require(group and original and "runtime.jsonl" in group,"missing fixture "+case)
                if mode!="active":
                    def raw(obj):
                        return {k:v for k,v in obj.items() if k not in ("trace.jsonl","graph.jsonl")}
                    require(raw(group)==raw(original),"parent files")
                    require(same([t for t in entries(group,"trace") if t["kind"]!="graph"],
                                 entries(original,"trace")), "parent trace")
                if mode=="off":
                    require(not entries(group,"graph"),"disabled graph")
                    continue
                try:
                    stats,err=one(w,case,mode,group)
                except Exception as e:
                    raise ValueError((case,mode,str(e))) from e
                totals[mode].update(stats)
                error=max(error,err)
        denied=mutate(w,by_file(z,"active","multi"))
    a=totals["active"]
    require(all(a[k]>0 for k in ("keep","seek","listenKept","previous","commit","rank_bind","empty","end")),
            "coverage")
    return dict(engineering=pin,cases=len(CASES),totals=totals,maxAbs=error,denied=denied)


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--archive",type=Path,default=ARCHIVE)
    p.add_argument("--bcl",type=Path)
    p.add_argument("--training",type=Path)
    p.add_argument("--sha256")
    p.add_argument("--streams-only",action="store_true")
    args=p.parse_args()
    require(bool(args.bcl)==bool(args.sha256) and (not args.streams_only or args.bcl),"paired arguments")
    spec=(SOURCE/"architecture.json").read_bytes()
    require(digest(spec)==ARCH and digest((SOURCE/"DESIGN.md").read_bytes())==DESIGN,"design freeze")
    check_spec(strict(spec))
    raw=(SOURCE/"model.json").read_bytes()
    w=model(raw,MODEL)
    out=dict(schema="g1-review/1",model=MODEL,architecture=ARCH,scope="offline",nativeStarts=0,permission=False)
    if args.training:
        out["training"]=provenance(args.training)
    if args.bcl:
        out["stream"]=artifact(w,args.bcl,args.sha256)
    if not args.streams_only:
        witness=[]
        out["numerical"]=checks(w)
        out["history"]=counterfactuals(w,witness)
        require(witness and len(set(out["numerical"]["topology"]))==2,"action path")
        with tempfile.TemporaryDirectory() as tmp:
            out["host"]=verify_host(Path(tmp),raw,MODEL,args.archive)
        if args.bcl:
            with tempfile.TemporaryDirectory() as tmp:
                out["crossCheck"]=csharp_forward(Path(tmp),raw,w,vectors()+witness)
    print(json.dumps(out,sort_keys=True,separators=(",",":"),allow_nan=False))


if __name__=="__main__":
    main()
