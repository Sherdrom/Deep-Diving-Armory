"""Check planned vs observed exits for two NPCs in the native, empty sandbox."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from itertools import groupby
import json
from statistics import median
from time import monotonic
from zipfile import ZipFile

from patrol.crossing import ROOT, DIGEST
from patrol.quiet_reset import changed_doors

ARCHIVE = ROOT / "archives/patrol-duet-native.zip"
BUILD = "4424310f3c4175af291514e480b983f1d3636c8a1594542435b75d36c3de78ad"
MAPS = {"A": "132426d7e5d75f2aa53de00a8a93b21bc76682da880c71791a35a2c47934bcf0", "B": DIGEST}
STARTS = (("A", 157, 486), ("B", 126, 71), ("A", 114, 158), ("B", 97, 119))
CHOICE_BUILD = "cf3bbb88e32fd24ea24a588162c6524c2944382922564f2f18c7ba54557ce93c"
CHOICES = ("original", "goal", "exit")
ARMS = ("local", "radio", "apart", "apartOff")


@dataclass(frozen=True)
class Path:
    state: int
    index: int
    nodes: tuple

    def changes(self, source, goal):
        """A previous or unresolved path cannot announce the new destination."""
        if self.state != 1 or not source or not goal or source == goal or self.nodes[-1][1] != goal:
            return ()
        result = []
        last = source
        for _, room in self.nodes:
            if not room:
                break
            if room != last:
                result.append(room)
                last = room
        return tuple(result)


def path_at(raw, offset):
    if offset+3 > len(raw):
        raise ValueError("Truncated path")
    state, index, count = raw[offset:offset+3]
    end = offset+3+count*2
    if (state not in range(5) or count < 0 or (state == 1) != (count > 0) or
            state == 1 and index < 0 or end > len(raw)):
        raise ValueError("Invalid steering path")
    nodes = tuple(zip(raw[offset+3:end:2], raw[offset+4:end:2]))
    if any(k <= 0 or room < 0 for k, room in nodes):
        raise ValueError("Invalid waypoint ID")
    return Path(state, index, nodes), end


@dataclass(frozen=True)
class Frame:
    room: int
    goal: int
    patrol: bool
    received: int
    path: Path


def frames_of(track, *, ticks=720, stride=30):
    if (ticks not in (60, 720) or stride not in (30,60) or
            len(track["frames"]) != ticks or len(track["states"]) != ticks // stride):
        raise ValueError("Unexpected trace length or independent poll count")
    frames = [[], []]
    for tick, raw in enumerate(track["frames"], 1):
        if len(raw) < 44:
            raise ValueError("Incomplete pair")
        pos = 36
        for i, actor in enumerate(frames):
            start = 18*i
            room, _, _, goal, patrol = raw[start:start+5]
            received = raw[pos]
            path, pos = path_at(raw, pos+1)
            if path.state == 1:
                heads = [k for k, _ in path.nodes[:2]]
                if raw[start+10:start+12] != (heads+[0])[:2]:
                    raise ValueError("Current or next node disagrees with the forward path")
            if tick%stride == 0 and room != track["states"][tick//stride-1][i]:
                raise ValueError("Native hull sample mismatch")
            actor.append(Frame(room, goal, bool(patrol), received, path))
        if pos != len(raw):
            raise ValueError("Trailing fields in pair")
    return frames


def receipts(track, frames):
    """Return real acceptances only, checking each update against the sender and recipient."""
    ids = track["ids"]
    delivered, accepted = [0, 0], [0, 0]
    last = 0
    changes = [Counter(), Counter()]
    offers = []
    for raw in track["messages"]:
        tick, sender, receiver, source, goal, sight, old, new = raw[:8]
        path, end = path_at(raw, 8)
        if (end != len(raw) or not 1 <= tick <= len(frames[0]) or tick < last or {sender, receiver} != set(ids)
                or sight not in (0, 1) or track["offband"] and not sight):
            raise ValueError("Invalid channel, clock or recipient")
        i, j = ids.index(sender), ids.index(receiver)
        f = frames[i][tick-1]
        if f.room != source or (f.goal if f.patrol else 0) != goal:
            raise ValueError("Unmatched sender observation")
        if old != accepted[j] or new-old not in (0, 1):
            raise ValueError("Broken receiver counter")
        delivered[i] += 1
        last = tick
        if new > old:
            accepted[j] = new
            changes[j][tick] += 1
            offers.append((i, tick, source, goal, path))
    for i, actor in enumerate(frames):
        total = 0
        for t, frame in enumerate(actor, 1):
            total += changes[i][t]
            if frame.received != total:
                raise ValueError("Missing or mistimed receipt")
        final = track["final"][i]
        if (final["received"] != total or final["sent"] != delivered[i]
                or final["room"] != actor[-1].room or final["dest"] != actor[-1].goal):
            raise ValueError("Native end counters disagree with the trace")
    return offers


def changed_rooms(frames, tick, limit=True):
    """Count a crossing sampled on the same tick as a new goal. Never infer a crossing."""
    start = frames[tick-1]
    previous, changes = start.room, []
    for t, f in enumerate(frames[tick:], tick+1):
        if not f.room:
            break
        if f.room != previous:
            changes.append((f.room, t))
            previous = f.room
            if len(changes) == 2:
                break
        if limit and (not f.patrol or f.goal != start.goal or f.room == start.goal):
            break
    return changes


def prediction(frames, tick, source, goal, sent=None, *, wait=30):
    """Check the observed plan at send, then the first matching path within 30 ticks."""
    before = sent.changes(source, goal) if sent is not None else ()
    after, lag = (), None
    for t in range(tick, min(tick+wait, len(frames))+1):
        frame = frames[t-1]
        if frame.room != source or frame.goal != goal or not frame.patrol:
            break
        after = frame.path.changes(source, goal)
        if after:
            lag = t-tick
            break
    actual = changed_rooms(frames, tick)
    return dict(at=tick, room=source, goal=goal, sent=list(before[:2]), available=list(after[:2]),
                lag=lag, exits=[r for r, _ in actual], ticks=[t for _, t in actual],
                unrestricted=[r for r, _ in changed_rooms(frames, tick, False)])


def audit(track, home, other, *, choice=False, ticks=720, staged=False):
    if staged and not choice:
        raise ValueError("Staged starts require the paired decision trace")
    arm = track["arm"]
    expected = [home, other if arm.startswith("apart") else home]
    if (arm not in (CHOICES if choice else ARMS) or track["rooms"] != expected or len(set(track["ids"])) != 2 or
            len(track["ids"]) != 2 or track["offband"] != (arm in ("local", "apartOff")) or
            abs(track["stop"]-track["start"]-ticks/60) >= .004 or track["pages"] < 1 or
            not 0 < track["packed"] < track["seconds"]):
        raise ValueError("Wrong start, arm, duration or read cost")
    frames = frames_of(track, ticks=ticks)
    for i, room in enumerate(expected):
        initial = track["initial"][i]
        start = frames[i][int(staged)]
        idle = frames[i][0]
        if staged and (idle.patrol or idle.goal or idle.received or idle.path.state != 0):
            raise ValueError("Expected one inactive initialization frame")
        if (initial["room"] != room or f"after={room} " not in track["spawns"][i]
                or initial["received"] or initial["sent"] or initial["route"] != 6
                or "role=hunter " not in track["duties"][i] or frames[i][0].room != room
                or start.room != room or not start.patrol or not start.goal):
            raise ValueError("Unverified actor placement or first assignment")
    for state in ("initial", "final"):
        channels = [a["channel"] for a in track[state]]
        if (channels[0] != channels[1]) != track["offband"]:
            raise ValueError("Channel assignment drift")
    offers = receipts(track, frames)
    if choice:
        return frames
    starts = [prediction(f, 1, f[0].room, f[0].goal) for f in frames]
    first = {}
    for sender, tick, room, goal, path in offers:
        if goal and room and sender not in first:
            first[sender] = prediction(frames[sender], tick, room, goal, path)
    second = [prediction(f, 1, f[0].room, f[0].goal, wait=60) for f in frames]
    return dict(opening=starts, second=second, match=matching_paths(frames, offers),
                reports=list(first.values()), sent=len(track["messages"]),
                accepted=len(offers), tickOne=sum(tick == 1 for _, tick, *_ in offers),
                local=sum(m[5] for m in track["messages"] if m[7] > m[6]))


def check_scene(row, build, k):
    key = STARTS[k][0]
    before = row["before"]
    if (row["key"] != key or row["layoutHash"] != MAPS[key] or row["build"] != build or
            before["chars"] or not row["tracks"] or row["load"] <= 0 or
            row["wall"] < row["load"] + sum(t["seconds"] for t in row["tracks"])
            + sum(r["elapsed"] for r in row["resets"])):
        raise ValueError("Unexpected build, scene or timer")
    for j, reset in enumerate(row["resets"]):
        checks = reset["checks"]
        matches = [i for i in range(1, len(checks)) if checks[i-1] == checks[i] == before]
        if (not 2 <= len(checks) <= 12 or reset["frames"] != 10*len(checks) or reset["elapsed"] <= 0 or
                reset["ready"] != (j+1 < len(row["tracks"])) or
                (matches != [len(checks)-1] if reset["ready"] else matches or len(checks) != 12) or
                reset["closed"] and not any(not state["chars"] and changed_doors(before, state) == reset["closed"]
                                             for state in checks)):
            raise ValueError("Invalid two-person scene reset")
        if reset["ready"] and row["tracks"][j+1]["start"] < row["tracks"][j]["stop"]+reset["frames"]/60-.004:
            raise ValueError("New trial started before reset")


def count_predictions(cases, field):
    result = dict(n=len(cases))
    for k in (1, 2):
        data = [p for p in cases if len(p[field]) >= k]
        result[str(k)] = dict(plans=len(data),
                              followed=sum(p[field][:k] == p["exits"][:k] for p in data),
                              eventually=sum(p[field][:k] == p["unrestricted"][:k] for p in data))
    return result


def matching_paths(frames, messages):
    """Compare only simultaneous, usable paths at existing delivery times. Referee access only."""
    first = {}
    subsequent = set()
    for i, tick, source, goal, path in messages:
        if not goal or source == goal:
            continue
        peer = frames[1-i][tick-1]
        route = path.changes(source, goal)
        other = peer.path.changes(peer.room, peer.goal) if peer.patrol else ()
        if route and all(f.room == source and f.goal == goal and f.patrol for f in frames[i][:tick]):
            subsequent.add(i)
        if not route or not other:
            continue
        first.setdefault("ready", tick)
        if route[0] != other[0] or source != peer.room or "shared" in first:
            continue
        actual = [changed_rooms(f, tick) for f in frames]
        first.update(shared=tick, sameGoal=goal == peer.goal,
                     bothFollowed=all(a and a[0][0] == route[0] for a in actual),
                     bothLeft=all(actual), plans=[list(route[:2]), list(other[:2])],
                     exits=actual)
    first["earlyReports"] = len(subsequent)
    return first


def summarize(records):
    openings = [p for c in records for p in c["opening"]]
    reports = [p for c in records for p in c["reports"]]
    matching = [c["match"] for c in records]
    same = [m for m in matching if "shared" in m]
    return dict(n=len(records), actors=len(openings),
                **{k: sum(c[k] for c in records) for k in ("sent", "accepted", "local", "tickOne")},
                first=count_predictions(openings, "available"), sentPaths=count_predictions(reports, "sent"),
                withinHalf=count_predictions(reports, "available"),
                firstSecond=count_predictions([p for c in records for p in c["second"]], "available"),
                paired=sum("ready" in m for m in matching), shared=len(same),
                sameGoal=sum(m["sameGoal"] for m in same), bothLeft=sum(m["bothLeft"] for m in same),
                bothFollowed=sum(m["bothFollowed"] for m in same),
                earlyReports=sum(m["earlyReports"] for m in matching))


def passive(rows, extra):
    if [(r["worker"], r["slot"]) for r in rows] != [(i, j) for i in range(4) for j in range(4)]:
        raise ValueError("Missing or reordered initial blocks")
    missing = []
    timings = dict(cold=[], warm=[], read=[])
    cases = {}

    def collect(row, k, arms):
        check_scene(row, BUILD, k)
        if tuple(t["arm"] for t in row["tracks"]) != arms:
            raise ValueError("Unexpected trial order or repeated condition")
        for j, track in enumerate(row["tracks"]):
            if j:
                timings["warm"].append(row["resets"][j-1]["elapsed"]+track["seconds"])
            else:
                timings["cold"].append(row["load"]+track["seconds"])
            timings["read"].append(track["packed"])
            result = audit(track, *STARTS[k][1:])
            cases.setdefault(row["seed"], {})[track["arm"]] = result

    for r in rows:
        i, j = r["worker"], r["slot"]
        k = (i+j) % 4
        n = len(r["tracks"])
        arms = ARMS[i:]+ARMS[:i]
        if r["seed"] != 21800+4*i+j or not 1 <= n <= 4 or len(r["resets"]) != min(n, 3):
            raise ValueError("Opening, treatment count or reset history changed")
        collect(r, k, arms[:n])
        missing.extend((r["seed"], k, arm) for arm in arms[n:])
    schedule = [(i, j, seed, k, arm) for i in range(4)
                for j, (seed, k, arm) in enumerate(missing[i::4])]
    if len(schedule) != len(extra):
        raise ValueError("Missing or extra fresh scenes")
    for (i, j, seed, k, arm), r in zip(schedule, extra):
        if (i, j, seed) != (r["worker"], r["slot"], r["seed"]) or r["resets"]:
            raise ValueError("Unpaired or reused replacement scene")
        collect(r, k, (arm,))
    records = [dict(arm=arm, **data[arm]) for data in cases.values() for arm in ARMS]
    return dict(total=summarize(records), cases=cases,
                same=summarize([r for r in records if r["arm"] in ("local", "radio")]),
                separate=summarize([r for r in records if r["arm"].startswith("apart")]),
                byArm={a: summarize([r for r in records if r["arm"] == a]) for a in ARMS},
                failed=[r["seed"] for r in rows if not r["resets"][-1]["ready"]],
                reloads=len(extra), reused=len(timings["warm"]),
                seconds={k: round(median(v), 3) for k, v in timings.items()})


def verify_change(track, frames, home):
    """Corroborate recorded reroutes with the accepted message and the two decision frames."""
    arm = track["arm"]
    actor, partner = track["ids"]
    assignment = f"DDASPLIT receiver={actor} sender={partner} mode={arm}"
    change, other = track["changes"]
    if (assignment not in track["assignment"] or other != "none" or
            arm == "original" and change != "none"):
        raise ValueError("Invalid recipient or intervention in control")
    if change == "none":
        return None
    tick, at, origin, previous, goal, exit_room, chosen, count = map(int, change.split(","))
    if (not 1 <= at < tick <= 120 or tick-at >= 30 or origin != home or not goal or
            home in (previous, goal) or chosen <= 0 or chosen in (home, previous, exit_room) or
            any(f.room != home for f in frames[0][:tick]) or frames[0][tick-1].goal != chosen):
        raise ValueError("Invalid departure window or new assignment")
    prior = frames[0][tick-2]
    messages = [m for m in track["messages"] if m[0] <= tick and m[2] == actor and m[7] > m[6]]
    if not messages or prior.received != count or prior.goal != previous or not prior.patrol:
        raise ValueError("No matching pre-decision state")
    last = messages[-1]
    if last[:5] != [at, partner, actor, home, goal] or last[7] != count:
        raise ValueError("Departure did not use the most recent accepted report")
    if arm == "goal" and (goal != previous or exit_room):
        raise ValueError("Goal-only reroute requires a shared destination")
    if arm == "exit":
        advertised = path_at(last, 8)[0].changes(home, goal)
        own = prior.path.changes(home, previous)
        if not exit_room or advertised[:1] != (exit_room,) or own[:1] != (exit_room,):
            raise ValueError("Claimed exit does not match both native paths")
    return dict(tick=tick, at=at, previous=previous, goal=goal, via=exit_room, chosen=chosen)


def visits(actor, home):
    """Store half-open frame intervals, keeping separate returns and actors distinct."""
    start = 0
    for room, visit in groupby(f.room for f in actor):
        end = start + sum(1 for _ in visit)
        if room and room != home:
            yield room, start, end
        start = end


def covered(intervals, until=720, dwell=15):
    return {room for room, start, end in intervals if min(end, until)-start >= dwell}


def choice_case(row, k, arm, *, build=CHOICE_BUILD, staged=False):
    check_scene(row, build, k)
    if row["resets"] or len(row["tracks"]) != 1 or row["tracks"][0]["arm"] != arm:
        raise ValueError("Changed arm order or reused a decision test")
    t = row["tracks"][0]
    home = STARTS[k][1]
    frames = audit(t, home, home, choice=True, staged=staged)
    change = verify_change(t, frames, home)
    intervals = [list(visits(actor, home)) for actor in frames]
    rooms = [covered(v) for v in intervals]
    exits = [v[0][0] if v else None for v in intervals]
    return dict(home=home, key=row["key"], change=change, ids=t["ids"],
                position=[t["frames"][0][j] for j in (1, 2, 19, 20)],
                goals=[f[int(staged)].goal for f in frames], first=exits, intervals=intervals,
                rooms=sorted(rooms[0] | rooms[1]), shared=sorted(rooms[0] & rooms[1]))


def prefix_totals(cases, seconds, dwell):
    """Only re-score observed motion. Do not extrapolate beyond the recorded 12 seconds."""
    if not 1 <= seconds <= 12 or not 1 <= dwell <= 720:
        raise ValueError("Invalid coverage window")
    totals = Counter()
    for group in cases.values():
        for arm, record in group.items():
            team = set().union(*(covered(v, seconds*60, dwell) for v in record["intervals"]))
            totals[arm] += len(team)
    return dict(totals)


def first_drift(original, repeat):
    """Compare measured fields only. Matching samples need not imply identical engine state."""
    def difference(columns=None):
        for tick, (a, b) in enumerate(zip(original, repeat), 1):
            if (a != b if columns is None else any(a[j] != b[j] for j in columns)):
                return tick
        return None
    return dict(record=difference(), position=difference((1, 2, 19, 20)), room=difference((0, 18)),
                goal=difference((3, 21)), heads=difference((10, 11, 28, 29)),
                targetMovement=difference((9, 15, 27, 33)), clearance=difference((17, 35)))


def compare(cases, arm, reference="original"):
    pairs = [(v[arm], v[reference]) for v in cases.values()]
    deltas = [len(a["rooms"])-len(b["rooms"]) for a, b in pairs]
    active = [d for (a, _), d in zip(pairs, deltas) if a["change"]]
    reroutes = [a for a, _ in pairs if a["change"]]
    similar = [d for (a, b), d in zip(pairs, deltas) if a["goals"] == b["goals"] and
               max(abs(x-y) for x, y in zip(a["position"], b["position"])) <= 10]
    per_map = {k: sum(d for (a, _), d in zip(pairs, deltas) if a["key"] == k) for k in MAPS}
    return dict(n=len(pairs), net=sum(deltas), byMap=per_map, delta=deltas,
                improved=sum(d > 0 for d in deltas), worse=sum(d < 0 for d in deltas),
                active=len(active), activeGain=sum(d > 0 for d in active), activeNet=sum(active),
                chosenFirst=sum(a["change"]["chosen"] == a["first"][0] for a in reroutes),
                chosenVisited=sum(a["change"]["chosen"] in covered(a["intervals"][0]) for a in reroutes),
                samePosition=sum(a["position"] == b["position"] for a, b in pairs),
                sameGoals=sum(a["goals"] == b["goals"] for a, b in pairs),
                sameFirst=sum(a["first"] == b["first"] for a, b in pairs),
                sameRooms=sum(a["rooms"] == b["rooms"] for a, b in pairs),
                matched=len(similar), matchedNet=sum(similar))


def choices(rows, repeat):
    cases = {}
    baseline = {}
    drift = {}
    for batch, width in ((rows, 3), (repeat, 1)):
        schedule = [(i, j) for i in range(4) for j in range(4*width)]
        if [(r["worker"], r["slot"]) for r in batch] != schedule:
            raise ValueError("Incomplete or reordered decision test")
        for r in batch:
            i, slot = r["worker"], r["slot"]
            j = slot // width
            k = (i+j) % 4
            order = CHOICES if i < 2 else CHOICES[::-1]
            arm = order[(slot%width+k+i) % 3] if width == 3 else "original"
            if r["seed"] != 21900+4*i+j:
                raise ValueError("Unpaired seed")
            case = choice_case(r, k, arm)
            cases.setdefault(r["seed"], {})[arm if width == 3 else "repeat"] = case
            if arm == "original":
                trace = r["tracks"][0]["frames"]
                if width == 3:
                    baseline[r["seed"]] = trace
                else:
                    drift[r["seed"]] = first_drift(baseline[r["seed"]], trace)
    return score_choices(cases, drift)


def score_choices(cases, drift):
    totals = {}
    for arm in (*CHOICES, "repeat"):
        runs = [g[arm] for g in cases.values()]
        totals[arm] = dict(rooms=sum(len(a["rooms"]) for a in runs),
                           shared=sum(len(a["shared"]) for a in runs),
                           bothLeft=sum(all(a["first"]) for a in runs),
                           sameFirst=sum(bool(a["first"][0]) and a["first"][0] == a["first"][1]
                                         for a in runs))
    tests = {a: compare(cases, a) for a in ("goal", "exit", "repeat")}
    for arm in ("goal", "exit"):
        r = tests[arm]
        r["promote"] = (r["net"] >= .5*r["n"] and min(r["byMap"].values()) >= 0 and
                        r["activeGain"] >= 4 and (arm == "goal" or r["net"] >= tests["goal"]["net"]))
    return dict(cases=cases, totals=totals, tests=tests, drift=drift,
                againstRepeat={a: compare(cases, a, "repeat") for a in ("goal", "exit")})


def serialize(summary):
    return (json.dumps(summary, sort_keys=True, separators=(",", ":"))+"\n").encode()


def verify_archive(z, builds):
    for key, name in (("A", "deep_close_combat_4"), ("B", "deep_meet_on_the_battleground")):
        if sha256((ROOT.parents[2]/"sub"/(name+".sub")).read_bytes()).hexdigest() != MAPS[key]:
            raise ValueError("Authored map changed")
    manifest = z.read("SHA256SUMS").decode().splitlines()
    names = set()
    for line in manifest:
        digest, file = line.split("  ", 1)
        if file in names or sha256(z.read(file)).hexdigest() != digest:
            raise ValueError(f"Archive data mismatch for {file}")
        names.add(file)
    if sorted(z.namelist()) != sorted([*names, "SHA256SUMS"]):
        raise ValueError("Archive manifest is incomplete")
    for name, digest in builds.items():
        if sha256(z.read("test/"+name+"-server.dll")).hexdigest() != digest:
            raise ValueError("Experiment binary changed")


def replay():
    with ZipFile(ARCHIVE) as z:
        verify_archive(z, {"duet": BUILD, "choice": CHOICE_BUILD})

        def rows(name):
            return list(map(json.loads, z.open(name+".jsonl")))

        observation = passive(rows("duet"), rows("makeup"))
        result = choices(rows("choice"), rows("repeat"))
        for name, data in (("duet", observation), ("choice", result)):
            if serialize(data) != z.read(name+"-report.json"):
                raise ValueError(f"Replayed report differs for {name}")
    return observation, result


if __name__ == "__main__":
    from argparse import ArgumentParser
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, nargs="+", default=[], help="Rescore prefixes (1 to 12)")
    parser.add_argument("--dwell", type=int, default=15, help="Minimum uninterrupted frames for prefixes")
    args = parser.parse_args()
    if not 1 <= args.dwell <= 720 or any(not 1 <= s <= 12 for s in args.seconds):
        parser.error("Expected 1–12 seconds and 1–720 frames")
    started = monotonic()
    observation, result = replay()
    print("64 passive tracks", observation["total"])
    print("reused", observation["reused"], "reloaded", observation["reloads"], observation["seconds"])
    print("48 decision tests and 16 controls", result["totals"])
    for arm, test in result["tests"].items():
        print(arm, test)
    for seed, group in result["cases"].items():
        drift = result["drift"][seed]
        if group["original"]["ids"] == group["repeat"]["ids"] and drift["record"] != 1:
            print("same IDs and first frame", seed, drift)
    for seconds in args.seconds or [12]:
        print(seconds, "seconds,", args.dwell, "frames", prefix_totals(result["cases"], seconds, args.dwell))
    print(f"Offline duet replay took {monotonic()-started:.2f} seconds.")
