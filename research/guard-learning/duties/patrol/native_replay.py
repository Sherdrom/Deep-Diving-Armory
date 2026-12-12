"""Replay real patrol decisions from personal room observations and accepted receipts."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from patrol import continuation, detours, duet, exit_overlap, first_fork, native_signal, readiness, schedule
from patrol import reach, waypoint_clock

FILE = schedule.FILE.with_name("native-replay.jsonl.gz")
DIGEST = "16e192134a0d90afc65c9013379e96a942bad263e0f8fa47d41e341bde530e4d"


def movements(frames, choices):
    """Judge observed travel only. Entry on the next decision frame counts."""
    result = {}
    for j, choice in enumerate(choices):
        start, here, goal = choice[0], choice[2], choice[10]
        next_tick = choices[j+1][0] if j+1 < len(choices) else None
        first = arrival = dwell = None
        status = "censored"
        for tick in range(start+1, len(frames)+1):
            f = frames[tick-1]
            if f.room != here and first is None:
                first = f.room
                # Judge the uninterrupted physical stay, including frames
                # after a new choice, separately from the original action.
                dwell = next((i-tick for i in range(tick+1, len(frames)+1)
                              if frames[i-1].room != first), len(frames)+1-tick)
            if f.room == goal:
                arrival = tick
                status = "direct" if next_tick is None or tick <= next_tick else "renewed"
                break
            if not f.patrol or f.goal != goal:
                status = "changed" if tick == next_tick else "interrupted"
                break
        # A later visit after a change of objective is only a sensitivity
        # check and must not count as successful execution of this decision.
        later = arrival or next((t for t in range(start+1, len(frames)+1)
                                 if frames[t-1].room == goal), None)
        result[start] = dict(status=status, first=first, dwell=dwell, arrival=arrival, next=next_tick, anyEntry=later)
    return result


def events(frames, inbox, choices):
    """One visit per clock interval or move. Interleave receipts at the actual decision counter."""
    decisions = {r[0]: r[6] for r in choices}
    if len(decisions) != len(choices):
        raise ValueError("Duplicate native choice")
    n = 0
    last = None
    for tick, frame in enumerate(frames, 1):
        sample = tick//120, frame.room
        if sample != last:
            yield [tick, frame.room]
            last = sample
        if tick in decisions:
            count = decisions[tick]
            if not n <= count <= len(inbox):
                raise ValueError("Bad receipt index")
            while n < count:
                if inbox[n][1] != tick:
                    raise ValueError("Future receipt")
                yield list(inbox[n][1:4])
                n += 1
            yield [tick]
        while n < len(inbox) and inbox[n][1] == tick:
            yield list(inbox[n][1:4])
            n += 1
    if n != len(inbox) or len(frames) < max(decisions):
        raise ValueError("Unconsumed native input")


def inputs():
    groups = {}
    trace = 0
    for batch in native_signal.BATCHES:
        for row in detours.load(batch):
            for track in row["tracks"]:
                trace += 1
                frames = duet.frames_of(track, stride=track["stride"])
                offers = duet.receipts(track, frames)
                motion = [movements(f, g) for f, g in zip(frames, track["decisions"])]
                graph = track["graph"]
                panel, refs = groups.setdefault(tuple(map(tuple, graph)), (dict(Graph=graph, Actors=[]), []))
                for i, choices in enumerate(track["decisions"]):
                    sender = 1-i
                    inbox = [r for r in offers if r[0] == sender]
                    windows = [w for w in native_signal.legs(track["decisions"][sender], choices,
                               frames[sender], inbox) if w["available"]]
                    panel["Actors"].append(dict(Id=track["ids"][i], Project=track["arm"] == "project",
                        Events=list(events(frames[i], inbox, choices)),
                        Windows=[[w["start"], w["ticks"][-1]] for w in windows]))
                    refs.append(dict(key=row["key"], batch=batch, mode=row.get("mode"), seed=row["seed"], trace=trace,
                                     actor=i, arm=track["arm"], choices=choices, windows=windows,
                                     positions={r[0]: track["frames"][r[0]-2][18*i+1:18*i+3] for r in choices},
                                     sent=motion[sender], received=motion[i]))
    return [p for p, _ in groups.values()], [r for _, refs in groups.values() for r in refs]


def run(work, panels, graph=None):
    if graph is None:
        graph = first_fork.build_maps(work)
    params = continuation.settings(readiness.verified()[0])
    return schedule.run(work, graph, dict(params, Choice="native-replay", Native=panels))


def branch(choices, window, rows, graph):
    start, ticks = window["start"], window["ticks"]
    expected = [r for r in choices if start <= r[0] <= ticks[-1]]
    if tuple(r[0] for r in expected if r[3] >= start and r[7]) != ticks:
        raise ValueError("Mismatched eligible decisions")
    if not rows or len(rows) > len(expected):
        raise ValueError("Missing or extra masked decisions")
    checked = 0
    for j, row in enumerate(rows):
        actual = expected[j]
        if actual[3] < start:
            if row != actual:
                raise ValueError("Changed before delivery")
            continue
        # A cut must preserve position, clock, acceptance count and history.
        # Only the destination is removed. Both planners must then agree.
        if (len(row) != 13 or row[:5] != actual[:5] or row[5:8] != [0, actual[6], 0]
                or row[11:] != actual[11:] or row[8:11] != [row[10]]*3
                or row[10] not in graph[actual[2]]):
            raise ValueError("Changed a field other than the destination or used a hidden plan")
        checked += actual[7]
        if row[10] != actual[10]:
            if not actual[7] or j+1 != len(rows):
                raise ValueError("Reused a path after its first changed exit")
            return checked, (actual, row[10])
    if len(rows) != len(expected):
        raise ValueError("Stopped without a change")
    return checked, None


def candidate(ref, rows, graph):
    choices = ref["choices"]
    if not rows or len(rows) > len(choices):
        raise ValueError("Missing or extra candidate decisions")
    for j, row in enumerate(rows):
        actual = choices[j]
        if (len(row) != 13 or row[:8] != actual[:8] or row[11:] != actual[11:]
                or row[10] != row[9 if ref["arm"] == "project" else 8]
                or any(r not in graph[row[2]] for r in row[8:11])
                or not row[7] and row[8] != row[9]):
            raise ValueError("Different native input or invalid candidate exit")
        if row[10] == actual[10]:
            continue
        if j+1 != len(rows):
            raise ValueError("Continued after the first candidate change")
        # The first different commitment requires a previous arrival and a
        # fresh position-only report. No new plan may be inferred from it.
        if not (j and choices[j-1][10] == row[2] and row[4] and not row[5]
                and 0 <= row[1]-row[3]//120 <= 2 and row[12] > 1):
            raise ValueError("Ineligible first position-only change")
        return dict(tick=row[0], actor=ref["actor"], room=row[2], selected=actual[10], candidate=row[10])
    if len(rows) != len(choices):
        raise ValueError("Truncated native candidate replay")
    return None


def review(panels, refs, results):
    graphs = [{r[0]: set(r[1:]) for r in p["Graph"]} for p in panels]
    actors = [(g, a) for g, p in zip(graphs, panels) for a in p["Actors"]]
    if len(results) != len(refs) or len(actors) != len(refs):
        raise ValueError("Missing actor")
    for ref, output in zip(refs, results):
        if output["original"] != ref["choices"]:
            raise ValueError(f"Did not reproduce native decisions in trace {ref['trace']} actor {ref['actor']}")
    records = []
    paired = {}
    for (graph, actor), ref, output in zip(actors, refs, results):
        trial = paired.setdefault(ref["trace"], dict(trace=ref["trace"], seed=ref["seed"],
            key=ref["key"], batch=ref["batch"], mode=ref["mode"], first=[]))
        change = candidate(ref, output["candidate"], graph)
        if change:
            # Compare at the first different frame in the pair. Later decisions
            # by the second actor are only valid under the recorded history.
            if trial["first"] and trial["first"][0]["tick"] > change["tick"]:
                trial["first"].clear()
            if not trial["first"] or trial["first"][0]["tick"] == change["tick"]:
                trial["first"].append(change)
        windows = ref["windows"]
        if not len(windows) == len(output["branches"]) == len(output["keep"]) == len(actor["Windows"]):
            raise ValueError("Missing matched branch")
        for i, w in enumerate(windows):
            record = dict(key=ref["key"], seed=ref["seed"], trace=ref["trace"], batch=ref["batch"],
                          actor=ref["actor"], arm=ref["arm"], revised=w["revised"],
                          start=w["start"], eligible=len(w["ticks"]))
            for name in ("branches", "keep"):
                checked, difference = branch(ref["choices"], w, output[name][i], graph)
                record[name+"Checked"] = checked
                record[name] = None
                if difference:
                    actual, masked = difference
                    tick = actual[0]
                    record[name] = dict(tick=tick, here=actual[2], source=actual[4], head=actual[5], at=actual[3],
                                        position=ref["positions"][tick], neighbors=sorted(graph[actual[2]]),
                                        selected=actual[10], masked=masked, sender=ref["sent"][w["start"]],
                                        recipient=ref["received"][tick])
            records.append(record)
    return records, list(paired.values())


def summary(records, name="branches"):
    forks = [r for r in records if r[name]]
    changes = [r[name] for r in forks]
    crossed = [d for d in changes if d["here"] == d["source"]
               and d["sender"]["first"] and d["recipient"]["first"]]
    def reached(pair, states):
        return all(pair[k]["status"] in states for k in ("sender", "recipient"))
    return dict(windows=len(records), eligible=sum(r["eligible"] for r in records),
                checked=sum(r[name+"Checked"] for r in records), changed=len(changes),
                seeds=len({r["seed"] for r in forks}), traces=len({r["trace"] for r in forks}),
                arms=dict(Counter(r["arm"] for r in forks)), maps=dict(Counter(r["key"] for r in forks)),
                sharedSource=sum(d["source"] == d["here"] for d in changes),
                bothCrossed=len(crossed),
                split=sum(d["sender"]["first"] != d["recipient"]["first"] for d in crossed),
                originalOverlap=sum(d["head"] == d["selected"] for d in changes),
                maskedOverlap=sum(d["head"] == d["masked"] for d in changes),
                sender=dict(Counter(d["sender"]["status"] for d in changes)),
                recipient=dict(Counter(d["recipient"]["status"] for d in changes)),
                both=sum(reached(d, ("direct",)) for d in changes),
                bothWithRenewals=sum(reached(d, ("direct", "renewed")) for d in changes),
                bothAnyTime=sum(all(d[k]["anyEntry"] for k in ("sender", "recipient")) for d in changes))


def screen(paired):
    affected = [r for r in paired if r["first"]]
    primary = [r for r in paired if r["batch"] == "forecast"]
    modes = {}
    for mode in ("base", "repeat", "fast", "project"):
        group = [r for r in primary if r["mode"] == mode]
        if sorted(r["seed"] for r in group) != list(range(23700, 23716)):
            raise ValueError("Missing matched native screen")
        modes[mode] = sorted(r["seed"] for r in group if r["first"])
    return dict(traces=len(paired), changed=len(affected), seeds=len({r["seed"] for r in affected}),
                maps=dict(Counter(r["key"] for r in affected)), forecast=modes,
                enoughChanges=all(len(modes[k]) >= 4 for k in ("base", "repeat")))


def alternatives(layout, centres, room, position, selected, neighbors, message):
    """Predict only from the previous personal pose, the layout and the actual receipt."""
    if room != message.room or selected not in neighbors:
        raise ValueError("Expected same-room choice")
    own, peer = exit_overlap.heads(layout, centres, room, position, selected, message)
    if own is None or peer is None:
        return dict(own=own, peer=peer, shared=None, options=[])
    options = []
    if own == peer:
        for dest in neighbors:
            if dest in (selected, message.goal):
                continue
            first, _ = exit_overlap.heads(layout, centres, room, position, dest, message)
            if first is not None and first != peer:
                options.append([dest, first])
    return dict(own=own, peer=peer, shared=own == peer, options=options)


def exits(records):
    layouts = detours.layouts()
    maps = waypoint_clock.graphs()
    centres = {key: maps[name][1] for key, name in zip("AB", reach.LAYOUTS)}
    for row in records:
        d = row["branches"]
        if not d or d["here"] != d["source"]:
            continue
        key = row["key"]
        estimate = alternatives(layouts[key], centres[key], d["here"], d["position"],
                                d["selected"], d["neighbors"], exit_overlap.Report(d["source"], d["head"], d["at"]))
        a, b = d["recipient"]["first"], d["sender"]["first"]
        observed = ("shared" if a == b else "split") if a and b else "unresolved"
        yield dict(key=key, seed=row["seed"], trace=row["trace"], tick=d["tick"], actor=row["actor"],
                   room=d["here"], selected=d["selected"], head=d["head"], estimate=estimate,
                   entered=[a, b], dwell=[d["recipient"]["dwell"], d["sender"]["dwell"]], outcome=observed)


def exit_summary(rows):
    totals = {}
    for kind in ("shared", "split", "unresolved"):
        group = [r for r in rows if r["outcome"] == kind]
        warned = [r for r in group if r["estimate"]["shared"]]
        totals[kind] = dict(n=len(group), seeds=len({r["seed"] for r in group}),
                            bothStayed=sum(all(n is not None and n >= 15 for n in r["dwell"]) for r in group),
                            sameGoal=sum(r["selected"] == r["head"] for r in group),
                            unknown=sum(r["estimate"]["shared"] is None for r in group),
                            warned=len(warned), warnedSeeds=len({r["seed"] for r in warned}),
                            alternatives=sum(bool(r["estimate"]["options"]) for r in warned))
    return totals


def digest(panels, raw):
    return sha256(json.dumps(panels, separators=(",", ":")).encode()+raw).hexdigest()


def verified(rebuild=False):
    panels, refs = inputs()
    raw = gzip.decompress(FILE.read_bytes())
    if digest(panels, raw) != DIGEST:
        raise ValueError("Changed personal input or frozen decision")
    if rebuild:
        with TemporaryDirectory(prefix="dda-replay-") as tmp:
            if run(Path(tmp), panels) != raw:
                raise ValueError("Different native replay or branch")
    records, paired = review(panels, refs, list(map(json.loads, raw.splitlines())))
    return sum(len(r["choices"]) for r in refs), records, paired


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", action="store_true")
    parser.add_argument("--details", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--all", action="store_true", help="Include non-revised legs")
    mode.add_argument("--screen", action="store_true", help="Keep personal plans on actual position reports")
    mode.add_argument("--exits", action="store_true", help="Check first room predictions at same-room forks")
    args = parser.parse_args()
    start = monotonic()
    count, records, paired = verified(args.rebuild)
    print("original decisions", count)
    selected = [r for r in records if r["revised"] or args.all]
    if args.exits:
        details = list(exits(records))
        print("exits", json.dumps(exit_summary(details)))
    elif args.screen:
        print("candidate", json.dumps(screen(paired)))
        details = [r for r in paired if r["first"]]
    else:
        for name in ("branches", "keep"):
            print(name, json.dumps(summary(selected, name)))
        details = [r for r in selected if r["branches"] or r["keep"]]
    if args.details:
        for r in details:
            print(json.dumps(r))
    print("seconds", round(monotonic()-start, 3))
