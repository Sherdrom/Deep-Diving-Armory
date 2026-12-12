"""Check the opening tie and separate-start controls against the same timed patrols."""
from argparse import ArgumentParser
from collections import Counter
from itertools import product
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

from harness.maps import SPLITS
from patrol.check_moves import compare
from patrol.coverage import MODELS, PROFILES, RESULTS
from patrol.reach import LAYOUTS
from station.centered import DUTIES, native_inputs


SETS = {"six": SPLITS["replication"], "small": ["Dugong", "deep_contract_room"], "station": LAYOUTS}
FORK = RESULTS / "first-fork.jsonl"
ORIGIN = RESULTS / "fork-origin.jsonl"


def hits(row):
    return [sum(n for mask, n in enumerate(row["joint"]) if mask & 1 << arm) for arm in range(6)]


def validate(forks, origins):
    names = [m for group in SETS.values() for m in group]
    expected = set(product(names, PROFILES, (False, True)))
    tables = {}
    for r in forks:
        key = r["name"], r["profile"], r["duo"]
        if (key not in expected or r["n"] != 1024 or type(r["branches"]) != int
                or r["branches"] < (4096 if r["duo"] else 2048)):
            raise ValueError("Unexpected fork group")
        for field in ("expected", "hits"):
            v = r[field]
            if (len(v) != 4 or not all(0 <= x <= 1024+1e-9 for x in v)
                    or (not r["duo"] and v[2] != v[3])):
                raise ValueError("Inconsistent first-exit results")
        tables[key] = r
        expected.remove(key)
    if expected:
        raise ValueError("Missing fork layout")
    pending = set(product(names, PROFILES, (False, True), (False, True)))
    initial = {}
    for r in origins:
        key = name, profile, radio, apart = r["name"], r["profile"], r["radio"], r["apart"]
        n = 818 if radio else 206
        j = r["joint"]
        if (key not in pending or len(j) != 64 or any(type(x) != int or x < 0 for x in j)
                or sum(j) != n or len(r["expected"]) != 6 or not all(0 <= x <= n for x in r["expected"])
                or not 0 <= r["initial"] <= j[63] or r["Received"] != (0 if apart else n)
                or not 0 <= r["Changed"] <= r["Received"]):
            raise ValueError("Invalid opening cohort or counters")
        if r["initial"] != initial.setdefault((name, radio, apart), r["initial"]):
            raise ValueError("Changing the clock changed the spawn")
        if apart:
            if (any(x and bool(m & 4) != bool(m & 16) for m, x in enumerate(j))
                    or r["expected"][2] != r["expected"][4]):
                raise ValueError("Same-room recheck affected a separate opening")
        elif r["initial"]:
            raise ValueError("Marker on the original start")
        pending.remove(key)
    if pending:
        raise ValueError("Incomplete origins")
    for name, duo in product(names, (False, True)):
        if len({tables[name, p, duo]["branches"] for p in PROFILES}) != 1:
            raise ValueError("Different first choices across clocks")
        if not duo:
            continue
        for p in PROFILES:
            same = [r for r in origins if (r["name"], r["profile"], r["apart"]) == (name, p, False)]
            controls = tables[name, p, True]
            for i in (0, 1):
                if (sum(hits(r)[i] for r in same) != controls["hits"][i] or
                        not math.isclose(sum(r["expected"][i] for r in same), controls["expected"][i], abs_tol=1e-9)):
                    raise ValueError("Hand or shipped reference differs between experiments")


def summaries(forks, origins):
    validate(forks, origins)
    for size, names in SETS.items():
        for profile in PROFILES:
            def member(r):
                return r["name"] in names and r["profile"] == profile
            for duo in (False, True):
                group = [r for r in forks if member(r) and r["duo"] == duo]
                total = sum(r["n"] for r in group)
                rates = {field: [round(100*sum(column)/total, 4) for column in zip(*(r[field] for r in group))]
                         for field in ("hits", "expected")}
                yield dict(size=size, profile=profile, duo=duo, n=total, **rates)
            for apart in (False, True):
                group = [r for r in origins if member(r) and r["apart"] == apart]
                radio = Counter()
                for r in group:
                    if r["radio"]:
                        radio.update(dict(enumerate(r["joint"])))
                def exclusive(a, b):
                    return sum(n for m, n in radio.items() if m & 1<<a and not m & 1<<b)
                yield dict(size=size, profile=profile, apart=apart,
                           initial=sum(r["initial"] for r in group), changed=sum(r["Changed"] for r in group),
                           hits=list(map(sum, zip(*(hits(r) for r in group)))),
                           expected=[round(sum(col), 3) for col in zip(*(r["expected"] for r in group))],
                           radioOnly=[exclusive(2, 3), exclusive(3, 2)])


def build_maps(work):
    maps = work / "maps.json"
    subprocess.run([sys.executable, "-B", "-m", "harness.maps", maps, "--centered"], cwd=DUTIES, check=True)
    native_inputs(maps)
    subprocess.run(["dotnet", "build", "DutyTraining.csproj", "-c", "Release", "--disable-build-servers",
                    "-m:1", "-p:NuGetAudit=false", "-o", work/"bin"], cwd=DUTIES, check=True)
    return maps


def rebuild(work):
    maps = build_maps(work)
    for task, model, table in (("fork", DUTIES/"route-v6.json", FORK),
                               ("origin", MODELS/"patrol-order.json", ORIGIN)):
        raw = subprocess.check_output(["dotnet", work/"bin/DutyTraining.dll", "coverage-"+task, maps, model,
                                       MODELS/"patrol-moves.json"], cwd=DUTIES,
                                      env=dict(os.environ, DOTNET_ROLL_FORWARD="Major"))
        compare(raw, table)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()
    start = monotonic()
    f, o = (list(map(json.loads, file.read_text().splitlines())) for file in (FORK, ORIGIN))
    for row in summaries(f, o):
        print(json.dumps(row))
    if args.rebuild:
        with TemporaryDirectory(prefix="dda-fork-") as tmp:
            rebuild(Path(tmp))
    print(f"{sum(r['branches'] for r in f)} first-exit paths checked in {monotonic()-start:.3f}s.")
