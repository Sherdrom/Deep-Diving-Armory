"""Predict a multi-room detour from a previous pose and a fixed indoor waypoint graph."""
from __future__ import annotations

from argparse import ArgumentParser
from dataclasses import dataclass
import gzip
from heapq import heappop, heappush
import json
from math import dist
from time import monotonic
from xml.etree import ElementTree
from zipfile import ZipFile

from harness.maps import ROOT
from patrol import duet, native_projection, paired_reset, reach, scene_roster, waypoint_clock


def landing_points(name, graph, centres):
    """Approximate the game's goal selection using only the ship's own path points."""
    with gzip.open(ROOT/(name+".sub")) as source:
        points = ElementTree.parse(source).getroot().findall("WayPoint")
    choices = {}
    seen = set()
    for w in points:
        k = int(w.get("ID"))
        if k not in graph:
            continue
        room, xy, _ = graph[k]
        if k in seen or xy != (float(w.get("x"))+8, float(w.get("y"))-8):
            raise ValueError("Survey and ship waypoint coordinates disagree")
        seen.add(k)
        special = any(int(w.get(key, "0")) != 0 for key in ("ladders", "gap"))
        choices.setdefault(room, []).append((special, dist(centres[room], xy), k))
    if seen != graph.keys():
        raise ValueError("Missing ship waypoint")
    return {room: min(options)[2] for room, options in choices.items()}


def layouts():
    networks = waypoint_clock.graphs()
    result = {}
    for key, name in zip("AB", reach.LAYOUTS):
        graph, centres = networks[name]
        edges = {(room, graph[j][0]) for room, _, links in graph.values() for j in links}
        result[key] = graph, landing_points(name, graph, centres), edges
    return result


def shortest(graph, source, position, goal, target):
    """Return room changes to first entry and to the designated landing respectively."""
    origin = min(((dist(xy, position), k) for k, (room, xy, _) in graph.items()
                  if room == source), default=None)
    if origin is None or target is None:
        return None, None
    queue = [(*origin, ())]
    visited = set()
    first = None
    while queue:
        length, k, changes = heappop(queue)
        if k in visited:
            continue
        visited.add(k)
        here, xy, links = graph[k]
        if here == goal and first is None:
            first = changes
        if k == target:
            return first, changes
        for j in links:
            if j not in visited:
                room, other, _ = graph[j]
                path = changes if room == here else changes + (room,)
                heappush(queue, (length+dist(xy, other), j, path))
    return first, None


def forecast(layout, source, position, goal, previous):
    graph, targets, edges = layout
    first, landing = shortest(graph, source, position, goal, targets.get(goal))
    border = landing
    if previous != source:
        # At a boundary the closest point may still belong to the previous room.
        nearest = min(((dist(xy, position), k, room) for k, (room, xy, _) in graph.items()
                       if room in (previous, source)), default=None)
        if nearest and nearest[2] == previous:
            continuation = shortest(graph, previous, position, goal, targets.get(goal))[1]
            border = None if continuation is None else (previous,) + continuation
    return (source, goal) not in edges, first, landing, border


@dataclass(frozen=True)
class Observation:
    key: str
    seed: int
    mode: str
    track: int
    actor: int
    tick: int
    previous: int
    source: int
    position: tuple
    goal: int
    switch: bool
    missing_edge: bool
    entry: tuple | None
    landing: tuple | None
    border: tuple | None
    path: tuple | None
    crossed: tuple
    arrival_frames: int | None
    new_transit: tuple

    @property
    def arrived(self):
        return self.arrival_frames is not None


def first_coverage(frames, home):
    """First 15-frame stay by either actor. Resolve same-frame ties by actor order."""
    result = {}
    for i, actor in enumerate(frames):
        for room, start, end in duet.visits(actor, home):
            if end-start >= 15:
                stamp = start+15, i
                result[room] = min(stamp, result.get(room, stamp))
    return result


def observe(row, layout):
    for index, track in enumerate(row["tracks"]):
        frames = duet.frames_of(track, stride=track["stride"])
        first = first_coverage(frames, track["rooms"][0])
        for i, choices in enumerate(track["decisions"]):
            for k, decision in enumerate(choices):
                tick, source, goal = decision[0], decision[2], decision[10]
                if tick < 2:
                    raise ValueError("No previous frame")
                previous, x, y = track["frames"][tick-2][18*i:18*i+3]
                prediction = forecast(layout, source, (x, y), goal, previous)
                # Only the judge can see this frame or any subsequent steering.
                until = choices[k+1][0] if k+1 < len(choices) else len(frames[i])
                path = None
                for f in frames[i][tick-1:until]:
                    if not f.patrol or f.goal != goal or f.room != source:
                        break
                    via = f.path.changes(source, goal)
                    if via:
                        if via[-1] == goal and all(room for _, room in f.path.nodes):
                            path = via
                        break
                arrival = None
                crossed = []
                last = source
                for step, f in enumerate(frames[i][tick:until], 1):
                    if f.room != last:
                        crossed.append(f.room)
                        last = f.room
                    if f.room == goal:
                        arrival = step
                        break
                mode = row.get("mode", "roster" if "observations" in row else "empty")
                stop = tick+arrival if arrival is not None else until
                new = tuple(sorted(room for room, (at, actor) in first.items()
                                   if i == actor and tick < at <= stop and room not in (source, goal)))
                yield Observation(row["key"], row["seed"], mode, index,
                                  i, tick, previous, source, (x, y), goal, goal != decision[8],
                                  *prediction, path, tuple(crossed), arrival, new)


