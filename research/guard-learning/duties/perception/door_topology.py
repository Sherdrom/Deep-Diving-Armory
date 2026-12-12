"""Replay the paired hunter encounters against the authored waypoint cut at door 122."""
from collections import Counter
import gzip
import json
from pathlib import Path
from xml.etree import ElementTree

from harness.maps import ROOT

LAYOUT = "deep_close_combat_4"
HERE = Path(__file__).resolve().parents[1]


def sides():
    with gzip.open(ROOT / (LAYOUT + ".sub")) as source:
        layout = ElementTree.parse(source).getroot()
    door = layout.find("Item[@ID='122']")
    gap = layout.find("Gap[@ID='242']")
    if door is None or gap is None or door.get("linked") != gap.get("ID"):
        raise ValueError("Door-to-gap link changed")
    hulls = [(int(h.get("ID")), tuple(map(int, h.get("rect").split(",")))) for h in layout.findall("Hull")]
    nodes = {w.get("ID"):w for w in layout.findall("WayPoint")
             if w.get("spawn", "").lower() == "path" and w.get("IsDisabled", "").lower() != "true"}
    edges = {k:set() for k in nodes}
    location = {}
    for key, node in nodes.items():
        x, y = float(node.get("x")), float(node.get("y"))
        location[key] = next((i for i,(l,t,w,h) in hulls if l <= x <= l+w and t-h <= y <= t), None)
        for attribute, other in node.attrib.items():
            if attribute.lower().startswith("linkedto") and other in nodes:
                edges[key].add(other)
                edges[other].add(key)

    def reachable(start, blocked):
        pending = list(start - blocked)
        seen = set(pending)
        while pending:
            extra = edges[pending.pop()] - seen - blocked
            pending.extend(extra)
            seen.update(extra)
        return seen

    blocked = {k for k,w in nodes.items() if w.get("gap") == gap.get("ID")}
    if blocked != {"333"}:
        raise ValueError("Map no longer has the calibrated door waypoint")
    starts = {anchor:{k for k in nodes if location[k] == anchor} for anchor in (158,486)}
    if not reachable(starts[158], set()).intersection(starts[486]):
        raise ValueError("Open navigation graph does not join the two anchors")
    result = {}
    for anchor, points in starts.items():
        hull_ids = {location[k] for k in reachable(points, blocked)} - {None}
        if anchor not in hull_ids or set(result).intersection(hull_ids):
            raise ValueError("Removing the door did not separate the rooms")
        result.update(dict.fromkeys(hull_ids,anchor))
    return result


def report():
    side = sides()
    rows = [json.loads(line) for line in (HERE / "results/patrol/route-confirmation.jsonl").read_text().splitlines()]
    rows = [r for r in rows if r["seed"] % 3 == 0 and r["arm"] in ("adaptive","follow")]
    counts = Counter()
    outcomes = {}
    for r in rows:
        seed, arm, fixture = r["seed"], r["arm"], r["fixture"]
        group = "other map"
        if fixture["layout"] == LAYOUT:
            group = "same side" if side[fixture["home"]] == side[fixture["target"]] else "opposite sides"
            for positions in zip(*(sample[1:] for sample in r["movement"])):
                if any(room not in side for room in positions) or len({side[room] for room in positions}) != 1:
                    raise ValueError(f"Actor changed sides or visited an unclassified room in {seed}/{arm}")
        key = (seed,arm)
        if key in outcomes:
            raise ValueError("Duplicate paired encounter")
        outcomes[key] = (group,r["at90"]["win"])
        counts[arm,group,r["at90"]["win"]] += 1
    seeds = sorted({seed for seed,_ in outcomes})
    if len(seeds) != 32 or any(outcomes[s,"adaptive"][0] != outcomes[s,"follow"][0] for s in seeds):
        raise ValueError("Expected the same 32 openings")
    for (arm,group,win), count in sorted(counts.items()):
        print(arm,group,"win" if win else "loss",count)
    print("Shared losses", [s for s in seeds if not (outcomes[s,"adaptive"][1] or outcomes[s,"follow"][1])])
    print("Room groups", {k:sorted(room for room,s in side.items() if s == k) for k in (158,486)})


if __name__ == "__main__":
    report()
