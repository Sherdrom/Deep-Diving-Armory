"""Run or independently score the paired dedicated-server station benchmark."""
import argparse
from collections import Counter
import hashlib
import json
from math import comb
from pathlib import Path
import platform
import random

from handoff import encounter, fixture, reply_fields, rows_at, verify_encounter
from native import MOD, close
from route_native import TrialServer

SEEDS = range(8000, 8024)
SETTINGS = {
    "rule": {"resident": "off", "hunter": "off", "ordinary": "off"},
    "current": {"resident": "outpost on", "hunter": "hunter adaptive", "ordinary": "off"},
    "patrol": {"resident": "outpost patrol", "hunter": "hunter patrol", "ordinary": "off"},
    "station": {"resident": "outpost station", "hunter": "hunter station", "ordinary": "ordinary station"},
}


def opening(seed):
    rooms = fixture(seed, SEEDS.start)
    rooms["ordinary"] = rooms["elite" if (seed-SEEDS.start)//2%2 == 0 else "hunter"]
    return rooms


def validate(rows):
    keys = set()
    for row in rows:
        key = (row["seed"], row["arm"])
        if key in keys or key[0] not in SEEDS or key[1] not in SETTINGS:
            raise ValueError(f"Unexpected or duplicate encounter {key}")
        if len(set(row["ids"])) != 4 or len(row["ids"]) != 4:
            raise ValueError("Expected three team members and one entrant")
        expected = opening(key[0])
        first_tick, initial = row["trace"][0]
        if first_tick != 0 or [initial[str(i)]["hull"] for i in row["ids"]] != [
                expected["elite"], expected["hunter"], row["entrantRoom"], expected["ordinary"]]:
            raise ValueError(f"Incorrect native starting rooms {key}")
        verify_encounter(row, expected)
        keys.add(key)
    if len({r["build"] for r in rows}) > 1:
        raise ValueError("Mixed binaries in the same evaluation")
    return keys


def report(rows):
    if len(validate(rows)) != len(SEEDS)*len(SETTINGS):
        raise ValueError("Incomplete comparison")
    results = {}
    for arm in SETTINGS:
        arm_rows = [r for r in rows if r["arm"] == arm]
        results[arm] = {r["seed"]: r["end"] in ("wipe", "withdraw") for r in arm_rows}
        print(arm, dict(Counter(r["end"] for r in arm_rows)),
              "hunter credited", sum(r["hunterCredit"] for r in arm_rows))
        if arm == "station":
            observed = [r for r in arm_rows if " orders=" in r["final"][0]]
            print("readable final resident status",len(observed),"/",len(arm_rows))
            for name in ("orders", "covered", "checkedRooms", "interrupted"):
                print(name, "encounters", sum(reply_fields(r["final"][0],name)[name] > 0 for r in observed))
    for arm in ("rule", "current", "patrol"):
        diffs = Counter(int(results["station"][s])-int(results[arm][s]) for s in SEEDS)
        up, down = diffs[1], diffs[-1]
        n = up + down
        p = min(1, 2 * sum(comb(n,i) for i in range(min(up,down)+1)) / 2**n)
        print("station vs", arm, "discordant", up, down, "delta", (up-down)/len(SEEDS), "p", p)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("run", "report"))
    parser.add_argument("records", type=Path)
    args = parser.parse_args()
    rows = rows_at(args.records)
    if args.phase == "report":
        report(rows)
        return
    completed = validate(rows)
    target = {"Darwin":"Mac","Linux":"Linux","Windows":"Windows"}[platform.system()]
    build = hashlib.sha256((MOD/"bin"/target/"Server"/"Deep-Diving-ArmoryServer.dll").read_bytes()).hexdigest()
    if rows and rows[0]["build"] != build:
        raise ValueError("Installed server differs from the recorded binary")
    schedule = []
    for seed in SEEDS:
        arms = list(SETTINGS)
        random.Random(seed+5123).shuffle(arms)
        schedule.extend((seed,arm) for arm in arms if (seed,arm) not in completed)
    if schedule:
        server = TrialServer(MOD.parent/"BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
        owned = False
        try:
            if server.call("game_status").get("running"):
                raise RuntimeError("An empty dedicated server is required")
            server.call("launch_game",wait_ready_seconds=60)
            owned = True
            with args.records.open("a",buffering=1) as out:
                for i,(seed,arm) in enumerate(schedule):
                    if i and i%12 == 0:
                        server.recycle()
                    row = encounter(server, seed, opening(seed), arm, None, SETTINGS[arm])
                    row["build"] = build
                    print(json.dumps(row,separators=(",",":")),file=out)
                    print(seed,arm,row["end"],flush=True)
        finally:
            close(server, owned)
    report(rows_at(args.records))


if __name__ == "__main__":
    main()
