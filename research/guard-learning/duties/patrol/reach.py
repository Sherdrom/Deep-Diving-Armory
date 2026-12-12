"""Audit whether a position report still matches by estimated arrival. No server needed."""
from collections import Counter, namedtuple
from hashlib import sha256
from heapq import heappop, heappush
import json
from math import ceil, dist
from statistics import median
from zipfile import ZipFile

from patrol.crossing import ARCHIVE, MAP, ROOT, ROUTES
from patrol.report_window import requests
from patrol.station_draws import mobile
from station.survey import samples

LAYOUTS = ("deep_close_combat_4", MAP)
INPUTS = {
    "network": "3728f86c88a9545044fa553212ddf3e4d5e2847d8b5e682bfae35aad2e432829",
    "validation": "0a73f5df696c97e243677d719d7a93b9207a980857d995c8c4600a12e7029368",
    "long": "2785f12d7736cd50e4d4cd7f37b7a6f1669a94d635763029751a1b466f384687",
    "distance": "cfbb3841ba836d9c74d1d4c93164f083da2ff1c5d675dc33c6f45b5c6123e683",
    "budget": "356cf3fc0b55d0c3c955d522cf77ce807f9125a03ad0662398549b7144ba5bc2",
}
# Sensitivity checks, not claims about the speed of an individual character.
TIMES = {"fast": (300, 0), "travel": (235, 0), "allowance": (235, 1.75)}


def read(archive, name):
    raw = archive.read(name+".jsonl")
    if sha256(raw).hexdigest() != INPUTS[name]:
        raise ValueError("Different input for "+name)
    return map(json.loads, raw.splitlines())


def indoors(frame):
    available = {r[0] for r in frame["rooms"]}
    nodes = {}
    for k, room, owner, disabled, x, y, *links in frame["paths"]:
        if owner != frame["ship"] or disabled or not room or room not in available:
            continue
        if k in nodes:
            raise ValueError("Duplicate waypoint")
        nodes[k] = room, (x, y), links
    graph = {}
    for k, (room, point, links) in nodes.items():
        peers = tuple(sorted(v for v in links if v in nodes))
        if any(k not in nodes[j][2] for j in peers):
            raise ValueError("Unexpected one-way indoor link")
        graph[k] = room, point, peers
    return graph


def networks(rows):
    graphs, checks = {}, Counter()
    for row in rows:
        name = row["name"]
        if name not in LAYOUTS:
            continue
        for which in ("first", "second"):
            g = indoors(row[which])
            if not g or g != graphs.setdefault(name, g):
                raise ValueError("Unstable local waypoint identities or geometry")
            checks[name] += 1
    if checks != Counter({name: 8 for name in LAYOUTS}):
        raise ValueError("Incomplete station map checks")
    return graphs


Route = namedtuple("Route", "length entry travel")


def route(graph, source, position, goal):
    """Return total length and the first waypoint and length outside the origin."""
    if not source or not goal:
        return None
    if source == goal:
        return Route(0., None, 0.)
    initial = min(((dist(position, xy), k) for k, (room, xy, _) in graph.items()
                   if room == source), default=None)
    if initial is None:
        return None
    todo, visited = [(*initial, 0, 0.)], set()
    while todo:
        length, k, entry, travel = heappop(todo)
        if k in visited:
            continue
        visited.add(k)
        room, here, links = graph[k]
        if room != source and not entry:
            entry, travel = k, length
        if room == goal:
            return Route(length, entry, travel)
        for j in links:
            if j not in visited:
                heappush(todo, (length + dist(here, graph[j][1]), j, entry, travel))
    return None


def distance(graph, source, position, goal):
    path = route(graph, source, position, goal)
    return path.length if path else None


def quiet(graph, batch, rows):
    """Compare with actual first entries on the two recorded successful arms."""
    errors = {key: [] for key in ROUTES}
    for row in rows:
        key = row["key"]
        arm = "open" if batch == "long" else "distance"
        frames, = (t["frames"] for t in row["tracks"] if t["arm"] == arm)
        first = frames[0]
        goal = ROUTES[key][2]
        length = distance(graph, first[0], first[1:3], goal)
        actual = next(i for i, f in enumerate(frames, 1) if f[0] == goal)/60
        errors[key].append((length, actual))
    return {k: timing(group) for k, group in errors.items()}


def timing(group):
    if not group:
        return dict(n=0)
    errors = [s-d/235 for d, s in group]
    return dict(n=len(group), seconds=round(median(s for d, s in group), 3),
                predicted=round(median(d/235 for d, s in group), 3),
                bias=round(median(errors), 3), absolute=round(median(map(abs, errors)), 3))


def legs(graph, frames, actors):
    """Check newly issued goals. Keep interruptions and unobserved arrivals separate."""
    current = {}
    for i, (tick, states, nav, before) in enumerate(frames):
        for k in actors:
            a = nav.get(k)
            if (not a or k not in before or a.seeks <= before[k].seeks or a.action != "Patrol"
                    or not a.patrol or a.issued != a.patrol or not mobile(states[k])):
                continue
            room = states[k]["hull"]
            if a.patrol == current.get(k) or room == a.patrol:
                current[k] = a.patrol
                continue
            current[k] = a.patrol
            length = distance(graph, room, (a.x, a.y), a.patrol)
            if length is None:
                yield "unmapped", None
                continue
            for t, state, later, _ in frames[i+1:]:
                if not mobile(state[k]):
                    yield "inactive", None
                    break
                if state[k]["hull"] == a.patrol:
                    yield "entered", (length, (t-tick)/60)
                    break
                b = later.get(k)
                if not b or b.action != "Patrol" or b.patrol != a.patrol:
                    yield "interrupted", None
                    break
            else:
                yield "ended", None


