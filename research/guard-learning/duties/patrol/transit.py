"""Test first and second room-change forecasts against archived local NPC trajectories."""
from bisect import bisect_right
from collections import Counter, namedtuple
from math import dist, fsum
import json
from statistics import mean, median
from time import monotonic
from zipfile import ZipFile

from patrol import dawn, duet, onset, reach
from station import resume

Point = namedtuple("Point", "tick room xy goal")
HORIZONS = (120, 240)
FILE = onset.FILE.with_name("patrol-transit.json")


def segments(points, graph):
    """Follow the actor across interruptions. End each leg on its first observed crossing."""
    if not points[0].goal or points[0].goal == points[0].room:
        raise ValueError("Missing initial patrol request")
    if not points[0].room:
        raise ValueError("Missing initial room")
    result = []
    i = 0
    for leg in range(2):
        start = points[i]
        goal = start.goal if start.goal != start.room else 0
        path = reach.route(graph, start.room, start.xy, goal)
        via = graph[path.entry][0] if path else None
        redirected = False
        while i+1 < len(points):
            i += 1
            p = points[i]
            if not p.room or p.tick <= points[i-1].tick:
                raise ValueError("Unobserved room or reversed time")
            if p.room != start.room:
                break
            if goal and p.goal and p.goal not in (start.room, goal):
                redirected = True
        end = points[i]
        entered = end.room if end.room != start.room else None
        kind = ("censored" if not entered else "unplanned" if not goal else
                "goal" if entered == goal else "via" if entered == via else "other")
        result.append(dict(start=start.tick, source=start.room, xy=start.xy, goal=goal,
                           travel=path.travel if path else None, via=via,
                           duration=end.tick-start.tick, entered=entered, kind=kind,
                           redirected=redirected, returned=leg == 1 and entered == points[0].room))
        if not entered:
            break
    return result


def quiet(rows, graphs, staged):
    for row in rows:
        layout = dict(zip("AB", reach.LAYOUTS))[row["key"]]
        for track in row["tracks"]:
            for actor in range(2):
                observations = []
                for tick, raw in enumerate(track["frames"], 1):
                    room, x, y, goal, patrol = raw[18*actor:18*actor+5]
                    if tick > int(staged):
                        observations.append(Point(tick, room, (x,y), goal if patrol else 0))
                yield segments(observations, graphs[layout])


def cohorts(*, choices=False):
    with ZipFile(duet.ARCHIVE) as z:
        duet.verify_archive(z, {"duet":duet.BUILD, "choice":duet.CHOICE_BUILD})
        rows, extra = (list(map(json.loads, z.open(name+".jsonl"))) for name in ("duet", "makeup"))
        duet.passive(rows, extra)
        fitting = rows + extra
        original = []
        if choices:
            candidate, repeat = (list(map(json.loads, z.open(name+".jsonl"))) for name in ("choice","repeat"))
            duet.choices(candidate, repeat)
            original = [r for r in candidate if r["tracks"][0]["arm"] == "original"]
    with ZipFile(dawn.ARCHIVE) as z:
        duet.verify_archive(z, dawn.BUILDS)
        rows = list(map(json.loads, z.open("screen.jsonl")))
        dawn.screen(rows)
        return fitting, original, [r for r in rows if r["mode"] == "base"]


def archives(graphs, records=None):
    rows, _, base = cohorts() if records is None else records
    fitting = list(quiet(rows, graphs, False))
    checking = list(quiet(base, graphs, True))
    if len(fitting) != 128 or len(checking) != 32:
        raise ValueError("Incomplete quiet cohorts")
    return fitting, checking