def load(batch):
    if batch in scene_roster.BUILDS:
        return scene_roster.load(batch)[0]
    jobs = {"forecast": (native_projection.analyze, "forecast-report.json"),
            "reuse": (paired_reset.analyze, "reuse-report.json"),
            "empty": (paired_reset.empty_scenes, "empty-report.json")}
    validate, report = jobs[batch]
    with ZipFile(native_projection.ARCHIVE) as z:
        duet.verify_archive(z, {"forecast": native_projection.BUILD, "reuse": paired_reset.BUILD})
        rows = list(map(json.loads, z.open(batch+".jsonl")))
        summary = validate(rows)
        if (summary if batch == "empty" else summary[0]) != json.loads(z.read(report)):
            raise ValueError("Different original report")
    return rows


def missing_edges(observations):
    group = [o for o in observations if o.missing_edge]
    exits = [o for o in group if o.crossed and o.crossed[0]]
    return dict(decisions=len(group), seeds=len({o.seed for o in group}),
                reached=sum(o.arrived for o in group), moved=len(exits),
                entryCorrect=sum(bool(o.entry and o.entry[0] == o.crossed[0]) for o in exits),
                landingCorrect=sum(bool(o.landing and o.landing[0] == o.crossed[0]) for o in exits),
                previousCorrect=sum(bool(o.border and o.border[0] == o.crossed[0]) for o in exits),
                followed=sum(o.arrived and o.path == o.crossed for o in group),
                transit=sum(len(o.new_transit) for o in group),
                transitWithoutArrival=sum(bool(o.new_transit) and not o.arrived for o in group))


def summarize(observations):
    labeled = [o for o in observations if o.path]
    direct = [o for o in labeled if len(o.path) == 1]
    indirect = [o for o in labeled if len(o.path) > 1]
    flagged = {}
    for name in ("missing_edge", "entry", "landing", "border"):
        def warn(o):
            return o.missing_edge if name == "missing_edge" else len(getattr(o, name) or ()) > 1
        flagged[name] = dict(
            detected=sum(warn(o) for o in indirect), false=sum(warn(o) for o in direct),
            unscored=sum(warn(o) for o in observations if not o.path),
            arrived=sum(o.arrived and warn(o) for o in labeled),
            unavailable=sum(getattr(o, name) is None for o in observations))
    return dict(seeds=len({o.seed for o in observations}), decisions=len(observations),
                boundary=sum(o.previous != o.source for o in observations),
                direct=len(direct), directArrived=sum(o.arrived for o in direct),
                indirect=len(indirect), indirectArrived=sum(o.arrived for o in indirect),
                unscored=len(observations)-len(labeled),
                unscoredArrived=sum(o.arrived for o in observations if not o.path),
                flagged=flagged, missing=missing_edges(observations))


def replay():
    maps = layouts()
    batches = {}
    for name in ("forecast", "reuse", "empty", "roster", "reference"):
        batches[name] = [o for row in load(name) for o in observe(row, maps[row["key"]])]
    return batches


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--switches", action="store_true", help="Only actual changes from the old suggestion")
    parser.add_argument("--missing", action="store_true", help="Check actual exits on missing ship edges")
    parser.add_argument("--seed", type=int, help="Show each individual decision")
    args = parser.parse_args()
    start = monotonic()
    batches = replay()
    if args.seed is not None and not any(o.seed == args.seed for b in batches.values() for o in b):
        parser.error("Seed absent from accepted recordings")
    for name, obs in (("forecast", batches["forecast"]), ("prior", batches["reuse"]+batches["empty"]),
                      ("new", batches["roster"]+batches["reference"])):
        for key in "AB":
            group = [o for o in obs if o.key == key and (not args.switches or o.switch)
                     and (not args.missing or o.missing_edge)]
            if args.seed is not None:
                for o in group:
                    if o.seed == args.seed:
                        print(json.dumps(vars(o)))
            elif group:
                print(name, key, json.dumps(missing_edges(group) if args.missing else summarize(group)))
    print("seconds", round(monotonic()-start, 3))
