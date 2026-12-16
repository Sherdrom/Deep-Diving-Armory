"""Recover the room graph before sampling. Splits are by authored map family."""
from collections import deque
import gzip
import json
from math import dist
from pathlib import Path
from xml.etree import ElementTree as ET

from graph_network import domain

ROOT = Path(__file__).resolve().parents[1]
# Never select a checkpoint on the holdout ships or sibling variants.
HOLDOUT = {"deep_close_combat_3", "deep_103_shipyard", "deep_farport_shipyard-fl"}
EXCLUDED = {"deep_contract_room"}
VALIDATION = {"deep_close_combat_2", "deep_redsun_mining"}


def rect(node):
    x, top, w, h = map(int, node.get("rect").split(","))
    return x, top-h, x+w, top


def active(node):
    return node.get("IsDisabled", "false").lower() != "true"


def extract(path):
    with gzip.open(path) as stream:
        root = ET.parse(stream).getroot()
    boxes = {int(h.get("ID")): rect(h) for h in root.findall("Hull")}
    rooms = {}
    for h in root.findall("Hull"):
        i = int(h.get("ID"))
        l,b,r,t = boxes[i]
        rooms[i] = dict(id=i, center=[(l+r)/2, (b+t)/2], width=r-l, height=t-b,
                        name=h.get("RoomName", ""))
    points, edges, defaults = {}, {}, {}
    for w in root.findall("WayPoint"):
        if w.get("spawn") != "Path" or not active(w):
            continue
        # WayPoint.Load stores a 16x16 rect. Hull.FindHull uses its center (inclusive).
        x,y = int(w.get("x"))+8, int(w.get("y"))-8
        for i,(l,b,r,t) in boxes.items():
            if l <= x <= r and b <= y <= t:
                waypoint = int(w.get("ID"))
                points[waypoint] = (i, w, x, y)
                key = ("ladders" in w.attrib or "gap" in w.attrib, dist((x,y),rooms[i]["center"]))
                if i not in defaults or key < defaults[i]:
                    defaults[i] = key
                    rooms[i].update(waypoint=waypoint, target=[x,y])
                break
    for i,w,x,y in points.values():
        for key, value in w.attrib.items():
            if not key.startswith("linkedto") or int(value) not in points:
                continue
            j,other,u,v = points[int(value)]
            if i != j:
                pair = tuple(sorted((i,j)))
                vertical = "ladders" in w.attrib or "ladders" in other.attrib or abs(y-v) > abs(x-u)
                edges[pair] = edges.get(pair, False) or vertical
    source = "Path" if edges else "Gap"
    if not edges:
        for gap in root.findall("Gap"):
            if not active(gap):
                continue
            a,b,c,d = rect(gap)
            overlap = sorted(i for i,(l,m,r,t) in boxes.items()
                             if max(a,l) < min(c,r) and max(b,m) < min(d,t))
            if len(overlap) == 2:
                edges[tuple(overlap)] = gap.get("horizontal", "").lower() == "false"
    graph = {i:set() for i in rooms}
    for i,j in edges:
        graph[i].add(j)
        graph[j].add(i)
    return rooms, graph, edges, source


def bfs(graph, start):
    queue = deque([start])
    hops = {start:0}
    while queue:
        i = queue.popleft()
        for j in sorted(graph[i]):
            if j not in hops:
                hops[j] = hops[i]+1
                queue.append(j)
    return hops


def zones(graph):
    remaining = set(graph)
    largest = set()
    while remaining:
        component = set(bfs(graph, min(remaining)))
        remaining -= component
        if len(component) > len(largest):
            largest = component
    if len(largest) < 6:
        return
    if len(largest) <= 65:
        yield sorted(largest)
        return
    # Connected induced windows. Cover even peripheral nodes without tiny remainders.
    unseen = largest.copy()
    nearest = dict.fromkeys(largest, len(graph))
    while unseen:
        center = min(unseen, key=lambda i: (-nearest[i], i))
        hops = bfs(graph, center)
        window = sorted(hops, key=lambda i:(hops[i],i))[:48]
        unseen.difference_update(window)
        nearest = {i:min(d,hops[i]) for i,d in nearest.items()}
        yield sorted(window)


def build(path):
    rooms, graph, edges, method = extract(path)
    for num, ids in enumerate(zones(graph)):
        index = {v:i for i,v in enumerate(ids)}
        links = [[index[j] for j in sorted(graph[v]) if j in index] for v in ids]
        limit = max(len(domain(ids,links,i)[1]) for i in range(len(ids)))
        yield dict(name=f"{path.stem}#{num}", ship=path.stem, source=method, ids=ids, links=links,
                   rooms=[rooms[i] for i in ids], maxLegal=limit,
                   edges=[dict(a=index[i], b=index[j], length=dist(rooms[i]["center"],rooms[j]["center"]),
                               vertical=up) for (i,j),up in sorted(edges.items()) if i in index and j in index])


def main():
    result = dict(train=[], validation=[], holdout=[])
    for path in sorted((ROOT.parents[1]/"sub").glob("*.sub")):
        if path.stem in EXCLUDED:
            continue
        split = "holdout" if path.stem in HOLDOUT else "validation" if path.stem in VALIDATION else "train"
        maps = list(build(path))
        print(path.stem, split, [(len(m["ids"]),m["maxLegal"]) for m in maps])
        result[split].extend(maps)
    if {m["ship"] for m in result["holdout"]} != HOLDOUT:
        raise ValueError("missing holdout")
    out = ROOT/"data/maps.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":"))+"\n")


if __name__ == "__main__":
    main()
