"""Replay the coverage screens offline. Add --retrain to rebuild and reproduce every raw table."""
from argparse import ArgumentParser
from collections import Counter
import json
import os
from math import hypot
from pathlib import Path
from statistics import mean
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from zipfile import ZipFile

from harness.maps import SPLITS
from patrol.check_moves import compare
from patrol.clock import screen
from station.centered import DUTIES, native_inputs
from station.connectivity import match_hulls, snapshot_maps
from station.survey import choices, samples

MODELS = DUTIES / "models"
RESULTS = DUTIES / "results/patrol"
PROFILES = ("regular", "slow")
BITS = ("hand", "released", "full", "next", "mute", "first", "room", "static", "instant")
LAYOUT = "deep_meet_on_the_battleground"


def table(name):
    return RESULTS / ("coverage-" + name + ".jsonl")


def read(name):
    with table(name).open("rb") as src:
        return list(map(json.loads, src))


def selection(train, window):
    def rank(rows, key, score, candidates, keep):
        a = [r for r in rows if r["split"] == "train"]
        b = [r for r in rows if r["split"] == "validation"]
        order = lambda r: (-score(r), key(r))
        if (len(rows) != len(candidates)+keep or len(a) != len(candidates) or len(b) != keep
                or set(map(key, a)) != candidates or set(map(key, b)) != set(map(key, a[:keep]))
                or a != sorted(a, key=order) or b != sorted(b, key=order)):
            raise ValueError("Unexpected ranking or selection split")
        return b[0]

    weights = {r["index"]: r["weights"] for r in train if r["split"] == "train"}
    for r in train:
        if (r["weights"] != weights[r["index"]] or len(r["hits"]) != 4 or len(r["early"]) != 4
                or r["score"] != 900*sum(r["hits"])+sum(r["early"])):
            raise ValueError("Incorrect weights or training objective")
    winner = rank(train, lambda r: r["index"], lambda r: r["score"], set(range(36)), 4)
    if any(r["model"]["Weights"] != winner["weights"] or len(r["hits"]) != 2 or
           r["n"] != (816 if r["split"] == "train" else 1636) for r in window):
        raise ValueError("Window selection changed weights or cohort")
    second = rank(window, lambda r: r["model"]["Window"], lambda r: sum(r["hits"]), {3, 5, 7, 9}, 2)
    return winner["weights"], second["model"]


def evaluate(rows, profile):
    if {r["profile"] for r in rows} != set(PROFILES):
        raise ValueError("Missing or extra clock")
    group = [r for r in rows if r["profile"] == profile]
    totals, passed = screen(group)
    strata = {(duo, mobile): Counter() for duo in (True, False) for mobile in (True, False)}
    for r in group:
        counts = [0]*32
        moving = 0
        for raw, n in r["detail"].items():
            mask = int(raw)
            if not (0 <= mask < 1024 and str(mask) == raw and type(n) is int and n > 0):
                raise ValueError("Bad joint outcome")
            counts[mask & 31] += n
            mobile = bool(mask & 512)
            if mobile:
                moving += n
            if not r["duo"] or not (r["local"] or r["radio"]):
                if len({bool(mask & (1 << b)) for b in (2, 3, 4, 6)}) != 1:
                    raise ValueError("An undelivered report changed a result")
            if r["name"] not in SPLITS["replication"] or not r["local"]:
                continue
            bucket = strata[r["duo"], mobile]
            bucket["n"] += n
            for bit, label in enumerate(BITS):
                if mask & (1 << bit):
                    bucket[label] += n
                    if not mask & 4:
                        bucket[label+"Only"] += n
                elif mask & 4:
                    bucket["over"+label] += n
        if counts != r["counts"] or moving*2 != sum(counts):
            raise ValueError("Joint counts do not reproduce paired marker groups")
    return totals, strata, passed


def bounds(rows, graphs):
    pending = {(p, name) for p in PROFILES for name in SPLITS["replication"]}
    by_map = {}
    for row in rows:
        key = row["profile"], row["name"]
        data = row["starts"]
        if key not in pending:
            raise ValueError("Unexpected expectation group")
        pending.remove(key)
        starts = [i for i, exits in enumerate(graphs[key[1]]) if len(exits) >= 2]
        if [r["start"] for r in data] != starts or any(
                not 0 <= r[k] <= r["best"]+1e-12 <= 1+2e-12 for r in data for k in ("hand", "actual")):
            raise ValueError("Invalid starting rooms or impossible probabilities")
        by_map[key] = [mean(r[k] for r in data) for k in ("hand", "actual", "best")]
    if pending:
        raise ValueError("Incomplete expectation group")
    # Each map has the same case count, regardless of its number of junctions.
    return {p: tuple(map(mean, zip(*(v for (profile, _), v in by_map.items() if profile == p))))
            for p in PROFILES}


