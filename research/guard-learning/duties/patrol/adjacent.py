"""Exact ten-sample discovery on the original distribution and stationary adjacent rooms."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from time import monotonic

from harness.maps import SPLITS
from patrol import first_fork, schedule
from station import resume

FILE = schedule.FILE.with_name("adjacent.jsonl")
DIGEST = "cd03521662809c71fbc744b5bf1bd3895d3601d3790a107542b0574c85cecb02"


def screen(data):
    results = []
    expected = {(split,name,p) for split in ("train","validation") for name in SPLITS[split]
                for p in schedule.PROFILES}
    indices = {}
    for row in data:
        key = row["split"],row["name"],row["profile"]
        starts = tuple(x["start"] for x in row["starts"])
        if (key not in expected or not starts or tuple(sorted(set(starts)))!=starts
                or indices.setdefault(row["name"],starts)!=starts):
            raise ValueError("Unmatched graph or start")
        expected.remove(key)
        for r in row["starts"]:
            for law in ("original","adjacent"):
                hand,prior,candidate,best = r[law]
                if not all(0<=v<=best+1e-11<=1+2e-11 for v in (hand,prior,candidate)):
                    raise ValueError("Impossible discovery probability")
    if expected:
        raise ValueError("Missing map or speed")
    for split,p in product(("train","validation"),schedule.PROFILES):
        rows = [r for g in data if (g["split"],g["profile"])==(split,p) for r in g["starts"]]
        old,near = [[mean(r[law][i] for r in rows) for i in range(4)] for law in ("original","adjacent")]
        results.append(dict(split=split,profile=p,n=len(rows),original=old,adjacent=near,
                            passed=old[2]>=old[1] and near[2]-near[1]>=.03))
    return results


def verified(rebuild=False):
    raw = FILE.read_bytes()
    if sha256(raw).hexdigest()!=DIGEST:
        raise ValueError("Adjacent comparison changed")
    data = list(map(json.loads,raw.splitlines()))
    if rebuild:
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            graph = first_fork.build_maps(work)
            cfg = dict(schedule.settings(resume.verified()),Choice="adjacent")
            if schedule.run(work,graph,cfg)!=raw:
                raise ValueError("Failed to reproduce individual starts")
    return screen(data)


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",action="store_true")
    args = parser.parse_args()
    start = monotonic()
    print("Hand, original plan, adjacent mixture, optimum with known speed")
    for result in verified(args.rebuild):
        print(json.dumps(result))
    print(f"Verified in {monotonic()-start:.2f}s")
