"""Align received reports, patrol requests and room changes after the first team sighting."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from itertools import groupby
import json
from time import monotonic

from patrol import crossing
from patrol.station_draws import mobile
from station import contact_frames, contact_outcomes, resume, survey
from station.second_contact import ROLES, paired_rows

EARLY = 360
POLL = 30


def timeline(row):
    keys = [str(row["ids"][j]) for j in (0,1,3)]
    result = []
    first = None
    for t,state,nav,prev in survey.samples(row):
        if set(nav)!=set(keys):
            raise ValueError("Missing or misassigned guard readings")
        poll = []
        for actor in keys:
            a = nav[actor]
            if a.observed.intersection(row["entrants"]) and first is None:
                first = t
            if not t:
                if a.reports or a.accepted or a.seeks:
                    raise ValueError("Nonempty initial counts")
                prev_a = a
            else:
                prev_a = prev[actor]
            received = a.reports-prev_a.reports
            accepted = a.accepted-prev_a.accepted
            if not 0<=accepted<=received:
                raise ValueError("More accepted reports than received")
            room = state[actor]["hull"] if mobile(state[actor]) else 0
            request = a.patrol if room and resume.request(a,prev_a) else 0
            poll.append(dict(room=room,received=received,accepted=accepted,report=a.last_report if accepted else 0,
                             request=request,action=a.action,path=a.path,end=a.end_room,node=a.node,
                             x=a.x,y=a.y,attempts=a.seeks-prev_a.seeks))
        result.append(poll)
    if first is None or first+EARLY>(len(result)-1)*POLL:
        raise ValueError("Incomplete six seconds after contact")
    return dict(seed=row["seed"],arm=row["arm"],first=first,end=row["end"],polls=result)


def window(trial,stop):
    start = trial["first"]
    if not start<=stop<len(trial["polls"])*POLL or stop%POLL:
        raise ValueError("Invalid paired observation window")
    polls = trial["polls"][start//POLL:stop//POLL+1]
    data = {}
    for k,role in enumerate(ROLES):
        readings = [p[k] for p in polls]
        counts = Counter()
        current = readings[0]["request"]
        run = longest = 0
        changes = []
        for i,(a,b) in enumerate(zip(readings,readings[1:]),1):
            counts["received"] += b["received"]
            counts["accepted"] += b["accepted"]
            goal = b["request"]
            if goal:
                counts["requests"] += 1
                if goal!=current:
                    counts["switches"] += bool(current)
                    changes.append([start+i*POLL,goal])
                current = goal
            if not (a["room"] and b["room"]):
                counts["unavailable"] += 1
            elif not goal:
                counts["noPatrol"] += 1
            elif goal==a["room"]:
                counts["local"] += 1
            elif a["room"]!=b["room"]:
                counts["crossed"] += 1
            else:
                counts["same"] += 1
                run = run+1 if a["request"]==goal else 1
                longest = max(longest,run)
                continue
            run = 0
        data[role] = dict(initial=readings[0],counts=dict(counts),changes=changes,longest=longest)
    return data


def activated(row):
    """The measured controls never act on the eligibility counter."""
    if row["arm"]=="patrol":
        return None
    if row["arm"]=="progress":
        events = [(t,"turn") for t,_,_,_,base,_,actual,_ in survey.choices(row) if actual!=base]
        events += [(d["sample"],"extend") for d in survey.extensions(row)]
    elif row["arm"] in ("uniform","distance"):
        events = [(d["at"],"extend") for d in crossing.events(row)[0] if d["kind"]==0]
    else:
        raise ValueError("Unexpected experimental arm")
    return min(events,default=None)


def compare(hand,other,active):
    if (hand["seed"]!=other["seed"] or hand["first"]!=other["first"] or hand["arm"]!="patrol"):
        raise ValueError("Unmatched first contact")
    early = hand["first"]+EARLY
    common = (min(len(hand["polls"]),len(other["polls"]))-1)*POLL
    before = min(common,active[0]-POLL) if active else common
    if before<0:
        raise ValueError("No pre-intervention poll")
    base,alt = [r["polls"][:before//POLL+1] for r in (hand,other)]
    differences = {}
    for field in ("room","request","received","accepted"):
        differences[field] = next((i*POLL for i,(x,y) in enumerate(zip(base,alt))
                                   if any(a[field]!=b[field] for a,b in zip(x,y))),None)
    different = []
    for k,role in enumerate(ROLES):
        def visits(trace):
            return [v for v,_ in groupby(p[k]["room"] for p in trace if p[k]["room"])]
        if any(a!=b for a,b in zip(visits(base),visits(alt))):
            different.append(role)
    return dict(seed=hand["seed"],arm=other["arm"],result=contact_outcomes.outcome(hand["end"],other["end"]),
                common=common,active=active,before=before,diff=differences,route=different,
                early=[window(r,early) for r in (hand,other)],whole=[window(r,common) for r in (hand,other)])


def compact(data):
    counts = Counter()
    for record in data.values():
        counts.update(record["counts"])
    return dict(heard=sum(bool(a["initial"]["received"]) for a in data.values()),
                used=sum(bool(a["initial"]["accepted"]) for a in data.values()),
                received=counts["received"],accepted=counts["accepted"],switches=counts["switches"],
                requests=counts["requests"],same=counts["same"],crossed=counts["crossed"],
                noPatrol=counts["noPatrol"],unavailable=counts["unavailable"],local=counts["local"],
                long=sum(a["longest"]>=4 for a in data.values()))


def comparisons(rows):
    by_seed = defaultdict(dict)
    for row in rows:
        group = by_seed[row["seed"]]
        if row["arm"] in group:
            raise ValueError("Duplicate mission arm")
        group[row["arm"]] = row
    for group in by_seed.values():
        hand = timeline(group.pop("patrol"))
        for row in group.values():
            yield compare(hand,timeline(row),activated(row))


def controls(batches):
    # For the one-frame runs the early decision log was drained at intermediate
    # frames. Use the complete half-second survey only, never infer interventions.
    for batch in ("pilot","single"):
        for mode in ("begin","off"):
            rows = [r for r in batches[batch] if r["reader"]==mode]
            if len(rows)!=2 or len({r["build"] for r in rows})!=1:
                raise ValueError("Unmatched repeat")
            yield batch,mode,compare(*(timeline(r) for r in rows),None)


def summary(pairs):
    out = Counter()
    for r in pairs:
        out["n"] += 1
        out[r["result"]] += 1
        out["active"] += bool(r["active"] and r["active"][0]<=r["common"])
        out["route"] += bool(r["route"])
        for key,t in r["diff"].items():
            out[key] += t is not None
    return dict(out)


def report(rows):
    counts = Counter()
    for r in rows:
        trial = timeline(r)
        counts.update(compact(window(trial,trial["first"]+EARLY)))
    return dict(n=len(rows),**counts)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--seed",type=int)
    parser.add_argument("--controls",action="store_true")
    args = parser.parse_args()
    start = monotonic()
    rows = list(paired_rows())
    pairs = list(comparisons(rows))
    if args.seed is not None:
        selected = [r for r in pairs if r["seed"]==args.seed]
        if not selected:
            parser.error("No such archived comparison")
        for r in selected:
            print(json.dumps(r))
    else:
        for arm in ("progress","distance","uniform"):
            for changed in (True,False):
                g = [r for r in pairs if r["arm"]==arm and r["result"].endswith("Only")==changed]
                print(arm,"changed" if changed else "same",json.dumps(summary(g)))
        for batch in (21000,21600):
            group = [r for r in rows if batch<=r["seed"]<batch+16]
            for arm in sorted({r["arm"] for r in group}):
                print(batch,arm,json.dumps(report([r for r in group if r["arm"]==arm])))
    if args.controls:
        batches,_ = contact_frames.archive()
        print("new",json.dumps(report(batches["new"])))
        for batch,mode,r in controls(batches):
            print(batch,mode,r["result"],r["diff"],r["route"])
    print(f"Verified in {monotonic()-start:.2f}s")


if __name__=="__main__":
    main()
