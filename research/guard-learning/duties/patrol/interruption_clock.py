"""Prospective two-second room-change calibration using archived personal histories."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from functools import lru_cache
import json
from statistics import mean
from time import monotonic

from patrol import onset
from station import interrupted_travel as travel

METHODS = ("clock","elapsed","action")
STATES = ("request","idle","switched")
TARGETS = ("move","goal")


@lru_cache(None)
def baseline(profiles,degree,age):
    """Condition on continued occupancy. Mix the two survivor masses before dividing."""
    remaining = move = correct = 0
    for profile in profiles:
        first = onset.first_exit(profile,degree,age+travel.HORIZON)
        remaining += 1-sum(p for t,_,p in first if t<=age)
        for t,choice,p in first:
            if t>age:
                move += p
                if choice==0:
                    correct += p
    if remaining<=0:
        raise ValueError("No movement history supports this elapsed time")
    return move/remaining,correct/remaining


def targets(label,goal):
    if type(label)!=int or label<0 or not goal:
        raise ValueError("Expected an observed window")
    return int(label!=0),int(label==goal)


def regularize(records,prior,weight):
    """Pool within opening before combining actors, overlapping windows and maps."""
    return tuple((sum(mean(values) for values in records[k].values())+weight*p)/
                 (len(records[k])+weight) for k,p in enumerate(prior))


class Calibration:
    def __init__(self,training,profiles):
        self.profiles = profiles
        self.seeds = set()
        self.groups = defaultdict(lambda: [defaultdict(list),defaultdict(list)])
        for row in training:
            seed = row["seed"]
            if seed in self.seeds:
                raise ValueError("Duplicated training opening")
            self.seeds.add(seed)
            for x,y,_ in row["cases"]:
                if x.seed!=seed or x.state not in STATES:
                    raise ValueError("Unexpected training observation")
                if type(y)!=int:
                    continue
                for state in (None,x.state):
                    bucket = self.groups[x.age//travel.HORIZON,state]
                    for dst,v in zip(bucket,targets(y,x.goal)):
                        dst[seed].append(v)

    def predict(self,x):
        if x.seed in self.seeds or x.state not in STATES:
            raise ValueError("Overlapping opening or unknown task state")
        raw = baseline(self.profiles,x.degree,x.age)
        age = x.age//travel.HORIZON
        elapsed = regularize(self.groups[age,None],raw,1)
        action = regularize(self.groups[age,x.state],elapsed,4)
        return raw,elapsed,action


def losses(examples):
    """Equal opening weights. A window, actor or correlated role is never an extra trial."""
    report = {}
    for i,target in enumerate(TARGETS):
        by_seed = defaultdict(list)
        for seed,p,y in examples:
            by_seed[seed].append(tuple((model[i]-y[i])**2 for model in p))
        if not by_seed:
            raise ValueError("No scored opening")
        groups = [tuple(map(mean,zip(*values))) for values in by_seed.values()]
        report[target] = dict(zip(METHODS,map(mean,zip(*groups))))
        report[target].update(improved=sum(g[2]<g[1] for g in groups),
                              worse=sum(g[2]>g[1] for g in groups))
    return dict(report,n=len(examples),openings=len(by_seed))


def evaluate(model,rows,native=False):
    skip = Counter()
    states = defaultdict(list)
    revised = 0
    for row in rows:
        if row["seed"] in model.seeds:
            raise ValueError("An opening was used for both training and scoring")
        for x,sampled,exact in row["cases"]:
            if x.seed!=row["seed"] or (native and exact is None):
                raise ValueError("Incomplete observation or frame reference")
            label = exact if native else sampled
            if type(label)!=int:
                skip[label] += 1
                continue
            if native and type(sampled)==int and sampled!=exact:
                revised += 1
            states[x.state].append((x.seed,model.predict(x),targets(label,x.goal)))
    report = losses([r for group in states.values() for r in group])
    report["byState"] = {k:losses(g) for k,g in states.items()}
    a,b = report["move"],report["goal"]
    return dict(report,excluded=skip,revised=revised,
                passed=a["action"]<min(a["clock"],a["elapsed"]) and b["action"]<=b["elapsed"])


def screen():
    rows = list(travel.station_rows())
    clocks = onset.clocks()
    profiles = clocks["regular"],clocks["slow"]
    first = Calibration(rows[:16],profiles)
    later = Calibration(rows[:32],profiles)
    reports = dict(middle=evaluate(first,rows[16:32]),last=evaluate(later,rows[32:]),
                   native=evaluate(later,rows[32:],native=True))
    return reports,all(r["passed"] for r in reports.values())


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--details",action="store_true")
    args = parser.parse_args()
    start = monotonic()
    result,passed = screen()
    for name,group in result.items():
        print(name,json.dumps({k:v for k,v in group.items() if args.details or k!="byState"}))
    print("Eligible for simulation study",passed)
    print("seconds",round(monotonic()-start,3))
