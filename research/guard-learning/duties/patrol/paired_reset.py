"""Verify both fresh and reused pairs, including the time lost on a failed reset."""
from argparse import ArgumentParser
import json
from math import isfinite
from statistics import median
from time import monotonic
from zipfile import ZipFile

from patrol import duet, native_projection as projection, quiet_reset

BUILD = "5179452a2d58c1574fe0b1823d9f8986cedd83698cfe6299e036f6b9ca3e3e8b"


def protocol():
    for i in range(4):
        for j in range(2):
            for n,mode in enumerate(("reuse","fresh") if i<2 else ("fresh","reuse")):
                yield i,2*j+n,23820+2*i+j,(i+2*j)%4,mode


def rounds(row,k):
    runs,tracks = row["rounds"],row["tracks"]
    if (len(tracks)!=2 or len(runs) not in (1,2) or row["load"]!=sum(x["load"] for x in runs)
            or not 0<=row["wall"]-sum(x["wall"] for x in runs)<.1):
        raise ValueError("Incomplete time or pair")
    first = runs[0]["reset"]
    if (bool(first)!=(row["mode"]=="reuse") or
            (len(runs)==1)!=bool(first and first["ready"]) or
            any(part["reset"] is not None for part in runs[1:])):
        raise ValueError("Unexpected reuse or missing reload")
    for i,part in enumerate(runs):
        if part["index"]!=i or part["count"]!=3-len(runs) or min(part["ending"],part["empty"])<=0:
            raise ValueError("Unexpected segment order")
        group = tracks[i:i+part["count"]]
        reset = part["reset"]
        duet.check_scene(dict(row,**part,tracks=group,resets=[reset] if reset else []),BUILD,k)
        cost = sum(x["seconds"] for x in group)+sum(part[p] for p in ("load","empty","ending"))
        if reset:
            if (reset["elapsed"]<=0 or not isfinite(reset["elapsed"]) or
                    not reset["ready"] and len(reset["checks"])!=12):
                raise ValueError("Partial reset probe")
            cost+=reset["elapsed"]
        if not 0<=part["wall"]-cost<1:
            raise ValueError("Unaccounted work or double-counted reset")
    return first


def check(row,job,reference):
    worker,slot,seed,k,mode = job
    if [row[p] for p in ("worker","slot","seed","mode")]!=[worker,slot,seed,mode]:
        raise ValueError("Unexpected seed or order")
    reset = rounds(row,k)
    cases = []
    for track in row["tracks"]:
        case,reference = projection.track_result(track,duet.STARTS[k][1],"base",reference)
        cases.append(case)
    a,b = cases
    return dict(seed=seed,key=row["key"],wall=row["wall"],loads=len(row["rounds"]),
                reset=reset and reset["elapsed"],ready=bool(reset and reset["ready"]),
                sameFirst=a["first"]==b["first"],sameSet=a["covered"]==b["covered"],
                deviation=abs(len(a["covered"])-len(b["covered"])),
                covered=[a["covered"],b["covered"]],first=[a["first"],b["first"]]),reference


def analyze(rows):
    jobs = list(protocol())
    if len(rows)!=len(jobs):
        raise ValueError("Missing fresh or reused segment")
    cases,reference = {},{}
    for row,job in zip(rows,jobs):
        _,_,seed,_,mode = job
        result,reference[seed] = check(row,job,reference.get(seed))
        cases.setdefault(seed,{})[mode] = result
    comparison = {}
    for mode in ("fresh","reuse"):
        parts = [g[mode] for g in cases.values()]
        comparison[mode] = {key:sum(r[key] for r in parts) for key in
                            ("loads","ready","sameFirst","sameSet","deviation","wall")}
        comparison[mode]["maps"] = {k:sum(r["wall"] for r in parts if r["key"]==k) for k in "AB"}
    gains = [g["fresh"]["wall"]-g["reuse"]["wall"] for g in cases.values()]
    a,b = comparison["fresh"],comparison["reuse"]
    passed = (all(a["maps"][k]>b["maps"][k] for k in "AB")
              and b["deviation"]<=a["deviation"] and b["sameSet"]>=a["sameSet"])
    return dict(passed=passed,**comparison,medianSaved=median(gains),better=sum(x>0 for x in gains),
                saved=sum(gains),fraction=sum(gains)/a["wall"]),cases


def empty_scenes(rows):
    if len(rows)!=8:
        raise ValueError("Incomplete empty scene check")
    result = []
    for index,r in enumerate(rows):
        i,j = divmod(index,2)
        k = (i+j)%4
        track, = r["tracks"]
        polls = r["snapshots"]
        if ([r[p] for p in ("worker","slot","seed")]!=[i,j,23900+index] or
                len(polls)!=28 or r["before"]["chars"] or any(p["chars"] for p in polls)
                or abs(r["end"]-r["initial"]-14)>=.004 or r["elapsed"]<=0 or
                r["wall"]<r["load"]+r["elapsed"]+track["seconds"]+r["reset"]["elapsed"]):
            raise ValueError("Unexpected empty interval")
        duet.check_scene(dict(r,resets=[]),BUILD,k)
        projection.track_result(track,duet.STARTS[k][1],"base",None)
        reset = r["reset"]
        checks = reset["checks"]
        matches = [u for u in range(1,len(checks)) if checks[u-1]==checks[u]==polls[-1]]
        if (not 2<=len(checks)<=12 or reset["frames"]!=10*len(checks) or
                (matches!=[len(checks)-1] if reset["ready"] else bool(matches) or len(checks)!=12)
                or reset["closed"] and not any(not p["chars"] and
                   quiet_reset.changed_doors(polls[-1],p)==reset["closed"] for p in checks)):
            raise ValueError("Invalid post-observation cleanup")
        changes = [30*(v+1) for v,(a,b) in enumerate(zip([r["before"]]+polls,polls))
                   if a["items"]!=b["items"]]
        result.append(dict(seed=r["seed"],key=r["key"],changes=changes,
                           different=r["before"]["items"]!=polls[-1]["items"],
                           ready=reset["ready"],elapsed=r["elapsed"],
                           remaining=sorted(k for k,v in polls[-1].items() if checks[-1][k]!=v)))
    return result


def replay(empty=False):
    with ZipFile(projection.ARCHIVE) as z:
        duet.verify_archive(z,{"reuse":BUILD})
        if empty:
            summary = empty_scenes(list(map(json.loads,z.open("empty.jsonl"))))
            if json.loads(z.read("empty-report.json"))!=summary:
                raise ValueError("Different empty scene results")
            return summary,{}
        summary,cases = analyze(list(map(json.loads,z.open("reuse.jsonl"))))
        if json.loads(z.read("reuse-report.json"))!=summary:
            raise ValueError("Changed reuse report")
        return summary,cases


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--details",action="store_true")
    parser.add_argument("--empty",action="store_true")
    args = parser.parse_args()
    start = monotonic()
    report,cases = replay(args.empty)
    if args.details:
        print(json.dumps(cases))
    print(json.dumps(report))
    print("seconds",round(monotonic()-start,3))
