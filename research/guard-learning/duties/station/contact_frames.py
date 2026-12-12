"""Validate native clock boundaries and resample the same five NPCs at different rates."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
import json
from statistics import median
from time import monotonic
from zipfile import ZipFile

from patrol.handoff import layouts, verify_encounter
from patrol import reach
from station import contact_clock, contact_estimate
from station.contact_estimate import active_rooms, RESIDENTS, VISITORS
from station.survey import decode, samples
from station.second_contact import paired_rows

FILE = reach.ROOT / "archives/station-contact-native.zip"
BUILDS = dict(eye="d3047964681615ebdb3b8a8f373bb1dcdbd530b16cd29355496977592febaec5",
              early="bba1e2bee053b338c1842702f30e4d0083cb43e53515b7169c920dc2a5ef47a2")
DIGESTS = {
    "pilot": "b5e1f92bb460e9df3a3389de3e2056d3b82165f1504f8d0197edabe7dffbd558",
    "single": "8a27e494a4cc208aac04aabf2f533a80a44ada6215159365bf02e571c727f6db",
    "first": "4549bd2de5e28de79e6fa451c10fdebfd3191fb99088fbf5da8a8bcb589db275",
    "second": "8c3fc1c86e7cf97ecb12d5778e474c961a70a0f2b1292517942ec7ba2cb502b5",
    "new": "a819a21c89cb4453714a01e3300a70bb6df88eacc3172f1d208197384ea13a24"
}


def check_observed(ids,nav,events,tick):
    for i in RESIDENTS:
        if ids[i] not in nav:
            continue
        marks = nav[ids[i]].observed
        for j in VISITORS:
            if (int(ids[j]) in marks)!=(events.get((i,j),1801)<=tick):
                raise ValueError(f"First cumulative sight differs at {tick} for {i}/{j}")


def validate(row,*,observation_limit=1800):
    verify_encounter(row,row["fixture"],observation_limit=observation_limit)
    ids = list(map(str,row["ids"]))
    last = row["trace"][-1][0]
    data = row["frames"]
    rooms = data["rooms"]
    old = list(samples(row))
    on = row["reader"]=="begin"
    if not on:
        if row["reader"]!="off" or any(data.values()):
            raise ValueError("The clock was not off")
    elif len(rooms)!=last+1 or any(len(r)!=5 or any(type(v)!=int or v<0 for v in r) for r in rooms):
        raise ValueError("Missing a frame or actor")
    events = {}
    for t,a,b,x,y in data["visits"]:
        if (not 0<t<=last or a not in RESIDENTS or b not in VISITORS or (a,b) in events
                or t<max(events.values(),default=0) or min(x,y)<0):
            raise ValueError("Unexpected, duplicate or out-of-order observation")
        events[a,b] = t
    patrols = data["patrols"]
    if (len({a for t,a,x in patrols})!=len(patrols)
            or any(not 0<t<=last or a not in RESIDENTS or x<0 for t,a,x in patrols)):
        raise ValueError("Invalid first patrol")
    for t,state,nav,_ in old:
        if on:
            if active_rooms(ids,state)!=rooms[t]:
                raise ValueError(f"Independent room check failed at {t}")
            check_observed(ids,nav,events,t)
    if "single" in row:
        if len(row["single"])!=min(300,last):
            raise ValueError("Incomplete independent one-frame read")
        for t,(state,fields) in enumerate(row["single"],1):
            nav = {k:decode(v) for k,v in fields.items()}
            if not set(ids)==set(state) or not all(ids[k] in nav for k in RESIDENTS):
                raise ValueError("Missing one-frame resident")
            if on:
                if active_rooms(ids,state)!=rooms[t]:
                    raise ValueError(f"Single-frame occupancy mismatch at {t}")
                check_observed(ids,nav,events,t)
            if t%30==0 and (state!=old[t//30][1] or nav!=old[t//30][2]):
                raise ValueError("One-frame and ordinary polling disagree")


def name_of(batch):
    return "early" if batch=="first" else "eye"


def details(data,j,step=1,until=None):
    rooms = data["rooms"]
    stop = len(rooms)-1 if until is None else min(until,len(rooms)-1)
    hits = [e for e in data["visits"] if e[2]==j and e[0]<=stop]
    first = hits[0][0] if hits else None
    shared = next((t for t in range(0,stop+1,step) if rooms[t][j] and any(
        rooms[t][i]==rooms[t][j] for i in RESIDENTS)),None)
    seen = None if first is None else (first+step-1)//step*step
    # A terminal poll which is not on this grid is not an extra sample.
    if seen is not None and seen>stop:
        seen = None
    return {k:v for k,v in (("shared",shared),("tracked",seen)) if v is not None}


def classify(row,j):
    f = row["frames"]
    all_frames = details(f,j)
    first = all_frames.get("tracked")
    shared = all_frames.get("shared")
    polls = [details(f,j,step) for step in (30,120)]
    earliest = [e for e in f["visits"] if e[2]==j and e[0]==first]
    # A controller event is within a frame. Simultaneous post-update occupancy
    # does not establish which came first. Require every tied observer to agree.
    apart = bool(earliest) and all(x and y and x!=y for _,_,_,x,y in earliest)
    confirmed = apart and (shared is None or first<shared)
    return dict(seed=row["seed"],arm=row["arm"],guest=j,initial=shared==0,seen=first,shared=shared,
                event=earliest,cross=confirmed,order=contact_clock.order(all_frames),
                polls=polls,miss=[shared is not None and "shared" not in p for p in polls],
                late=[shared is not None and p.get("shared",float("inf"))>shared for p in polls])


def schedule(batch):
    names = dict(pilot=(21613,"patrol"),single=(21613,"patrol"))
    for i in range(4):
        if batch in names:
            yield i,*names[batch]
        elif batch=="first":
            yield i,(21007,21010)[i//2],("patrol","progress")[i%2]
        elif batch=="second":
            yield i,(21609,21613)[i//2],("patrol","distance")[i%2]
        elif batch=="new":
            for j in range(4):
                yield i,22400+j*4+(i+j)%4,"patrol"
        else:
            raise ValueError("Unknown batch")


def check_batches(batches):
    old = {(r["seed"],r["arm"]):r for r in paired_rows()}
    if set(batches)!={"pilot","single","first","second","new"}:
        raise ValueError("Missing experiment")
    def start_key(r):
        f = r["fixture"]
        return tuple(f[k] for k in ("layout","elite","hunter","goal"))
    used = {start_key(r) for r in old.values()}
    for batch,rows in batches.items():
        if [(r["worker"],r["seed"],r["arm"]) for r in rows]!=list(schedule(batch)):
            raise ValueError("Incomplete or shifted run schedule")
        for r in rows:
            validate(r)
            off = batch=="pilot" and r["worker"]%2==1 or batch=="single" and r["worker"]%2==0
            if (off!=(r["reader"]=="off") or r["build"]!=BUILDS[name_of(batch)] or
                    ("single" in r)!=(batch=="single")):
                raise ValueError("Wrong build, sampling mode or control")
            if batch=="new":
                index = r["seed"]-22400
                name = reach.LAYOUTS[index%2]
                en,hn = bool(index&2),bool(index&4)
                f = r["fixture"]
                if ((f["layout"],f["en"],f["hn"])!=(name,en,hn) or
                        list(start_key(r)[1:])!=layouts(name)[en,hn][32+index//8]):
                    raise ValueError("Wrong fresh opening or distance stratum")
                if start_key(r) in used:
                    raise ValueError("Reused evaluation fixture")
                used.add(start_key(r))
            elif r["fixture"]!=old[r["seed"],r["arm"]]["fixture"]:
                raise ValueError("Historical opening changed")
        if batch=="new":
            for base in (22400,22408):
                design = [(r["fixture"]["layout"],r["fixture"]["en"],r["fixture"]["hn"])
                          for r in rows if base<=r["seed"]<base+8]
                if len(set(design))!=8 or set(g[0] for g in design)!=set(reach.LAYOUTS):
                    raise ValueError("Unbalanced fresh openings")


def cases(rows):
    return [classify(r,j) for r in rows if r["reader"]=="begin" for j in VISITORS]


def summarize(records):
    return dict(n=len(records),orders=dict(Counter(r["order"] for r in records)),
                cross=sum(r["cross"] for r in records),ever=sum(r["shared"] is not None for r in records),
                missed=[sum(r["miss"][i] for r in records) for i in (0,1)],
                delayed=[sum(r["late"][i] and not r["miss"][i] for r in records) for i in (0,1)],
                sampled=[dict(Counter(contact_clock.order(r["polls"][i]) for r in records)) for i in (0,1)])


def ranking(rows):
    paired = defaultdict(dict)
    for r in rows:
        paired[r["seed"]][r["arm"]=="patrol"] = r["frames"]
    result = {}
    for seed,pair in paired.items():
        stop = min(len(f["rooms"])-1 for f in pair.values())
        result[seed] = [[contact_clock.compare(details(pair[True],j,step,stop),
                                               details(pair[False],j,step,stop))
                         for step in (1,30,120)] for j in VISITORS]
    return result


def first_observers(rows):
    """Count each confirmed cross-room event once, keeping ties distinct."""
    links = contact_estimate.connections()
    roles = {0:"resident",1:"hunter",3:"ordinary"}
    observers,neighbors,patrols = Counter(), Counter(), Counter()
    for row in rows:
        edges = links[row["fixture"]["layout"]]
        for v in cases([row]):
            if not v["cross"]:
                continue
            events = v["event"]
            observers[roles[events[0][1]] if len(events)==1 else "tie"] += 1
            flags = {(x,y) in edges for _,_,_,x,y in events}
            neighbors["mixed" if len(flags)>1 else "direct" if True in flags else "other"] += 1
            earlier = {i for t,i,_ in row["frames"]["patrols"] if i in (0,1) and t<v["seen"]}
            patrols[len(earlier)] += 1
    return dict(roles=dict(observers),links=dict(neighbors),priorPatrolRequests=dict(patrols))


def report(batches):
    check_batches(batches)
    fresh = batches["new"]
    groups = {"controls":batches["pilot"]+batches["single"],
              "regression":batches["first"]+batches["second"],
              "22400":[r for r in fresh if r["seed"]<22408],
              "22408":[r for r in fresh if r["seed"]>=22408]}
    edges = contact_estimate.connections()
    estimates,values = contact_estimate.evaluate(fresh,edges,contact_estimate.training(edges))
    all_rows = [r for group in groups.values() for r in group if r["reader"]=="begin"]
    counts = dict(rounds=sum(map(len,groups.values())),enabled=len(all_rows),
                  frames=sum(len(r["frames"]["rooms"])-1 for r in all_rows),
                  polls=sum(len(r["survey"]) for r in all_rows),
                  single=sum(len(r.get("single",[])) for r in all_rows))
    return dict(counts=counts,initial=summarize([r for r in cases(all_rows) if r["initial"]]),
                separate={k:summarize([r for r in cases(v) if not r["initial"]]) for k,v in groups.items()},
                rankings=ranking(groups["regression"]),validation=estimates,bySeed=values)


def archive():
    with ZipFile(FILE) as z:
        for name,digest in BUILDS.items():
            if sha256(z.read("test/"+name+"-server.dll")).hexdigest()!=digest:
                raise ValueError("Unverified isolated build")
        rows = {}
        for name,digest in DIGESTS.items():
            raw = z.read(name+".jsonl")
            if sha256(raw).hexdigest()!=digest:
                raise ValueError("Unexpected archive contents")
            rows[name] = list(map(json.loads,raw.splitlines()))
        result = report(rows)
        if encoded(result)!=z.read("report.json"):
            raise ValueError("Contact clocks changed")
    return rows,result


def encoded(data):
    return (json.dumps(data,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--seed",type=int)
    args = parser.parse_args()
    begin = monotonic()
    rows,result = archive()
    with ZipFile(FILE) as z:
        print("Batch seconds",json.loads(z.read("elapsed.json")))
    print("Fresh medians", {k:median(r[k] for r in rows["new"]) for k in ("wall","advance","readTime")})
    print("Fresh cross-room first observers",first_observers(rows["new"]))
    if args.seed is not None:
        if not any(r["seed"]==args.seed for group in rows.values() for r in group):
            parser.error("Unknown seed")
        for name,group in rows.items():
            for r in group:
                if r["seed"]==args.seed:
                    print(name,r["worker"],r["reader"],json.dumps(cases([r])))
    for k,v in result.items():
        if k!="bySeed":
            print(k,json.dumps(v))
    print(f"Verified in {monotonic()-begin:.2f}s")


if __name__=="__main__":
    main()
