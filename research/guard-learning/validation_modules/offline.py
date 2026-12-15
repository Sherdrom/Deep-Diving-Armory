"""Read the frozen BCL tapes without executing or importing the delivery under review."""
from collections import Counter
from pathlib import Path
import json
import math
import sys
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from modules_reader import audit, review_game, eq, match, require, fields, strict, pinned, local_points, NAMES

G = HERE.parent
ZIP = "05b89d884e41bb497e8ffb2ab6f91ff0817d9f482383392576d5b9a65034c968"
POINT = "70de7da2d539fdbcc36a3c219bcb51de5e437bcfefec2bceb16e90f756b87a53"
MODES = ["active","shadow","off","baseline"]+NAMES


def inputs(z,case,mode):
    def read(k):
        name = f"evidence/{mode}/{case}/{k}.jsonl"
        return list(map(strict,z.read(name).splitlines())) if name in z.NameToInfo else []
    return dict(game="bcl_"+case, mode=mode, actors=[31,52], records=None,
                g1=(G/"intent_graph/model.json").read_bytes(), g2=(G/"intent_modules/model.json").read_bytes(),
                **{k:read(k) for k in "graph modules joint runtime point intent events".split()}),read("trace")


def host(data):
    # Shape-only adaptation of the original rank stream to exercise the sealed entry point.
    out = []
    events = data["events"]
    labels = [(i,r) for i,r in enumerate(events,1) if r["kind"]=="choice"]
    for j,w in enumerate(data["runtime"],1):
        if w["channel"]=="route_inputs":
            q,r = labels[len(out)]
            a = r["data"]
            record = strict(w["data"]["wire"])["context"]
            out.append(dict(ticket=a["ticket"], counter=None, sample=None, source=a["source"], input=j,
                            proposal=q-1, choice=q, actual=a["target"], legal=record["legal"]))
    return out


def controls(z,case):
    def streams(m):
        root = f"evidence/{m}/{case}/"
        return {f[len(root):]:z.read(f) for f in z.namelist()
                if f.startswith(root) and f[len(root):] not in ("joint.jsonl","modules.jsonl")}
    ref = streams("baseline")
    require(ref==streams("shadow")==streams("off"),"shadow changed base stream")


def check_trace(data,trace,old):
    def log(kind):
        return [r["data"] for r in trace if r["kind"]==kind]
    eq(log("graph"),data["graph"],"BCL graph")
    eq([r["wire"] for r in log("evaluate")],
       [r["data"]["wire"] for r in data["runtime"] if r["channel"]=="route_inputs"],"BCL wire")
    eq([r for r in trace if r["kind"] in ("binding","proposal","choice","drained")],data["events"],"port")
    for i,r in enumerate(trace):
        if r["kind"]=="evaluate":
            eq([trace[i-1]["data"]["kind"],trace[i+1]["kind"],trace[i+2]["kind"]],
               ["rank_bind","proposal","choice"],"selector order")
    if data["mode"] in ("state","active","shadow"):
        # A native query can be short-circuited by the original AI before G2 is consulted.
        gait = log("gait")
        for r in data["modules"]:
            if r["kind"]=="query":
                expected = dict(ID=r["actor"],tick=r["frame"],run=r["data"]["returned"])
                require(expected in gait, "gait callback")
                gait.remove(expected)
    tries = log("try")
    for r in data["modules"]:
        if r["kind"]=="result":
            action = dict(actor=r["actor"],item=r["data"]["ladder"],accepted=r["data"]["accepted"])
            require(action in tries,"no external interaction")
            tries.remove(action)
    # The old point score must still use the original resume vector, even if G2 overrides it.
    intent = {(r["seat"],r["call"]):r["h"] for r in data["intent"]}
    target = {}
    for r in data["point"]:
        if r["kind"]!="choice":
            continue
        d = r["data"]
        ids,rows = local_points(d,r["goal"])
        scores = []
        for row in rows:
            x = row+intent[r["seat"],d["call"]]
            y = [math.tanh(old[192+j]+math.fsum(a*b for a,b in zip(old[24*j:24*j+24],x))) for j in range(8)]
            scores.append(math.fsum(a*b for a,b in zip(old[200:],y)))
        match(d["scores"],scores,"old scores")
        eq(d["selected"],ids[scores.index(max(scores))] if scores else None,"old spatial argmax")
        target[r["seat"],r["seq"]] = d
    actual = log("native")
    seeks = [r for r in data["graph"] if r["kind"]=="seek" and r["data"]["sent"]]
    require(len(actual)==len(seeks),"movement count")
    for r,v in zip(seeks,actual):
        d = r["data"]
        fields(v,"movement",tick=r["frame"],who=int(r["seat"][1]),goal=d["goal"])
        g = target[r["seat"],r["seq"]]
        p = next(n for n in g["graph"] if n["id"]==d["point"])
        match([v["x"],v["y"]],[g["cx"]+p["x"],g["cy"]+p["y"]],"destination")


