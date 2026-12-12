"""Inspect sampled room coverage in completed five-person station trials.

These are referee observations for analysis only. A shared room does not
establish sight, and the sampled history cannot exclude a visit between reads.
"""
from collections import Counter
import json
from pathlib import Path
from zipfile import ZipFile


ARCHIVE = Path(__file__).resolve().parents[1] / "archives/crew-opposition-native.zip"
ARMS = ("patrol", "wing", "station")


def mobile(actor):
    return bool(actor["hull"]) and not any(actor[k] for k in ("down", "dead", "removed", "captured"))


def coverage(row):
    trace = row["trace"]
    ids = set(map(str, row["ids"]))
    guests = set(map(str, row["entrants"]))
    guards = ids - guests
    if len(guests) != 2 or len(guards) != 3 or not guests <= ids:
        raise ValueError("Expected two visitors and three residents")
    if not trace or trace[0][0] != 0 or trace[-1][0] != 1800 or row["end"] != "draw":
        raise ValueError("Expected a complete station timeout")
    last = trace[-1][1]
    rooms = {i: set() for i in guests}
    shared = set()
    previous = -1
    # handoff.encounter stores changes only, plus the terminal sample.
    for tick, actors in trace:
        if set(actors) != ids or tick <= previous or tick % 30:
            raise ValueError("Inconsistent participants or timestamp")
        previous = tick
        occupied = {actors[i]["hull"] for i in guards if mobile(actors[i])}
        for i in guests:
            room = actors[i]["hull"]
            rooms[i].add(room)
            if mobile(actors[i]) and room in occupied:
                shared.add(i)
    remaining = {i for i in guests if mobile(last[i]) and last[i]["hull"] != row["exit"]}
    missed = remaining - shared
    return dict(remaining=len(remaining), unshared=len(missed),
                unchanged=sum(len(rooms[i]) == 1 for i in missed))


def report(rows):
    pairs = {(r["seed"], r["arm"]): r for r in rows}
    seeds = range(17024, 17056)
    if len(pairs) != len(rows) or set(pairs) != {(s, a) for s in seeds for a in ARMS}:
        raise ValueError("Expected all 32 three-way held-out station openings")
    result = {}
    for seed in seeds:
        group = [pairs[seed, a] for a in ARMS]
        if any(r["fixture"] != group[0]["fixture"] for r in group):
            raise ValueError("Unpaired station layouts")
        if any(r["end"] not in ("draw", "withdraw", "wipe") for r in group):
            raise ValueError("Unexpected historical station outcome")
    for arm in ARMS:
        draws = {s: coverage(pairs[s, arm]) for s in seeds if pairs[s, arm]["end"] == "draw"}
        counts = Counter(pairs[s, arm]["fixture"]["layout"] for s in draws)
        result[arm] = dict(draws=len(draws), byMap=dict(counts),
                           **{key: [s for s, c in draws.items() if c[key]]
                              for key in ("unshared", "unchanged")})
    result["allDraw"] = [s for s in seeds if all(pairs[s, a]["end"] == "draw" for a in ARMS)]
    result["allUnshared"] = [s for s in result["allDraw"] if all(s in result[a]["unshared"] for a in ARMS)]
    return result


if __name__ == "__main__":
    with ZipFile(ARCHIVE) as archive:
        with archive.open("test.jsonl") as raw:
            print(json.dumps(report(list(map(json.loads, raw))), indent=2))
