"""Extract traversable indoor room edges from the shipped DDA path waypoints."""
import gzip
import json
from pathlib import Path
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


def waypoints(name, *, centered=False):
    """Return hull IDs and enabled path points. Keep historical sampling by default."""
    folder = ROOT if (ROOT / (name + ".sub")).is_file() else ROOT.parents[2] / "Content/Submarines"
    with gzip.open(folder / (name + ".sub")) as source:
        root = ElementTree.parse(source).getroot()
    bounds = [tuple(map(int, h.get("rect").split(","))) for h in root.findall("Hull")]
    ids = [int(h.get("ID")) for h in root.findall("Hull")]
    nodes = {}
    for w in root.findall("WayPoint"):
        if w.get("spawn", "Path" if centered else "").lower() != "path" or w.get("IsDisabled", "").lower() == "true":
            continue
        x, y = float(w.get("x")), float(w.get("y"))
        if centered:
            # WayPoint.Load uses a 16 x 16 rect. MapEntity.Position is its centre.
            x, y = x + 8, y - 8
        room = next((i for i, (l, t, width, height) in enumerate(bounds)
                     if l <= x <= l + width and t - height <= y <= t), None)
        links = [v for k, v in w.attrib.items() if k.lower().startswith("linkedto")]
        nodes[w.get("ID")] = room, links, x, y
    return ids, nodes


def rooms(name, *, centered=False):
    ids, nodes = waypoints(name, centered=centered)
    edges = [set() for _ in ids]
    for room, links, _, _ in nodes.values():
        if room is None:
            continue
        for link in links:
            if link in nodes and nodes[link][0] is not None and nodes[link][0] != room:
                other = nodes[link][0]
                edges[room].add(other)
                edges[other].add(room)
    assert sum(len(e) >= 2 for e in edges) >= 2, name
    return [sorted(e) for e in edges]


if __name__ == "__main__":
    from argparse import ArgumentParser
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--centered", action="store_true", help="Use runtime path-point centres")
    args = parser.parse_args()
    result = {split: {name: rooms(name, centered=args.centered) for name in names} for split, names in SPLITS.items()}
    args.output.write_text(json.dumps(result, separators=(",", ":")))
