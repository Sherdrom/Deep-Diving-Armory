"""Reconcile departure effects with frozen transfers and check fresh, graph-only trials."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from harness.maps import SPLITS
from patrol import continuation, first_fork, keep, readiness, receipt_order, schedule, shared_departure

DIGESTS = {
    "shared-value":"227566362e74a159d5b7e16f8300773dc56fcff9b6daff1b3ab59299048fcdcc",
    "space-train":"89b2bcd1f5adc37a525d48f75f5b8bcce4967b7c4392244167cbc30666f0fdce",
    "space-validation":"6c15a359001d522e7f9400f66b79d7a54af7a19185e2f82109ac57ada0f4c847",
}


def read(key):
    raw = schedule.FILE.with_name(key+".jsonl").read_bytes()
    if sha256(raw).hexdigest()!=DIGESTS[key]:
        raise ValueError("Departure analysis changed")
    return raw


def summarize(group):
    joint = list(map(sum,zip(*(r["joint"] for r in group))))
    expected = list(map(sum,zip(*(r["expected"] for r in group))))
    return dict(n=sum(joint),hits=[schedule.count(joint,i) for i in range(3)],expected=expected,
                delta=expected[1]-expected[0],extra=expected[1]-expected[2])


def explain(rows,old,new):
    names = SPLITS["replication"]
    def controls(source):
        return {(r["profile"],r["name"]):r for r in source if r["name"] in names and r["duo"] and r["radio"]}
    a,b = controls(old),controls(new)
    seen = set()
    for r in rows:
        key = (r["profile"],r["name"],r["space"],r["move"])
        n = sum(r["joint"])
        if (key[:2] not in a or key in seen or r["space"] not in (-1,0,1) or r["move"] not in range(4)
                or n<=0 or not schedule.valid_counts(r["joint"],8,n) or len(r["expected"])!=3
                or not all(0<=v<=n+1e-9 for v in r["expected"])):
            raise ValueError("Invalid departure subgroup")
        seen.add(key)
    result = {}
    for p in schedule.PROFILES:
        g = [r for r in rows if r["profile"]==p]
        for name in names:
            sample = [r for r in g if r["name"]==name]
            if not sample or (p,name) not in a or (p,name) not in b:
                raise ValueError("Missing departure comparison")
            r = summarize(sample)
            prior,reply = a[p,name],b[p,name]
            groups = [(prior,2),(reply,2),(reply,3)]
            if (r["n"]!=818 or r["hits"]!=[schedule.count(x["joint"],i) for x,i in groups]
                    or any(not isclose(actual,x["expected"][i],rel_tol=0,abs_tol=1e-8)
                           for actual,(x,i) in zip(r["expected"],groups))
                    or any(sum(row["joint"][2*k]+row["joint"][2*k+1] for row in sample)
                           !=sum(c for m,c in enumerate(reply["joint"]) if m>>2&3==k) for k in range(4))):
                raise ValueError("Stratified results disagree with original transfer")
        result[p] = dict(total=summarize(g))
        for axis in ("move","space"):
            result[p][axis] = {k:summarize([r for r in g if r[axis]==k]) for k in sorted({r[axis] for r in g})}
    return result


def check(rows,split,winner):
    ids = [0,5,6,7] if split=="train" else [0,winner]
    receipt_order.check(rows,split,ids,set())
    lookup = {(r["name"],r["profile"],r["id"]):r for r in rows}
    for r in rows:
        counts = r["departures"]
        v = r["id"]
        if (len(counts)!=2 or any(type(c)!=int or not r["changed"][i]<=c<=r["n"] for i,c in enumerate(counts))
                or v==0 and counts!=[0,0]):
            raise ValueError("Changed route without an accepted offer")
        if split=="train" and v>5:
            lower = lookup[r["name"],r["profile"],v-1]
            if any(a>b for a,b in zip(counts,lower["departures"])):
                raise ValueError("Non-nested alternative exits")
    return continuation.summarize(rows)


def screen(run=None):
    selected = shared_departure.verified()["winner"]
    def load(key,v):
        raw = read(key)
        if run and run(key,v)!=raw:
            raise ValueError(f"Cannot reproduce {key}")
        return list(map(json.loads,raw.splitlines()))
    analysis = explain(load("shared-value",selected),
                       list(map(json.loads,keep.FILES["test"].read_bytes().splitlines())),
                       list(map(json.loads,shared_departure.read("test").splitlines())))
    train = check(load("space-train",None),"train",None)
    winner = continuation.choose(train)
    if winner is None:
        raise ValueError("No eligible alternative exit")
    validation = check(load("space-validation",winner),"validation",winner)
    return analysis,train,winner,validation,continuation.choose(validation)==winner


def verified(rebuild=False):
    if not rebuild:
        return screen()
    cal,_ = readiness.verified()
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        graph = first_fork.build_maps(work)
        def run(key,v):
            return schedule.run(work,graph,dict(continuation.settings(cal),Choice=key,Variant=v))
        return screen(run)


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",action="store_true")
    start = monotonic()
    analysis,train,winner,validation,passed = verified(parser.parse_args().rebuild)
    print(json.dumps(analysis))
    print("Training",[(r["id"],r["margin"]) for r in train])
    print("Selected",winner,"passed",passed,json.dumps(validation[-1]))
    print(f"Verified in {monotonic()-start:.2f}s")
