"""Reproduce the mixed discovery objective and the original eight-map admission test."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from time import monotonic

from patrol import adjacent, first_fork, order, schedule
from station import contact_estimate, resume

HISTORY = schedule.FILE.with_name("contact-history.jsonl")
SCREEN = schedule.FILE.with_name("contact-order.jsonl")
DIGEST = ("2ce8706f05ef6ec55453cdbc6c0c683109dcf44c2f5e0dd529a198d0beae2601",
          "faa31b84f37d48b1e1f5be9b9b9b23f291675627cf34a362781c28966537e062")
FRACTIONS = {2:.1,3:1.}


def parameters():
    training = contact_estimate.training(contact_estimate.connections())
    exact,neighbor,other = [contact_estimate.predictions(training,1080,i)[0][-1] for i in range(3)]
    if not 0<=other<neighbor<exact<=1:
        raise ValueError("Expected an ordered calibration at the final observation")
    return (neighbor-other)/(exact-other),exact,other


def summary(rows,params):
    credit,exact,other = params
    adjacent.verified()
    reference = list(map(json.loads,adjacent.FILE.read_bytes().splitlines()))
    if len(reference)!=len(rows):
        raise ValueError("Missing movement trials")
    result = {}
    for r,old in zip(rows,reference):
        if (any(r[k]!=old[k] for k in ("split","name","profile")) or
                len(r["starts"])!=len(old["starts"])):
            raise ValueError("Different graph or speed")
        for x,baseline in zip(r["starts"],old["starts"]):
            if (x["start"]!=baseline["start"] or
                    any(x["original"][i]!=baseline["original"][i] for i in (0,1,-1))):
                raise ValueError("Original single-actor reference changed")
            for k in ("original","wide","combined"):
                values = x[k]
                if len(values)!=5 or not all(0<=v<=values[4]+1e-11<=1+2e-11 for v in values):
                    raise ValueError("Invalid expected coverage")
            for i in range(4):
                a,b,c = (x[k][i] for k in ("original","wide","combined"))
                if a>b+1e-11 or not isclose(a*(1-credit)+b*credit,c,abs_tol=1e-11,rel_tol=0):
                    raise ValueError("Exposure duplicated or wrong mixture")
    for split in ("train","validation"):
        result[split] = []
        for p in schedule.PROFILES:
            group = [x for r in rows if (r["split"],r["profile"])==(split,p) for x in r["starts"]]
            old = [mean(x["original"][i] for x in group) for i in range(5)]
            calibrated = [other+(exact-other)*mean(x["combined"][i] for x in group) for i in range(5)]
            result[split].append(dict(profile=p,n=len(group),original=old,estimated=calibrated))
    return result


def choose(groups):
    eligible = [i for i in FRACTIONS if all(r["estimated"][i]>r["estimated"][1] for r in groups)]
    if not eligible:
        return None
    return max(eligible,key=lambda i:min(r["original"][i]-r["original"][1] for r in groups))


def transfer(rows):
    baseline = order.read("test")
    if len(rows)!=len(baseline):
        raise ValueError("Incomplete migration screen")
    for r,b in zip(rows,baseline):
        def controls(q):
            # Compare both hand and shipped outcomes on the very same openings.
            return [sum(q["joint"][k::4]) for k in range(4)]
        if (order.identity(r)!=order.identity(b) or r["expected"][:2]!=b["expected"][:2] or
                controls(r)!=controls(b)):
            raise ValueError("Map or paired control changed")
    return order.results(rows)


def frozen(raw,params):
    table = summary(list(map(json.loads,raw.splitlines())),params)
    chosen = choose(table["train"])
    if chosen is None or not all(r["estimated"][chosen]>r["estimated"][1] for r in table["validation"]):
        raise ValueError("No prequalified single-actor policy")
    return table,FRACTIONS[chosen]


def verified(retrain=False):
    raw,screen = (p.read_bytes() for p in (HISTORY,SCREEN))
    if tuple(sha256(s).hexdigest() for s in (raw,screen))!=DIGEST:
        raise ValueError("Contact screens changed")
    params = parameters()
    table,weight = frozen(raw,params)
    if retrain:
        with TemporaryDirectory() as temp:
            work = Path(temp)
            graph = first_fork.build_maps(work)
            settings = schedule.settings(resume.verified())
            def run(mode,factor):
                return schedule.run(work,graph,dict(settings,Choice=mode,ContactCredit=params[0]*factor))
            generated = run("contact",1.)
            if generated!=raw or run("contact-test",weight)!=screen:
                raise ValueError("Retraining did not reproduce the archive")
    return table,weight,transfer(list(map(json.loads,screen.splitlines())))


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--retrain",action="store_true")
    start = monotonic()
    table,weight,results = verified(parser.parse_args().retrain)
    print("Hand, previous, 10%, 100%, known-speed upper bound")
    print(json.dumps(table))
    print("Selected fraction",weight)
    print(json.dumps(results))
    print(f"Verified in {monotonic()-start:.2f}s")
