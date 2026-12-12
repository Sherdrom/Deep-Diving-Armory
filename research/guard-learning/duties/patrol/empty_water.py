"""Audit paired single-actor loading costs and environment differences without a server."""
from argparse import ArgumentParser
from collections import Counter
from functools import lru_cache
import gzip
from hashlib import sha256
from itertools import combinations
import json
from math import isfinite
from statistics import median
from time import monotonic
from xml.etree import ElementTree
from zipfile import ZipFile

from patrol import crossing, entry_points, reach, step_height
from station import connectivity

ARCHIVE = crossing.ARCHIVE.with_name("empty-water-native.zip")
BUILDS = {"water":"ca1685759c0860116649f0d31b0a59245f6bb7d449f4188662747ff8421a9d02",
          "shift":"e232a96c921cc12d609d3f70bd99f6adf850e904c050b6a7691608549d724b6c"}
DIGESTS = {"water":"7785a95f5b3e1dc17d71dbdf7a7d105bf5e1359933e0e326fe1ed33153ac81be",
           "shift":"45887b68942cd352da8ca7e83e17fc5ba41710fae716c88de65e3679f5365599"}
ROUTES = {"low":(155,3,157),"upper":(155,43,157),"reverse":(157,26,155),
          "gap":(398,1190,138),"same":(398,1190,320),"far":(126,1231,128)}


def startup():
    with ZipFile(ARCHIVE) as archive:
        raw = archive.read("startup.jsonl")
    if sha256(raw).hexdigest()!="58b04dc640f9aba277e5f2597aee29939d9bb4c890828b3fc771c0b19e659a15":
        raise ValueError("Changed startup probes")
    ok,failed = map(json.loads,raw.splitlines())
    if (ok["worker"]!=0 or ok["message"]!="started and verified 30 frames" or failed["worker"]!=1
            or "GameServer+<StartGame>" not in failed["message"] or failed["queries"]<1
            or "respawn manager before a level was loaded" not in failed["message"]
            or not 0<failed["seconds"]<90):
        raise ValueError("Missing startup or explicit failure")
    return dict(normal=ok["seconds"],failed=failed["seconds"])


def read():
    data = {}
    with ZipFile(ARCHIVE) as archive:
        for name,digest in DIGESTS.items():
            raw = archive.read(name+".jsonl")
            dll = "bench" if name=="water" else name
            if (sha256(raw).hexdigest()!=digest or
                    sha256(archive.read(f"test/{dll}-server.dll")).hexdigest()!=BUILDS[name]):
                raise ValueError("Changed timing archive or build")
            data[name] = list(map(json.loads,raw.splitlines()))
    return data


def digest(values):
    return sha256(";".join(sorted(values)).encode()).hexdigest().upper()


@lru_cache(None)
def original(layout):
    raw = (connectivity.ROOT/(layout+".sub")).read_bytes()
    if sha256(raw).hexdigest()!=(step_height.ORIGINAL if layout==reach.LAYOUTS[0] else crossing.DIGEST):
        raise ValueError("Unexpected main submarine")
    items = ElementTree.fromstring(gzip.decompress(raw)).findall("Item")
    own = digest(f"{v.get('ID')}.{v.get('identifier')}" for v in items)
    return len(items),own


@lru_cache(None)
def routes(layout,dx=0,dy=0,geometry=True):
    """Reproduce the entire native fingerprint, changing only the global vessel translation."""
    _,points,positions = connectivity.extracted(layout,True)
    def value(k,room,links):
        x,y = positions[k]
        pos = f"{round(x)+dx}.{round(y)+dy}." if geometry else ""
        return f"{k}.{room}.False."+pos+",".join(map(str,sorted(set(links)&points.keys())))
    return digest(value(k,*p) for k,p in points.items())


def scene(row,layout,offsets):
    b = row["before"]
    local = b["local"]
    n,own = original(layout)
    _,points,_ = connectivity.extracted(layout,True)
    if (b["chars"] or row["resets"] or local["own"]!=own or
            not n==int(local["authored"])==int(local["fixed"])<=int(local["total"])
            or len(points)!=int(local["waypoints"])):
        raise ValueError("Wrong initial ship, actor or authored items")
    if "shift" in b:
        info = b["shift"]
        dx,dy = int(info["dx"]),int(info["dy"])
        if (info["topo"]!=routes(layout,geometry=False) or info["local"]!=routes(layout)
                or local["routes"]!=routes(layout,dx,dy)
                or info["seed"]!=f"dda-duty-{row['seed']}" or info["empty"]!=str(int(row["empty"]))
                or info["events"]!=str(int(not row["empty"]))):
            raise ValueError("Invalid native topology or level mode")
        offsets[row["empty"]].add((dx,dy))
    elif not any(routes(layout,*p)==local["routes"] for p in offsets[row["empty"]]):
        raise ValueError("Route changes exceed observed ship translation")


