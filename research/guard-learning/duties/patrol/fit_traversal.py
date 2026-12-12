"""Estimate the value of surveying a room from paired dedicated-server outcomes."""
import argparse
import json
from pathlib import Path

from patrol.route_native import report


def fit(rows):
    report(rows, 2704, 32, ["route", "survey"])
    pairs = {}
    for row in rows:
        pairs.setdefault(row["seed"], {})[row["arm"]] = row

    deltas = []
    by_context = [[] for _ in range(4)]
    for pair in pairs.values():
        delta = int(pair["survey"]["win"]) - int(pair["route"]["win"])
        deltas.append(delta)
        observations = set()
        for row in pair.values():
            contexts = row["contexts"]
            if len(contexts) != len(row["hunters"]) or any(c not in range(4) for c in contexts):
                raise ValueError("Missing or invalid starting context")
            observations.update(contexts)
        if len(observations) == 1:
            by_context[observations.pop()].append(delta)

    global_mean = sum(deltas) / len(deltas)
    # Four prior observations keep rare contexts close to the overall paired difference.
    values = [(sum(group) + 4 * global_mean) / (len(group) + 4) for group in by_context]
    return {
        "counts": [len(group) for group in by_context],
        "netWins": [sum(group) for group in by_context],
        "global": global_mean,
        "values": values,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("data", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = fit([json.loads(line) for line in args.data.read_text().splitlines()])
    with args.output.open("x") as output:
        print(json.dumps(result["values"], separators=(",", ":")), file=output)
    print(json.dumps(result))
