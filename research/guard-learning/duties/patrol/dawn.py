"""Check in-frame steering events and matched opening delays in an empty sandbox."""
from collections import Counter
from itertools import groupby
import json
import re
from statistics import median
import struct
from time import monotonic
from zipfile import ZipFile

from patrol import duet

ARCHIVE = duet.ROOT / "archives/patrol-dawn-native.zip"
BUILDS = {"dawn": "4ab85ac80995e1cef5c0fd1f53b6447e07ec9bb0afed8ffbcee8e2b3fba68cc2",
          "timing": "92a2c63e0af7a03dded4906485f916ae29242d1c12c7eac9550a3e8d235978db",
          "gait": "31019d6b6137bc056c47ce7b9289b041b8a59b4ccc22e2677d18b8abfe58a390"}
KNOWN = ((0, 21900), (3, 21903), (3, 21909), (3, 21912))
TIMING = re.compile(r"DDATIMING actors=(\d+),(\d+) before=(\d+),(\d+) after=(\d+),(\d+) released=(\d+)")


def delay(bits):
    if not 0 <= bits <= 0x3f800000:
        raise ValueError("Expected the original delay in [0, 1]")
    return struct.unpack(">f", struct.pack(">I", bits))[0]


def release(track, expected):
    """Validate timing before either staged controller is allowed to act."""
    receipt = TIMING.fullmatch(track["timing"].partition(" sort=")[0])
    if not receipt:
        raise ValueError("Missing staged release")
    a, b, x, y, u, v, origin = map(int, receipt.groups())
    if [a, b] != track["ids"] or track["rooms"] != [origin, origin]:
        raise ValueError("Wrong pair or hull on release")
    if [u, v] != ([x, y] if expected is None else expected):
        raise ValueError("Restored delay did not come from the matching reference")
    for bits in (x, y, u, v):
        delay(bits)
    for i, bits in enumerate((u, v)):
        if abs(track["movement"][i][3] - delay(bits)*10000) > .51:
            raise ValueError("Native timer at release disagrees with the receipt")
    return dict(before=[x, y], after=[u, v])


def motion(track, *, staged=False):
    """Require one decision and a continuous chain of native writes per actor and tick."""
    events = track["movement"]
    if (any(len(row) != 20 or row[1] not in (0, 1) for row in events)
            or [row[:3] for row in events[:2]] != [[0, 0, 0], [0, 1, 0]]
            or any(a[0] > b[0] for a, b in zip(events, events[1:]))):
        raise ValueError("Missing or unordered movement samples")
    result = []
    for i in (0, 1):
        prev = events[i]
        stats = dict(timer=prev[3], initial=prev[6:10], position=prev[16:18],
                     updates=0, inherited=0, firstPath=None, firstRefresh=None, firstMove=None)
        records = (row for row in events[2:] if row[1] == i)
        end = 0
        for tick, group in groupby(records, key=lambda row: row[0]):
            rows = list(group)
            if tick == 1 and staged:
                if (len(rows) != 1 or rows[0][2] != 4 or prev[3] != rows[0][3]
                        or any(prev[4:10]) or any(rows[0][4:10]) or rows[0][18:] != [0, 0]):
                    raise ValueError("Staged AI moved before its first decision")
                end, prev = tick, rows[0]
                continue
            if tick != end+1 or tick > 60 or [r[2] for r in rows] not in ([1, 2, 3, 3, 4], [1, 2, 3, 3, 3, 4]):
                raise ValueError("Bad in-frame update order")
            end = tick
            pre, post, *updates, last = rows
            if prev[3] != pre[3] or post[3]-last[3] not in (166, 167):
                raise ValueError("Native timer did not decrement by one tick")
            if post[3] != pre[3]:
                if pre[3] > 0 or post[3] <= 0:
                    raise ValueError("Unexpected path refresh")
                if stats["firstRefresh"] is None:
                    stats["firstRefresh"] = tick
            if post[4] and stats["firstPath"] is None:
                stats["firstPath"] = tick
            if (prev[8:10] != pre[8:10] or pre[8:10] != post[8:10] or last[8:10] != updates[-1][8:10]
                    or any(a[8:10] != b[10:12] for a, b in zip([post, *updates], updates))):
                raise ValueError("Break in the target movement write chain")
            if (any(w[8:10] != w[12:14] or not 0 <= w[14] < len(track["writers"]) for w in updates)
                    or "SteeringManager.Update" not in track["writers"][updates[0][14]]
                    or updates[0][6:8] != updates[0][8:10]):
                raise ValueError("Cannot trace movement to the steering update")
            if (not any(pre[4:6]) and not any(post[4:6]) and any(pre[6:8]) and pre[6:8] == post[6:8]
                    and stats["firstPath"] is None):
                stats["inherited"] += 1
            if any(last[8:10]) and stats["firstMove"] is None:
                stats["firstMove"] = tick
            # The independent end-of-frame sampler uses 1/100 and the setter uses 1/10000.
            raw = track["frames"][tick-1][18*i:18*i+18]
            if (last[4:6] != raw[10:12] or last[18:20] != raw[3:5]
                    or abs(last[8]-100*raw[15]) > 51 or abs(last[9]-100*raw[9]) > 51):
                raise ValueError("Movement event and frame disagree")
            stats["updates"] += len(updates)
            prev = last
        if end != 60:
            raise ValueError("Missing first-second measurements")
        result.append(stats)
    return result


