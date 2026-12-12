"""Compare XML paths with server observations; keep generated hulls visible in the audit."""
from functools import lru_cache
import gzip
from xml.etree import ElementTree

from harness.maps import ROOT, rooms, waypoints


def edges(nodes):
    return {tuple(sorted((room, nodes[other][0])))
            for room, links in nodes.values() if room
            for other in links if other in nodes and nodes[other][0] and nodes[other][0] != room}


@lru_cache(None)
def extracted(name, centered):
    ids, points = waypoints(name, centered=centered)
    nodes = {int(k): (ids[i] if i is not None else 0, tuple(map(int, links)))
             for k, (i, links, x, y) in points.items()}
    locations = {int(k): (x, y) for k, (i, links, x, y) in points.items()}
    graph = rooms(name, centered=centered)
    if edges(nodes) != {tuple(sorted((ids[i], ids[j]))) for i, links in enumerate(graph) for j in links}:
        raise ValueError("Map export differs from node graph")
    return set(ids), nodes, locations


@lru_cache(None)
def hull_geometry(name):
    path = ROOT / (name + ".sub")
    if not path.is_file():
        path = ROOT.parents[2] / "Content/Submarines" / path.name
    with gzip.open(path) as source:
        root = ElementTree.parse(source).getroot()
    return {int(h.get("ID")): tuple(map(int, h.get("rect").split(","))) for h in root.findall("Hull")}


def match_hulls(name, observed):
    # Native loading can renumber IDs. Samples round the centres of odd-width rooms.
    matches = {}
    for source, (x, y, width, height) in hull_geometry(name).items():
        candidates = [k for k, cx, cy, w, h in observed if w == width and h == height
                      and abs(cx-x-w/2) <= .5 and abs(cy-y+h/2) <= .5]
        if len(candidates) != 1 or candidates[0] in matches.values():
            raise ValueError(f"Ambiguous hull geometry in {name} for {source}")
        matches[source] = candidates[0]
    return matches


def compare(name, frame):
    vessel = frame["ship"]
    hulls = {h[0] for h in frame["rooms"]}
    if not vessel or len(hulls) != len(frame["rooms"]) or not hulls:
        raise ValueError("Invalid vessel roster")
    matched = match_hulls(name, frame["rooms"])
    all_nodes, local, positions, outside = {}, {}, {}, []
    for k, room, owner, disabled, x, y, *links in frame["paths"]:
        if k in all_nodes or not k:
            raise ValueError("Duplicate waypoint")
        if disabled:
            continue
        if room and room not in hulls:
            # A path point on this ship can also be assigned to a linked vessel.
            outside.append(k)
            room = 0
        all_nodes[k] = (room, links)
        if owner == vessel:
            local[k] = (room, links)
            if (x, y) in positions:
                raise ValueError(f"Ambiguous waypoint geometry in {name}")
            positions[x, y] = k
    actual = edges(local)
    extra = edges(all_nodes) - actual
    _, _, centers = extracted(name, True)
    if len(centers) != len(positions) or set(centers.values()) != set(positions):
        raise ValueError(f"Cannot pair the path points of {name} by position")
    mapping = {source: positions[xy] for source, xy in centers.items()}
    result = dict(localPoints=len(local), localEdges=len(actual),
                  foreignPoints=len(all_nodes)-len(local), foreignEdges=sorted(extra),
                  outside=sorted(outside), remappedPoints=sum(i != j for i, j in mapping.items()),
                  remappedRooms=sum(i != j for i, j in matched.items()))
    for centered in (False, True):
        _, calculated, _ = extracted(name, centered)
        translated = {mapping[k]: (matched[room] if room else 0,
                                   [mapping[j] for j in links if j in mapping])
                      for k, (room, links) in calculated.items()}
        predicted = edges(translated)
        result["center" if centered else "corner"] = dict(
            roomErrors=sorted(k for k in local if k not in translated or local[k][0] != translated[k][0]),
            missed=sorted(actual-predicted), extra=sorted(predicted-actual))
    result["generatedHulls"] = sorted(hulls-set(matched.values()))
    return result


def audit(rows):
    reports = {}
    for row in rows:
        name = row["name"]
        first, last = (row[key] for key in ("first", "second"))
        a, b = compare(name, first), compare(name, last)
        if (row["seed"] in reports or first["ship"] != last["ship"]
                or any(a[key] != b[key] for key in ("localPoints", "localEdges", "corner", "center"))):
            raise ValueError("Repeated seed or inconsistent native path geometry")
        initial = {k: (room, x, y) for k, room, owner, disabled, x, y, *_ in first["paths"]
                   if not disabled and owner != first["ship"]}
        drift = [k for k, room, owner, disabled, x, y, *_ in last["paths"]
                 if not disabled and k in initial and room == initial[k][0] and room
                 and (initial[k][1]-x)**2 + (initial[k][2]-y)**2 > 100**2]
        reports[row["seed"]] = dict(name=name, first=a, lastForeign=b["foreignEdges"], drift=sorted(drift))
    return reports


def local_graph(name, frame):
    """Use only this ship's links, preserving the file's room order for comparable draws."""
    authored = list(match_hulls(name, frame["rooms"]).values())
    available = {h[0] for h in frame["rooms"]}
    local = {k: (room if room in available else 0, links)
             for k, room, owner, disabled, x, y, *links in frame["paths"]
             if owner == frame["ship"] and not disabled}
    links = edges(local)
    # Extra docked hulls matter only if they are connected by main-vessel path points.
    extra = sorted({i for pair in links for i in pair} - set(authored))
    index = {k: i for i, k in enumerate(authored + extra)}
    graph = [set() for _ in index]
    for a, b in links:
        graph[index[a]].add(index[b])
        graph[index[b]].add(index[a])
    return [sorted(v) for v in graph]


def snapshot_maps(rows):
    """Require identical ship-owned graphs across times and repeated openings."""
    maps = {}
    for row in rows:
        name = row["name"]
        for state in ("first", "second"):
            graph = local_graph(name, row[state])
            if graph != maps.setdefault(name, graph):
                raise ValueError(f"Unstable ship graph for {name}")
    return maps
