"""Calibrate the first crossing distribution at departure, before any interruption."""
from argparse import ArgumentParser
from collections import Counter
import json
from statistics import mean
from time import monotonic

from patrol import onset
from station import interrupted_travel as travel

TIMES = (120,240,360)


def prior(clocks):
    # In the planner a diversion counts as a move, as on a two-exit graph.
    def by(t,p):
        return sum(v for _,_,v in onset.first_exit(clocks[p],2,t))
    return tuple(mean(by(t,p) for p in ("regular","slow")) for t in TIMES)


def grouped(rows,native=False):
    openings = {}
    skipped = Counter()
    for row in rows:
        seed = row["seed"]
        if seed in openings:
            raise ValueError("Repeated opening")
        trials = openings[seed] = []
        for x,y,z in row["starts"]:
            if x.seed!=seed or x.age or x.state!="request":
                raise ValueError("Expected first request")
            result = z if native else y
            if result in ("short","lost"):
                skipped[result] += 1
                continue
            if result is None:
                raise ValueError("Missing frame reference")
            t,room = result
            if (t is None)!=(room==0) or t is not None and not 0<t<=TIMES[-1]:
                raise ValueError("Nonphysical crossing time")
            trials.append(tuple(int(t is not None and t<=h) for h in TIMES))
    return openings, skipped


def fit(openings,original):
    rates = [tuple(map(mean,zip(*trials))) for trials in openings.values() if trials]
    return tuple(map(mean,zip(original,*rates)))


def assess(training,other,original,native=False):
    source,_ = grouped(training)
    check,skipped = grouped(other,native)
    if source.keys() & check.keys():
        raise ValueError("Overlapping departure cohorts")
    candidate = fit(source,original)
    def scores(predictions):
        return {seed:[mean((y-p)**2 for y in values) for p,values in zip(predictions,zip(*trials))]
                for seed,trials in check.items() if trials}
    control,updated = scores(original),scores(candidate)
    if not updated:
        raise ValueError("No complete six-second window")
    a,b = [tuple(map(mean,zip(*table.values()))) for table in (control,updated)]
    return dict(n=sum(map(len,check.values())),openings=len(updated),excluded=skipped,original=original,
                calibrated=candidate,old=a,new=b,score=[mean(a),mean(b)],
                improved=sum(mean(updated[k])<mean(control[k]) for k in updated),passed=mean(b)<mean(a))


def screen():
    rows = list(travel.station_rows())
    original = prior(onset.clocks())
    groups = dict(middle=assess(rows[:16],rows[16:32],original),
                  last=assess(rows[:32],rows[32:],original),
                  native=assess(rows[:32],rows[32:],original,True))
    return groups,all(g["passed"] for g in groups.values())


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.parse_args()
    start = monotonic()
    results,passed = screen()
    for name,value in results.items():
        print(name,json.dumps(value))
    print("Eligible for training",passed)
    print("seconds",round(monotonic()-start,3))
