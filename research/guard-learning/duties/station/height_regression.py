"""Inspect archived patrol requests and the matched five-person map-only regression."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import groupby
import json
from time import monotonic
from zipfile import ZipFile

from patrol import crossing, step_height
from station import after_contact as contact

SEEDS = (21014,21602,21606,22404,22406,22410)
SOURCE = 155
TARGET = 157
MISSION_HASH = "b714b12ba0f945549598bd944d6e2a3368cae91edffde8329503e1957a0c5bb8"


def sightings(trial,k):
    return [(i,a[k]) for i,a in enumerate(trial["polls"])
            if a[k]["room"]==SOURCE and a[k]["request"]==TARGET]


def historical(rows):
    totals = Counter()
    low = set()
    for r in rows:
        if r["fixture"]["layout"]!=step_height.MAP.stem:
            continue
        trial = contact.timeline(r)
        for k in range(3):
            matches = sightings(trial,k)
            if not matches:
                continue
            first,p = matches[0]
            below = p["y"]<400
            if below:
                low.add(r["seed"])
            key = "low" if below else "high"
            totals[key] += 1
            totals[key+"Polls"] += len(matches)
            totals[key+"Failed"] += sum(a["path"]=="unreachable" for _,a in matches)
            totals[key+"Entered"] += any(q[k]["room"]==TARGET for q in trial["polls"][first+1:])
    return dict(totals,seeds=sorted(low))


def control(row):
    """Compare the same roster slot even if it never issues the expected request."""
    trial = contact.timeline(row)
    origins = trial["polls"][0]
    slots = [i for i in (0,1) if origins[i]["room"]==SOURCE]
    if len(slots)!=1:
        raise ValueError("Expected one elite in the starting room")
    k = slots[0]
    matching = sightings(trial,k)
    trace = [p[k] for p in trial["polls"]]
    win = trial["end"] in ("wipe","withdraw")
    result = dict(role=contact.ROLES[k],win=win,observations=len(matching),
                  firstRoomTick=next((i*contact.POLL for i,b in enumerate(trace) if b["room"]==TARGET),None),
                  lastTick=(len(trace)-1)*contact.POLL,
                  unreachable=sum(v["path"]=="unreachable" for _,v in matching))
    if not matching:
        return dict(result,status="noRequest",arrived=False)
    j,a = matching[0]
    later = trace[j+1:j+11]
    first = next((i for i,b in enumerate(later,1) if b["room"] not in (0,SOURCE)),None)
    entered = next((i for i,b in enumerate(later,1) if b["room"]==TARGET),None)
    # Diagnostic only. An old path can persist even when no new movement was
    # requested. Use the full seek counter, including non-patrol actions.
    intervals = later[:first-1] if first else later
    silent = (b["room"]==SOURCE and b["path"]=="unreachable" and not b["attempts"] for b in intervals)
    gap = max((len(list(g)) for zero,g in groupby(silent) if zero),default=0)
    status = ("entered" if entered else "otherRoom" if first else "inactive" if any(not q["room"] for q in later)
              else "truncated" if len(later)<10 else "stayed")
    return dict(result,request=j*contact.POLL,y=a["y"],path=a["path"],status=status,
                node=a["node"],end=a["end"],minX=min(b["x"] for b in trace[:j+1]),silentTicks=gap*contact.POLL,
                firstOpen=next((i*contact.POLL for i,b in matching if b["path"]=="open" and b["end"]==TARGET),None),
                arrived=entered is not None,delay=None if not entered else entered*contact.POLL,
                exit=later[first-1]["room"] if first else None)


def evaluate(rows,reference):
    digests = step_height.verified_layouts()
    groups = defaultdict(dict)
    for worker in range(4):
        group = [r for r in rows if r["worker"]==worker]
        expected = SEEDS if worker<2 else SEEDS[3:]+SEEDS[:3]
        if tuple(r["seed"] for r in group)!=expected:
            raise ValueError("Repeated or missing map run")
    if len(rows)!=24:
        raise ValueError("Unexpected mission count")
    for r in rows:
        seed,i = r["seed"],r["worker"]
        original = reference[seed]
        variant = "B" if i in (1,2) else "A"
        if (r["layoutHash"]!=digests[variant] or r["arm"]!="patrol" or r["build"]!=crossing.TASK_BUILD
                or r["end"] not in ("wipe","withdraw","draw") or r["fixture"]!=original["fixture"]
                or r["entrants"]!=[r["ids"][2],r["ids"][4]] or len(set(r["ids"]))!=5
                or r["end"]=="draw" and r["trace"][-1][0]!=1800):
            raise ValueError("Wrong build, layout, opening or endpoint")
        def start_key(t):
            return (t["exit"],[t["trace"][0][1][str(k)]["hull"] for k in t["ids"]],
                    [[a[v] for v in ("kit","mags","inGun","rounds")] for a in t["prepared"]])
        if start_key(r)!=start_key(original):
            raise ValueError("Changed initial placement or equipment")
        for slot,role in enumerate(contact.ROLES[:2]):
            actor = r["ids"][slot]
            receipt = r["receipts"][role].splitlines()
            if receipt[:2]!=[f"DDATIME id={actor} mode=0",f"DDALINE id={actor} enabled=0"]:
                raise ValueError("Nonbaseline controller")
        if r["receipts"]["ordinary"]!="DDADUTY off":
            raise ValueError("Unexpected third patrol")
        list(contact.survey.choices(r))
        crossing.events(r)
        groups[seed][i] = control(r)
    result = {}
    for version,workers in (("A",(0,3)),("B",(1,2))):
        runs = [d[i] for d in groups.values() for i in workers]
        result[version] = dict(arrivals=sum(r["arrived"] for r in runs),wins=sum(r["win"] for r in runs),
            ever=sum(r["firstRoomTick"] is not None for r in runs),
            silentTicks=[r.get("silentTicks") for r in runs if r["role"]=="hunter"],
            firstPaths=dict(Counter(f'{r["path"]}/{r["node"]}/{r["end"]}' if r["observations"]
                                    else "noRequest" for r in runs)),
            counts=dict(Counter(r["status"] for r in runs)),
            unreachable=sum(r["unreachable"] for r in runs),requests=sum(r["observations"] for r in runs),
            otherFirst=sum(r.get("exit") not in (None,TARGET) for r in runs),
            disagreed=[s for s,d in groups.items() if d[workers[0]]["win"]!=d[workers[1]]["win"]])
    def totals(d,i,j):
        return int(d[i]["arrived"])+int(d[j]["arrived"])
    repaired = [s for s,d in groups.items() if totals(d,0,3)<2 and totals(d,1,2)==2]
    lost = [s for s,d in groups.items() if totals(d,0,3)==2 and totals(d,1,2)==0]
    pairs = [(d[i],d[j]) for d in groups.values() for i,j in ((0,1),(3,2))]
    return dict(**result,repaired=repaired,lost=lost,passed=len(repaired)>=4 and not lost,
                gains=sum(b["win"] and not a["win"] for a,b in pairs),
                losses=sum(a["win"] and not b["win"] for a,b in pairs),groups=dict(groups))


def read():
    with ZipFile(step_height.ARCHIVE) as archive, ZipFile(crossing.ARCHIVE) as builds:
        raw = archive.read("mission.jsonl")
        if (sha256(raw).hexdigest()!=MISSION_HASH or
                sha256(builds.read("test/budget-server.dll")).hexdigest()!=crossing.TASK_BUILD):
            raise ValueError("Changed mission records or controller")
    batches,_ = contact.contact_frames.archive()
    old,new = list(contact.paired_rows()),batches["new"]
    reference = {r["seed"]:r for r in old+new if r["arm"]=="patrol"}
    history = [historical(old),historical(new)]
    if sorted(h for batch in history for h in batch["seeds"])!=list(SEEDS):
        raise ValueError("Unexpected historical selection")
    return list(map(json.loads,raw.splitlines())),reference,history


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--seed",type=int,choices=SEEDS)
    args = parser.parse_args()
    start = monotonic()
    rows,reference,history = read()
    result = evaluate(rows,reference)
    groups = result.pop("groups")
    print(json.dumps(dict(history=history,**result)))
    if args.seed is not None:
        print(json.dumps(groups[args.seed]))
    print(f"Verified in {monotonic()-start:.2f}s")