def status(states, visitors, request, delay):
    """Join the referee data only after the receiver's decision and ETA have been fixed."""
    def present(tick):
        return {k for k in visitors if mobile(states[tick][k]) and states[tick][k]["hull"] == request.room}
    first = present(request.tick)
    if not first:
        return "empty"
    if delay is None:
        return "unmapped"
    tick = request.tick + ceil(2*delay)*30
    if tick not in states:
        return "ended"
    if first & present(tick):
        return "present"
    if any(mobile(states[tick][k]) for k in first):
        return "moved"
    return "inactive"


def shared_paths(frames, actors):
    """Referee only. Do not assume that either NPC has received the other NPC's route."""
    counts = Counter()
    for i, (_, state, nav, previous) in enumerate(frames):
        if not all(k in nav and k in previous and mobile(state[k]) and nav[k].action == "Patrol"
                   and nav[k].patrol and nav[k].patrol != state[k]["hull"] and nav[k].issued == nav[k].patrol
                   and nav[k].seeks > previous[k].seeks for k in actors):
            continue
        a, b = actors
        source = state[a]["hull"]
        if state[b]["hull"] != source:
            continue
        counts["together"] += 1
        goal = nav[a].patrol
        if nav[b].patrol != goal:
            continue
        counts["sameGoal"] += 1
        if not all(nav[k].path == "open" and nav[k].end_room == goal for k in actors):
            continue
        counts["pairedPaths"] += 1
        outside = all(nav[k].node_room not in (0, source) for k in actors)
        if outside:
            counts["bothNodesOutside"] += 1

        def observed_exit(k):
            for _, later, readings, _ in frames[i+1:]:
                if not mobile(later[k]):
                    return None
                if later[k]["hull"] != source:
                    return later[k]["hull"]
                if k not in readings or readings[k].action != "Patrol" or readings[k].patrol != goal:
                    return None
            return None

        if all(observed_exit(k) for k in actors):
            counts["bothExited"] += 1
            if outside:
                counts["comparable"] += 1
    return counts


def inspect(graph, row):
    actors = tuple(map(str, row["ids"][:2]))
    frames = list(samples(row))
    chosen = {}
    for r in requests(frames, actors):
        if r.source == r.room:
            chosen.setdefault("here", r)
        elif r.goal == r.room:
            chosen.setdefault("heading", r)
        else:
            chosen.setdefault("other", r)
            if r.span:
                chosen.setdefault("repeat", r)
            if r.span >= 120:
                chosen.setdefault("sustained", r)
    states = {t: s for t, s, _, _ in frames}
    visitors = tuple(map(str, row["entrants"]))
    cases = {}
    for key, r in chosen.items():
        receiver = frames[r.tick//30][2][r.actor]
        length = distance(graph, r.source, (receiver.x, receiver.y), r.room)
        cases[key] = dict(tick=r.tick, actor=r.actor, source=r.source, goal=r.goal, room=r.room,
                          span=r.span, length=None if length is None else round(length, 2),
                          now=status(states, visitors, r, 0))
        for label, (speed, overhead) in TIMES.items():
            delay = None if length is None else (length/speed + overhead if length else 0)
            cases[key][label] = status(states, visitors, r, delay)
    return cases, list(legs(graph, frames, actors)), shared_paths(frames, actors)


def review():
    with ZipFile(ROOT/"archives/station-survey-native.zip") as station, ZipFile(ARCHIVE) as new:
        graphs = networks(read(station, "network"))
        result = {batch: quiet(graphs[MAP], batch, read(new, batch)) for batch in ("long", "distance")}
        reports, movements, pairs = {}, [], {}
        for archive, batch, start in ((station, "validation", 21000), (new, "budget", 21600)):
            rows = [r for r in read(archive, batch) if r["arm"] == "patrol"]
            if sorted(r["seed"] for r in rows) != list(range(start, start+16)):
                raise ValueError("Missing or duplicated baseline")
            for row in rows:
                cases, trials, pairs[row["seed"]] = inspect(graphs[row["fixture"]["layout"]], row)
                reports[row["seed"]] = cases
                movements.extend(trials)
    result["shared"] = {
        k: dict(samples=sum(c[k] for c in pairs.values()), openings=sorted(n for n, c in pairs.items() if c[k]))
        for k in ("together", "sameGoal", "pairedPaths", "bothNodesOutside", "bothExited", "comparable")}
    result["legs"] = dict(counts=dict(Counter(k for k, _ in movements)),
                          timing=timing([v for k, v in movements if k == "entered"]))
    for key in ("here", "heading", "other", "repeat", "sustained"):
        records = {n: item[key] for n, item in reports.items() if key in item}
        lengths = [v["length"] for v in records.values() if v["length"] is not None]
        result[key] = dict(n=len(records), length=median(lengths) if lengths else None,
                           present=sorted(n for n, v in records.items() if v["travel"] == "present"),
                           counts={label: dict(Counter(v[label] for v in records.values()))
                                   for label in ("now", *TIMES)})
    return result, reports


if __name__ == "__main__":
    print(json.dumps(review()[0], sort_keys=True, indent=2))
