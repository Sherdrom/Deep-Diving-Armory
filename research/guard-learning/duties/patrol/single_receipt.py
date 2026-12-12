"""Compare revealing one delivered suffix with its paired one-stop path."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from harness.maps import SPLITS
from patrol import continuation, first_fork, readiness, schedule

FILE = schedule.FILE.with_name("single-receipt.jsonl")
DIGEST = "e894a6dd92770e4c225b81581b7bab65062c43f8819f69d6254ac59366937564"
COUNTS = ("n","Heard","Choices","Plans","Exits","Paths")


def check(rows):
    pending = {(s,name,p,i,m) for s in ("train","validation") for name in SPLITS[s]
               for p in schedule.PROFILES for i in range(2) for m in (False,True)}
    baseline = {}
    for row in rows:
        key = tuple(row[k] for k in ("split","name","profile","receiver","moved"))
        if key not in pending or type(key[3])!=int or type(key[4])!=bool:
            raise ValueError("Unexpected report window")
        pending.remove(key)
        n,h,c,b,e,t = counts = [row[k] for k in COUNTS]
        if (any(type(i)!=int for i in counts) or n!=1638 or not 0<=e<=b<=c<=h<=n or not 0<=t<=b
                or not schedule.valid_counts(row["Joint"],4,n)):
            raise ValueError("Inconsistent decision opportunities")
        _,lost,won,both = row["Joint"]
        if (lost+won>t or min(row["Positive"],row["Negative"])<0
                or not 0<=row["Positive"]+row["Negative"]<=t+1e-9
                or baseline.setdefault(key[:3],lost+both)!=lost+both):
            raise ValueError("Changed reference outcome or effect without a path change")
    if pending:
        raise ValueError("Missing report window")


def summarize(rows):
    results = []
    for split in ("train","validation"):
        for p in schedule.PROFILES:
            for who in (0,1):
                for moved in (False,True):
                    g = [r for r in rows if (r["split"],r["profile"],r["receiver"],r["moved"])==
                         (split,p,who,moved)]
                    counts = {k:sum(r[k] for r in g) for k in COUNTS}
                    pos,neg = [sum(r[k] for r in g)*100/counts["n"] for k in ("Positive","Negative")]
                    joint = list(map(sum,zip(*(r["Joint"] for r in g))))
                    results.append(dict(split=split,profile=p,receiver=who,moved=moved,**counts,
                                        won=joint[2],lost=joint[1],delta=pos-neg,upper=pos))
    return results


def verified(rebuild=False):
    raw = FILE.read_bytes()
    if sha256(raw).hexdigest()!=DIGEST:
        raise ValueError("Changed one-report experiment")
    rows = list(map(json.loads,raw.splitlines()))
    check(rows)
    if rebuild:
        cal,_ = readiness.verified()
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            graph = first_fork.build_maps(work)
            params = dict(continuation.settings(cal),Choice="single-receipt")
            if schedule.run(work,graph,params)!=raw:
                raise ValueError("One-report intervention did not reproduce")
    return summarize(rows)


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",action="store_true")
    start = monotonic()
    for row in verified(parser.parse_args().rebuild):
        print(json.dumps(row))
    print(f"Verified in {monotonic()-start:.2f}s")
