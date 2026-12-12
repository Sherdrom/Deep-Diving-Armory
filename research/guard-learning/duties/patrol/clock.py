"""Fit the two-second patrol clock on the original traces, then score unseen starts."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from harness.maps import SPLITS
from patrol.itinerary_native import adjacent, report, segments


def samples(rows):
    # Signed number of two-second steps. A negative value ends a move without
    # an observed arrival. Do not turn a short unfinished observation into a miss.
    result = []
    for row in rows:
        for ticks, reached, censored in segments(row, adjacent(row["layout"])):
            if not censored:
                steps = (ticks + 119) // 120
                result.append(steps if reached else -steps)
    return sorted(result)


def initial_contact(row):
    together = row["origins"][0] == row["origins"][1]
    for _, (a, b) in row["trace"]:
        if (a["room"] == b["room"]) != together:
            break
        if a["received"] or b["received"]:
            return True
    return False


def evaluate(train, test):
    expected = train.count(1) / len(train)
    actual = test.count(1) / len(test)
    return dict(observed=len(test), within2s=test.count(1), predicted=expected,
                fixedError=1-actual, fittedError=actual*(1-expected)**2 + (1-actual)*expected**2)


def load(path, validation):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt") as f:
        rows = [json.loads(line) for line in f]
    report(rows, validation=validation)
    return rows


def screen(rows, local=True):
    # Only the off-channel pair group has two versions. Never count an opening twice.
    large, small = set(SPLITS["replication"]), {"Dugong","deep_contract_room"}
    groups = {(False,False,True),(False,True,True),(True,False,True),(True,False,False),(True,True,True)}
    pending = {(name, *group) for name in large | small for group in groups}
    totals = {(size,duo): Counter() for size in ("six","small") for duo in (False,True)}
    for r in rows:
        name, duo, radio = r["name"], r["duo"], r["radio"]
        key = name, duo, radio, r["local"]
        counts = r["counts"]
        # Every fifth case is off-channel, with two duo then two solo cases repeating.
        offband = 206 if duo else 204
        if (key not in pending or len(counts) != 32 or any(type(n) is not int or n < 0 for n in counts)
                or sum(counts) != (1024-offband if radio else offband)):
            raise ValueError(f"Invalid clock test group {key}")
        pending.remove(key)
        if duo and not radio and r["local"] != local:
            continue
        total = totals["six" if name in large else "small",duo]
        for mask, n in enumerate(counts):
            total["n"] += n
            for bit, label in enumerate(("hand","released","full","next","mute")):
                if mask & (1 << bit):
                    total[label] += n
            if duo and radio and (mask & 12) in (4,8):
                total["fullOnly" if mask & 4 else "nextOnly"] += n
    if pending or any(t["n"] != (6144 if size == "six" else 2048) for (size,_),t in totals.items()):
        raise ValueError("Incomplete paired clock test")
    for duo in (False,True):
        a,b = totals["six",duo],totals["small",duo]
        if 100*(a["full"] - max(a["hand"],a["released"])) < 3*a["n"]:
            return totals, False
        if 100*(b["full"] - b["released"]) < -3*b["n"]:
            return totals, False
    pair = totals["six",True]
    return totals, pair["fullOnly"] > pair["nextOnly"]


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Trace checks require Python assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--validation", type=Path)
    parser.add_argument("--transfer", type=Path)
    parser.add_argument("--sensitivity-output", type=Path, help="Export validation times only for a frozen-model stress test")
    args = parser.parse_args()
    if args.sensitivity_output and not args.validation:
        parser.error("--sensitivity-output requires --validation")
    fitted = samples(load(args.original, False))
    with args.output.open("x") as out:
        print(json.dumps(fitted, separators=(",", ":")), file=out)
    print("Training durations", dict(Counter(fitted)))
    if args.validation:
        rows = load(args.validation, True)
        test = samples(rows)
        if args.sensitivity_output:
            with args.sensitivity_output.open("x") as out:
                print(json.dumps(test, separators=(",", ":")), file=out)
        print("Independent durations", dict(Counter(test)))
        print("Two-second arrival prediction", evaluate(fitted, test))
        pairs = [(r["origins"][0] == r["origins"][1], initial_contact(r)) for r in rows if r["offband"]]
        print("Off-channel matches, mute / same room / total", sum(not heard for _, heard in pairs),
              sum(together == heard for together, heard in pairs), len(pairs))
    if args.transfer:
        rows = [json.loads(line) for line in args.transfer.read_text().splitlines()]
        for local in (True,False):
            totals, passed = screen(rows, local)
            print("Local reports", local, "screen passed", passed)
            for group, counts in totals.items():
                print(group, dict(counts))