def case(row, batch, k):
    duet.check_scene(row, BUILDS[batch], k)
    if len(row["tracks"]) != 1 or row["resets"]:
        raise ValueError("Expected a fresh round per track")
    t = row["tracks"][0]
    home = duet.STARTS[k][1]
    ticks = 60 if batch == "dawn" else 720
    staged = batch != "dawn"
    frames = duet.audit(t, home, home, choice=True, ticks=ticks, staged=staged)
    if t["arm"] != "original" or duet.verify_change(t, frames, home):
        raise ValueError("Unexpected departure rule")
    intervals = [list(duet.visits(actor, home)) for actor in frames]
    return dict(ids=t["ids"], home=home, goals=[a[int(staged)].goal for a in frames],
                actors=motion(t, staged=staged),
                first=[v[0][0] if v else None for v in intervals],
                rooms=sorted(set().union(*(duet.covered(v) for v in intervals))))


def schedule(batch):
    for i, (k, seed) in enumerate(KNOWN):
        if batch == "dawn":
            for j, mode in enumerate(("level", "level", "local", "local")):
                yield i, j, k, seed, mode
            continue
        start = 22000 if batch == "timing" else 22100
        other = "natural" if batch == "timing" else "both"
        for j, (home, number) in enumerate(((k, seed), (i, start+i), ((i+1)%4, start+4+i))):
            order = ("paired", other) if (i+j)%2 else (other, "paired")
            for n, mode in enumerate(("base", *order)):
                yield i, 3*j+n, home, number, mode


def paired(reference, sample, a, b):
    """A pair is one team. Ties and two missing first exits are retained."""
    drift = duet.first_drift(reference["frames"], sample["frames"])
    result = dict(drift=drift, sameIDs=a["ids"] == b["ids"], sameGoals=a["goals"] == b["goals"])
    for name in ("timer", "firstPath", "position"):
        matches = sum(x[name] == y[name] for x, y in zip(a["actors"], b["actors"]))
        result[name+"Actors"] = matches
    if len(sample["frames"]) == 720:
        result.update(first=a["first"] == b["first"], rooms=a["rooms"] == b["rooms"],
                      delta=abs(len(a["rooms"])-len(b["rooms"])),
                      different=len(set(a["rooms"]) ^ set(b["rooms"])))
    if "limits" in reference:
        for name, column in (("sort", 2), ("objective", 3), ("speed", 4)):
            result[name] = next((x[0] for x, y in zip(reference["limits"], sample["limits"])
                                 if x[column] != y[column]), None)
    return result


def summarize(group):
    r = dict(n=len(group))
    for field in ("sameIDs", "sameGoals", "timerActors", "firstPathActors", "positionActors",
                  "first", "rooms", "delta", "different"):
        if field in group[0]:
            r[field] = sum(row[field] for row in group)
    for field in ("position", "heads", "targetMovement", "record"):
        r[field+"60"] = sum((row["drift"][field] or 721) > 60 for row in group)
    for field in ("objective", "sort", "speed"):
        if field in group[0]:
            r[field+"60"] = sum(row[field] is None for row in group)
    return r


