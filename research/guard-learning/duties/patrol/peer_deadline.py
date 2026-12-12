"""Replay first forks and second-stop arrival timing from paired offline patrols."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import product
from math import fsum
from time import monotonic
import gzip
import json

from harness.maps import SPLITS
from patrol import opening_reply, renewal, schedule
from station.centered import native_layouts

ARCHIVE = schedule.FILE.with_name("peer-deadline.jsonl.gz")
DIGEST = "0e9997fa48dc9469185fff401fa8b072015bfa6998263cb68a6b01f84ba3537f"
WINDOW = schedule.FILE.with_name("peer-window-train.jsonl")
WINDOW_DIGEST = "66ec9d3ed04038ef4f9913aff3263be8980139348645946f190dd71aba305b9c"
ARMS = ("head", "inferred")
MODES = renewal.MODES


def check_walk(walk, origin, token, graph):
    path = walk["trace"]
    if (len(path) != 20 or path[:2] != origin or not 0 <= walk["score"] <= 1 + 1e-12
            or any(a != b and b not in graph[a] for a, b in zip(path, path[2:]))):
        raise ValueError("Changed start, impossible travel or invalid marker probability")
    when = next((k for k, room in enumerate(token) if room in path[2*k:2*k+2]), 10)
    if when != walk["when"]:
        raise ValueError("Discovery time differs from the blind trajectory")


def check_log(rows, path, graph, starts, radio):
    times = [(t, i) for i, start in enumerate(starts) for t in range(start, 1081, 120)]
    if [(r[0], r[1]) for r in rows] != sorted(times):
        raise ValueError("Missing poll or wrong decision order")
    issued = [None, None]
    positions = {(r[0], r[1]): r[2] for r in rows}
    for t, i, room, deciding, sent, *plan in rows:
        if (deciding not in (0, 1) or len(plan) != 4 or path[2*((t+119)//120)+i] != room or
                any(b not in graph[a] for a, b in zip([room]+plan, plan))):
            raise ValueError("Illegal route or inconsistent logged room")
        if not deciding and plan != issued[i]:
            raise ValueError("Changed an unfinished route")
        issued[i] = plan
        other = 1-i
        # Moves at this tick resolve before either actor chooses or sends.
        last = t - (t-starts[other]) % 120
        ready = t > starts[other] or (t == starts[other] and i == 1)
        if sent != (ready and (radio or positions[last, other] == room)):
            raise ValueError("Incorrect delivery or initialization time")


def timing(log, at, report, graph, stop=None):
    """Resolve actual entries on this arm, including same-tick moves before planning."""
    t, i = log[at][:2]
    sent, sender, room, _, _, head, second, *_ = report
    if stop is None:
        stop = next((r[0] for r in log[at+1:] if r[1] == i and r[3] and
                     len(graph[r[2]]) > 1 and r[0]+120 <= 1080), None)
    entries = []
    for u, actor, current, *_ in log:
        if u > sent and actor == sender and room != current:
            entries.append((u, current))
            room = current
    arrival = entries[1][0] if [r for _, r in entries[:2]] == [head, second] else None
    if arrival is not None and arrival <= t:
        return "past"
    if stop is None:
        return "endHit" if arrival is not None else "endUnknown"
    if arrival is None:
        return "unseen"
    return "early" if arrival < stop else "tie" if arrival == stop else "later"


def response(old, changed, at, report, graph):
    """Freeze the deadline to the next draw, even if it ends at a leaf."""
    i = old[at][1]
    def finish(log):
        return next((r[0] for r in log[at+1:] if r[1] == i and r[3]), 1081)
    stop = finish(old)
    if stop != finish(changed):
        raise ValueError("First movement duration changed")
    signal = second = False
    heard = old[at][4]
    for a, b in zip(old[at+1:], changed[at+1:]):
        if a[0] >= stop:
            break
        if a[:5] != b[:5]:
            raise ValueError("Earlier movement or delivery changed before the response")
        if a[1] == i:
            heard |= a[4]
        elif a[5] != b[5]:
            if not a[3] or not heard:
                raise ValueError("Peer response without an identical prior movement and a new report")
            signal = True
            second = a[2] == report[5] and b[5] == report[6]
            break
    def hit(log):
        return stop <= 1080 and timing(log, at, report, graph, stop) in ("early", "tie")
    first, revised = hit(old), hit(changed)
    return dict(signal=signal, signalSecond=second, observed=stop <= 1080,
                newEarly=revised and not first, lostEarly=first and not revised,
                linked=signal and revised and not first)


def fork(row, arm, graph, starts):
    probe = row[arm]
    at, old, changed = probe["at"], probe["initial"], probe["changed"]
    full, actual = row["log"], row["actual"]
    before, once = probe["before"], probe["once"]
    for log, walk in ((old, before), (changed, once)):
        check_walk(walk, actual["trace"][:2], row["token"], graph)
        check_log(log, walk["trace"], graph, starts, row["radio"])
    if (not 0 <= at < len(old) or old[:at] != full[:at] or changed[:at+1] != full[:at+1]
            or old[at][:5] != full[at][:5] or old[at][5] == full[at][5] or not old[at][3]):
        raise ValueError("Intervention did not reproduce exactly the first fork")
    t, i = old[at][:2]
    report = next((r for r in reversed(old[:at]) if r[1] != i and r[4]), None)
    if report is None or t//120-report[0]//120 > 2:
        raise ValueError("Missing or expired delivery")
    estimate = probe["estimate"]
    if arm == "head":
        if estimate is not None:
            raise ValueError("A head-only decision received an estimate")
    elif (not estimate or len(estimate) != 4 or estimate[0] != report[5] or estimate == report[5:]
          or any(b not in graph[a] for a, b in zip([report[2]]+estimate, estimate))):
        raise ValueError("Wrong estimate at the first fork")
    cut = 2*(t//120+1)
    if any(w["trace"][:cut] != before["trace"][:cut] for w in (once, actual)):
        raise ValueError("Earlier movement changed")
    active = t < 120*before["when"]
    if not active and not (before["when"] == once["when"] == actual["when"]):
        raise ValueError("A later choice changed an earlier discovery")
    a, b = set(before["trace"]), set(once["trace"])
    old_exit = old[at][5]
    return dict(active=active, direct=old_exit == report[6], end=t+120 > 1080,
                before=timing(old, at, report, graph), once=timing(changed, at, report, graph),
                full=timing(full, at, report, graph), replaced=old_exit not in b,
                added=len(b-a), lost=len(a-b), changed=before["trace"] != once["trace"],
                gap=once["score"]-before["score"], fullGap=actual["score"]-before["score"],
                gain=before["when"] == 10 and once["when"] < 10,
                loss=once["when"] == 10 and before["when"] < 10,
                fullGain=before["when"] == 10 and actual["when"] < 10,
                fullLoss=actual["when"] == 10 and before["when"] < 10,
                **response(old, changed, at, report, graph))


def analyze(raw):
    reference = renewal.FILE.read_bytes()
    if sha256(reference).hexdigest() != renewal.DIGEST:
        raise ValueError("Changed renewal control")
    original = json.loads(reference)
    pairs = original["settings"]["Pairs"]
    native = native_layouts()
    graphs = {name: native[name] for split in renewal.SPLIT for name in SPLITS[split]}
    expected = iter((name, index, p, s) for name, index, (p, s) in
                    product(graphs, range(2048), MODES))
    groups, controls = defaultdict(list), defaultdict(list)
    origins = {}
    for line in raw.splitlines():
        r = json.loads(line)
        name, index, profile, swapped = (r[k] for k in ("name", "index", "profile", "swapped"))
        split, radio = r["split"], r["radio"]
        if (next(expected, None) != (name, index, profile, swapped) or name not in SPLITS[split]
                or radio != ((index//2*4 + index%2) % 5 != 0) or not 0 <= r["pair"] < 16):
            raise ValueError("Missing or reordered cases")
        graph = graphs[name]
        token = r["token"]
        origin = r["actual"]["trace"][:2]
        stamp = r["pair"], origin, token
        if (len(token) != 10 or len(set(origin)) != 2 or len(graph[origin[0]]) < 2
                or (len(graph[origin[1]]) < 2) != r["fallback"] or index % 2 and len(set(token)) != 1
                or origins.setdefault((name, index), stamp) != stamp):
            raise ValueError("Unpaired marker, clock or start")
        check_walk(r["actual"], origin, token, graph)
        controls[renewal.cell(r)].append(r["original"])
        starts = pairs[r["pair"]][::-1 if swapped else 1]
        if any(r[k] for k in ARMS):
            check_log(r["log"], r["actual"]["trace"], graph, starts, radio)
        for arm in ARMS:
            if r[arm]:
                event = fork(r, arm, graph, starts)
                groups[split, profile, swapped, radio, arm].append(event)
    if next(expected, None) is not None:
        raise ValueError("Incomplete paired sample")
    for name in graphs:
        if Counter(v[0] for (m, _), v in origins.items() if m == name) != Counter({j: 128 for j in range(16)}):
            raise ValueError("Unbalanced station start pairs")
    for split in renewal.SPLIT:
        for saved in original["rules"][split]["tables"]:
            runs = controls.pop(renewal.cell(saved))
            if (len(runs) != saved["n"] or sum(r["when"] < 10 for r in runs) != saved["hits"][0]
                    or round(fsum(r["score"] for r in runs), 8) != saved["expected"][0]):
                raise ValueError("Original paired outcomes not reproduced")
    if controls:
        raise ValueError("Unexpected control groups")
    return groups


def summarize(events):
    active = [e for e in events if e["active"]]
    return dict(forks=len(events), active=len(active), noTime=sum(e["end"] for e in active),
                timing={k: dict(Counter(e[k] for e in active)) for k in ("before", "once", "full")},
                gap=round(fsum(e["gap"] for e in events), 6),
                fullGap=round(fsum(e["fullGap"] for e in events), 6),
                **{k: sum(e[k] for e in active) for k in (
                    "changed", "gain", "loss", "fullGain", "fullLoss", "added", "lost", "replaced",
                    "signal", "signalSecond", "observed", "newEarly", "lostEarly", "linked")})


def screen(rows, *, feedback=False):
    ids = [0, -1, -2, 1, 2, 3] + ([-3, -4, -5] if feedback else [])
    seed = 2690101 if feedback else 2680101
    pending = set(product(SPLITS["train"], MODES))
    allocations = {}
    for r in rows:
        name, profile, swapped = r["name"], r["profile"], r["swapped"]
        key = name, (profile, swapped)
        if (key not in pending or r["split"] != "train" or r["n"] != 1638
                or r["seed"] != seed + 1000*SPLITS["train"].index(name)
                or r["ids"] != ids or not schedule.valid_counts(r["joint"], 1 << len(ids), 1638)
                or not schedule.valid_counts(r["pairs"], 16, 1638)
                or allocations.setdefault(name, r["pairs"]) != r["pairs"]):
            raise ValueError("Unpaired window screen")
        pending.remove(key)
        for k in ("expected", "mixed", "paths"):
            if len(r[k]) != len(ids) or not all(0 <= x <= r["n"] for x in r[k]):
                raise ValueError("Invalid window outcome")
        for i, changed in enumerate(r["paths"]):
            flips = sum(n for m, n in enumerate(r["joint"]) if (m >> i & 1) != (m >> 1 & 1))
            if (type(changed) != int or (i == 1 and changed) or flips > changed or
                    any(abs(r[k][i]-r[k][1]) > changed+1e-9 for k in ("mixed", "expected"))):
                raise ValueError("Outcomes changed without a different path")
    if pending:
        raise ValueError("Missing training map or clock")
    report = []
    for profile, swapped in MODES:
        group = [r for r in rows if (r["profile"], r["swapped"]) == (profile, swapped)]
        totals = {k: [sum(values) for values in zip(*(r[k] for r in group))]
                  for k in ("expected", "mixed", "joint", "paths")}
        e = totals["expected"]
        hits = [schedule.count(totals["joint"], i) for i in range(len(ids))]
        # A response rule also has to beat the same rule with an inferred second stop.
        margin = [x - (max(*e[:3], e[6+i]) if feedback else max(e[:3])) for i, x in enumerate(e[3:6])]
        report.append(dict(profile=profile, swapped=swapped, hits=hits, paths=totals["paths"],
                           expected=e, mixed=totals["mixed"], margin=margin))
    minimum = [min(values) for values in zip(*(r["margin"] for r in report))]
    winner = minimum.index(max(minimum))+1 if max(minimum) > 0 else None
    return dict(report=report, minimum=minimum, winner=winner)


def windows(execute=None):
    raw = WINDOW.read_bytes()
    if sha256(raw).hexdigest() != WINDOW_DIGEST:
        raise ValueError("Changed window evidence")
    if execute is not None and execute("peer-window-train", None) != raw:
        raise ValueError("Rebuilt training screen differs")
    return screen(list(map(json.loads, raw.splitlines())))


def verified(execute=None):
    raw = gzip.decompress(ARCHIVE.read_bytes())
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Changed first-fork evidence")
    if execute is not None and execute("peer-deadline", None) != raw:
        raise ValueError("Rebuilt first forks differ")
    return analyze(raw)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", action="store_true")
    parser.add_argument("--local", action="store_true", help="Only same-room delivery")
    parser.add_argument("--direct", action="store_true", help="The original exit was the reported second stop")
    parser.add_argument("--windows", action="store_true", help="Only compare the three new fixed rules")
    args = parser.parse_args()
    start = monotonic()
    with opening_reply.runner(args.rebuild) as execute:
        if args.windows:
            if args.direct or args.local:
                parser.error("The window screen uses all connected starts")
            print(json.dumps(windows(execute)))
        else:
            results = verified(execute)
            for split, arm, (profile, swapped) in product(renewal.SPLIT, ARMS, MODES):
                events = results[split, profile, swapped, not args.local, arm]
                print(split, arm, profile, "swapped" if swapped else "paired",
                      json.dumps(summarize([e for e in events if not args.direct or e["direct"]])))
    print("seconds", round(monotonic()-start, 3))
