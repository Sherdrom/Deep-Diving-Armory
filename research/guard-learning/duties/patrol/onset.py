"""Leave out whole openings and check predictive room-change timing on the second batch."""
from collections import Counter
from contextlib import redirect_stdout
import io
from functools import lru_cache
import json
from statistics import mean
from zipfile import ZipFile

from patrol import clock as trials, deviations, reach
from patrol.coverage import MODELS, RESULTS
from station import resume


TIMES = (120, 240, 360)
METHODS = ("immediate", "pooled", "personal", "paused", "observed")
FILE = RESULTS/"patrol-onset.jsonl"


def links(graph):
    result = {}
    for room, _, peers in graph.values():
        result.setdefault(room, set()).update(graph[j][0] for j in peers if graph[j][0] != room)
    return {k: sorted(v) for k, v in result.items()}


def weights(moves):
    counts = Counter((m["steps"], m["outcome"]) for m in moves)
    if not counts or any(n < 1 or outcome not in ("arrive","stay","divert") for n,outcome in counts):
        raise ValueError("Invalid patrol clock")
    return tuple((n, outcome, count/len(moves)) for (n,outcome),count in sorted(counts.items()))


@lru_cache(None)
def first_exit(clock, degree, ticks):
    """When is the first transition? Retrying at the same point keeps the first hand choice."""
    if degree <= 0:
        raise ValueError("No local exit")
    mass = Counter()
    for duration, outcome, prob in clock:
        if duration > ticks:
            continue
        if outcome == "stay" or (outcome == "divert" and degree == 1):
            for finish, choice, weight in first_exit(clock, degree, ticks-duration):
                mass[finish+duration, choice] += prob*weight
        elif outcome == "arrive":
            mass[duration,0] += prob
        else:
            for i in range(1,degree):
                mass[duration,i] += prob/(degree-1)
    return tuple((t, i, amount) for (t, i), amount in sorted(mass.items()))


@lru_cache(None)
def events(clock, degrees, start, pause, wait):
    """Cumulative probabilities of >=1 and >=2 changes at each fixed mission clock tick."""
    probability = [0.]*(2*len(TIMES))
    for n, choice, chance in first_exit(clock, len(degrees), TIMES[-1]-start):
        t = start + n
        if pause is not None and t > pause:
            t += wait
        for j, limit in enumerate(TIMES):
            if t <= limit:
                probability[2*j] += chance
                second = first_exit(clock,degrees[choice],limit-t)
                probability[2*j+1] += chance*sum(mass for _,_,mass in second)
    return tuple(probability)


def actual(actor):
    return tuple(int(len(actor["changes"]) > n and actor["changes"][n][0] <= t)
                 for t in TIMES for n in range(2))


def onset(actor):
    return tuple(int(actor["onset"] <= t) for t in TIMES)


def average(vectors):
    values = list(vectors)
    if not values or len({len(row) for row in values}) != 1:
        raise ValueError("Missing or mismatched vectors")
    return tuple(map(mean, zip(*values)))


def forecast(clock, degrees, seen, training):
    """Only a first-poll flag and starting topology from the current actor are supplied."""
    matching = [a for a in training if a["seen"] == seen]
    if not matching:
        raise ValueError("No matching first-poll observations")
    def predict(a, paused=False):
        p = a["pause"] if paused else None
        return events(clock,degrees,a["onset"],p["tick"] if p else None,p["until"]-p["tick"] if p else 0)
    return dict(immediate=events(clock,degrees,0,None,0),
                pooled=average(predict(a) for a in training),
                personal=average(predict(a) for a in matching),
                paused=average(predict(a,True) for a in matching),
                observed=average(actual(a) for a in matching))


def loss(p, truth):
    if len(p) != len(truth):
        raise ValueError("Missing outcomes")
    return mean((x-y)**2 for x,y in zip(p,truth))


def paired(rows, graphs, clocks):
    if [r["seed"] for r in rows] != [*range(21000,21016), *range(21600,21616)]:
        raise ValueError("Expected two complete chronological batches")
    for row in rows:
        seed = row["seed"]
        training = [actor for r in rows[:16] if r["seed"] != seed for actor in r["actors"].values()]
        if len(training) != (30 if seed < 21600 else 32):
            raise ValueError("Opening leakage or incomplete training pair")
        graph = graphs[row["layout"]]
        people = {}
        for role in resume.ROLES:
            a = row["actors"][role]
            degrees = tuple(len(graph[other]) for other in graph[a["origin"]])
            start = average(onset(b) for b in training if b["seen"] == a["seen"])
            people[role] = dict(target=actual(a), onset=onset(a), personal=start,
                                pooled=average(onset(b) for b in training),
                                predictions={k: forecast(v, degrees, a["seen"], training) for k,v in clocks.items()})
        yield dict(seed=seed, split="fit" if seed<21600 else "check", actors=people)


def summarize(data, profiles=("regular","slow")):
    scores = {}
    for split in ("fit","check"):
        group = [row for row in data if row["split"] == split]
        actors = [a for row in group for a in row["actors"].values()]
        current = scores[split] = dict(
            observed=average(a["target"] for a in actors),
            personalCounts={p: [round(x*len(actors),3) for x in
                             average(a["predictions"][p]["personal"] for a in actors)] for p in profiles},
            onset={k:mean(loss(a[k],a["onset"]) for a in actors) for k in ("personal","pooled")})
        for profile in profiles:
            means = {}
            for method in METHODS:
                losses = [mean(loss(a["predictions"][profile][method], a["target"])
                               for a in row["actors"].values()) for row in group]
                means[method] = mean(losses)
            current[profile] = means
    groups = [scores[k][p] for k in scores for p in profiles]
    scores["personalPassed"] = all(x["personal"] < min(x["pooled"],x["immediate"]) for x in groups)
    scores["pausedPassed"] = all(x["paused"] < x["personal"] for x in groups)
    return scores


def clocks():
    original = json.loads((MODELS/"patrol-moves.json").read_bytes())
    observed = {"regular": Counter(), "slow": Counter()}
    for name in ("itinerary-native","patrol-ordered-check","patrol-clock-validation"):
        with redirect_stdout(io.StringIO()):
            batch = trials.load(RESULTS/(name+".jsonl.gz"), name != "itinerary-native")
        profile = "slow" if name == "patrol-clock-validation" else "regular"
        for row in batch:
            observed[profile].update(deviations.departure_ticks(row["trace"], deviations.adjacent(row["layout"])))
    result = {}
    for profile, counts in observed.items():
        rounded = Counter()
        for (outcome,ticks), n in counts.items():
            rounded[outcome, (ticks+119)//120] += n
        if deviations.distribution(rounded) != original[profile]:
            raise ValueError("New movement samples disagree with original steps")
        result[profile] = tuple((120*t, kind, p) for t,kind,p in weights(original[profile]))
        result[profile+"Fine"] = weights(deviations.distribution(counts))
    return result


def evaluate():
    with ZipFile(resume.contact.STATION) as z:
        graphs = {name: links(g) for name,g in reach.networks(reach.read(z,"network")).items()}
    return list(paired(resume.verified(), graphs, clocks()))


def verified():
    results = evaluate()
    lines = (json.dumps(r,sort_keys=True,separators=(",",":")) for r in results)
    if list(lines) != FILE.read_text().splitlines():
        raise ValueError("Forecast or chronology changed")
    return results


if __name__ == "__main__":
    results = verified()
    for profiles in (("regular","slow"),("regularFine","slowFine")):
        print(json.dumps(summarize(results, profiles), indent=2))