def gait(track, expected):
    match = re.fullmatch(r"(\d+),(\d+) applied=(\d+),(\d+)", track["timing"].partition(" sort=")[2])
    if not match:
        raise ValueError("Missing objective sort delay")
    x, y, u, v = map(int, match.groups())
    if [u, v] != ([x, y] if expected is None else expected):
        raise ValueError("Wrong objective sort delay")
    for bits in (x, y, u, v):
        delay(bits)
    # HumanAIController processes its sort timer on the initial frame even though there
    # is not yet a current objective. The steering timer starts one update later.
    timers = [delay(u)-1/60, delay(v)-1/60]
    events = track["limits"]
    if [(e[0], e[1]) for e in events] != [(t, i) for t in range(2, 61) for i in (0, 1)]:
        raise ValueError("Missing native speed sample")
    targets = {(q[0], q[1]): q[8:10] for q in track["movement"] if q[2] == 4}
    speeds = Counter()
    for tick, i, timer, obj, speed, _, _, dx, dy in events:
        timers[i] = timers[i]-1/60 if timers[i] > 0 else 1.
        if abs(timers[i]*10000-timer) > .57:
            raise ValueError("Objective timer drifted")
        if obj not in (1, 2, 3) or speed <= 0 or targets[tick, i] != [dx, dy]:
            raise ValueError("Invalid native speed or movement result")
        speeds[f"{obj}/{speed}"] += 1
    return dict(before=[x, y], after=[u, v], speeds=dict(speeds))


def report(rows, batch):
    plan = list(schedule(batch))
    if [(r["worker"], r["slot"], r["seed"]) for r in rows] != [(i, j, s) for i, j, _, s, _ in plan]:
        raise ValueError("Missing, unpaired or reordered trials")
    cases, comparisons, references = {}, {}, {}
    for row, (_, j, k, seed, mode) in zip(rows, plan):
        t = row["tracks"][0]
        data = case(row, batch, k)
        group = cases.setdefault(seed, {})
        tests = comparisons.setdefault(seed, {})
        if batch == "dawn":
            if row["stream"] != (f"DDASTREAM local={seed}" if mode == "local" else None):
                raise ValueError("Wrong random stream")
            arm = f"{mode}{j%2}"
            group[arm] = data
            if j%2 == 0:
                references[seed] = t
            else:
                tests[mode] = paired(references[seed], t, group[mode+"0"], data)
            continue
        if row["mode"] != mode:
            raise ValueError("Wrong timing comparison")
        group[mode] = data
        expected = group["base"]["timing"]["after"] if mode in ("paired", "both") else None
        data["timing"] = release(t, expected)
        if batch == "gait":
            sort = group["base"]["sort"]["after"] if mode == "both" else None
            data["sort"] = gait(t, sort)
        elif " sort=" in t["timing"]:
            raise ValueError("Sort timing intervention in single-clock batch")
        if mode == "base":
            references[seed] = t
        else:
            tests[mode] = paired(references[seed], t, group["base"], data)
    actors = [a for g in cases.values() for v in g.values() for a in v["actors"]]
    stats = dict(actors=len(actors), writes=sum(a["updates"] for a in actors),
                 moving=sum(any(a["initial"]) for a in actors),
                 inherited=sum(a["inherited"] for a in actors),
                 hasPath=sum(a["firstPath"] is not None for a in actors),
                 onRefresh=sum(a["firstPath"] is not None and a["firstPath"] == a["firstRefresh"]
                               for a in actors))
    summary = {}
    for label, new in (("regression", False), ("new", True)):
        groups = [m for seed, m in comparisons.items() if (seed >= 22000) == new]
        if groups:
            summary[label] = {arm: summarize([g[arm] for g in groups]) for arm in groups[0]}
    if batch != "dawn":
        a, b = ("natural", "paired") if batch == "timing" else ("paired", "both")
        control, candidate = summary["new"][a], summary["new"][b]
        stats["useForScreening"] = (candidate["first"] > control["first"]
                                    and candidate["rooms"] >= control["rooms"]
                                    and candidate["delta"] < control["delta"]
                                    and (batch != "gait" or candidate["speed60"] > control["speed60"]))
    costs = {field: round(median(row[field] for row in rows), 3) for field in ("load", "wall")}
    costs["track"] = round(median(row["tracks"][0]["seconds"] for row in rows), 3)
    return dict(cases=cases, comparisons=comparisons, summary=summary, costs=costs, stats=stats)


