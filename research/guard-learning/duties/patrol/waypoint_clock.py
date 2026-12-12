"""Check waypoint distance at departure with measured and graph-only origins."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import json
from math import dist
from statistics import mean
from time import monotonic
from zipfile import ZipFile

from patrol import departure_clock as departure, onset, reach
from station import interrupted_travel as travel, second_contact


def graphs():
    with ZipFile(second_contact.STATION) as z:
        data = list(reach.read(z,"network"))
    network = reach.networks(data)
    centres = {}
    for r in data:
        name = r["name"]
        if name in network:
            for key in ("first","second"):
                rooms = {k:(x,y) for k,x,y,_,_ in r[key]["rooms"]}
                if centres.setdefault(name,rooms)!=rooms:
                    raise ValueError("Different hull centres")
    return {k:(v,centres[k]) for k,v in network.items()}


def origin(graph,centre,previous,room):
    doors = [pos for r,pos,links in graph.values() if r==room
             and any(graph[k][0]==previous for k in links)]
    return min(doors,key=lambda p:(dist(centre,p),p),default=centre)


def band(graph,room,xy,goal):
    path = reach.route(graph,room,xy,goal)
    if path is None:
        return None
    return int(path.travel>235)+int(path.travel>470)


def assign(rows,networks,native=False):
    """Identical start clocks and labels for personal-coordinate and graph forecasts."""
    checked,_ = departure.grouped(rows,native)
    result = {}
    for row in rows:
        if len(row["starts"])!=len(row["origins"]):
            raise ValueError("Missing departure origin")
        labels = iter(checked[row["seed"]])
        examples = result[row["seed"]] = []
        for (x,y,z),(previous,px,py) in zip(row["starts"],row["origins"]):
            if (z if native else y) in ("lost","short"):
                continue
            graph,centres = networks[x.layout]
            estimate = origin(graph,centres[x.room],previous,x.room)
            actual = band(graph,x.room,(px,py),x.goal)
            proxy = band(graph,x.room,estimate,x.goal)
            examples.append((actual,proxy,next(labels)))
        if next(labels,None) is not None:
            raise ValueError("Missed observed crossing")
    return result


def fit(examples,field,prior):
    buckets = [defaultdict(list) for _ in range(3)]
    for seed,starts in examples.items():
        for entry in starts:
            group = entry[field]
            if group is not None:
                buckets[group][seed].append(entry[2])
    result = {}
    for k,bucket in enumerate(buckets):
        rates = [tuple(map(mean,zip(*trials))) for trials in bucket.values()]
        result[k] = tuple(map(mean,zip(*([prior]*4+rates))))
    return result


def origin_errors(rows,examples):
    """Separate the centre fallback from the cases with a recorded previous room."""
    counts = {"noPrevious":Counter(),"previous":Counter()}
    for r in rows:
        origins = [previous for (previous,_,_),(_,y,_) in zip(r["origins"],r["starts"])
                   if isinstance(y,tuple)]
        if len(origins)!=len(examples[r["seed"]]):
            raise ValueError("Mismatched departure sample")
        for previous,(measured,estimated,_) in zip(origins,examples[r["seed"]]):
            group = counts["previous" if previous else "noPrevious"]
            group["n"] += 1
            if measured is None or estimated is None:
                group["missing"] += 1
            elif estimated!=measured:
                group["over" if estimated>measured else "under"] += 1
    return counts


def assess(training,rows,original,native=False):
    if training.keys() & rows.keys():
        raise ValueError("Shared opening in distance comparison")
    models = [fit(training,i,original) for i in (0,1)]
    uniform = departure.fit({s:[e[2] for e in v] for s,v in training.items()},original)
    errors = defaultdict(list)
    support = Counter()
    same = fallback = 0
    for cases in rows.values():
        per_seed = defaultdict(list)
        for actual,proxy,label in cases:
            support[str(proxy)] += 1
            same += actual==proxy and proxy is not None
            fallback += actual is None or proxy is None
            for name,estimate in (("clock",original),("uniform",uniform),
                                  ("measured",models[0].get(actual,original)),
                                  ("proxy",models[1].get(proxy,original))):
                per_seed[name].append(tuple((p-y)**2 for p,y in zip(estimate,label)))
        for name,values in per_seed.items():
            errors[name].append(tuple(map(mean,zip(*values))))
    score = {name:mean(map(mean,losses)) for name,losses in errors.items()}
    return dict(n=sum(support.values()),openings=len(errors["clock"]),bands=support,agree=same,
                missing=fallback,score=score,
                byTime={name:tuple(map(mean,zip(*losses))) for name,losses in errors.items()},
                improved=sum(mean(a)<mean(b) for a,b in zip(errors["proxy"],errors["clock"])),
                probabilities=models[1],
                passed=score["proxy"]<min(score["clock"],score["uniform"]))


def screen():
    rows = list(travel.station_rows())
    original = departure.prior(onset.clocks())
    network = graphs()
    old,second,last = [assign(rows[i:i+16],network) for i in (0,16,32)]
    exact = assign(rows[32:],network,True)
    results = dict(middle=assess(old,second,original),last=assess(old|second,last,original),
                   native=assess(old|second,exact,original))
    results["middle"]["origin"] = origin_errors(rows[16:32],second)
    results["last"]["origin"] = origin_errors(rows[32:],last)
    return results,all(r["passed"] for r in results.values())


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.parse_args()
    start = monotonic()
    results,passed = screen()
    for name,report in results.items():
        print(name,json.dumps(report))
    print("Eligible for training",passed)
    print("seconds",round(monotonic()-start,3))
