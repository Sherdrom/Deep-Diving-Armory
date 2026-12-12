"""Verify the first-meeting or mobile reservation screen and its selected model."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from patrol import continuation, first_fork, readiness, receipt_order, schedule

DIGESTS = {
    "train":"18a30e55577dd1d7f977b979ad6761ec3b35ba30703fee9aae49ded20dd7440f",
    "validation":"9cb834fc6629a31d0fd022f9e5a4ea05fbb2ae2aff53273d310b27ce47db4851",
}
MOVING = {
    "train":"72e2bc6fd98a1f24783f11e122b15d366e8953786e6f810cd9b2d83c1b703d9a",
    "validation":"fe3547e93caa994f304582a9925de9c3efe2dbc9f9fbcba3083fca16efa06fcf",
}


def review(rows,split,winner,moving=False):
    if (split=="train" and winner is not None or
            split=="validation" and winner not in range(1,5) or split not in DIGESTS):
        raise ValueError("Expected a single training winner on validation maps")
    receipt_order.check(rows,split,range(5) if winner is None else [0,winner],
                        set(range(1,5)) if moving else set())
    controls = {(r["name"],r["profile"]):r for r in rows if r["id"]==0}
    for row in rows:
        strata = row["strata"]
        trace = row["encounters"]
        if row["id"]==0:
            if trace is None or len(trace)!=2:
                raise ValueError("Missing blind control samples")
            for ticks,terms in zip(trace,strata):
                if (len(ticks)!=10 or any(len(t)!=5 or any(x<0 for x in t) for t in ticks)
                        or any(ticks[0]) or len(terms)!=4 or
                        not isclose(sum(map(sum,ticks)),(3*terms[1]+terms[3])/8,abs_tol=1e-7,rel_tol=0)):
                    raise ValueError("Mobile meetings do not reproduce the blind path score")
        elif trace is not None:
            raise ValueError("Only the control was selected for attribution")
        if len(strata)!=2:
            raise ValueError("Missing full or next-only reference")
        if moving and strata[1]!=controls[row["name"],row["profile"]]["strata"][1]:
            raise ValueError("Unreported stops affected the one-stop scores")
        for terms,total in zip(strata,row["expected"]):
            if (len(terms)!=4 or not all(0<=v<=row["n"] for v in terms)
                    or not isclose((3*sum(terms[:2])+sum(terms[2:]))/8,total,rel_tol=0,abs_tol=1e-7)):
                raise ValueError("Conditional scores disagree with the original mixture")
    report = continuation.summarize(rows)
    return report,continuation.choose(report)


def encounters(rows):
    """Control's mobile contribution, full minus next, on the same blind pair."""
    for profile in schedule.PROFILES:
        pairs = [r["encounters"] for r in rows if r["id"]==0 and r["profile"]==profile]
        gaps = [[sum(a[t][k]-b[t][k] for a,b in pairs) for k in range(5)] for t in range(10)]
        yield dict(profile=profile,byTick=list(map(sum,gaps)),byKind=list(map(sum,zip(*gaps))))


def by_map(rows,winner):
    original = {(r["name"],r["profile"]):r for r in rows if r["id"]==0}
    for r in rows:
        if r["id"]!=winner:
            continue
        key = r["name"],r["profile"]
        a,b = original[key]["expected"]
        c,d = r["expected"]
        gap = [(u-v)*w/8 for u,v,w in zip(*r["strata"],(3,3,1,1))]
        old_gap = [(u-v)*w/8 for u,v,w in zip(*original[key]["strata"],(3,3,1,1))]
        yield dict(name=key[0],profile=key[1],changed=r["changed"],oldGap=a-b,
                   fullChange=c-a,nextChange=d-b,newGap=c-d,contribution=gap,prior=old_gap)


def verify(work=None,*,moving=False):
    if work is not None:
        graph = first_fork.build_maps(work)
        params = continuation.settings(readiness.verified()[0])
    selected = None
    for split,digest in (MOVING if moving else DIGESTS).items():
        name = ("moving-" if moving else "meeting-")+split
        raw = schedule.FILE.with_name(name+".jsonl").read_bytes()
        if sha256(raw).hexdigest()!=digest:
            raise ValueError("Unexpected first meeting table")
        if work is not None:
            trial = dict(params,Choice=name,Variant=selected)
            if schedule.run(work,graph,trial)!=raw:
                raise ValueError("Changed joint movement screen on "+split)
        rows = list(map(json.loads,raw.splitlines()))
        report,winner = review(rows,split,selected,moving)
        yield dict(split=split,report=report,winner=winner,control=list(encounters(rows)),
                   maps=list(by_map(rows,selected or winner)))
        if winner is None:
            break
        selected = winner


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",action="store_true")
    parser.add_argument("--moving",action="store_true",help="Review the separate mobile reservation runs")
    args = parser.parse_args()
    start = monotonic()
    with TemporaryDirectory() as folder:
        for result in verify(Path(folder) if args.rebuild else None,moving=args.moving):
            print(json.dumps(result))
    print("seconds",round(monotonic()-start,3))
