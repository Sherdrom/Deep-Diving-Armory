"""Compare two archived team event clocks. A room match never establishes identity."""
from collections import Counter, defaultdict
from time import monotonic

from patrol.station_draws import mobile
from station.second_contact import paired_rows
from station.survey import describe, samples


def order(first):
    seen,room = first.get("tracked"),first.get("shared")
    if seen is None:
        return "neither" if room is None else "roomOnly"
    if room is None:
        return "seenOnly"
    return "seenFirst" if seen<room else "roomFirst" if room<seen else "samePoll"


def events(row):
    starts = [describe(row,index)["first"] for index in (0,1)]
    actors = set(map(str,row["ids"]))-set(map(str,row["entrants"]))
    for tick,state,nav,_ in samples(row):
        for first,guest in zip(starts,row["entrants"]):
            target = state[str(guest)]
            if not mobile(target) or tick>=first.get("tracked",float("inf")):
                continue
            for actor in actors:
                a = nav.get(actor)
                if a and mobile(state[actor]) and a.clue==target["hull"] and a.age<240 and a.cue in (
                        "Footstep","Gunshot"):
                    first.setdefault("soundHere",tick)
    for first in starts:
        yield dict(order=order(first),sound="soundHere" in first,
                   atStart=first.get("shared")==0,
                   onePoll="shared" in first and first.get("tracked")==first["shared"]+30,
                   report=first.get("reportHere",float("inf"))<first.get("tracked",float("inf")))


def replay():
    groups = {}
    for row in paired_rows():
        key = (21000 if row["seed"]<21600 else 21600,row["arm"])
        counts = groups.setdefault(key,Counter())
        for event in events(row):
            counts[event["order"]] += 1
            if not event["atStart"]:
                counts["apart"] += 1
                counts["seenBeforeOrWithoutRoom"] += event["order"] in ("seenFirst","seenOnly")
            for label in ("sound","report","atStart","onePoll"):
                counts[label] += event[label]
    return groups


def times(row,step,until):
    clocks = [{},{}]
    guards = set(map(str,row["ids"]))-set(map(str,row["entrants"]))
    for t,state,nav,_ in samples(row):
        if t>until:
            break
        if t%step:
            continue
        for first,guest in zip(clocks,row["entrants"]):
            target = state[str(guest)]
            if any(guest in nav[k].observed for k in guards if k in nav):
                first.setdefault("tracked",t)
            if mobile(target) and any(mobile(state[k]) and state[k]["hull"]==target["hull"] for k in guards):
                first.setdefault("shared",t)
    return clocks


def rank(a,b,clock):
    if clock not in a and clock not in b:
        return "unknown"
    x,y = (r.get(clock,float("inf")) for r in (a,b))
    return "hand" if x<y else "other" if x>y else "tie"


def compare(a,b):
    seen,room = (rank(a,b,clock) for clock in ("tracked","shared"))
    known = {"hand","other"}
    if seen in known and room in known:
        return "agree" if seen==room else "reverse"
    if seen in known:
        return "seenOnly"
    if room in known:
        return "roomOnly"
    return "noOrder"


def ordering():
    by_seed = defaultdict(dict)
    for r in paired_rows():
        by_seed[r["seed"]][r["arm"]] = r
    groups = defaultdict(Counter)
    for arms in by_seed.values():
        hand = arms.pop("patrol")
        for arm,row in arms.items():
            ends = [r["trace"][-1][0] for r in (hand,row)]
            for step in (30,120):
                group = groups[arm,step]
                group["cutPairs"] += ends[0]!=ends[1]
                for a,b in zip(times(hand,step,min(ends)),times(row,step,min(ends))):
                    group[compare(a,b)] += 1
                    for clock in ("tracked","shared"):
                        group[clock+"_"+rank(a,b,clock)] += 1
    return dict(groups)


if __name__=="__main__":
    start = monotonic()
    for group,result in replay().items():
        print(*group,dict(result))
    for group,result in ordering().items():
        print(*group,dict(result))
    print(f"Verified in {monotonic()-start:.2f}s")
