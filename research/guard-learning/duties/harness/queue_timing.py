"""Replay complete-opening dispatch using archived wall times. No game process is started."""
from collections import defaultdict
from hashlib import sha256
from itertools import groupby
import json
from math import fsum, isclose, isfinite
from pathlib import Path
from time import monotonic
from zipfile import ZipFile


ARCHIVES = Path(__file__).resolve().parents[1]/"archives"
BATCHES = {
    "records":("clock",24,"c9405f1602e2b49e7336393fa350e9172f46a02f91b86fb4fbeed0eb8282293f"),
    "contact":("ladder",28,"336718a6379ee07c54989793263bbaf21b9013d7ddc7e8b5425c7bc2f2d59e13"),
    "floor-missions":("platform",24,"6b6e77fbe54c0d4545e867ac40e3e8b67772a797ecca980904653515aa84a304"),
    "retry-fresh":("platform",32,"63eb3d25cd8adce630090031f3757f3956d4131bc9dd3fe0711398851a2508e4"),
}


def dispatch(durations):
    workers = [0.]*4
    for seconds in durations:
        if not isfinite(seconds) or seconds<=0:
            raise ValueError("Invalid opening duration")
        i = min(range(4),key=workers.__getitem__)
        workers[i] += seconds
    return workers


def replay(rows,expected):
    original = defaultdict(list)
    jobs = {}
    if len({r["build"] for r in rows})!=1:
        raise ValueError("Different builds")
    for seed,group in groupby(rows,key=lambda r:r["seed"]):
        g = list(group)
        first = g[0]
        if seed in jobs or any(r["worker"]!=first["worker"] or r["fixture"]!=first["fixture"]
                              or not isfinite(r["wall"]) or r["wall"]<=0 for r in g):
            raise ValueError("Split, repeated or inconsistent opening")
        if "land" in first:
            if len(g)!=2 or {r["land"] for r in g}!={False,True}:
                raise ValueError("Missing movement pair")
        elif len(g)!=3 or {r["arm"] for r in g}!={"station","patrol","clock"}:
            raise ValueError("Missing patrol arm")
        original[first["worker"]].append(seed)
        jobs[seed] = (first["fixture"].get("hops",-1),fsum(r["wall"] for r in g))
    if len(jobs)!=expected or set(original)!=set(range(4)) or len(set(map(len,original.values())))!=1:
        raise ValueError("Incomplete four-worker schedule")
    lanes = [original[i] for i in range(4)]
    order = [seed for slot in zip(*lanes) for seed in slot]
    far = sorted(order,key=lambda s:-jobs[s][0])
    def times(schedule):
        return [jobs[s][1] for s in schedule]
    fixed = [fsum(times(lane)) for lane in lanes]
    fifo,distance = [dispatch(times(schedule)) for schedule in (order,far)]
    if any(not isclose(fsum(t),fsum(fixed)) for t in (fifo,distance)):
        raise ValueError("Different amount of work")
    return dict(rounds=len(rows),openings=len(jobs),total=fsum(fixed),ideal=fsum(fixed)/4,
                fixed=max(fixed),fifo=max(fifo),distance=max(distance))


def timings():
    reports = {}
    for name,(stem,expected,digest) in BATCHES.items():
        with ZipFile(ARCHIVES/f"patrol-{stem}-native.zip") as archive:
            data = archive.read(name+".jsonl")
        if sha256(data).hexdigest()!=digest:
            raise ValueError("Unverified timings for "+name)
        reports[name] = replay(list(map(json.loads,data.splitlines())),expected)
    reports["sum"] = {k:sum(r[k] for r in reports.values()) for k in reports["records"]}
    return reports


if __name__=="__main__":
    start = monotonic()
    for name,r in timings().items():
        print(name,json.dumps({k:round(v,3) for k,v in r.items()}))
    print(f"Verified in {monotonic()-start:.3f}s")
