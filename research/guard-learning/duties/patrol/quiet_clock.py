"""Leave a complete start out of both quiet clocks, including cross-batch repeats."""
from collections import Counter, defaultdict
from contextlib import redirect_stdout
import io
import json
from statistics import mean
from time import monotonic

from patrol import departure_clock as departure, deviations, onset, reach, waypoint_clock as waypoint
from station import interrupted_travel as travel

FILES = ("itinerary-native","patrol-ordered-check","patrol-clock-validation")


def load():
    if not __debug__:
        raise RuntimeError("Leave archive checks enabled")
    with redirect_stdout(io.StringIO()):
        return {name:onset.trials.load(onset.RESULTS/(name+".jsonl.gz"),name!=FILES[0]) for name in FILES}


def excluding(batches,seed=None,*,layout=None):
    if (seed is None)==(layout is None):
        raise ValueError("Hold out one seed or one map")
    counts = {"regular":Counter(),"slow":Counter()}
    for name,rows in batches.items():
        counts["slow" if name==FILES[2] else "regular"].update(
            deviations.timings([r for r in rows if r["seed"]!=seed and r["layout"]!=layout]))
    return {p:tuple((120*t,kind,mass) for t,kind,mass in onset.weights(deviations.distribution(group)))
            for p,group in counts.items()}


def holdouts(rows=None):
    """Remove the destination map from the quiet prior and the station fit together."""
    batches = load()
    network = waypoint.graphs()
    if rows is None:
        rows = list(travel.station_rows())
    def layout(row):
        name, = set(x.layout for x,_,_ in row["starts"])
        return name
    for name in reach.LAYOUTS:
        training = [r for r in rows[:32] if layout(r)!=name]
        testing = [r for r in rows[32:] if layout(r)==name]
        prior = departure.prior(excluding(batches,layout=name))
        fitted = waypoint.assign(training,network)
        for native in (False,True):
            scored = waypoint.assign(testing,network,native)
            yield name,native,testing,fitted,scored,prior,network[name]


def cross_map():
    for name,native,_,fitted,scored,prior,_ in holdouts():
        result = waypoint.assess(fitted,scored,prior)
        yield dict(layout=name,native=native,fit=len(fitted),n=result["n"],
                   openings=result["openings"],improved=result["improved"],score=result["score"])


def fixed_inputs(row,scored,native,graph):
    """Expose the birth coordinate only while the local occupancy prefix is unbroken."""
    if len(row["births"])!=len(row["starts"]):
        raise ValueError("Missing initial-position history")
    seen = set()
    labels = iter(scored[row["seed"]])
    for (x,y,z),birth,(previous,_,_) in zip(row["starts"],row["births"],row["origins"]):
        first = x.slot not in seen
        seen.add(x.slot)
        if (z if native else y) in ("lost","short"):
            continue
        actual,proxy,label = next(labels)
        if birth is not None:
            if previous:
                raise ValueError("Stale birth position")
            group = "first" if first else "again"
            position = waypoint.band(graph,x.room,birth,x.goal)
        else:
            group = "entry" if previous else "gap"
            position = proxy
        yield group,(proxy,position,actual),label
    if next(labels,None) is not None:
        raise ValueError("Incomplete coordinate comparison")


def fixed():
    for name,native,testing,training,scored,prior,(graph,_) in holdouts():
        for field,method in enumerate(("measured","proxy")):
            curve = waypoint.fit(training,field,prior)
            counts = Counter()
            totals = defaultdict(lambda:[0.,0.,0.])
            sizes = [len(v) for v in scored.values() if v]
            for row in testing:
                for group,bands,truth in fixed_inputs(row,scored,native,graph):
                    counts[group] += 1
                    weight = 1/(len(sizes)*len(scored[row["seed"]]))
                    for i,k in enumerate(bands):
                        totals[group][i] += weight*onset.loss(curve.get(k,prior),truth)
            if sum(counts.values())!=sum(sizes):
                raise ValueError("Different fixed-table observations")
            yield dict(layout=name,native=native,fit=method,counts=counts,contribution=totals,
                       scores=list(map(sum,zip(*totals.values()))))


def examples(row,network):
    layout = row["layout"]
    graph,centres = network[layout]
    neighbours = travel.wait.junction.neighbors(layout)
    for slot in (0,1):
        samples = []
        for tick,pair in row["trace"]:
            if tick%travel.POLL:
                continue
            if tick!=len(samples)*travel.POLL:
                raise ValueError("Incomplete quiet clock")
            a = pair[slot]
            room,goal = a["room"],a["dest"]
            valid = bool(room and goal and goal!=room and a["action"]=="Patrol")
            samples.append(travel.Sample(room,a["action"],goal,valid))
        rooms = [x.room for x in samples]
        for x in travel.at_risk(row["seed"],layout,slot,samples,neighbours,include_start=True):
            if x.age:
                continue
            result = travel.first_entry(rooms,x.tick,travel.POLL,departure.TIMES[-1])
            if not isinstance(result,tuple):
                yield result
                continue
            start = x.tick//travel.POLL
            prev = next((r for r in reversed(rooms[:start]) if r!=x.room),0)
            point = waypoint.origin(graph,centres[x.room],prev,x.room)
            band = waypoint.band(graph,x.room,point,x.goal)
            yield band,tuple(int(result[0] is not None and result[0]<=t) for t in departure.TIMES)


def report():
    batches = load()
    network = waypoint.graphs()
    training = waypoint.assign(list(travel.station_rows())[:32],network)
    seeds = {r["seed"] for batch in batches.values() for r in batch}
    if len(seeds)!=8 or seeds & training.keys():
        raise ValueError("Unexpected quiet starts")
    priors = {s:departure.prior(excluding(batches,s)) for s in seeds}
    models = {s:waypoint.fit(training,1,priors[s]) for s in seeds}
    errors = defaultdict(lambda:defaultdict(list))
    skipped = defaultdict(Counter)
    for name,rows in batches.items():
        for r in rows:
            s = r["seed"]
            for item in examples(r,network):
                for label in (name,"all"):
                    if isinstance(item,str):
                        skipped[label][item] += 1
                        continue
                    band,y = item
                    pair = priors[s],models[s].get(band,priors[s])
                    errors[label][s].append([onset.loss(p,y) for p in pair])
    for name in (*FILES,"all"):
        group = errors[name]
        losses = [tuple(map(mean,zip(*g))) for g in group.values()]
        yield dict(batch=name,openings=len(group),n=sum(map(len,group.values())),excluded=skipped[name],
                   score=tuple(map(mean,zip(*losses))),improved=sum(b<a for a,b in losses))


if __name__=="__main__":
    from argparse import ArgumentParser
    parser = ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--cross-map",action="store_true")
    group.add_argument("--fixed",action="store_true")
    args = parser.parse_args()
    start = monotonic()
    for row in (fixed() if args.fixed else cross_map() if args.cross_map else report()):
        print(json.dumps(row))
    print("seconds",round(monotonic()-start,3))
