"""Predict first entry from the ordered messages a recipient actually received."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from time import monotonic

from harness.maps import SPLITS
from patrol import continuation, first_fork, onset, readiness, schedule

FILE = schedule.FILE.with_name("receipt-fit.jsonl")
DIGEST = "c24f58474ffb11d81384a9e98fdb69a4cd086a83d73f7a8f4985601a76a02e60"
DIVISORS = (10000,1000,100,1)
LEVELS = ("clock","leg","distance","wait","history")


def validate(rows):
    pairs = {(s,name,p) for s in ("train","validation") for name in SPLITS[s] for p in schedule.PROFILES}
    for row in rows:
        key = row["split"],row["name"],row["profile"]
        if key not in pairs or row["n"]!=1638:
            raise ValueError("Unexpected receipt cohort")
        pairs.remove(key)
        totals = Counter()
        previous = 0
        for code,*data in row["cells"]:
            if (type(code)!=int or code<=previous or len(data)!=27 or
                    any(type(x)!=int or x<0 for x in data)):
                raise ValueError("Bad receipt counts")
            previous = code
            leg,distance,wait,moves,turns = map(int,str(code).zfill(5))
            if (not 1<=leg<=4 or not 0<=distance<=leg or leg==1 and distance!=1
                    or wait+moves>3 or turns>min(2,3-wait)):
                raise ValueError("Invalid receipt history")
            survivors = data[0]
            reached = 0
            for t,(total,risk,hit) in enumerate(zip(data[0::3],data[1::3],data[2::3]),1):
                if (not hit<=risk<=survivors or not 0<=total-risk<=reached or
                    (t<(distance or 2) and hit)):
                    raise ValueError("Inconsistent first entry or censoring")
                totals[leg,t] += total
                survivors = risk-hit
                reached = total-risk+hit
        if any(totals[leg,t]!=row["n"]*(2*(10-t)-1) for leg in range(1,5) for t in range(1,10)):
            raise ValueError("Receipt missing or undelivered report included")
    if pairs:
        raise ValueError("Missing forecast map")


def clock():
    # Same definition as ArrivalForecast.By. A diversion counts as a movement.
    profiles = json.loads((schedule.MODELS/"patrol-moves.json").read_bytes())
    baseline = {j:[0.]*9 for j in range(1,5)}
    for profile in schedule.PROFILES:
        law = onset.weights(profiles[profile])
        mass = Counter({(0,0):1.})
        for t in range(9):
            for done in range(4):
                for dt,kind,p in law:
                    if t+dt>9:
                        continue
                    amount = mass[t,done]*p
                    moved = int(kind!="stay")
                    mass[t+dt,done+moved] += amount
                    if moved:
                        for u in range(t+dt,10):
                            baseline[done+1][u-1] += amount/len(schedule.PROFILES)
    return baseline


def hazards(cumulative):
    last = 0
    result = []
    for v in cumulative:
        result.append((v-last)/(1-last) if last<1 else 0)
        last = v
    return result


def fit(rows,baseline):
    # Compute estimates on training openings only. Missing histories inherit
    # the deepest supported parent, including the occupied-room distance.
    train = [r for r in rows if r["split"]=="train"]
    rates = {}
    tables = {}
    for divisor in DIVISORS:
        groups = defaultdict(lambda:[0]*27)
        for row in train:
            for code,*data in row["cells"]:
                key = code//divisor
                groups[key] = list(map(sum,zip(groups[key],data)))
        for key,data in sorted(groups.items()):
            parent = hazards(baseline[key]) if divisor==10000 else rates[key//(100 if divisor==1 else 10)]
            survival = 1.
            hazard,curve = [],[]
            for t,(risk,hit,prior) in enumerate(zip(data[1::3],data[2::3],parent),1):
                p = (hit+32*prior)/(risk+32)
                if divisor==1000 and t<(key%10 or 2):
                    p = 0.
                hazard.append(p)
                survival *= 1-p
                curve.append(1-survival)
            rates[key] = hazard
            tables[key] = curve
    return tables


def estimates(code,base,tables):
    values = [base[code//10000]]
    for divisor in DIVISORS:
        values.append(tables.get(code//divisor,values[-1]))
    return values


def evaluate(rows,tables,base,profile):
    scores = defaultdict(float)
    totals = Counter()
    for row in rows:
        if row["profile"]!=profile or row["split"]!="validation":
            continue
        for code,*data in row["cells"]:
            leg = code//10000
            curves = estimates(code,base,tables)
            for t,(total,risk,first) in enumerate(zip(data[0::3],data[1::3],data[2::3])):
                hits = total-risk+first
                totals[leg,t] += total
                for method,curve in enumerate(curves):
                    p = curve[t]
                    scores[leg,t,method] += (total-hits)*p*p + hits*(1-p)**2
    def by_leg(leg,times):
        return [mean(scores[leg,t,m]/totals[leg,t] for t in times) for m in range(len(LEVELS))]
    early = [by_leg(leg,range(3)) for leg in range(1,5)]
    aligned = [by_leg(leg,range(leg-1,leg+2)) for leg in range(1,5)]
    def average(values):
        return list(map(mean,zip(*values)))
    first,late = average(early),average(early[1:])
    return dict(early=early,aligned=aligned,average=first,tail=late,
                passed=first[-1]<min(first[0],first[1]) and late[-1]<=late[2])


def verified(rebuild=False):
    raw = FILE.read_bytes()
    if sha256(raw).hexdigest()!=DIGEST:
        raise ValueError("Changed arrival observations")
    rows = list(map(json.loads,raw.splitlines()))
    validate(rows)
    baseline = clock()
    tables = fit(rows,baseline)
    results = {p:evaluate(rows,tables,baseline,p) for p in schedule.PROFILES}
    if rebuild:
        cal,_ = readiness.verified()
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            graph = first_fork.build_maps(work)
            params = dict(continuation.settings(cal),Choice="receipt-fit")
            if schedule.run(work,graph,params)!=raw:
                raise ValueError("Changed first entries or received histories")
    return tables,results


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",action="store_true")
    start = monotonic()
    tables,result = verified(parser.parse_args().rebuild)
    print("Tables",len(tables),*LEVELS)
    for p,r in result.items():
        print(p,json.dumps(r))
    print(f"Verified in {monotonic()-start:.2f}s")