def failures(z):
    checks = [
        ("geometry","point","taskId",1,"prepare before commit"),
        ("geometry","point","data.rankSeq",2,"missing rank"),
        ("geometry","point","data.choice",1,"point control"),
        ("geometry","point","data.binding","bad","point binding"),
        ("fit","query","data.score",1,"score state"),
        ("fit","query","data.local",[],"local state"),
        ("fit","query","data.returned",False,"gait"),
        ("fit","successor","data.trigger",7,"result anchor"),
        ("fit","successor","frame",1,"successor"),
        ("fit","successor","data.sourceProposal",8,"result anchor"),
        ("fit","query","graphEvent",1,"order and owner"),
        ("fit","query","actor",52,"order and owner"),
        ("fit","query","ordinal",100,"order and owner"),
        ("fit","query","proposal",11,"task and proposal"),
        ("radio","receive","data.sender","h1","receipt identity"),
        ("radio","receive","data.message",2,"message"),
        ("radio","receive","data.goal",99,"unrequested claim"),
        ("radio","sent","data.accepted",0,"broadcast completion"),
        ("ladder_climbed","ladder","data.apply",False,"interaction"),
        ("ladder_climbed","result","data.request",0,"interaction request"),
        ("geometry","point","data.applied",True,"point control","shadow"),
        ("fit","query","data.added",True,"gait","shadow"),
    ]
    rejects = []
    for case,kind,field,value,reason,*mode in checks:
        data,_ = inputs(z,case,mode[0] if mode else "active")
        data["records"] = host(data)
        for stream in ("modules","joint"):
            r = next(x for x in data[stream] if x.get("module") and x["kind"]==kind)
            path = field.split(".")
            for key in path[:-1]:
                r = r[key]
            r[path[-1]]=value
        try:
            review_game(**data)
        except KeyError as ex:
            if reason!="missing rank" or ex.args!=(("h0",2),):
                raise
            rejects.append([case,kind,field,reason])
            continue
        except ValueError as ex:
            require(str(ex)==reason, "wrong rejection "+str(ex))
            rejects.append([case,kind,field,reason])
            continue
        raise ValueError("missed "+field)
    return rejects


def main(path):
    pinned(path.read_bytes(),ZIP)
    point = strict(pinned((G/"spatial_move/model.json").read_bytes(),POINT))
    with zipfile.ZipFile(path) as z:
        require(z.testzip() is None and len(z.namelist())==len(set(z.namelist())), "archive")
        report = strict(z.read("evidence/report.json"))
        names = sorted(report["scenarios"])
        require(len(set(names))==len(names)==40, "scenarios")
        for case in names:
            controls(z,case)
        output = {}
        for mode in MODES:
            g,h = Counter(),Counter()
            left=right=0.
            for case in names:
                data,trace = inputs(z,case,mode)
                try:
                    check_trace(data,trace,point["weights"])
                    if mode in ("shadow","active"):
                        data["records"] = host(data)
                        result = review_game(**data)
                    else:
                        result = audit(**data)
                except Exception as e:
                    raise ValueError((case,mode)) from e
                g.update(result["graph"])
                h.update(result["heads"])
                left=max(left,result["maxG1"])
                right=max(right,result["maxG2"])
            fields(report["counts"][mode],"report",calls=g["enter"],binds=g["rank_bind"],
                   tasks=g["commit"],feedback=g["previous"],parentDraws=0,
                   scores={k:h["scalars."+k] for k in NAMES if h["scalars."+k]})
            output[mode]=dict(graph=g,modules=h,maxG1=left,maxG2=right)
        return dict(source=ZIP,cases=names,review=output,rejected=failures(z),status="PASS_BCL_ONLY")


if __name__=="__main__":
    print(json.dumps(main(Path(sys.argv[1])),sort_keys=True,separators=(",",":"),allow_nan=False))
