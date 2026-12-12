"""Extract traversable indoor room edges from the shipped DDA path waypoints."""
import gzip
import json
from pathlib import Path
import sys
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[4] / "sub"
SPLITS = {
    "train": ["deep_close_combat_1", "deep_close_combat_2", "deep_frozen_armory", "deep_103_shipyard"],
    "validation": ["deep_close_combat_3", "deep_raate_fight"],
    "final": ["Humpback", "Orca2", "Azimuth", "'Typhoon'"],
    "replication": ["Berilia", "Remora", "Barsuk", "Camel", "Herja", "Winterhalter"],
    "transfer": ["Kastrull", "Orca", "R-29", "Typhon2", "Venture", "Typhon"],
    "small": ["Hemulen", "Mule"],
    "audit": ["deep_contract_room", "xianbei", "Dugong"],
    "confirmation": ["deep_farport_shipyard-fl", "xiaohua", "deep_meet_on_the_battleground"],
    "test": ["deep_close_combat_4", "deep_redsun_mining", "deep_typhoon_fight"],
}


def rooms(name):
    folder = ROOT if (ROOT / (name + ".sub")).is_file() else ROOT.parents[2] / "Content/Submarines"
    root = ElementTree.fromstring(gzip.open(folder / (name + ".sub")).read())
    bounds = [tuple(map(int, h.get("rect").split(","))) for h in root.findall("Hull")]
    edges = [set() for _ in bounds]
    nodes = {}
    for w in root.findall("WayPoint"):
        if w.get("spawn", "").lower() != "path" or w.get("IsDisabled", "").lower() == "true":
            continue
        x, y = float(w.get("x")), float(w.get("y"))
        room = next((i for i, (l, t, width, height) in enumerate(bounds)
                     if l <= x <= l + width and t - height <= y <= t), None)
        if room is not None:
            nodes[w.get("ID")] = room, [v for k, v in w.attrib.items() if k.lower().startswith("linkedto")]
    for room, links in nodes.values():
        for link in links:
            if link in nodes and nodes[link][0] != room:
                other = nodes[link][0]
                edges[room].add(other)
                edges[other].add(room)
    assert sum(len(e) >= 2 for e in edges) >= 2, name
    return [sorted(e) for e in edges]


if __name__ == "__main__":
    result = {split: {name: rooms(name) for name in names} for split, names in SPLITS.items()}
    Path(sys.argv[1]).write_text(json.dumps(result, separators=(",", ":")))
