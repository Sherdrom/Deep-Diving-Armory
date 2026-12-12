"""Compare one stop, reconstructed plans and four delivered stops without a server."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
import json
from time import monotonic

from patrol import first_fork, opening_reply, schedule

FILE = schedule.FILE.with_name("peer-inference.jsonl")
DIGEST = "bd192821a60136c7d6be65fc80d1baa93cec7f6fd836d7e91db60598be30b6bd"
MODES = ("same", *schedule.MODES)
COUNTS = ("Eligible", "WrongSecond", "WrongTail", "Forks", "Gains", "Losses")
FOLLOW = ("short", "stayed", "otherFirst", "headOnly", "reported", "estimated", "otherSecond")


def exclusive(joint, a, b):
    return sum(n for m, n in enumerate(joint) if m & (1 << a) and not m & (1 << b))


def validate(rows, origins, clocks):
    def key(r):
        return r["name"], r["profile"], r["radio"]
    base = {(*key(r), r["apart"]): r for r in origins}
    timing = {key(r): r for r in clocks}
    pending = set(product(timing, MODES))
    for row in rows:
        k, mode = key(row), row["mode"]
        if (k, mode) not in pending:
            raise ValueError("Unexpected or duplicate inference group")
        pending.remove((k, mode))
        n = 818 if row["radio"] else 206
        j, e = row["joint"], row["expected"]
        if (not schedule.valid_counts(j, 32, n) or len(e) != 5 or not all(0 <= x <= n for x in e)
                or not 0 <= row["initial"] <= j[-1] or len(row["audit"]) != 2
                or not 0 <= row["gainMass"] + row["lossMass"] <= row["paths"] + 1e-9
                or min(row["gainMass"], row["lossMass"]) < 0 or not 0 <= row["paths"] <= n):
            raise ValueError("Invalid paired trajectories or marker probabilities")
        # Match both old baselines jointly, including first-sample hits and schedule allocation.
        ref = base[(*k, mode != "same")]
        old, expected = ref["joint"], ref["expected"]
        if mode != "same":
            ix = schedule.MODES.index(mode)
            old, expected = timing[k]["joint"][ix], timing[k]["expected"][ix]
        if (row["frequencies"] != timing[k]["frequencies"] or row["initial"] != ref["initial"]
                or e[:2] != expected[:2] or any(sum(j[b::4]) != sum(old[b::4]) for b in range(4))):
            raise ValueError("Unpaired opening, clock or baseline")
        for cell in row["audit"]:
            if set(cell) != {*COUNTS, "Followed"} or any(type(cell[k]) != int or cell[k] < 0 for k in COUNTS):
                raise ValueError("Invalid decision audit")
            if not schedule.valid_counts(cell["Followed"], len(FOLLOW), cell["WrongSecond"]):
                raise ValueError("Missing or duplicated sender observations")
            if not (cell["WrongSecond"] <= cell["WrongTail"] <= cell["Eligible"] and
                    cell["Gains"] + cell["Losses"] <= cell["Forks"] <= cell["WrongTail"]):
                raise ValueError("Exit changed without an incorrect estimate")
        both = combine(row["audit"])
        if (both["Forks"] > n - row["initial"] or both["Eligible"] > 18 * (n - row["initial"])
                or both["Gains"] != exclusive(j, 4, 3) or both["Losses"] != exclusive(j, 3, 4)
                or both["Gains"] + both["Losses"] > row["paths"]):
            raise ValueError("Discovery changes do not match first forks")
    if pending:
        raise ValueError("Missing inference groups")


def combine(cells):
    totals = {k: sum(c[k] for c in cells) for k in COUNTS}
    totals["Followed"] = [sum(v) for v in zip(*(c["Followed"] for c in cells))]
    return totals


def summarize(rows, mode, profile, *, cohort="six", radio=None):
    group = [r for r in rows if r["name"] in first_fork.SETS[cohort] and r["mode"] == mode
             and r["profile"] == profile and (radio is None or r["radio"] == radio)]
    j = [sum(c) for c in zip(*(r["joint"] for r in group))]
    hits = [schedule.count(j, i) for i in range(5)]
    audit = [combine([r["audit"][i] for r in group]) for i in (0, 1)]
    combined = combine(audit)
    # A retrospective bound for choosing one whole trajectory. It cannot bound replanning.
    best = sum(n for m, n in enumerate(j) if m & 0b11100)
    return dict(n=sum(j), hits=hits, union=best, target=max(hits[:2]) + (3*sum(j)+99)//100,
                expected=[sum(c) for c in zip(*(r["expected"] for r in group))],
                changedPaths=sum(r["paths"] for r in group), gainMass=sum(r["gainMass"] for r in group),
                lossMass=sum(r["lossMass"] for r in group), audit=combined, away=audit[1],
                second=dict(zip(FOLLOW, combined["Followed"])))


def verified(rebuild=None):
    raw = FILE.read_bytes()
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Changed inference evidence")
    if rebuild is not None and rebuild("peer-inference", None) != raw:
        raise ValueError("Inference results changed after rebuilding")
    def load(path):
        return list(map(json.loads, path.read_bytes().splitlines()))
    origins, clocks = load(first_fork.ORIGIN), load(schedule.FILE)
    first_fork.validate(load(first_fork.FORK), origins)
    schedule.validate(clocks, origins)
    rows = list(map(json.loads, raw.splitlines()))
    validate(rows, origins, clocks)
    return rows


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", action="store_true")
    parser.add_argument("--cohort", choices=first_fork.SETS, default="six")
    parser.add_argument("--radio", choices=("connected", "local"))
    args = parser.parse_args()
    start = monotonic()
    with opening_reply.runner(args.rebuild) as execute:
        rows = verified(execute)
    for mode, profile in product(MODES, schedule.PROFILES):
        result = summarize(rows, mode, profile, cohort=args.cohort,
                           radio={None: None, "connected": True, "local": False}[args.radio])
        print(mode, profile, json.dumps(result))
    print("seconds", round(monotonic()-start, 3))
