"""Check ETA-based team search, including the initial message experiment, without a server."""
from argparse import ArgumentParser
from collections import Counter
import gzip
from itertools import product
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from zipfile import ZipFile

from harness.maps import SPLITS
from patrol.check_moves import compare
from patrol.clock import screen
from patrol.coverage import MODELS, PROFILES, RESULTS
from patrol.itinerary_native import SHIPPING, TICKS
from patrol.reach import networks, read as archived
from station.centered import DUTIES, native_inputs


def read(label):
    with (RESULTS/f"order-{label}.jsonl").open("rb") as data:
        return list(map(json.loads, data))


def selection(rows):
    grid = [dict(Strength=a, Continue=b, Grace=c)
            for a, b, c in product((.6, 1, 1.6), (.4, .75, 1), (0, 2))]
    pool = set(range(len(grid)))
    if len(rows) != len(grid)+4:
        raise ValueError("Incomplete training or selection")
    for group, split, n in ((rows[:18], "train", 816), (rows[18:], "validation", 1636)):
        if (set(r["index"] for r in group) != pool or
                any(r["split"] != split or r["weights"] != grid[r["index"]] or r["n"] != n or
                    len(r["rates"]) != 2 or not all(0 <= x <= 1 for x in r["rates"]) for r in group) or
                group != sorted(group, key=lambda r: (-sum(r["rates"]), r["index"]))):
            raise ValueError("Invalid selection, cohort, parameters or ordering")
        pool = {r["index"] for r in group[:4]}
    return rows[18]["weights"]


def starts():
    results = Counter()
    with ZipFile(DUTIES/"archives/station-survey-native.zip") as archive:
        maps = networks(archived(archive, "network"))
    for filename in ("itinerary-native", "patrol-clock-validation"):
        with gzip.open(RESULTS/f"{filename}.jsonl.gz") as source:
            rows = [r for r in map(json.loads, source) if r["origins"][0] == r["origins"][1]]
        if len(rows) != 4 or len({(r["layout"], r["offband"]) for r in rows}) != 4:
            raise ValueError("Expected two maps and both channels in each batch")
        for row in rows:
            trace = row["trace"]
            if row["build"] != SHIPPING or tuple(t for t, pair in trace if len(pair)==2) != TICKS:
                raise ValueError("Unexpected build or incomplete trajectory")
            start = row["origins"][0]
            first = dict(trace)[1]
            if any(a["room"] != start or not a["dest"] for a in first):
                raise ValueError("Invalid first tick")
            graph = maps[row["layout"]]
            exits = {graph[j][0] for room, _, links in graph.values() if room==start for j in links
                     if graph[j][0] != start}
            # First observed different hull; a very brief crossing can fall between polls.
            actual = [next((pair[i]["room"] for t, pair in trace if pair[i]["room"] != start), None)
                      for i in range(2)]
            results["adjacent"] += all(a["dest"] in exits for a in first)
            if None in actual:
                results["incomplete"] += 1
            elif actual[0] == actual[1]:
                results["sameExit"] += 1
            else:
                results["differentExit"] += 1
            results["paired"] += 1
            results["same"] += first[0]["dest"] == first[1]["dest"]
            results["received"] += any(a["received"] for a in first)
    return dict(results)


def identity(r):
    return r["profile"], r["name"], r["duo"], r["radio"], r["local"]


def check(row, prior):
    joint, counts, expected = row["joint"], row["counts"], row["expected"]
    n = sum(counts)
    if (len(joint) != 64 or any(type(x) != int or x < 0 for x in joint) or
            [joint[i]+joint[i+32] for i in range(32)] != counts or
            len(expected) != 6 or not all(math.isfinite(v) and 0 <= v <= n for v in expected)):
        raise ValueError("Invalid joint outcomes or expected rates")
    connected = row["duo"] and (row["radio"] or row["local"])
    if not connected and (any(v and (i >> 2) not in (0, 15) for i, v in enumerate(joint)) or
                          len(set(expected[2:])) != 1):
        raise ValueError("An unsent plan changed the patrol")
    if prior is None:
        if "departure" in row:
            raise ValueError("Unexpected initial recheck")
        return
    delivered, full, one = row["departure"]
    if (delivered != (n if connected else 0) or
            any(type(x) != int or not 0 <= x <= delivered for x in (delivered, full, one))):
        raise ValueError("Inconsistent initial receipt or revision count")
    # Bits 0, 1 and 4 are unchanged controls. Bit 5 is the original full plan.
    def controls(values, shift):
        result = Counter()
        for mask, count in enumerate(values):
            result[mask & 19 | ((mask >> shift) & 1) << 2] += count
        return result
    if (identity(row) != identity(prior) or controls(joint, 5) != controls(prior["joint"], 2)
            or [expected[k] for k in (0, 1, 4, 5)] != [prior["expected"][k] for k in (0, 1, 4, 2)]):
        raise ValueError("Changed original patrols in the departure comparison")
    if "departure" in prior:
        if (row["departure"] != prior["departure"] or len(row["retries"]) != 2 or
                any(type(v) != int or not 0 <= v <= delivered for v in row["retries"]) or
                [item["N"] for item in row["legs"]] != [item["N"] for item in prior["legs"]]):
            raise ValueError("Retry readings do not match the first transit")
    elif "retries" in row:
        raise ValueError("Unexpected retry")
    for key, size, reference in (("legs", 5, 5), ("exits", 2, 3)):
        values = row[key]
        if (len(values) != size or sum(v["N"] for v in values) != delivered or
                any(any(type(v[k]) != int or v[k] < 0 for k in ("N", "Gain", "Loss")) or
                    v["Gain"]+v["Loss"] > v["N"] or abs(v["Expected"]) > v["N"] for v in values)):
            raise ValueError("Invalid opening attribution")
        if key == "legs" and values[-1]["N"] != delivered-full:
            raise ValueError("Incorrect number of unchanged first rooms")
        for field, a, b in (("Gain", 2, reference), ("Loss", reference, 2)):
            if sum(v[field] for v in values) != sum(c for m, c in enumerate(joint) if m & (1 << a) and not m & (1 << b)):
                raise ValueError("Opening gain/loss differs from joint outcomes")
        if not math.isclose(sum(v["Expected"] for v in values), expected[2]-expected[reference], abs_tol=1e-9):
            raise ValueError("Inconsistent expected gain")


