"""Verify native movement to each end of the long hull and controls on the original layout."""
from collections import Counter, defaultdict, deque
from hashlib import sha256
import json
from time import monotonic
from zipfile import ZipFile

from patrol import crossing
from station import contact_frames, junction_delays, movement_gaps, survey
from station.second_contact import paired_rows
from station.resume import request

LAYOUT = "deep_meet_on_the_battleground"
POINTS = (0,1093,1537,1067)
SIDES = {"same":(398,1190,320),"reverse":(138,1067,398),"east":(373,1186,138),"back":(138,1119,373)}
HASHES = {"points":"53fe675a87163c39e6736d41a390055900df53f8f6a3cc2ed4f63946a3021808",
          "sides":"7e55a3104b2d411f0c83e6af008265f53a21fc56a18828ce1e0b3402cefbe17c"}


def read():
    with ZipFile(movement_gaps.ARCHIVE) as archive, ZipFile(crossing.ARCHIVE) as builds:
        if sha256(builds.read("test/long-server.dll")).hexdigest()!=crossing.BUILDS["long"]:
            raise ValueError("Unexpected navigation build")
        result = {}
        for batch,digest in HASHES.items():
            raw = archive.read(batch+".jsonl")
            if sha256(raw).hexdigest()!=digest:
                raise ValueError("Changed single-actor records")
            result[batch] = list(map(json.loads,raw.splitlines()))
    return result


def analyze(batch,rows):
    graph = junction_delays.neighbors(LAYOUT)
    ids,nodes = junction_delays.maps.waypoints(LAYOUT,centered=True)
    if [(r["worker"],r["slot"]) for r in rows]!=[(i,j) for i in range(4) for j in range(4)]:
        raise ValueError("Incomplete or reordered observations")
    groups = defaultdict(list)
    for r in rows:
        i,j = r["worker"],r["slot"]
        variant = (i+j)%4
        key = list(SIDES)[variant] if batch=="sides" else "B"
        point = 0 if batch=="sides" else POINTS[variant]
        source,node,goal = SIDES[key] if batch=="sides" else (398,1190,138)
        dx = ((22,15,28,19) if source==398 else (5,-6,11,-12))[j]
        seed = (22610 if batch=="sides" else 22600)+j
        if ((r["key"],r["seed"],r["dx"],r.get("point",0))!=(key,seed,dx,point)
                or r["build"]!=crossing.BUILDS["long"] or r["layoutHash"]!=junction_delays.MAPS[LAYOUT]
                or goal not in graph[source] or len(r["tracks"])!=1 or r["resets"]):
            raise ValueError("Wrong route, build or opening")
        crossing.check_reuse(r)
        t = r["tracks"][0]
        a = t["frames"]
        room,_,x,y = nodes[str(node)]
        actor = t["actor"]
        ack = (f"DDAGOAL actor={actor} point={point} hull={goal}" if point else
               f"DDAFIRST actor={actor} start={source} goal={goal} budget=open")
        if (ids[room]!=source or point and ids[nodes[str(point)][0]]!=goal or ack not in t["goal"]
                or f"after={source} " not in t["spawn"] or "role=hunter " not in t["duty"]
                or len(a)!=720 or any(len(f)!=22 for f in a) or t["pages"]<1
                or not 0<t["seconds"] or abs(t["stop"]-t["start"]-12)>=.004
                or [v[0] for v in a[29::30]]!=t["states"]):
            raise ValueError("Unverified task, sample duration or native hull read")
        if a[0][0]!=source or abs(a[0][1]-x-dx)>2 or not y+6<=a[0][2]<=y+16:
            raise ValueError("Different initial placement")
        arrival = next((n for n,v in enumerate(a,1) if v[0]==goal),None)
        active = a[:arrival-1] if arrival else a
        if any(v[3]!=goal or v[4]!=1 for v in active):
            raise ValueError("Different target before entry")
        groups[key if batch=="sides" else str(point)].append(dict(slot=j,first=arrival,
            node=any(v[10]!=0 for v in active),path=any(v[21]==goal for v in active),
            moved=max(abs(v[1]-a[0][1]) for v in active)))
    return {k:dict(five=sum(v["first"] is not None and v["first"]<=300 for v in g),
                   twelve=sum(v["first"] is not None for v in g),
                   first=[v["first"] for v in sorted(g,key=lambda r:r["slot"])],
                   node=sum(v["node"] for v in g),path=sum(v["path"] for v in g),
                   maxX=max(v["moved"] for v in g)) for k,g in groups.items()}


def report(data):
    points,sides = (analyze(b,data[b]) for b in ("points","sides"))
    passed = all(points[str(p)]["five"]>=3 for p in POINTS[2:]) and all(
        points[str(p)]["five"]<=1 for p in POINTS[:2])
    return dict(points=points,sides=sides,passed=passed)


def previous(rows):
    """Poll evidence is correlated within a leg. Keep the distinct opening count."""
    seeds,actors = set(),set()
    counts = Counter()
    crossings = 0
    for r in rows:
        if r["fixture"]["layout"]!=LAYOUT:
            continue
        prior = {}
        for t,state,nav,before in survey.samples(r):
            for slot in (0,1,3):
                k = str(r["ids"][slot])
                room = state[k]["hull"]
                if {prior.get(k),room}=={138,398}:
                    crossings += 1
                prior[k] = room
                if t and k in nav and {room,nav[k].patrol}=={138,398} and request(nav[k],before[k]):
                    counts[nav[k].path] += 1
                    seeds.add(r["seed"])
                    actors.add((r["seed"],r["arm"],slot))
    return dict(seeds=sorted(seeds),cases=len(actors),requests=dict(counts),transitions=crossings)


def alternate():
    """Sensitivity of the static graph only. Never change the cached map."""
    graph = junction_delays.neighbors(LAYOUT)
    seen = {398}
    routes = deque([[398]])
    while routes:
        path = routes.popleft()
        if path[-1]==138:
            return path
        for other in graph[path[-1]]:
            if other in seen or {path[-1],other}=={398,138}:
                continue
            routes.append(path+[other])
            seen.add(other)
    return None


if __name__=="__main__":
    start = monotonic()
    print(json.dumps(report(read())))
    old = list(paired_rows())
    new = contact_frames.archive()[0]["new"]
    print(json.dumps(dict(older=previous(old),new=previous(new),staticOnly=alternate())))
    print(f"Verified in {monotonic()-start:.2f}s")
