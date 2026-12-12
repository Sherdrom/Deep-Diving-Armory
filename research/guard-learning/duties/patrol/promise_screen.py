"""Pair observed delivery probabilities against the original ten-map opening tables."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
import json
from math import fsum
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from patrol import first_fork, promises, schedule, transit

FILE = schedule.FILE.with_name("promise-screen.jsonl")
DIGEST = "1ebef595b191fb8792b55b426daece605aca4935a6b1c153eca8212acd7c1863"


CONFLICT = schedule.FILE.with_name("conflict-screen.jsonl")
CONFLICT_DIGEST = "6a35a1d49fbfa50e6d10485c7a5087affea8dbc0da7e5197a06fbb234832e7d0"


def validated(*, conflict=False):
    table, digest = (CONFLICT,CONFLICT_DIGEST) if conflict else (FILE,DIGEST)
    def read(path):
        return list(map(json.loads,path.read_bytes().splitlines()))
    controls, previous, rows = map(read,(first_fork.ORIGIN, schedule.FILE, table))
    schedule.validate(previous, controls)
    schedule.validate(rows, controls, previous=previous)
    if sha256(table.read_bytes()).hexdigest() != digest:
        raise ValueError("Changed observed-delivery table")
    return rows


def ceiling(tables):
    """Judge-only upper bounds for choosing one fixed paired policy before a case."""
    n = sum(sum(table) for table in tables)
    counts = [sum(schedule.count(t,i) for t in tables) for i in range(8)]
    choice = sum(max(schedule.count(t,i) for i in range(2,8)) for t in tables)
    totals = list(map(sum, zip(*tables)))
    union = n - sum(totals[:4])
    hand_only = totals[1] + totals[3]
    return dict(n=n, required=max(counts[:2])+(3*n+99)//100, bestFixed=max(counts[2:]),
                byGroup=choice, anyPolicy=union,
                withReports=union-sum(totals[16:20]), handOnly=hand_only,
                recovered=union-counts[0]+hand_only)


def summarize(data, group, profile, mode, *, conflict=False):
    rows = [r for r in data if r["name"] in first_fork.SETS[group] and r["profile"] == profile]
    i = schedule.MODES.index(mode)
    radio = [r for r in rows if r["radio"]]
    def exclusive(a,b):
        return sum(n for r in radio for m,n in enumerate(r["joint"][i]) if m & 1<<a and not m & 1<<b)
    def gain(batch,a,b):
        return round(fsum(r["expected"][i][a]-r["expected"][i][b] for r in batch), 5)
    result = dict(group=group,profile=profile,mode=mode,
                  hits=[sum(schedule.count(r["joint"][i],arm) for r in rows) for arm in range(8)])
    if conflict:
        # Masks projected to old full, silent and new full, irrespective of the other arms.
        def switches(new,old,silent):
            return sum(n for r in rows for m,n in enumerate(r["joint"][i])
                       if (m>>5 & 1, m>>2 & 1, m>>4 & 1) == (new,old,silent))
        result["gained"] = [switches(1,0,s) for s in (0,1)]
        result["lost"] = [switches(0,1,s) for s in (0,1)]
        arms = (("conflict",5,6), ("two",7,6))
    else:
        result["ceiling"] = ceiling([r["joint"][i] for r in rows])
        arms = (("original",2,3), ("both",5,6), ("first",7,6))
    for name, full, next_only in arms:
        result[name] = dict(radio=[exclusive(full,next_only),exclusive(next_only,full),gain(radio,full,next_only)],
                            total=[result["hits"][full]-result["hits"][2],gain(rows,full,2)])
    return result


def passed(results, name):
    main = [r for r in results if r["group"]=="six" and r["mode"] in ("paired","swapped")]
    if len(main)!=4 or {(r["profile"],r["mode"]) for r in main} != set(product(schedule.PROFILES,("paired","swapped"))):
        raise ValueError("Missing timing comparisons")
    for r in main:
        gained, lost, expected = r[name]["radio"]
        if gained <= lost or expected <= 0 or min(r[name]["total"]) < 0:
            return False
    if name == "conflict":
        small = [r for r in results if r["group"]=="small" and r["mode"] in ("paired","swapped")]
        if len(small) != 4:
            raise ValueError("Missing small-map results")
        return (all(r["hits"][5] >= max(r["hits"][:2])+185 for r in main) and
                all(r["hits"][5] >= r["hits"][1]-61 for r in small))
    return True


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--replay", action="store_true", help="Verify movement and message reports in one archive pass")
    parser.add_argument("--rebuild", action="store_true", help="Replay, compile and reproduce the paired table")
    args = parser.parse_args()
    start = monotonic()
    for conflict in (False,True):
        rows = validated(conflict=conflict)
        results = [summarize(rows,*k,conflict=conflict)
                   for k in product(first_fork.SETS,schedule.PROFILES,schedule.MODES)]
        for r in results:
            print(json.dumps(r))
        names = ("conflict",) if conflict else ("both","first")
        print({name:passed(results,name) for name in names})
    if args.replay or args.rebuild:
        records = transit.cohorts(choices=True)
        movement, _ = transit.verified(records)
        report = promises.verified(records)
        print(dict(geometryPassed=movement["pass"], rolePassed=movement["rolePassed"],
                   reportsPassed=report["pass"]))
        del records
    if args.rebuild:
        if not report["pass"]:
            raise ValueError("Calibration did not qualify")
        with TemporaryDirectory(prefix="dda-promises-") as tmp:
            work = Path(tmp)
            graph = first_fork.build_maps(work)
            schedule.rebuild(work,graph=graph,fulfilled=report["calibrated"],target=FILE)
            schedule.rebuild(work,graph=graph,conflict=True,target=CONFLICT)
    print(f"Checked two tables of {len(rows)} groups in {monotonic()-start:.3f}s.")
