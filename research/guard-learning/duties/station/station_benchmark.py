"""Run or independently score the paired dedicated-server station benchmark."""
import argparse
from collections import Counter
from functools import lru_cache
import gzip
import hashlib
import itertools
import json
from math import comb
from pathlib import Path
import platform
import random
from xml.etree import ElementTree

from patrol.handoff import encounter, fixture, reply_fields, rows_at, verify_encounter
from harness.maps import rooms
from harness.native import MOD, close
from patrol.route_native import TrialServer

FIRST = range(8000, 8024)
SETTINGS = {
    "rule": {"resident": "off", "hunter": "off", "ordinary": "off"},
    "current": {"resident": "outpost on", "hunter": "hunter adaptive", "ordinary": "off"},
    "patrol": {"resident": "outpost patrol", "hunter": "hunter patrol", "ordinary": "off"},
    "station": {"resident": "outpost station", "hunter": "hunter station", "ordinary": "ordinary station"},
}


def opening(seed, seeds=FIRST):
    rooms = fixture(seed, seeds.start)
    rooms["ordinary"] = rooms["elite" if (seed-seeds.start)//2%2 == 0 else "hunter"]
    return rooms


def validate(rows, seeds=FIRST, arms=SETTINGS):
    keys = set()
    for row in rows:
        key = (row["seed"], row["arm"])
        if key in keys or key[0] not in seeds or key[1] not in arms:
            raise ValueError(f"Unexpected or duplicate encounter {key}")
        if len(set(row["ids"])) != 4 or len(row["ids"]) != 4:
            raise ValueError("Expected three team members and one entrant")
        expected = opening(key[0], seeds)
        first_tick, initial = row["trace"][0]
        if any(s["down"] or s["dead"] or s["captured"] or s["removed"] or s["lastattacker"] for s in initial.values()):
            raise ValueError(f"Invalid starting roster {key}")
        if first_tick != 0 or [initial[str(i)]["hull"] for i in row["ids"]] != [
                expected["elite"], expected["hunter"], row["entrantRoom"], expected["ordinary"]]:
            raise ValueError(f"Incorrect native starting rooms {key}")
        verify_encounter(row, expected)
        keys.add(key)
    if len({r["build"] for r in rows}) > 1:
        raise ValueError("Mixed binaries in the same evaluation")
    return keys


def post_coverage(row):
    # Changes in native state are recorded sparsely at half-second intervals.
    snapshots = dict(row["trace"])
    resident, hunter, ordinary = (str(row["ids"][i]) for i in (0, 1, 3))
    home = row["fixture"]["elite"]
    last = row["trace"][-1][0]
    state = snapshots[0]
    occupied = 0
    for tick in range(30,last+1,30):
        state = snapshots.get(tick,state)
        members = [state[i] for i in (resident,hunter,ordinary)]
        occupied += any(s["hull"] == home and not (s["down"] or s["dead"] or s["captured"] or s["removed"])
                        for s in members)
    return occupied/(last//30)


@lru_cache(None)
def branch_rooms(layout):
    with gzip.open(MOD/"sub"/(layout+".sub")) as src:
        hulls = ElementTree.parse(src).getroot().findall("Hull")
    return {int(h.get("ID")) for h,neighbors in zip(hulls,rooms(layout)) if len(neighbors) >= 3}


def gate_outcome(weights, sample, positive, negative):
    a,b = sample["x"]
    return sample[positive if weights[0]+weights[1]*a+weights[2]*b > 0 else negative]


def fit_opening_gate(samples, positive, negative):
    candidates = itertools.product(range(-2,3),repeat=3)
    return min(candidates,key=lambda w: (-sum(gate_outcome(w,s,positive,negative) for s in samples),sum(map(abs,w)),w))


def screen_opening_gate(rows):
    """Fit an opening-only selector using complete counterfactual pairs from the first cohort."""
    if len(validate(rows,FIRST)) != len(FIRST)*len(SETTINGS):
        raise ValueError("Opening screening uses the complete first cohort")
    paired = {}
    for row in rows:
        f = row["fixture"]
        sample = paired.setdefault(row["seed"], {"x": (f["ordinary"] == f["elite"], f["elite"] in branch_rooms(f["layout"]))})
        sample[row["arm"]] = row["end"] in ("wipe","withdraw")
    samples = list(paired.values())
    def score(weights, sample):
        return gate_outcome(weights,sample,"station","current")
    def fit(training):
        return fit_opening_gate(training,"station","current")
    weights = fit(samples)
    held_out = sum(score(fit(samples[:i]+samples[i+1:]),s) for i,s in enumerate(samples))
    print("gate weights",weights,"training wins",sum(score(weights,s) for s in samples),
          "leave-one-opening-out wins",held_out,"fixed previous",sum(s["current"] for s in samples),
          "fixed station",sum(s["station"] for s in samples))


def report(rows, seeds=FIRST):
    if len(validate(rows, seeds)) != len(seeds)*len(SETTINGS):
        raise ValueError("Incomplete comparison")
    results = {}
    for arm in SETTINGS:
        arm_rows = [r for r in rows if r["arm"] == arm]
        results[arm] = {r["seed"]: r["end"] in ("wipe", "withdraw") for r in arm_rows}
        print(arm, dict(Counter(r["end"] for r in arm_rows)),
              "hunter credited", sum(r["hunterCredit"] for r in arm_rows),
              "mean post coverage", sum(map(post_coverage,arm_rows))/len(arm_rows))
        if arm == "station":
            for index, role in enumerate(("outpost", "hunter", "ordinary")):
                statuses = [r["final"][index] for r in arm_rows if " orders=" in r["final"][index]]
                fields = ("orders", "covered", "checkedRooms", "interrupted")
                print(role, "readable", len(statuses), "encounters",
                      {key:sum(reply_fields(s,key)[key] > 0 for s in statuses) for key in fields})
    promoted = True
    for arm in ("rule", "current", "patrol"):
        diffs = Counter(int(results["station"][s])-int(results[arm][s]) for s in seeds)
        up, down = diffs[1], diffs[-1]
        n = up + down
        p = min(1, 2 * sum(comb(n,i) for i in range(min(up,down)+1)) / 2**n)
        delta = (up-down)/len(seeds)
        promoted &= delta >= .10 and p < .05/3
        print("station vs", arm, "discordant", up, down, "delta", delta, "p", p)
    print("All predeclared win-rate thresholds passed:", promoted)


def collect(records, seeds, assigned, settings, tag=None, expected_build=None, combat_mode=None):
    rows = rows_at(records)
    if any(r.get("study") != tag for r in rows):
        raise ValueError("Mixed study or frozen models")
    completed = validate(rows, seeds, settings)
    if any(seed not in assigned for seed,_ in completed):
        raise ValueError("A collection file must belong to a single assigned block")
    target = {"Darwin":"Mac","Linux":"Linux","Windows":"Windows"}[platform.system()]
    build = hashlib.sha256((MOD/"bin"/target/"Server"/"Deep-Diving-ArmoryServer.dll").read_bytes()).hexdigest()
    if expected_build is not None and build != expected_build:
        raise ValueError("Installed binary differs from the frozen training build")
    if rows and rows[0]["build"] != build:
        raise ValueError("Installed server differs from the recorded binary")
    schedule = []
    for seed in assigned:
        arms = list(settings)
        random.Random(seed+5123).shuffle(arms)
        schedule.extend((seed,arm) for arm in arms if (seed,arm) not in completed)
    if schedule:
        server = TrialServer(MOD.parent/"BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
        owned = False
        try:
            if server.call("game_status").get("running"):
                raise RuntimeError("An empty dedicated server is required")
            server.call("launch_game")
            owned = True
            server.wait_empty_lobby()
            with records.open("a",buffering=1) as out:
                for i,(seed,arm) in enumerate(schedule):
                    if i and i%12 == 0:
                        server.recycle()
                    mode = combat_mode[arm] if isinstance(combat_mode,dict) else combat_mode
                    row = encounter(server, seed, opening(seed, seeds), arm, None, settings[arm], mode)
                    row["build"] = build
                    if tag is not None:
                        row["study"] = tag
                    print(json.dumps(row,separators=(",",":")),file=out)
                    print(seed,arm,row["end"],flush=True)
        finally:
            close(server, owned)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("run", "report", "screen"))
    parser.add_argument("records", type=Path)
    parser.add_argument("--start", type=int, choices=(8000, 8200), default=8000)
    parser.add_argument("--half", choices=("first", "second"),
                        help="Collect 12 complete paired openings on this server in a separate file")
    args = parser.parse_args()
    seeds = range(args.start, args.start+24)
    rows = rows_at(args.records)
    if args.phase == "screen":
        if args.half or args.start != FIRST.start:
            parser.error("Screening takes the complete first cohort")
        screen_opening_gate(rows)
        return
    if args.phase == "report":
        if args.half:
            parser.error("Reporting requires the complete cohort")
        report(rows, seeds)
        return
    assigned = seeds[:12] if args.half == "first" else seeds[12:] if args.half == "second" else seeds
    collect(args.records, seeds, assigned, SETTINGS)
    rows = rows_at(args.records)
    if args.half:
        if len(validate(rows,seeds)) != len(assigned)*len(SETTINGS):
            raise ValueError("Incomplete server block")
    else:
        report(rows, seeds)


if __name__ == "__main__":
    main()