def station(graphs, references):
    for row in resume.contact.paired_rows():
        if row["arm"] != "patrol":
            continue
        ref = references[row["seed"]]
        frames = list(resume.samples(row))
        graph = graphs[ref["layout"]]
        for role, key in zip(resume.ROLES, map(str, row["ids"])):
            actor = ref["actors"][role]
            observations = []
            for t, states, nav, _ in frames:
                a = nav[key]
                if not resume.mobile(states[key]):
                    break
                observations.append(Point(t, states[key]["hull"], (a.x,a.y), a.patrol if a.action == "Patrol" else 0))
            first = observations[0]
            legs = segments(observations[actor["onset"]//30:], graph)
            changes = [[s["start"]+s["duration"],s["entered"]] for s in legs if s["entered"]]
            if ((first.tick, first.room, legs[0]["start"], legs[0]["source"], legs[0]["goal"], changes) !=
                    (0, actor["origin"], actor["onset"], actor["source"], actor["goal"], actor["changes"])):
                raise ValueError("Different patrol or change times")
            yield row["seed"], role, first, legs


def factor(travel):
    return .5 + travel / 235


class Curve:
    """Step function of cumulative exits, with unobserved tail mass kept in the room."""
    def __init__(self, observations):
        totals, exits = Counter(), Counter()
        for time, crossed in observations:
            if time < 0 or (crossed and time == 0):
                raise ValueError("Invalid exposure")
            totals[time] += 1
            exits[time] += int(crossed)
        at_risk = sum(totals.values())
        if not at_risk:
            raise ValueError("Empty time sample")
        survival = 1.
        self.times, self.probabilities = [], [0.]
        for time in sorted(totals):
            if exits[time]:
                survival *= (at_risk-exits[time])/at_risk
                self.times.append(time)
                self.probabilities.append(1-survival)
            at_risk -= totals[time]

    def cdf(self, ticks, scale):
        return self.probabilities[bisect_right(self.times, ticks/scale)]

    def jumps(self, scale):
        for i,t in enumerate(self.times):
            yield t*scale, self.probabilities[i+1]-self.probabilities[i]


def fit(pairs):
    result = []
    for i in range(2):
        rows = [pair[i] for pair in pairs if len(pair)>i]
        pool = Curve((s["duration"], bool(s["entered"])) for s in rows)
        scaled = Curve((s["duration"]/factor(s["travel"]), bool(s["entered"]))
                       for s in rows if s["travel"] is not None)
        result.append((pool, scaled))
    return result


def clock(model, travel):
    pool, scaled = model
    return (pool, 1.) if travel is None else (scaled, factor(travel))


def events(model, lengths, start):
    (first, x), (second, y) = [clock(m, d) for m,d in zip(model,lengths)]
    result = []
    for deadline in onset.TIMES:
        remaining = deadline-start
        result.append(first.cdf(remaining, x))
        result.append(fsum(p*second.cdf(remaining-t, y) for t,p in first.jumps(x) if t < remaining))
    return result


def itinerary(graph, origin, requested=None):
    """The next position is a predicted entry waypoint, never a measured future crossing."""
    neighbors = onset.links(graph)
    room, xy = origin.room, origin.xy
    visited = set()
    lengths = [None,None]
    for i in range(2):
        visited.add(room)
        choices = neighbors.get(room, [])
        if not choices:
            break
        goal = requested if i == 0 and requested else next((v for v in choices if v not in visited), choices[0])
        path = reach.route(graph, room, xy, goal)
        if not path:
            break
        lengths[i] = path.travel
        room, xy, _ = graph[path.entry]
    return lengths


def starts(references, held_out, seen, role=None):
    # Select the whole block before reading any actor from it.
    batch = [r for seed,r in references.items() if 21000 <= seed < 21016 and seed != held_out]
    same = Counter(r["actors"][role]["onset"] for r in batch
                   if role and r["actors"][role]["seen"] == seen)
    return same or Counter(a["onset"] for r in batch for a in r["actors"].values() if a["seen"] == seen)


def onset_loss(weights, actor):
    estimated = [sum(n for t,n in weights.items() if t <= limit)/sum(weights.values()) for limit in onset.TIMES]
    return onset.loss(estimated, onset.onset(actor))


def diagnose(model, graph, first, leg, lengths, truth):
    # Judge-only information. Never use these outputs to construct a forecast.
    point = Point(leg["start"],leg["source"],leg["xy"],leg["goal"])
    links = onset.links(graph)
    early, late = links[first.room][0], links[point.room][0]
    alternatives = dict(exactStart=lengths, exactPosition=itinerary(graph, point),
                        exactRequest=itinerary(graph, point, point.goal), poolAtStart=[None,None])
    return dict(moved=point.room != first.room, far=dist(point.xy,first.xy)>=235,
                changed=early != late, requested=late == point.goal,
                crossed=bool(leg["entered"]), matched=leg["entered"] == early,
                laterMatched=leg["entered"] == late,
                loss={k:onset.loss(events(model,path,point.tick),truth) for k,path in alternatives.items()})


def diagnostics(people):
    checks = [p["diagnosis"] for p in people]
    counts = {k:sum(x[k] for x in checks) for k in checks[0] if k != "loss"}
    counts["loss"] = {k:mean(x["loss"][k] for x in checks) for k in checks[0]["loss"]}
    counts["startLoss"] = {k:mean(p["startLoss"][k] for p in people) for k in ("seen","role")}
    return counts


def forecast(model, paths, weights):
    if not weights:
        raise ValueError("No matching training actors")
    total = sum(weights.values())
    samples = [tuple(x*n/total for x in events(model,paths,t)) for t,n in weights.items()]
    return tuple(map(fsum, zip(*samples)))


def score_segments(pairs, model):
    scores = {}
    overall = {"pool":[], "geometry":[]}
    for i in range(2):
        rows = [pair[i] for pair in pairs if len(pair)>i]
        errors = {"pool":[], "geometry":[]}
        for s in rows:
            for t in HORIZONS:
                if not s["entered"] and s["duration"] < t:
                    continue
                truth = int(bool(s["entered"]) and s["duration"] <= t)
                for name in errors:
                    c, scale = clock(model[i], s["travel"] if name == "geometry" else None)
                    errors[name].append((c.cdf(t,scale)-truth)**2)
        for name, values in errors.items():
            overall[name].extend(values)
        groups = {}
        for label, low, high in (("short",0,235), ("long",235,float("inf"))):
            group = [s for s in rows if s["travel"] is not None and low <= s["travel"] < high]
            observed = [s["duration"] for s in group if s["entered"]]
            groups[label] = dict(n=len(group), exits=len(observed), medianTicks=median(observed) if observed else None)
        scores[str(i+1)] = dict(n=len(rows), kinds=dict(Counter(s["kind"] for s in rows)),
                                missing=sum(s["travel"] is None for s in rows),
                                redirects=sum(s["redirected"] for s in rows),
                                returns=sum(s["returned"] for s in rows),
                                unknown=len(rows)*len(HORIZONS)-len(errors["pool"]), groups=groups,
                                loss={k:mean(v) for k,v in errors.items()})
    scores["loss"] = {k:mean(v) for k,v in overall.items()}
    return scores


def score_missions(people):
    result = {"actual":[sum(col) for col in zip(*(p["actual"] for p in people))]}
    for name in people[0]["estimates"]:
        predictions = [p["estimates"][name] for p in people]
        scores = [onset.loss(pred,p["actual"]) for p,pred in zip(people,predictions)]
        result[name] = dict(loss=mean(scores), expected=list(map(fsum,zip(*predictions))),
                            byLeg=[mean(onset.loss(pred[i::2],p["actual"][i::2])
                                        for p,pred in zip(people,predictions)) for i in range(2)])
    return result


def evaluate(records=None):
    with ZipFile(resume.contact.STATION) as z:
        graphs = reach.networks(reach.read(z,"network"))
    training, checking = archives(graphs, records)
    model = fit(training)
    references = {r["seed"]:r for r in resume.verified()}
    previous = {r["seed"]:r for r in onset.verified()}
    data = {"fit":[], "check":[]}
    for seed, role, first, legs in station(graphs,references):
        ref = references[seed]
        old = previous[seed]["actors"][role]
        actor = ref["actors"][role]
        weights = starts(references, seed, actor["seen"])
        by_role = starts(references, seed, actor["seen"], role)
        lengths = itinerary(graphs[ref["layout"]], first)
        estimates = {k:v["personal"] for k,v in old["predictions"].items()}
        estimates.update(pool=forecast(model,[None,None],weights),
                         geometry=forecast(model,lengths,weights),
                         rolePool=forecast(model,[None,None],by_role))
        probe = diagnose(model,graphs[ref["layout"]],first,legs[0],lengths,old["target"])
        data[previous[seed]["split"]].append(dict(seed=seed, role=role, lengths=lengths,
                    legs=legs, actual=old["target"], estimates=estimates, diagnosis=probe,
                    startLoss=dict(seen=onset_loss(weights,actor),role=onset_loss(by_role,actor))))
    report = {"quiet":score_segments(checking,model),"training":score_segments(training,model)}
    for split,people in data.items():
        if Counter((p["seed"],p["role"]) for p in people) != Counter(
                (r["seed"],role) for r in previous.values() if r["split"] == split for role in resume.ROLES):
            raise ValueError("Missing or duplicated opening")
        report[split] = score_segments([p["legs"] for p in people],model)
        report[split]["mission"] = score_missions(people)
        report[split]["diagnostic"] = diagnostics(people)
    report["rolePassed"] = all(report[k]["mission"]["rolePool"]["loss"] < report[k]["mission"]["pool"]["loss"]
                         and report[k]["diagnostic"]["startLoss"]["role"] < report[k]["diagnostic"]["startLoss"]["seen"]
                         for k in data)
    report["pass"] = (all(report[k]["loss"]["geometry"] < report[k]["loss"]["pool"]
                          for k in ("quiet","check")) and
                      all(report[k]["mission"]["geometry"]["loss"] < report[k]["mission"][other]["loss"]
                          for k in data for other in ("regular","slow","pool")))
    return report, data


def serialize(report):
    return json.dumps(report, sort_keys=True, indent=2, allow_nan=False)+"\n"


def verified(records=None):
    report, data = evaluate(records)
    if serialize(report) != FILE.read_text():
        raise ValueError("Changed two-leg calibration")
    return report, data


if __name__ == "__main__":
    begin = monotonic()
    results, _ = verified()
    print(serialize(results))
    print(f"Verified in {monotonic()-begin:.2f}s")