def results(rows, original=None):
    if {r["profile"] for r in rows} != set(PROFILES):
        raise ValueError("Missing or extra transit profile")
    by_key = {identity(r): r for r in original} if original is not None else {}
    output = {}
    for profile in PROFILES:
        current = [r for r in rows if r["profile"] == profile]
        totals, passed = screen(current)
        for r in current:
            key = identity(r)
            if original is not None and key not in by_key:
                raise ValueError("Missing paired control")
            check(r, by_key.get(key))
        radio = [r for r in current if r["name"] in SPLITS["replication"] and r["duo"] and r["radio"]]
        cases = sum(sum(r["counts"]) for r in radio)
        joint = [sum(col) for col in zip(*(r["joint"] for r in radio))]
        expected = [sum(col)/cases for col in zip(*(r["expected"] for r in radio))]
        actual = [sum(n for m, n in enumerate(joint) if m & 1 << i) for i in range(6)]
        if cases != 4908 or actual[2]-actual[3] != totals["six", True]["fullOnly"]-totals["six", True]["nextOnly"]:
            raise ValueError("Inconsistent radio comparison")
        result = dict(passed=passed, totals={size+("-pair" if duo else "-solo"): dict(t)
                                             for (size, duo), t in totals.items()},
                      radio=dict(n=cases, hits=actual, expected=expected))
        if original is not None:
            result["first"] = list(map(sum, zip(*(r["departure"] for r in radio))))
            result["gain"] = expected[2]-expected[5]
            if "retries" in radio[0]:
                result["retries"] = list(map(sum, zip(*(r["retries"] for r in radio))))
            for label in ("legs", "exits"):
                result[label] = []
                for cohort in zip(*(r[label] for r in radio)):
                    combined = Counter()
                    for stats in cohort:
                        combined.update(stats)
                    result[label].append(dict(combined))
        output[profile] = result
    return output


def regenerate(work):
    graphs = work/"maps.json"
    subprocess.run([sys.executable, "-B", "-m", "harness.maps", graphs, "--centered"], cwd=DUTIES, check=True)
    native_inputs(graphs)
    subprocess.run(["dotnet", "build", "DutyTraining.csproj", "-c", "Release", "--disable-build-servers",
                    "-m:1", "-p:NuGetAudit=false", "-o", work/"bin"], cwd=DUTIES, check=True)
    model = work/"order.json"
    for command, label in (("coverage-order-fit", "train"), ("coverage-order-test", "test"),
                           ("coverage-departure", "departure"), ("coverage-retry", "retry")):
        data = subprocess.check_output(["dotnet", work/"bin/DutyTraining.dll", command,
                                        graphs, model, MODELS/"patrol-moves.json"],
                                       cwd=DUTIES, env=dict(os.environ, DOTNET_ROLL_FORWARD="Major"))
        compare(data, RESULTS/f"order-{label}.jsonl")
        compare(model.read_bytes(), MODELS/"patrol-order.json")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--retrain", action="store_true")
    args = parser.parse_args()
    start = monotonic()
    weights = selection(read("train"))
    if weights != json.loads((MODELS/"patrol-order.json").read_bytes()):
        raise ValueError("Unexpected frozen parameters")
    trial = read("test")
    recheck = read("departure")
    original, departure, retry = results(trial), results(recheck, trial), results(read("retry"), recheck)
    print("Weights", weights, "Native first tick", starts())
    for profile in PROFILES:
        for name, data in (("order", original), ("departure", departure), ("retry", retry)):
            print(profile, name, json.dumps(data[profile], sort_keys=True))
    print("Departure gain reaches one point on both profiles", all(r["gain"] >= .01 for r in departure.values()))
    print("Retry qualified", all(retry[p]["passed"] and departure[p]["gain"] + retry[p]["gain"] >= .01
                                 for p in PROFILES))
    if args.retrain:
        with TemporaryDirectory(prefix="dda-order-") as tmp:
            regenerate(Path(tmp))
    print(f"Checks took {monotonic()-start:.3f} seconds.")
