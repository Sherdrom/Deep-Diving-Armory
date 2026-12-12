"""Compare same-actor origins against a frozen, opposite-map crossing forecast."""
from collections import Counter, defaultdict
from statistics import mean, median
import json
from time import monotonic

from patrol import onset, quiet_clock, waypoint_clock as waypoint
from station import interrupted_travel as travel, survey


def decisions(raw):
    by_actor = defaultdict(list)
    for tick,actor,previous,room,_,_,goal,_ in survey.choices(raw):
        by_actor[tick,str(actor)].append((previous,room,goal))
    return by_actor


def match(events,x):
    if not events:
        return "absent"
    if len(events)>1:
        return "multiple"
    return "matched" if events[0][1:]==(x.room,x.goal) else "different"


def before(frame,actor,x):
    tick,state,nav,_ = frame
    if tick!=x.tick-travel.POLL:
        raise ValueError("Wrong pre-decision clock")
    s = state[actor]
    if not travel.wait.mobile(s) or not s["hull"] or actor not in nav:
        return "gap",None
    if s["hull"]!=x.room:
        return "other",None
    a = nav[actor]
    return "same",(a.x,a.y)


def evaluate(cases,curve,prior):
    by_seed = defaultdict(list)
    for seed,bands,label in cases:
        by_seed[seed].append(tuple(onset.loss(curve.get(k,prior),label) for k in bands))
    if not by_seed:
        raise ValueError("Empty origin comparison")
    scores = [tuple(map(mean,zip(*v))) for v in by_seed.values()]
    return dict(openings=len(scores),n=len(cases),scores=tuple(map(mean,zip(*scores))),
                better=sum(x[2]<x[0] for x in scores),worse=sum(x[2]>x[0] for x in scores))


def compare(testing,inputs,scored,native,network):
    graph,centres = network
    counts,coverage = Counter(),Counter()
    groups = {"all":[],"same":[]}
    delays = []
    for row in testing:
        seed = row["seed"]
        raw,frames,turns = inputs[seed]
        first = {i:(t,r) for t,i,r in raw["frames"]["patrols"]}
        labels = iter(scored[seed])
        for x,y,z in row["starts"]:
            if (z if native else y) in ("lost","short"):
                continue
            current,proxy,label = next(labels)
            actor = str(raw["ids"][x.slot])
            events = turns.get((x.tick,actor))
            kind = match(events,x)
            counts[kind] += 1
            if kind!="matched":
                continue
            prior,_,_ = events[0]
            point = waypoint.origin(graph,centres[x.room],prior,x.room)
            entrance = waypoint.band(graph,x.room,point,x.goal)
            group,xy = before(frames[x.tick//travel.POLL-1],actor,x)
            coverage[group] += 1
            pre = proxy if xy is None else waypoint.band(graph,x.room,xy,x.goal)
            bands = proxy,entrance,pre,current
            example = seed,bands,label
            groups["all"].append(example)
            # Frame-level checks are diagnostics only. Neither filters the sample.
            t,r = first[x.slot]
            if 0<=x.tick-t<travel.POLL and r==x.room:
                delays.append(x.tick-t)
            if group=="same":
                groups["same"].append(example)
                if any(r[x.slot]!=x.room for r in raw["frames"]["rooms"][x.tick-travel.POLL+1:x.tick]):
                    coverage["intervening"] += 1
        if next(labels,None) is not None:
            raise ValueError("Unmatched forecast labels")
    if sum(counts.values())!=sum(map(len,scored.values())):
        raise ValueError("Not all starts accounted for")
    return groups,dict(counts=counts,coverage=coverage,first=len(delays),
                       medianDelay=median(delays) if delays else None)


def audit():
    inputs = {}
    rows = []
    for raw in travel.station_sources():
        frames = list(survey.samples(raw))
        rows.append(travel.inspect(raw,frames,raw["ids"][:2]))
        if "frames" in raw:
            inputs[raw["seed"]] = raw,frames,decisions(raw)
    for name,native,testing,training,scored,prior,network in quiet_clock.holdouts(rows):
        groups,summary = compare(testing,inputs,scored,native,network)
        for i,method in enumerate(("measured","proxy")):
            curve = waypoint.fit(training,i,prior)
            out = {key:evaluate(cases,curve,prior) for key,cases in groups.items()}
            yield dict(layout=name,native=native,fit=method,**summary,**out,
                       passed=all(v["scores"][2]<v["scores"][0] for v in out.values()))


if __name__=="__main__":
    start = monotonic()
    results = list(audit())
    for row in results:
        print(json.dumps(row))
    print("Previous poll eligible",all(r["passed"] for r in results))
    print("seconds",round(monotonic()-start,3))
