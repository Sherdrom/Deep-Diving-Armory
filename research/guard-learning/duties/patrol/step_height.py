"""Replay the native room 155 navigation experiment and matched scene reuse timings."""
from collections import Counter
import gzip
from hashlib import sha256
import json
from math import isfinite
from statistics import median
from time import monotonic
from xml.etree import ElementTree
from zipfile import ZipFile

from harness.maps import ROOT
from patrol import crossing

MAP = ROOT/"deep_close_combat_4.sub"
ARCHIVE = crossing.ARCHIVE.with_name("step-height-native.zip")
ORIGINAL = "132426d7e5d75f2aa53de00a8a93b21bc76682da880c71791a35a2c47934bcf0"
# The native log contains file hashes. gzip headers and deflate output can
# differ across Python/zlib versions, so check reconstructed XML separately.
VARIANTS = {
    "B":("62c946c13a45819e0bfe69673c800c941d73b5ac72973c7174ae04876cd8a8e2",
         "2b7f2b9c5712d57f416e6fe069436685d62fd4a51753e15bad3069d51ed032e4"),
    "C":("52ff7c34c0978575c708aeda6008ab97465dc999c4d4555094ab1880e7777391",
         "4f546626a82daed6bb140b88e78a1dea1bcee89ca2593bcaf8027c6683154620"),
}
ROUTES = {"low":(155,3,157,-133,337),"reverse":(157,26,155,203,433),"upper":(155,43,157,-184,465)}
OFFSETS = (-16,7,18,-9,12,-14,2,-3)


def variant(version,base):
    """Return a proposed sandbox map in memory. Never write the installed submarine."""
    if sha256(base).hexdigest()!=ORIGINAL:
        raise ValueError("Unexpected production layout")
    if version=="A":
        return base
    xml = gzip.decompress(base)
    if version=="B":
        point = b'<WayPoint ID="328" x="-117" y="478"'
        if xml.count(point)!=1:
            raise ValueError("Unexpected upper waypoint")
        xml = xml.replace(point,point.replace(b'478',b'406'))
    elif version=="C":
        for node,index,link in ((3,4,331),(331,2,3)):
            j = xml.index(b' />',xml.index(f'<WayPoint ID="{node}" '.encode()))
            xml = xml[:j]+f' linkedto{index}="{link}"'.encode()+xml[j:]
    else:
        raise ValueError("Unknown comparison map")
    ElementTree.fromstring(xml)
    return gzip.compress(xml,compresslevel=9,mtime=0)


def verified_layouts():
    base = MAP.read_bytes()
    digests = {"A":sha256(variant("A",base)).hexdigest()}
    for key,(file_hash,xml_hash) in VARIANTS.items():
        if sha256(gzip.decompress(variant(key,base))).hexdigest()!=xml_hash:
            raise ValueError("Unexpected reconstructed waypoint data")
        digests[key] = file_hash
    return digests


def scene_checks(row,stage):
    tracks = row["tracks"]
    if stage=="low":
        crossing.check_reuse(row)
        return
    loads,bases = row["loads"],row["baselines"]
    if (not loads or row["load"]!=loads[0] or len(loads)!=len(bases) or any(b["chars"] for b in bases)
            or any(not isfinite(x) or x<=0 for x in loads)
            or not sum(loads)+sum(t["seconds"] for t in tracks)<=row["wall"]<float("inf")):
        raise ValueError("Invalid scene load or timing")
    if stage=="check":
        if len(loads)!=3:
            raise ValueError("Missing reloaded control")
        return
    attempts = row["resets"]
    if len(attempts)!=(2 if row["reuse"] else 0):
        raise ValueError("Missing reset record")
    scene = 0
    for k,t in enumerate(tracks):
        if k:
            result = attempts[k-1] if attempts else None
            if result and result["ready"]:
                crossing.check_reuse(dict(before=bases[scene],resets=[result],tracks=tracks[k-1:k+1],
                                          load=loads[scene],wall=row["wall"]))
            else:
                scene += 1
        if t["scene"]!=scene or scene>=len(bases):
            raise ValueError("Scene used after a failed reset")
    if scene+1!=len(loads) or sum(r["elapsed"] for r in attempts)+sum(t["seconds"] for t in tracks)+sum(loads)>row["wall"]:
        raise ValueError("Inconsistent reload time or number of scenes")