def opening_check(data, network, validation, graph):
    frame = next(r["first"] for r in network if r["name"] == LAYOUT)
    ids = list(match_hulls(LAYOUT, frame["rooms"]).values())
    if len(ids) != len(graph) or [r["start"] for r in data] != [i for i, a in enumerate(graph) if len(a) >= 2]:
        raise ValueError("Unknown chamber or missing junction")
    for r in data:
        exits = graph[r["start"]]
        if (len(r["counts"]) != len(ids) or sum(r["counts"]) != 128 or r["revised"] not in exits or
                any(type(n) is not int or n < 0 or n and i not in exits for i, n in enumerate(r["counts"]))):
            raise ValueError("Inconsistent opening choices")
    summary = {}
    for row in validation:
        seed = row["seed"]
        if seed not in (21001, 21011):
            continue
        _, _, previous, start, _, _, actual, exits = next(choices(row))
        index = ids.index(start)
        if (previous or row["fixture"]["layout"] != LAYOUT or
                {ids[i] for i in graph[index]} != {e[0] for e in exits}):
            raise ValueError("First choice was not made on the recorded junction")
        policy = next(r for r in data if r["start"] == index)
        # Only the evaluator sees the second visitor, after both policies have selected exits.
        dest = row["fixture"]["secondEntrant"]["room"]
        if any(snapshot[str(row["ids"][-1])]["hull"] != dest for _, snapshot in row["trace"]):
            raise ValueError("Second visitor did not stay in the recorded room")
        toward, = [i for i in graph[index] if ids.index(dest) in graph[i]]
        observation = dict(start=start, actual=actual, adjacent=ids[toward], destination=dest,
                           initial=policy["counts"][toward], revised=ids[policy["revised"]])
        if summary.setdefault(seed, observation) != observation:
            raise ValueError("Opening did not match across arms")
    if Counter((r["seed"], r["arm"]) for r in validation if r["seed"] in (21001, 21011)) != Counter(
            (s, a) for s in (21001, 21011) for a in ("patrol", "progress")):
        raise ValueError("Missing native opening")
    return summary


def native_attempt(validation, openings, network):
    """Use native observations only after checking the offline opening choices."""
    row = next(r for r in validation if r["seed"] == 21001 and r["arm"] == "patrol")
    actor = str(next(choices(row))[1])
    target = openings[21001]["adjacent"]
    observed = [(t, states[actor]["hull"], nav[actor]) for t, states, nav, _ in samples(row) if actor in nav]
    active = [t for t, _, r in observed if r.issued == target and r.patrol == target]
    aligned = [t for t, _, r in observed if t in active and r.path == "open" and r.end_room == target]
    changed = next((t, r.issued) for t, _, r in observed if t > active[-1])
    # Match the two recorded waypoints of this particular offered exit. Native
    # actor and path coordinates in the archive are both ship-relative.
    entry, end = next((a, b) for tick, who, _, _, _, _, dest, links in choices(row)
                      if tick == active[0] and str(who) == actor and dest == target
                      for room, a, b in links if room == target)
    frame = next(r["first"] for r in network if r["name"] == LAYOUT)
    points = {k: (room, x, y, links) for k, room, owner, disabled, x, y, *links in frame["paths"]
              if not disabled and owner == frame["ship"]}
    origin, x, y, links = points[entry]
    if origin != openings[21001]["start"] or points[end][0] != target or end not in links and entry not in points[end][3]:
        raise ValueError("The recorded crossing differs from ship-owned geometry")
    path = [(nav.x, nav.y) for t, _, nav in observed if t in aligned]
    distances = [round(hypot(px-x, py-y)) for px, py in path]
    return dict(request=active[0], path=aligned, changed=changed, entry=(x, y),
                positions=path, distances=distances, arrived=any(room == target for _, room, _ in observed))


def delivery(rows):
    pending = {(p, name) for p in PROFILES for name in SPLITS["replication"]}
    totals = {(p, phase): [0]*6 for p in PROFILES for phase in ("early", "late", "all")}
    for r in rows:
        p, name = r["profile"], r["name"]
        if (p, name) not in pending or r["n"] != 818:
            raise ValueError("Missing or duplicate radio cohort")
        pending.remove((p, name))
        for phase in ("early", "late"):
            bins = r[phase]
            if (len(bins) != 6 or any(type(n) is not int or n < 0 for n in bins)
                    or not 0 < sum(bins) <= 8*r["n"] or phase == "early" and (bins[0] or bins[2])):
                raise ValueError("Impossible delivery counts")
            for i, n in enumerate(bins):
                totals[p, phase][i] += n
                totals[p, "all"][i] += n
    if pending:
        raise ValueError("Incomplete radio cohorts")
    return totals


