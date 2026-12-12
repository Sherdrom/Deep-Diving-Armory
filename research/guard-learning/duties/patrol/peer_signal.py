"""Isolate the effect of delivering a destination during the first divergent leg."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
from math import fsum
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import gzip
import json

from harness.maps import SPLITS
from patrol import continuation, first_fork, opening_reply, peer_deadline as deadline, readiness, renewal, schedule
from station.centered import native_layouts

NAMES = SPLITS["train"] + SPLITS["validation"]
ARCHIVE = schedule.FILE.with_name("peer-signal.jsonl.gz")
DIGEST = "ec601b7fdb27778670ecd81b56ebed7f41a12aca2c3a9f742b1c4d2c84e9f64c"
RESPONSE = schedule.FILE.with_name("peer-response-train.jsonl")
RESPONSE_DIGEST = "1b9c5096e64c3fbebaba52f6283e7be288fd0b48392674ea3abed068b97e346d"
# Cells are old/turn with normal delivery, then old/turn with position only.
CONTRASTS = dict(normal=(0, 1), quiet=(2, 3), maskOld=(0, 2), maskTurn=(1, 3))


def originals():
    raw = gzip.decompress(deadline.ARCHIVE.read_bytes())
    if sha256(raw).hexdigest() != deadline.DIGEST:
        raise ValueError("Changed original forks")
    for line in raw.splitlines():
        r = json.loads(line)
        for k, arm in enumerate(deadline.ARMS):
            probe = r[arm]
            if probe is None:
                continue
            at = probe["at"]
            tick, actor = probe["initial"][at][:2]
            yield [NAMES.index(r["name"]), r["index"], schedule.PROFILES.index(r["profile"]),
                   int(r["swapped"]), k, at, tick, actor], r, probe


def generate(work):
    params = continuation.settings(readiness.verified()[0])
    params.update(Choice="peer-signal", SignalCases=[k for k, _, _ in originals()])
    return schedule.run(work, first_fork.build_maps(work), params)


def responses(execute=None):
    raw = RESPONSE.read_bytes()
    if sha256(raw).hexdigest() != RESPONSE_DIGEST:
        raise ValueError("Changed response training table")
    if execute is not None and execute("peer-response-train", None) != raw:
        raise ValueError("Rebuilt response table differs")
    return deadline.screen(list(map(json.loads, raw.splitlines())), feedback=True)


def finish(log, at):
    return next((r[0] for r in log[at+1:] if r[1] == log[at][1] and r[3]), 1081)


def travel(trace, t):
    """Count entries, not dwell samples. Both simultaneous arrivals use the same past."""
    cut = 2*(t//120 + 1)
    seen = [set(trace[i:cut:2]) for i in (0, 1)]
    new, repeats, same, first = 0, 0, 0, 10
    for j in range(cut, 20, 2):
        rooms = trace[j:j+2]
        for i, room in enumerate(rooms):
            if room != trace[j-2+i] and room in seen[1-i]:
                repeats += 1
        if rooms[0] == rooms[1] and all(rooms[i] != trace[j-2+i] for i in (0, 1)):
            same += 1
        for room in set(rooms):
            if room not in seen[0] and room not in seen[1]:
                first = min(first, j//2)
                new += 1
        for i, room in enumerate(rooms):
            seen[i].add(room)
    return dict(new=new, repeats=repeats, same=same, first=first)


def peer_turn(a, b, at, stop):
    """First change by the peer strictly before the common leg ends."""
    who = a[at][1]
    for x, y in zip(a[at+1:], b[at+1:]):
        if x[0] >= stop:
            break
        if x[:5] != y[:5]:
            raise ValueError("Earlier physical change than the first response")
        if x[1] != who and x[5] != y[5]:
            if not x[3]:
                raise ValueError("Exit changed mid-leg")
            return x[0]
    return None


def check(key, r, probe, row, graph, pairs):
    if (row["key"] != key or row["name"] != r["name"] or row["slot"] != r["pair"]
            or row["token"] != r["token"]):
        raise ValueError("Different case, clock or marker")
    at, tick, who = key[5:]
    starts = pairs[r["pair"]][::-1 if r["swapped"] else 1]
    logs = [probe["initial"], probe["changed"], row["stay"]["log"], row["turn"]["log"]]
    walks = [probe["before"], probe["once"], row["stay"]["walk"], row["turn"]["walk"]]
    stop = finish(logs[0], at)
    prefix = 2*(tick//120 + 1)
    origin = walks[0]["trace"][:2]
    if (logs[0][at][5] == logs[1][at][5] or logs[0][:at] != logs[1][:at]
            or logs[0][at][:5] != logs[1][at][:5]):
        raise ValueError("Different histories before the fork")
    for k, (log, walk) in enumerate(zip(logs, walks)):
        deadline.check_walk(walk, origin, r["token"], graph)
        deadline.check_log(log, walk["trace"], graph, starts, r["radio"])
        if (log[:at+1] != logs[k % 2][:at+1] or not log[at][3] or finish(log, at) != stop
                or walk["trace"][:prefix] != walks[0]["trace"][:prefix]):
            raise ValueError("Changed the initial choice, its history or the leg clock")
    def clips(log):
        return [j for j, x in enumerate(log) if tick <= x[0] < stop and x[1] == who and x[4]]
    # A reaction can move the listener into or out of local range on later
    # polls. The first delivery must match, subsequent ones use each actual path.
    expected = clips(logs[2])
    for k, name in enumerate(("stay", "turn")):
        if (row[name]["clipped"] != clips(logs[k+2]) or clips(logs[k])[:1] != expected[:1] or not expected and
                (logs[k] != logs[k+2] or walks[k] != walks[k+2])):
            raise ValueError("Wrong position-only delivery or effect without receipt")
    # No destination reaches the peer in either quiet branch. Before the leg
    # ends both actions occupy the same room, so all peer choices must agree.
    for x, y in zip(logs[2][at:], logs[3][at:]):
        if x[0] >= stop:
            break
        if x[:5] != y[:5] or (x[1] != who and x != y):
            raise ValueError("A concealed destination changed the peer before movement")
    report = next(x for x in reversed(logs[0][:at]) if x[1] != who and x[4])
    active = tick < 120*walks[0]["when"]
    if not active and len({w["when"] for w in walks}) != 1:
        raise ValueError("A later report changed an earlier discovery")
    cells = []
    for log, walk in zip(logs, walks):
        reached = stop <= 1080 and deadline.timing(log, at, report, graph, stop) in ("early", "tie")
        cells.append(dict(**travel(walk["trace"], tick), reached=reached, when=walk["when"], score=walk["score"]))
    responses = {}
    for name, (a, b) in CONTRASTS.items():
        response = peer_turn(logs[a], logs[b], at, stop)
        if response is not None and not any(logs[a][j][0] <= response for j in expected):
            raise ValueError("Response before a destination could be received")
        responses[name] = response
    return dict(active=active, direct=logs[0][at][5] == report[6], observed=stop <= 1080,
                sent=bool(expected), cells=cells, responses=responses)


def summarize(events):
    active = [e for e in events if e["active"]]
    out = dict(forks=len(events), active=len(active), sent=sum(e["sent"] for e in active),
               observed=sum(e["observed"] for e in active))
    for name, (i, j) in CONTRASTS.items():
        diffs = Counter()
        for event in active:
            a, b = event["cells"][i], event["cells"][j]
            t = event["responses"][name]
            diffs["responses"] += t is not None
            diffs["beforeHit"] += t is not None and t < 120*min(a["when"], b["when"])
            diffs["gain"] += a["when"] == 10 and b["when"] < 10
            diffs["loss"] += b["when"] == 10 and a["when"] < 10
            diffs["sooner"] += b["first"] < a["first"]
            diffs["later"] += b["first"] > a["first"]
            for key in ("new", "repeats", "same", "reached"):
                diffs[key] += b[key] - a[key]
        # Blind scores include every fork to avoid conditioning on marker survival.
        gap = fsum(e["cells"][j]["score"] - e["cells"][i]["score"] for e in events)
        out[name] = dict(diffs, gap=round(gap, 6))
    return out


def verified(rebuild=False):
    raw = gzip.decompress(ARCHIVE.read_bytes())
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Changed position-only evidence")
    if rebuild:
        with TemporaryDirectory() as tmp:
            if generate(Path(tmp)) != raw:
                raise ValueError("Rebuilt signals differ from the archive")
    baseline = renewal.FILE.read_bytes()
    if sha256(baseline).hexdigest() != renewal.DIGEST:
        raise ValueError("Changed opening schedule")
    pairs = json.loads(baseline)["settings"]["Pairs"]
    graphs = native_layouts()
    groups = defaultdict(list)
    saved = iter(raw.splitlines())
    for key, r, branch in originals():
        event = check(key, r, branch, json.loads(next(saved, b"{}")), graphs[r["name"]], pairs)
        groups[r["split"], r["profile"], r["swapped"], r["radio"], deadline.ARMS[key[4]]].append(event)
    if next(saved, None) is not None:
        raise ValueError("Extra paired trials")
    return groups


def group(results, split, arm="head", *, radio=True, direct=True, modes=deadline.MODES):
    return [e for p, s in modes for e in results[split, p, s, radio, arm] if not direct or e["direct"]]


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", action="store_true")
    parser.add_argument("--all", action="store_true", help="Include exits other than the reported second stop")
    parser.add_argument("--local", action="store_true", help="Use the same-room-only channel")
    parser.add_argument("--details", action="store_true")
    parser.add_argument("--screen", action="store_true", help="Check the separate fresh training screen")
    args = parser.parse_args()
    start = monotonic()
    if args.screen:
        if args.local or args.all:
            parser.error("The training screen uses all connected starts")
        with opening_reply.runner(args.rebuild) as execute:
            result = responses(execute)
        if not args.details:
            result.pop("report")
        print(json.dumps(result))
    else:
        results = verified(args.rebuild)
        for split in renewal.SPLIT:
            for arm in deadline.ARMS:
                for modes in ([[m] for m in deadline.MODES] if args.details else [deadline.MODES]):
                    events = group(results, split, arm, radio=not args.local, direct=not args.all, modes=modes)
                    print(split, arm, modes if args.details else "", json.dumps(summarize(events)))
    print("seconds", round(monotonic()-start, 3))