def clock_exception(t,route,dx,index,age,expected):
    if sha256(json.dumps(t,sort_keys=True).encode()).hexdigest()!=expected:
        raise ValueError("Changed clock exception")
    if ([f[0] for f in t["frames"][29::30]]!=t["states"] or
            t["frames"][index][18:21]!=[2,0,age] or t["frames"][index][0]!=157):
        raise ValueError("Unexpected anomalous trace")
    try:
        crossing.measure(t,t["route"],dx,"long",route=route,spawn_height=(6,16))
    except ValueError as e:
        if str(e)!="Incomplete first-leg decision history":
            raise
    else:
        raise ValueError("Clock discrepancy no longer detected")


def inspect(row,stage,digests):
    i,j = row["worker"],row["slot"]
    if stage in ("transfer","repeat"):
        if i not in range(4) or j not in range(8) or row["reuse"]!=bool((i+j)%2):
            raise ValueError("Missing or misplaced reuse arm")
        key = "B" if i in (1,2) else "A"
        seed,dx = 22520+j,OFFSETS[j]
    elif stage in ("low","check") and i in range(3) and j in (0,1):
        key,seed,dx = "ABC"[i],22500+j,(-5,5)[j]
    else:
        raise ValueError("Unexpected trial")
    names = list(ROUTES)
    k = j%3
    if ((row["key"],row["seed"],row["dx"],row["build"],row["layoutHash"])!=
            (key,seed,dx,crossing.BUILDS["long"],digests[key])
            or [t["route"] for t in row["tracks"]]!=names[k:]+names[:k]):
        raise ValueError("Altered layout, opening or track sequence")
    scene_checks(row,stage)
    results = {}
    for t in row["tracks"]:
        route = t["route"]
        if t["arm"]!="stock":
            raise ValueError("Unexpected first-leg deadline")
        if stage=="transfer" and (i,j,route)==(1,7,"upper"):
            clock_exception(t,ROUTES[route],dx,142,127,
                            "d96ec37e2f1565a4d81044623a729cef276c1bd1192c7d712325226fec55b3e6")
            # Never score this trial. All four runs from this seed are repeated.
            continue
        results[route] = crossing.measure(t,route,dx,"long",route=ROUTES[route],spawn_height=(6,16))
    return results


def compare(trials):
    score = {}
    for key in "AB":
        counts = {}
        for reuse in (False,True):
            g = [trials[key,i,reuse] for i in range(8)]
            counts["reuse" if reuse else "reload"] = {
                k:sum(r[1][k]["confirmed"] for r in g) for k in ROUTES}
        score[key] = counts
    paired = [(trials[key,j,False],trials[key,j,True]) for key in "AB" for j in range(8)]
    diffs = []
    disagree = []
    for ((a,x),(b,y)) in paired:
        for k in ROUTES:
            if x[k]["confirmed"]!=y[k]["confirmed"]:
                disagree.append([a["key"],a["seed"],k])
            elif x[k]["confirmed"]:
                diffs.append(abs(x[k]["first"]-y[k]["first"]))
    cost = {}
    for index,label in enumerate(("reload","reuse")):
        rows = [p[index][0] for p in paired]
        wall = [r["wall"] for r in rows]
        cost[label] = dict(seconds=sum(wall),median=median(wall),loads=sum(len(r["loads"]) for r in rows),
                           resets=sum(len(r["resets"]) for r in rows),
                           failed=sum(not e["ready"] for r in rows for e in r["resets"]))
    a,b = (score[k]["reload"] for k in "AB")
    passed = b["low"]>=7 and b["low"]-a["low"]>=6 and all(b[k]>=a[k] for k in ("reverse","upper"))
    return dict(score=score,passed=passed,disagree=disagree,bothArrived=len(diffs),
                medianFrameGap=median(diffs) if diffs else None,maxFrameGap=max(diffs,default=None),
                cost=cost,saved=1-cost["reuse"]["seconds"]/cost["reload"]["seconds"],
                faster=sum(x[0]["wall"]>y[0]["wall"] for x,y in paired))


