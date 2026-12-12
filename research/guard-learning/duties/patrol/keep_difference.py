"""Trace the first plan change per extra delivered stop. Entry outcomes are referee-only."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from patrol import continuation, first_fork, keep_length, readiness, schedule

FILE = keep_length.FILE.with_name("keep-difference.jsonl")
DIGEST = "0ce20dc5227352eb3b5af36ba05c3cf0ff6c4d05c910db16e732ca4c617b7eb6"
LABELS = ("neither","shortOnly","longOnly","both")


def check(rows,base):
    if len(rows)!=len(base):
        raise ValueError("Missing prefix comparisons")
    for r,b in zip(rows,base):
        joint = list(map(sum,zip(*b["classes"])))
        if (r["name"]!=b["name"] or r["profile"]!=b["profile"] or r["joint"]!=joint
            or len(r["expected"])!=4 or len(r["groups"])!=3 or
            any(not isclose(x,sum(y),abs_tol=1e-9,rel_tol=0)
                for x,y in zip(r["expected"],zip(*b["conditional"])))):
            raise ValueError("Changed fixed-trajectory result")
        for i,outcomes in enumerate(r["groups"]):
            if len(outcomes)!=4 or not b["changed"][i]<=sum(g["Cases"] for g in outcomes)<=818:
                raise ValueError("Unexplained prefix change")
            for g in outcomes:
                if (not 0<=g["Exits"]<=g["Live"]<=g["Cases"] or min(g["Gains"],g["Losses"])<0
                    or g["Gains"]+g["Losses"]>g["Live"] or abs(g["Delta"])>g["Cases"]+1e-9):
                    raise ValueError("Invalid first-change counts")
            for key,mask in (("Gains",2),("Losses",1)):
                if sum(g[key] for g in outcomes)!=sum(v for j,v in enumerate(joint) if ((j>>i)&3)==mask):
                    raise ValueError("Missing gained or lost discovery")
            delta = r["expected"][i+1]-r["expected"][i]
            if not isclose(sum(g["Delta"] for g in outcomes),delta,abs_tol=1e-9,rel_tol=0):
                raise ValueError("Partial discovery attribution")


def summarize(rows):
    result = {}
    for profile in schedule.PROFILES:
        g = [r for r in rows if r["profile"]==profile]
        result[profile] = {}
        for leg in (2,3,4):
            def total(j):
                blocks = [r["groups"][leg-2][j] for r in g]
                return {k:sum(b[k] for b in blocks) for k in blocks[0]}
            result[profile][leg] = {label:total(j) for j,label in enumerate(LABELS)}
    return result


def verified(rebuild=False):
    raw = FILE.read_bytes()
    if sha256(raw).hexdigest()!=DIGEST:
        raise ValueError("Changed prefix attribution")
    keep_length.verified()
    rows = list(map(json.loads,raw.splitlines()))
    check(rows,keep_length.table())
    if rebuild:
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            cal,_ = readiness.verified()
            graph = first_fork.build_maps(work)
            if schedule.run(work,graph,dict(continuation.settings(cal),Choice="keep-difference"))!=raw:
                raise ValueError("Changed ordered decisions")
    return summarize(rows)


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",action="store_true")
    start = monotonic()
    print(json.dumps(verified(parser.parse_args().rebuild)))
    print(f"Verified in {monotonic()-start:.2f}s")