def handover(track, change):
    """Follow the native path after a reassignment, stopping at the next decision change."""
    actor = duet.frames_of(track)[0]
    tick = change["tick"]
    def endpoint(f):
        return f.path.nodes[-1][1] if f.path.state == 1 else None
    result = dict(atChange=endpoint(actor[tick-1]), atNewPath=None,
                  firstOther=next((i for i, f in enumerate(actor, 1)
                                   if f.room and f.room != actor[0].room), None))
    for i, frame in enumerate(actor[tick-1:], tick):
        if not frame.patrol or frame.goal != change["chosen"]:
            break
        if endpoint(frame) == change["chosen"]:
            result["atNewPath"] = i
            break
    return result


def screen(rows):
    """Same decision test, now with a fresh reference and a matched rerun in each block."""
    expected = [(i, j) for i in range(4) for j in range(16)]
    if [(r["worker"], r["slot"]) for r in rows] != expected:
        raise ValueError("Incomplete decision blocks")
    cases, drift, repeats = {}, {}, []
    for row in rows:
        i = row["worker"]
        j, index = divmod(row["slot"], 4)
        order = ("repeat", "goal", "exit")
        if i >= 2:
            order = order[::-1]
        mode = "base" if not index else order[(index-1+2*i+j)%3]
        arm = mode if mode in ("goal", "exit") else "original"
        seed = 22200+4*i+j
        if row["mode"] != mode or row["seed"] != seed:
            raise ValueError("Changed reference or rerun order")
        data = duet.choice_case(row, (i+j)%4, arm, build=BUILDS["gait"], staged=True)
        t = row["tracks"][0]
        data["actors"] = motion(t, staged=True)
        group = cases.setdefault(seed, {})
        original = group.get("original")
        data["timing"] = release(t, original["timing"]["after"] if original else None)
        data["sort"] = gait(t, original["sort"]["after"] if original else None)
        if mode == "base":
            reference = t
        elif mode == "repeat":
            comparison = paired(reference, t, original, data)
            repeats.append(comparison)
            drift[seed] = comparison["drift"]
        elif data["change"]:
            end = data["change"]["tick"]-1
            data["samePrefix"] = t["frames"][:end] == reference["frames"][:end]
            data["handover"] = handover(t, data["change"])
        group["original" if mode == "base" else mode] = data
    output = duet.score_choices(cases, drift)
    output["repeats"] = summarize(repeats)
    for arm in ("goal", "exit"):
        decision = output["tests"][arm]
        decision["expand"] = decision["promote"] and output["againstRepeat"][arm]["net"] > 0
        matched = [len(g[arm]["rooms"])-len(g["original"]["rooms"]) for g in cases.values()
                   if g[arm].get("samePrefix")]
        decision.update(samePrefix=len(matched), samePrefixNet=sum(matched))
    return output


def replay():
    results = {}
    with ZipFile(ARCHIVE) as archive:
        duet.verify_archive(archive, BUILDS)
        for batch in (*BUILDS, "screen"):
            rows = list(map(json.loads, archive.open(batch+".jsonl")))
            result = screen(rows) if batch == "screen" else report(rows, batch)
            if duet.serialize(result) != archive.read(batch+"-report.json"):
                raise ValueError(f"Replayed report differs for {batch}")
            results[batch] = result
    return results


if __name__ == "__main__":
    from argparse import ArgumentParser
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, nargs="+", default=[12], help="Coverage prefixes (1–12)")
    parser.add_argument("--dwell", type=int, default=15, help="Minimum consecutive frames in each room")
    parser.add_argument("--seed", type=int, help="Show the per-pair drift for one recorded opening")
    args = parser.parse_args()
    if not 1 <= args.dwell <= 720 or any(not 1 <= s <= 12 for s in args.seconds):
        parser.error("Expected 1–12 seconds and 1–720 frames")
    started = monotonic()
    reports = replay()
    for name in BUILDS:
        trial = reports[name]
        print(name, trial["stats"])
        for label, data in trial["summary"].items():
            for mode, metrics in data.items():
                print(label, mode, metrics)
    result = reports["screen"]
    print("screen controls", result["repeats"])
    for arm in ("goal", "exit"):
        print(arm, result["tests"][arm], "net vs repeat", result["againstRepeat"][arm]["net"])
    for seconds in args.seconds:
        print(seconds, "seconds,", args.dwell, "frames", duet.prefix_totals(result["cases"], seconds, args.dwell))
    if args.seed is not None:
        found = False
        for name, data in reports.items():
            if args.seed in data["cases"]:
                print(name, args.seed, data["comparisons" if name in BUILDS else "drift"][args.seed])
                found = True
        if not found:
            parser.error("Opening not in the archive")
    print(f"Offline opening replay took {monotonic()-started:.2f} seconds.")
