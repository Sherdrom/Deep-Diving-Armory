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


MAX_ROOM_POINTS = 12


def _select_real_points(cands, default_wp):
    """Pick up to MAX_ROOM_POINTS authentic .sub waypoints via deterministic farthest-point coverage."""
    if len(cands) <= MAX_ROOM_POINTS:
        return cands
    # Always keep the room's default waypoint first, then greedily maximize Euclidean pixel spread
    chosen = []
    used = set()
    for idx, c in enumerate(cands):
        if c[0] == default_wp:
            chosen.append(c)
            used.add(idx)
            break
    if not chosen:
        chosen.append(cands[0])
        used.add(0)
    while len(chosen) < MAX_ROOM_POINTS:
        best_i, best_d = -1, -1.0
        for idx, c in enumerate(cands):
            if idx in used:
                continue
            d_min = min((c[1] - p[1]) ** 2 + (c[2] - p[2]) ** 2 for p in chosen)
            if d_min > best_d:
                best_d, best_i = d_min, idx
        if best_i < 0:
            break
        chosen.append(cands[best_i])
        used.add(best_i)
    chosen.sort(key=lambda c: (c[1], c[2], c[0]))
    return chosen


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
    room_doors = {i: [] for i in rooms}
    for w in root.findall("WayPoint"):
        if w.get("spawn") != "Path" or not active(w):
            continue
        # WayPoint.Load stores a 16x16 rect. Hull.FindHull uses its center (inclusive).
        x,y = int(w.get("x"))+8, int(w.get("y"))-8
        for i,(l,b,r,t) in boxes.items():
            if l <= x <= r and b <= y <= t:
                waypoint = int(w.get("ID"))
                is_portal = ("ladders" in w.attrib or "gap" in w.attrib)
                points[waypoint] = (i, w, x, y, is_portal)
                if is_portal:
                    room_doors[i].append((x, y))
                key = (is_portal, dist((x,y),rooms[i]["center"]))
                if i not in defaults or key < defaults[i]:
                    defaults[i] = key
                    rooms[i].update(waypoint=waypoint, target=[x,y])
                break
    # Build undirected Path waypoint graph matching GuardNeuralBrain.PointMap
    wp_adj = {wid: set() for wid in points}
    for wid, (i,w,x,y,_) in points.items():
        for key, value in w.attrib.items():
            if not key.startswith("linkedto"):
                continue
            other_id = int(value)
            if other_id not in points or other_id == wid:
                continue
            wp_adj[wid].add(other_id)
            wp_adj[other_id].add(wid)
            j,other,u,v,_ = points[other_id]
            if i != j:
                room_doors[i].append((x, y))
                room_doors[j].append((u, v))
                pair = tuple(sorted((i,j)))
                vertical = "ladders" in w.attrib or "ladders" in other.attrib or abs(y-v) > abs(x-u)
                edges[pair] = edges.get(pair, False) or vertical
    # Also collect Gap centers as doorway pixel anchors
    for gap in root.findall("Gap"):
        if not active(gap):
            continue
        a,b,c,d = rect(gap)
        gx, gy = (a + c) / 2.0, (b + d) / 2.0
        overlap = sorted(i for i,(l,m,r,t) in boxes.items()
                         if max(a,l) < min(c,r) and max(b,m) < min(d,t))
        for hi in overlap:
            room_doors[hi].append((gx, gy))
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

    # Extract authentic interior waypoints per room matching GuardNeuralBrain.ChoosePoint
    room_cands = {i: [] for i in rooms}
    for wid, (i, w, x, y, is_portal) in sorted(points.items(), key=lambda kv: (kv[1][2], kv[1][3], kv[0])):
        deg = len(wp_adj[wid])
        if is_portal or deg == 0:
            continue
        cx, cy = rooms[i]["center"]
        rw, rh = rooms[i]["width"], rooms[i]["height"]
        if abs(x - cx) * 2 > rw or abs(y - cy) * 2 > rh:
            continue
        if room_cands[i] and room_cands[i][-1][1] == x and room_cands[i][-1][2] == y:
            continue
        room_cands[i].append((wid, x, y, deg))

    # Precompute BFS waypoint hops from each room's representative waypoint
    rep_bfs = {}
    for i, rm in rooms.items():
        rep = rm.get("waypoint")
        if rep is not None and rep in wp_adj:
            rep_bfs[i] = bfs(wp_adj, rep)
        else:
            rep_bfs[i] = {}
        cands = _select_real_points(room_cands[i], rep)
        doors = room_doors[i]
        out_pts = []
        for wid, x, y, deg in cands:
            ih = int(rep_bfs[i].get(wid, 0))
            dd = round(min((dist((x, y), dp) for dp in doors), default=0.0), 1)
            out_pts.append([x, y, deg, ih, dd])
        if not out_pts:
            tx, ty = rm.get("target", rm["center"])
            deg = len(wp_adj.get(rep, ())) if rep is not None else 1
            dd = round(min((dist((tx, ty), dp) for dp in doors), default=0.0), 1)
            out_pts.append([round(tx, 1), round(ty, 1), max(1, deg), 0, dd])
        rm["points"] = out_pts

    graph = {i:set() for i in rooms}
    for i,j in edges:
        graph[i].add(j)
        graph[j].add(i)
    return rooms, graph, edges, source, rep_bfs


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
    rooms, graph, edges, method, rep_bfs = extract(path)
    for num, ids in enumerate(zones(graph)):
        index = {v:i for i,v in enumerate(ids)}
        links = [[index[j] for j in sorted(graph[v]) if j in index] for v in ids]
        limit = max(len(domain(ids,links,i)[1]) for i in range(len(ids)))
        # Exact room-to-room waypoint BFS hop matrix (fallback 3*room_hops if disconnected)
        wp_hops = []
        for src_id in ids:
            bmap = rep_bfs.get(src_id, {})
            rm_d = bfs(graph, src_id)
            row_h = []
            for dst_id in ids:
                dst_wp = rooms[dst_id].get("waypoint")
                if dst_wp is not None and dst_wp in bmap:
                    row_h.append(int(bmap[dst_wp]))
                else:
                    row_h.append(int(rm_d.get(dst_id, 8)) * 3)
            wp_hops.append(row_h)
        yield dict(name=f"{path.stem}#{num}", ship=path.stem, source=method, ids=ids, links=links,
                   rooms=[rooms[i] for i in ids], maxLegal=limit, wpHops=wp_hops,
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
