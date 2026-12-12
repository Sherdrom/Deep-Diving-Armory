"""Rejudge anonymous personal waypoint origins at the decision frame, offline."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json
from statistics import mean, median
from time import monotonic
from zipfile import ZipFile

from patrol import decision_origin as origin, departure_clock, onset, quiet_clock, reach
from patrol import waypoint_clock as waypoint
from station import contact_frames, interrupted_travel as travel, survey

ARCHIVE = reach.ROOT/"archives/station-origin-native.zip"
BUILD = "ee5371e6426f5acb7fe6969389e87802facf2afd98c6cf9c2db103261dc7fc59"
RECORDS = "b09a81a12160d2184ea1a375bbf6e32ea8b81b59471d58680f06aef50a9e8c9d"


@dataclass(frozen=True)
class Choice:
    tick: int
    slot: int
    previous: int
    room: int
    goal: int
    x: int
    y: int
    unvisited: int
    issued: int
    source: int

    @property
    def poll(self):
        return ((self.tick-1)//travel.POLL+1)*travel.POLL


def check(raw):
    contact_frames.validate(raw)
    travel.wait.turns(raw)
    if raw["build"]!=BUILD or raw["reader"]!="begin" or raw["arm"]!="patrol":
        raise ValueError("Unexpected decision build or control")
    expected = origin.decisions(raw)
    confirmed = defaultdict(list)
    observations = []
    last = {}
    end = raw["trace"][-1][0]
    for fields in raw["frames"]["choices"]:
        x = Choice(*fields)
        if (any(type(v)!=int for v in fields) or x.slot not in (0,1) or x.unvisited not in (0,1)
                or not 0<x.tick<=end or not x.room or x.goal==x.room
                or x.issued and not x.tick<=x.issued<=end or not x.issued and x.source):
            raise ValueError("Invalid decision receipt")
        before = last.get(x.slot)
        if before and (before.tick>=x.tick or before.issued>=x.tick):
            raise ValueError("Overlapping decision receipts")
        if x.unvisited:
            confirmed[x.poll,str(raw["ids"][x.slot])].append((x.previous,x.room,x.goal))
        last[x.slot] = x
        observations.append(x)
    if confirmed!=expected:
        raise ValueError("Decision log and unvisited exit receipts disagree")
    return observations


def label(rooms,x,stride):
    # Include the end of the choice frame, even if the character exits immediately.
    end = x.tick+departure_clock.TIMES[-1]
    if end>=len(rooms):
        return "short"
    sample = [r[x.slot] for r in rooms[x.tick:end+1:stride]]
    if not all(sample):
        return "lost"
    delta = next((j*stride for j,r in enumerate(sample) if r!=x.room),None)
    return tuple(int(delta is not None and delta<=t) for t in departure_clock.TIMES)


def possible(rooms,x,stride):
    """Bound the three nested labels without imputing an unobserved exit."""
    deadlines = departure_clock.TIMES
    seen = -1
    for j in range(0,deadlines[-1]+1,stride):
        if x.tick+j>=len(rooms) or not rooms[x.tick+j][x.slot]:
            break
        seen = j
        if rooms[x.tick+j][x.slot]!=x.room:
            return [tuple(int(j<=t) for t in deadlines)]
    # A first exit can occur in any remaining bin, or after the last deadline.
    return [tuple(int(i>=first) for i in range(len(deadlines)))
            for first in range(sum(t<=seen for t in deadlines),len(deadlines)+1)]


def bounds(cases,curve,prior):
    losses = defaultdict(list)
    for seed,(proxy,_,personal),options in cases:
        delta = [onset.loss(curve.get(personal,prior),y)-onset.loss(curve.get(proxy,prior),y)
                 for y in options]
        losses[seed].append((min(delta),max(delta)))
    per_start = [tuple(map(mean,zip(*v))) for v in losses.values()]
    return dict(n=len(cases),known=sum(len(x[2])==1 for x in cases),
                difference=tuple(map(mean,zip(*per_start))))


def cases(rows,network,native):
    graph,centres = network
    main,paired,all_cases = [],[],[]
    counts = Counter()
    for row,choices in rows:
        seed = row["seed"]
        neighbors = travel.wait.junction.neighbors(row["fixture"]["layout"])
        by_poll = defaultdict(list)
        for x in choices:
            if x.unvisited:
                by_poll[x.poll,x.slot].append(x)
            if x.goal not in neighbors.get(x.room,()):
                counts["other"] += 1
                continue
            stride = 1 if native else travel.POLL
            rooms = row["frames"]["rooms"]
            point = waypoint.origin(graph,centres[x.room],x.previous,x.room)
            proxy = waypoint.band(graph,x.room,point,x.goal)
            personal = waypoint.band(graph,x.room,(x.x,x.y),x.goal)
            all_cases.append((seed,(proxy,None,personal),possible(rooms,x,stride)))
            truth = label(rooms,x,stride)
            if isinstance(truth,str):
                counts[truth] += 1
                continue
            if all_cases[-1][2]!=[truth]:
                raise ValueError("Inconsistent nested labels")
            counts["unvisited" if x.unvisited else "revisit"] += 1
            if not x.issued:
                counts["notIssued"] += 1
            if proxy!=personal:
                counts["different"] += 1
            if proxy is None or personal is None:
                counts["missing"] += 1
            main.append((seed,(proxy,None,personal),truth))
        # Keep the historical clock as a separate diagnostic, with its own origin and outcome.
        samples = travel.inspect(row,list(survey.samples(row)),row["ids"][:2])
        if len(samples["starts"])!=len(samples["origins"]):
            raise ValueError("Bad origin count")
        for (obs,y,z),(previous,px,py) in zip(samples["starts"],samples["origins"]):
            event = z if native else y
            if not isinstance(event,tuple):
                continue
            receipts = by_poll[obs.tick,obs.slot]
            if len(receipts)!=1 or (receipts[0].room,receipts[0].goal)!=(obs.room,obs.goal):
                continue
            x = receipts[0]
            estimated = waypoint.origin(graph,centres[x.room],previous,x.room)
            bands = tuple(waypoint.band(graph,x.room,p,x.goal)
                          for p in (estimated,(px,py),(x.x,x.y)))
            truth = tuple(int(event[0] is not None and event[0]<=t) for t in departure_clock.TIMES)
            paired.append((seed,bands,truth))
    return main,paired,all_cases,counts


def archive():
    with ZipFile(ARCHIVE) as z:
        data = z.read("decisions.jsonl")
        if (sha256(data).hexdigest()!=RECORDS or
                sha256(z.read("test/eye-server.dll")).hexdigest()!=BUILD):
            raise ValueError("Changed origin archive")
        return list(map(json.loads,data.splitlines()))


def audit(rows):
    schedule = [(r["worker"],r["seed"],r["arm"]) for r in rows]
    if schedule!=list(contact_frames.schedule("new")):
        raise ValueError("Missing or repeated decision opening")
    verified = {r["seed"]:(r,check(r)) for r in rows}
    original = []
    for r in travel.station_sources():
        if r["seed"] in verified and verified[r["seed"]][0]["fixture"]!=r["fixture"]:
            raise ValueError("Different starting positions")
        original.append(travel.inspect(r,list(survey.samples(r)),r["ids"][:2]))
    for name,native,testing,training,_,prior,network in quiet_clock.holdouts(original):
        selected = [verified[t["seed"]] for t in testing]
        if any(r["fixture"]["layout"]!=name for r,_ in selected):
            raise ValueError("Wrong held-out map")
        main,paired,all_cases,counts = cases(selected,network,native)
        for i,method in enumerate(("measured","proxy")):
            curve = waypoint.fit(training,i,prior)
            tested = origin.evaluate(main,curve,prior)
            proxy,clock,personal = tested["scores"]
            yield dict(layout=name,native=native,fit=method,counts=counts,decision=tested,
                       matched=origin.evaluate(paired,curve,prior),bounds=bounds(all_cases,curve,prior),
                       passed=personal<proxy and (i==1 or personal<clock))


def timing(rows):
    for r in rows:
        if (len(r["phases"])!=4 or not all(t>0 for t in r["phases"])
                or not 0<r["readTime"]<=r["phases"][2] or sum(r["phases"])>r["wall"]):
            raise ValueError("Inconsistent collection timers")
    group = defaultdict(list)
    for r in rows:
        group[r["worker"]].append(r)
    if sorted(map(len,group.values()))!=[4]*4:
        raise ValueError("Expected four full queues")
    return dict(seconds=sum(r["wall"] for r in rows),wallMedian=median(r["wall"] for r in rows),
                phaseTotals=list(map(sum,zip(*(r["phases"] for r in rows)))),
                setupMedian=[median(r[i]["phases"][0] for r in group.values()) for i in range(4)],
                readMedian=median(r["readTime"] for r in rows),
                longestQueue=max(sum(x["wall"] for x in v) for v in group.values()))


def summary(rows):
    events = [Choice(*v) for r in rows for v in r["frames"]["choices"]]
    return dict(count=len(events),unvisited=sum(x.unvisited for x in events),
                sameFrame=sum(x.issued==x.tick for x in events),
                delayed=[x.issued-x.tick for x in events if x.issued>x.tick],
                notIssued=sum(not x.issued for x in events))


if __name__=="__main__":
    start = monotonic()
    rows = archive()
    reports = list(audit(rows))
    for row in reports:
        print(json.dumps(row))
    print("Decisions",json.dumps(summary(rows)))
    print("Timing",json.dumps(timing(rows)))
    print("Personal origin eligible",all(r["passed"] for r in reports))
    print("seconds",round(monotonic()-start,3))