def progress_check(rows, original):
    paired = {(r["profile"], r["name"]): r["counts"] for r in original
              if r["duo"] and r["radio"] and r["name"] in SPLITS["replication"]}
    result = {p: Counter() for p in PROFILES}
    for row in rows:
        p, name = row["profile"], row["name"]
        counts = paired.pop((p, name), None)
        masks = row["paired"]
        if (counts is None or len(masks) != 8 or any(type(n) is not int or n < 0 for n in masks)
                or any(sum(masks[i::4]) != sum(n for j, n in enumerate(counts) if (j >> 2) & 3 == i)
                       for i in range(4))):
            raise ValueError("Progress experiment changed a frozen result")
        tally = result[p]
        for key in ("forecast", "confirmed"):
            changed = row[key]
            if (len(changed) != 2 or any(type(n) is not int or n < 0 for n in changed)
                    or sum(changed) > sum(row["early"]+row["late"])):
                raise ValueError("Impossible counts for changed first exits")
            tally[key+"Missed"] += changed[0]
            tally[key+"Changed"] += sum(changed)
        for bit, label in enumerate(("full", "next", "progress")):
            tally[label] += sum(n for j, n in enumerate(masks) if j & (1 << bit))
        tally["gained"] += masks[4]+masks[6]
        tally["lost"] += masks[1]+masks[3]
    if paired:
        raise ValueError("Missing paired progress data")
    return result


def rebuild(work):
    graphs = work / "maps.json"
    subprocess.run([sys.executable, "-B", "-m", "harness.maps", graphs, "--centered"], cwd=DUTIES, check=True)
    native_inputs(graphs)
    subprocess.run(["dotnet", "build", "DutyTraining.csproj", "-c", "Release", "--disable-build-servers",
                    "-m:1", "-p:NuGetAudit=false", "-o", work/"bin"], cwd=DUTIES, check=True)
    model = work / "coverage.json"
    revised = work / "history.json"
    for name in ("train", "test", "expected", "window", "confirm", "openings", "delivery"):
        command = "coverage-" + ("bound" if name == "expected" else name)
        result = subprocess.check_output(["dotnet", work/"bin/DutyTraining.dll", command, graphs,
                                          revised if name in ("confirm", "delivery") else model, MODELS/"patrol-moves.json"],
                                         cwd=DUTIES, env=dict(os.environ, DOTNET_ROLL_FORWARD="Major"))
        compare(result, table(name))
        if name == "train":
            compare(model.read_bytes(), MODELS/"patrol-coverage.json")
        if name == "window":
            _, selected = selection(read("train"), list(map(json.loads, result.splitlines())))
            revised.write_text(json.dumps(selected, separators=(",", ":"))+"\n")
            compare(revised.read_bytes(), MODELS/"patrol-history.json")


def replay():
    fit = selection(read("train"), read("window"))
    for data, name in zip(fit, ("coverage", "history")):
        if data != json.loads((MODELS/f"patrol-{name}.json").read_bytes()):
            raise ValueError("Frozen model disagrees with selection")
    with ZipFile(DUTIES/"archives/station-survey-native.zip") as archive:
        network = list(map(json.loads, archive.open("network.jsonl")))
        graphs = snapshot_maps(network + list(map(json.loads, archive.open("calibration.jsonl"))))
        validation = list(map(json.loads, archive.open("validation.jsonl")))
        openings = opening_check(read("openings"), network, validation, graphs[LAYOUT])
    for seed, result in openings.items():
        print(seed, result)
    print("21001 native attempt", native_attempt(validation, openings, network))
    expected = bounds(read("expected"), graphs)
    for profile, (hand, actual, best) in expected.items():
        print(profile, f"solo expectation hand={hand:.6%} history={actual:.6%} upper={best:.6%}")
    for key, counts in delivery(read("delivery")).items():
        print(*key, f"both arrivals={counts[5]}/{sum(counts)}", counts)
    for profile, summary in progress_check(read("delivery"), read("confirm")).items():
        print(profile, "progress", dict(summary))
    for name in ("test", "confirm"):
        rows = read(name)
        for profile in PROFILES:
            totals, strata, passed = evaluate(rows, profile)
            print(name, profile, "pass" if passed else "hold")
            for duo in (False, True):
                print("pair" if duo else "solo", dict(totals["six", duo]), "small", dict(totals["small", duo]))
                for moving in (False, True):
                    b = strata[duo, moving]
                    print("moving" if moving else "fixed", *(f"{k}={b[k]}" for k in BITS),
                          f"vs first +{b['overfirst']} -{b['firstOnly']}")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--retrain", action="store_true")
    args = parser.parse_args()
    start = monotonic()
    if args.retrain:
        with TemporaryDirectory(prefix="dda-coverage-") as folder:
            rebuild(Path(folder))
    replay()
    print(f"Elapsed {monotonic()-start:.2f}s")
