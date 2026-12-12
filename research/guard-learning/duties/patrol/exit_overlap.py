"""Judge shared exits at the actual first receipt and at later native choices."""
from __future__ import annotations

from argparse import ArgumentParser
from collections import Counter
from dataclasses import dataclass
import json
from time import monotonic

from patrol import detours, duet, reach, waypoint_clock


@dataclass(frozen=True)
class Report:
    room: int
    goal: int
    at: int


def heads(layout, centres, room, position, goal, message):
    """The sender's last reported room centre is a proxy. No private sender pose or path."""
    graph, targets, _ = layout
    def head(here, xy, dest):
        path = detours.shortest(graph, here, xy, dest, targets.get(dest))[1]
        return path[0] if path else None
    own = head(room, position, goal)
    peer = (head(message.room, centres[message.room], message.goal)
            if message.room in centres else None)
    return own, peer


def first_cross(actor, start, room, goal, end):
    """Count a crossing on a replan frame, but never continue through an earlier interruption."""
    for tick in range(start+1, min(end, len(actor))+1):
        f = actor[tick-1]
        if not f.room:
            return None
        if f.room != room:
            return f.room, tick
        if f.goal != goal or not f.patrol:
            return 0, tick
    return None if end > len(actor) else (0, end)


def example(row, track, index, frames, layout, centres, kind, i, tick, room, goal, message, seconds):
    pose = track["frames"][tick-1 if kind == "release" else tick-2]
    own, peer = heads(layout, centres, room, pose[i*18+1:i*18+3], goal, message)
    estimates = dict(goal=goal == message.goal,
                     route=None if own is None or peer is None else own == peer)
    # The judge starts the sender's trajectory at the accepted report. It may have
    # crossed before the recipient next chose. That is a stale report, not a new exit.
    end = tick+60*seconds
    a = first_cross(frames[i], tick, room, goal, end)
    b = first_cross(frames[1-i], message.at, room, message.goal, end)
    early = bool(b and b[0] and b[1] <= tick)
    if early or (a and not a[0]) or (b and not b[0]):
        outcome = "stale" if early else "stopped"
    elif a is None or b is None:
        outcome = "short"
    else:
        outcome = "shared" if a[0] == b[0] else "split"
    return dict(seed=row["seed"], key=row["key"], mode=row.get("mode", "probe"),
                index=index, actor=i, kind=kind, tick=tick, at=message.at, source=room,
                goal=goal, report=message.goal, own=own, peer=peer,
                estimates=estimates, outcome=outcome, exits=[a, b])


def events(row, layout, centres, seconds=4):
    for index, track in enumerate(row["tracks"]):
        frames = duet.frames_of(track, stride=track["stride"])
        offers = duet.receipts(track, frames)
        graph = {k: set(peers) for k, *peers in track["graph"]}
        # Both initial decisions precede the first acceptance. The other same-frame
        # transmission may have been discarded at the uninitialised receiver.
        first = [entry for entry in offers if entry[1] == 2]
        if len(first) != 1 or any(records[0][6] for records in track["decisions"]):
            raise ValueError("Unexpected receipt order at release")
        sender, tick, source, target, _ = first[0]
        i = 1-sender
        f = frames[i][tick-1]
        if (f.patrol and f.room == source and f.goal in graph[source] and
                target in graph[source] and len(graph[source]) > 1):
            yield example(row, track, index, frames, layout, centres, "release", i,
                          tick, source, f.goal, Report(source, target, tick), seconds)
        for i, records in enumerate(track["decisions"]):
            for r in records[1:]:
                tick, _, here, at, source, target, _, eligible, _, _, goal, _, _ = r
                if eligible and here == source:
                    yield example(row, track, index, frames, layout, centres, "choice", i,
                                  tick, here, goal, Report(source, target, at), seconds)


def summarize(group):
    stats = dict(n=len(group), seeds=len({r["seed"] for r in group}),
                 outcomes=dict(Counter(r["outcome"] for r in group)))
    for method in ("goal", "route"):
        flagged = [r for r in group if r["estimates"][method]]
        stats[method] = dict(warnings=len(flagged), seeds=len({r["seed"] for r in flagged}),
                             missing=sum(r["estimates"][method] is None for r in group),
                             outcomes=dict(Counter(r["outcome"] for r in flagged)))
    return stats


def replay(seconds=4):
    if seconds not in (4, 8):
        raise ValueError("Use the four-second check or the eight-second lookahead")
    layouts = detours.layouts()
    maps = waypoint_clock.graphs()
    centres = {k: maps[name][1] for k, name in zip("AB", reach.LAYOUTS)}
    for name, batches in (("main", ("forecast",)), ("other", ("reuse", "empty")),
                          ("new", ("roster", "reference"))):
        records = []
        for batch in batches:
            for row in detours.load(batch):
                key = row["key"]
                for e in events(row, layouts[key], centres[key], seconds):
                    records.append(dict(e, batch=batch))
        yield name, records


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--seconds", type=int, choices=(4, 8), default=4)
    args = parser.parse_args()
    start = monotonic()
    found = False
    for name, records in replay(args.seconds):
        if args.seed is not None:
            for r in records:
                if r["seed"] == args.seed:
                    print(json.dumps(r))
                    found = True
        else:
            for kind in ("release", "choice"):
                for key in "AB":
                    group = [r for r in records if r["kind"] == kind and r["key"] == key]
                    print(name, kind, key, json.dumps(summarize(group)))
    if args.seed is not None and not found:
        parser.error("No eligible same-room observations for this seed")
    print("seconds", round(monotonic()-start, 3))
