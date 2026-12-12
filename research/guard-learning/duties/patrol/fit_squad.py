"""Fit the second hunter's patrol assignment from paired native episodes."""
import argparse
from collections import defaultdict
from functools import cache
import gzip
import json
from pathlib import Path
from xml.etree import ElementTree

from harness.maps import ROOT

ARMS = ("adaptive", "mixed")


def duo_seeds(base, count):
    if base % 16 or count <= 0:
        raise ValueError("Use a 16-aligned base and a positive duo count")
    return [base + 4 * (i // 2) + 2 + i % 2 for i in range(count)]


@cache
def hull_widths(layout):
    with gzip.open(ROOT / (layout + ".sub")) as src:
        return {int(h.get("ID")): int(h.get("rect").split(",")[2])
                for h in ElementTree.parse(src).getroot().findall("Hull")}


def wide_start(fixture):
    return hull_widths(fixture["layout"])[fixture["home"]] >= 700


def select_arm(model, wide):
    values = model["values"][int(wide)]
    return ARMS[1] if values[1] > values[0] else ARMS[0]


def fit(rows):
    groups = defaultdict(dict)
    for row in rows:
        seed, arm = row["seed"], row["arm"]
        if arm in groups[seed]:
            raise ValueError("Repeated training arm")
        groups[seed][arm] = row
    if set(groups) != set(duo_seeds(4608, 32)) or len({r["build"] for r in rows}) != 1:
        raise ValueError("Expected the complete, single-build training set")
    scores = [[[] for _ in ARMS] for _ in range(2)]
    for group in groups.values():
        if set(group) != {*ARMS, "follow"}:
            raise ValueError("Incomplete training arms")
        fixture = group["follow"]["fixture"]
        if fixture["hunters"] != 2 or any(r["fixture"] != fixture for r in group.values()):
            raise ValueError("Unpaired training fixture")
        wide = wide_start(fixture)
        for i, arm in enumerate(ARMS):
            row = group[arm]
            if not row["contexts"] or any(bool(c & 1) != wide for c in row["contexts"]):
                raise ValueError("Map observation disagrees with native hunter context")
            scores[wide][i].append((3 * row["at90"]["win"] + row["win"]) / 4)
    means = [sum(scores[0][i] + scores[1][i]) / len(groups) for i in range(len(ARMS))]
    return {"schema": 1, "arms": list(ARMS), "counts": [len(s[0]) for s in scores],
            "values": [[(sum(s[i]) + 8 * means[i]) / (len(s[i]) + 8)
                        for i in range(len(ARMS))] for s in scores]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    model = fit([json.loads(line) for line in args.records.read_text().splitlines()])
    with args.output.open("x") as out:
        print(json.dumps(model, separators=(",", ":")), file=out)
    print("narrow:", select_arm(model, False), "wide:", select_arm(model, True))