def origins(rows,recheck,digests):
    """All four map/starting-position combinations are fresh rounds."""
    if [(r["worker"],r["slot"]) for r in rows]!=[(i,j) for i in range(4) for j in range(4)]:
        raise ValueError("Incomplete origin comparison")
    if [(r["worker"],r["slot"]) for r in recheck]!=[(i,0) for i in range(4)]:
        raise ValueError("Incomplete origin recheck")
    times = {k:{s:[] for s in ("near","left")} for k in "AB"}
    for n,r in enumerate(rows+recheck):
        i,j = r["worker"],r["slot"]
        key = "B" if i in (1,2) else "A"
        left = (i//2+j)%2
        name = "left" if left else "near"
        dx = (-24,-27,-30,-32)[j] if left else 21
        route = (155,2,157,-217,337) if left else ROUTES["low"]
        if (r["key"]!=key or r["seed"]!=22540+j or r["dx"]!=dx or r["layoutHash"]!=digests[key]
                or r["build"]!=crossing.BUILDS["long"] or len(r["tracks"])!=1 or r["resets"]):
            raise ValueError("Wrong origin or map")
        crossing.check_reuse(r)
        t = r["tracks"][0]
        if t["route"]!=name or t["arm"]!="stock":
            raise ValueError("Incorrect origin control")
        if n<len(rows) and (i,j)==(2,0):
            clock_exception(t,route,dx,211,166,"beac3a56e1af31a44ca1df6a9fa7f97df4f34bbf2c2aca54e3920b73dc52439d")
            continue
        data = crossing.measure(t,name,dx,"long",route=route,spawn_height=(6,16))
        if n<len(rows) and j==0:
            continue
        times[key][name].append((j,data["first"] if data["confirmed"] else None))
    return {k:{s:[t for _,t in sorted(group)] for s,group in routes.items()} for k,routes in times.items()}


def replay(stages):
    digests = verified_layouts()
    expected = {"low":{(i,j) for i in range(3) for j in (0,1)}-{(1,1)},
                "check":{(i,1) for i in range(3)},"transfer":{(i,j) for i in range(4) for j in range(8)},
                "repeat":{(i,7) for i in range(4)}}
    trials = {}
    pilot = {k:Counter() for k in "ABC"}
    for stage,keys in expected.items():
        for row in stages[stage]:
            k = row["worker"],row["slot"]
            if k not in keys:
                raise ValueError("Repeated opening")
            keys.remove(k)
            result = inspect(row,stage,digests)
            if stage=="transfer" and row["slot"]==7:
                continue
            if stage in ("transfer","repeat"):
                trials[row["key"],row["slot"],row["reuse"]] = row,result
            elif stage=="check" or row["slot"]==0:
                pilot[row["key"]].update({k:int(v["confirmed"]) for k,v in result.items()})
        if keys:
            raise ValueError("Incomplete schedule")
    # Retain all original timing costs, including the bracket with an invalid
    # controller age. Its wall time was measured outside the game.
    def cost(rows):
        return [sum(r["wall"] for r in rows if r["reuse"]==flag) for flag in (False,True)]
    original = cost(stages["transfer"])
    repeat = cost(stages["repeat"])
    clean = cost([r for r in stages["transfer"] if r["slot"]!=7])
    return dict(pilot=pilot,original=original,repeat=repeat,clean=clean,
                origins=origins(stages["origin"],stages["recheck"],digests),**compare(trials))


DIGESTS = {
    "low":"4da8259c3ba9df28e26887b5b497aa6636ad95f4a834d73d5608b3e738232990",
    "check":"f5dcbf500d550eaa0e1f3382b9f328e2151d3929953c3853c4da591df2781119",
    "transfer":"07dc57370735732f4faee6f532536ea694de6c503c498b29576fe89c9a677db3",
    "repeat":"152ffc84b1e9061c3851daa0319100dec0c5cd2313bf28cf871a26695041d913",
    "origin":"db97411ad8a04a43fb064292e16b684dd6e90dc071ad886149bafa3dd2ebb67f",
    "recheck":"e0636a1a360b5e95f38edbc37c634928ba7cf9f9bdc4a15cfcc3b1ed203817b7",
}


def read():
    stages = {}
    with ZipFile(ARCHIVE) as archive, ZipFile(crossing.ARCHIVE) as builds:
        if sha256(builds.read("test/long-server.dll")).hexdigest()!=crossing.BUILDS["long"]:
            raise ValueError("Unverified first-leg build")
        for name,digest in DIGESTS.items():
            raw = archive.read(name+".jsonl")
            if sha256(raw).hexdigest()!=digest:
                raise ValueError("Changed navigation records")
            stages[name] = list(map(json.loads,raw.splitlines()))
    return stages


if __name__=="__main__":
    start = monotonic()
    print(json.dumps(replay(read())))
    print(f"Verified in {monotonic()-start:.2f}s")