def track(row,layout):
    crossing.check_reuse(row)
    t, = row["tracks"]
    a = t["frames"]
    start,node,goal = ROUTES[row["key"]]
    _,points,positions = connectivity.extracted(layout,True)
    x,y = positions[node]
    actor = t["actor"]
    empty = int(row["empty"])
    if (points[node][0]!=start or t["arm"]!="open" or len(a)!=720 or any(len(m)!=22 for m in a)
            or t["pages"]<1 or not 0<t["seconds"] or abs(t["stop"]-t["start"]-12)>=.004
            or f"after={start} " not in t["spawn"] or "role=hunter " not in t["duty"]
            or f"DDAFIRST actor={actor} start={start} goal={goal} budget=open" not in t["goal"]
            or f"seed=dda-duty-{row['seed']} empty={empty} " not in t["spawn"]
            or f"events={1-empty}" not in t["spawn"] or empty and "subs=1 " not in t["spawn"]
            or [m[0] for m in a[29::30]]!=t["states"] or a[0][0]!=start
            or abs(a[0][1]-x-row["dx"])>2 or not y+6<=a[0][2]<=y+16):
        raise ValueError("Changed mode, command, spawn or independent hull sample")
    first = next((i for i,m in enumerate(a,1) if m[0]==goal),None)
    active = a[:first-1] if first else a
    if any(m[3]!=goal or m[4]!=1 or m[18]!=1 for m in active):
        raise ValueError("Command changed before first arrival")
    if first:
        crossing.measure(t,row["key"],row["dx"],"long",route=(start,node,goal,x,y),spawn_height=(6,16))
    return dict(first=first,five=bool(first and first<=300),twelve=bool(first),
                path=any(m[21]==goal for m in active))


def timing(rows):
    def summary(a):
        return {k:dict(total=round(sum(r[k] for r in a),4),median=round(median(r[k] for r in a),4))
                for k in ("wall","load","advance","close")}
    return dict(all=summary(rows),first=summary([r for r in rows if not r["slot"]]),
                later=summary([r for r in rows if r["slot"]]))


def repeated_scenes(data):
    """Compare pre-spawn checks only. Four measurements of a seed give six dependent pairs."""
    previous = entry_points.read()
    entry_points.report(previous)
    old = {}
    for name,rows in previous.items():
        pairs = [(a["before"],b["before"]) for a,b in combinations(rows,2) if a["seed"]==b["seed"]]
        old[name] = dict(pairs=len(pairs),sameItems=sum(a["items"]==b["items"] for a,b in pairs))
    matched = {(r["seed"],r["empty"]):r["before"] for r in data["water"]}
    results = {}
    for mode,label in ((False,"full"),(True,"empty")):
        pairs = [(matched[r["seed"],mode],r["before"]) for r in data["shift"] if r["empty"]==mode]
        results[label] = dict(pairs=len(pairs),sameItems=sum(a["items"]==b["items"] for a,b in pairs),
                              sameTypes=sum(a["local"]["kinds"]==b["local"]["kinds"] for a,b in pairs))
    return dict(previous=old,repeat=results)


def report(data):
    offsets = {False:set(),True:set()}
    pairs = {}
    for name,count in (("shift",2),("water",6)):
        rows = data[name]
        if [(r["worker"],r["slot"]) for r in rows]!=[(w,j) for w in range(4) for j in range(count)]:
            raise ValueError("Missing or reordered trials")
        for r in rows:
            i,j = r["worker"],r["slot"]
            k = (j+3*(i//2))%6
            seed = 22700+k+6*(i//2) if name=="water" else ((22700,22701),(22709,22702))[i//2][j]
            k = (seed-22700)%6
            key = list(ROUTES)[k]
            dx = ((22,15) if k in (3,4) else (-9,7))[i//2]
            layout = reach.LAYOUTS[k//3]
            if ((r["seed"],r["key"],r["dx"],r["build"])!=(seed,key,dx,BUILDS[name])
                    or r["empty"] is not bool((i+j)%2) or ("shift" in r["before"])!=(name=="shift")
                    or r["layoutHash"]!=(step_height.ORIGINAL if k<3 else crossing.DIGEST)
                    or not all(isfinite(r[v]) and r[v]>0 for v in ("load","close","advance","wall"))
                    or r["load"]+r["advance"]+r["close"]>r["wall"]):
                raise ValueError("Invalid paired schedule, elapsed time or build")
            scene(r,layout,offsets)
            if name=="water":
                pairs.setdefault(seed,{})[r["empty"]] = r,track(r,layout)
    totals = Counter()
    detail = []
    for seed,pair in sorted(pairs.items()):
        (a,x),(b,y) = pair[False],pair[True]
        before,after = a["before"],b["before"]
        matches = {k:before[k]==after[k] for k in ("items","doors","wet","chars")}
        matches.update({k:before["local"][k]==after["local"][k] for k in ("own","total","kinds")})
        matches.update({k:x[k]==y[k] for k in ("five","twelve","path")})
        totals.update(matches)
        detail.append(dict(seed=seed,key=a["key"],full=x,empty=y,faster=a["wall"]>b["wall"],same=matches))
    a,b = [[r for r in data["water"] if r["empty"]==mode] for mode in (False,True)]
    saved = 1-sum(r["wall"] for r in b)/sum(r["wall"] for r in a)
    passed = saved>=.25 and all(totals[k]==len(pairs) for k in ("items","wet","doors","chars","five","twelve"))
    return dict(full=timing(a),empty=timing(b),saved=saved,faster=sum(r["faster"] for r in detail),
                same=dict(totals),passed=passed,detail=detail)


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--pairs",action="store_true")
    args = parser.parse_args()
    start = monotonic()
    data = read()
    result = report(data)
    result["scenes"] = repeated_scenes(data)
    result["startup"] = startup()
    details = result.pop("detail")
    print(json.dumps(result))
    if args.pairs:
        for row in details:
            print(json.dumps(row))
    print(f"Verified in {monotonic()-start:.2f}s")
