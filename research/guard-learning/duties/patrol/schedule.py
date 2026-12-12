"""Verify, or regenerate, the staggered patrol comparison on ten stationary room graphs."""
from argparse import ArgumentParser
from itertools import product
import json
import math
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

from patrol import first_fork
from patrol.check_moves import compare
from patrol.coverage import MODELS, PROFILES, RESULTS
from station import resume
from station.centered import DUTIES


MODES = ["immediate", "mean", "paired", "swapped"]
FILE = RESULTS/"patrol-schedule.jsonl"


def settings(rows):
    calibration = rows[:16]
    if [r["seed"] for r in calibration] != list(range(21000,21016)):
        raise ValueError("Missing or out-of-order calibration pairs")
    return dict(Weights=json.loads((MODELS/"patrol-order.json").read_bytes()),
                Pairs=[[r["actors"][k]["onset"] for k in resume.ROLES] for r in calibration])


def count(v, arm):
    return sum(n for m, n in enumerate(v) if m & (1 << arm))


def valid_counts(v, size, total):
    return len(v) == size and all(type(n) is int and n >= 0 for n in v) and sum(v) == total


def validate(data, controls, *, previous=None):
    names = [name for group in first_fork.SETS.values() for name in group]
    pending = set(product(names, PROFILES, (False, True)))
    def key(r):
        return r["name"], r["profile"], r["radio"]
    reference = {key(r):r for r in controls if r["apart"]}
    if set(reference) != pending or sum(r["apart"] for r in controls) != len(reference):
        raise ValueError("Missing separate-start controls")
    frozen = {} if previous is None else {key(r):r for r in previous}
    if previous is not None and (len(previous) != len(pending) or set(frozen) != pending):
        raise ValueError("Incomplete reference schedules")
    allocation = {}
    for row in data:
        k = key(row)
        n = 818 if row["radio"] else 206
        if k not in pending or row["modes"] != MODES:
            raise ValueError("Unpaired schedule or opening")
        pending.remove(k)
        index = row["frequencies"]
        if not valid_counts(index, 16, n) or index != allocation.setdefault(row["radio"], index):
            raise ValueError("Different launch allocation")
        j, expected, pairs = row["joint"], row["expected"], row["across"]
        if (len(j) != 4 or len(expected) != 4 or len(pairs) != 8
                or not all(valid_counts(v, 256, n) for v in j)
                or not all(valid_counts(v, 16, n) for v in pairs)
                or any(len(v) != 8 or any(not 0 <= x <= n for x in v) for v in expected)):
            raise ValueError("Invalid joint table")
        for mode, policy in product(range(4), range(8)):
            if count(j[mode], policy) != count(pairs[policy], mode):
                raise ValueError("Cross-schedule totals disagree")
        if frozen:
            base = frozen[k]
            if index != base["frequencies"] or pairs[:5] != base["across"][:5]:
                raise ValueError("Changed opening pairs or prior results")
            def project(table):
                return [sum(table[b::32]) for b in range(32)]
            for m in range(4):
                if project(j[m]) != project(base["joint"][m]) or expected[m][:5] != base["expected"][m][:5]:
                    raise ValueError("Changed schedule controls")
            continue
        # Project the old 6-bit table onto hand, release, full, next, silent.
        old = reference[k]
        baseline = [0]*32
        for mask, number in enumerate(old["joint"]):
            baseline[(mask & 15) | ((mask & 32) >> 1)] += number
        for mask, number in enumerate(j[0]):
            if number and (mask>>2 & 7) != (mask>>5):
                raise ValueError("History changed an immediate opening")
            baseline[mask & 31] -= number
        if any(baseline) or expected[0][:5] != old["expected"][:4]+[old["expected"][5]] or expected[0][2:5] != expected[0][5:]:
            raise ValueError("Changed hand, release, or communication controls")
    if pending or any(x+y != 64 for x,y in zip(allocation[True],allocation[False])):
        raise ValueError("Unbalanced or missing schedule")


def summarize(data, group, profile, mode):
    rows = [r for r in data if r["name"] in first_fork.SETS[group] and r["profile"] == profile]
    i = MODES.index(mode)
    radio = [r for r in rows if r["radio"]]
    def exclusive(a, b):
        return sum(n for r in radio for m,n in enumerate(r["joint"][i]) if m & (1<<a) and not m & (1<<b))
    def gain(rows, a, b):
        return round(math.fsum(r["expected"][i][a]-r["expected"][i][b] for r in rows), 5)
    return dict(group=group, profile=profile, mode=mode, n=sum(sum(r["joint"][i]) for r in rows),
                hits=[sum(count(r["joint"][i],p) for r in rows) for p in range(8)],
                fullRadio=[exclusive(2,3), exclusive(3,2), gain(radio,2,3)],
                historyRadio=[exclusive(5,6), exclusive(6,5), gain(radio,5,6)],
                historyGain=gain(rows,5,2))


def decisions(results):
    check = [r for r in results if r["group"]=="six" and r["mode"] in ("paired","swapped")]
    if len(check)!=4:
        raise ValueError("Missing offset checks")
    def stable(key):
        return all(r[key][0] > r[key][1] and r[key][2] > 0 for r in check)
    return dict(fullStable=stable("fullRadio"),
                historyPass=stable("historyRadio") and all(r["hits"][5]>r["hits"][2] and r["historyGain"]>0 for r in check))


def run(work, graph, params):
    config = work/"schedule.json"
    config.write_text(json.dumps(params))
    return subprocess.check_output(["dotnet", work/"bin/DutyTraining.dll", "coverage-onset", graph, config,
                                   MODELS/"patrol-moves.json"], cwd=DUTIES,
                                  env=dict(os.environ, DOTNET_ROLL_FORWARD="Major"))


def rebuild(work, *, fulfilled=None, target=FILE, conflict=False, graph=None):
    if graph is None:
        graph = first_fork.build_maps(work)
    params = settings(resume.verified())
    if conflict:
        params["Conflict"] = True
    if fulfilled is not None:
        params["Fulfilled"] = fulfilled
    compare(run(work,graph,params), target)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()
    start = monotonic()
    data = list(map(json.loads, FILE.read_text().splitlines()))
    validate(data, list(map(json.loads,first_fork.ORIGIN.read_text().splitlines())))
    results = [summarize(data,*k) for k in product(first_fork.SETS,PROFILES,MODES)]
    for r in results:
        print(json.dumps(r))
    print(decisions(results))
    if args.rebuild:
        with TemporaryDirectory(prefix="dda-schedule-") as tmp:
            rebuild(Path(tmp))
    print(f"Checked {len(data)} paired groups in {monotonic()-start:.3f}s.")
