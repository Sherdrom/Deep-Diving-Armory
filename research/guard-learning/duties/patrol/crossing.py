"""Audit paired first-leg navigation and native arrivals, with no running server."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
from statistics import median
from time import monotonic
from zipfile import ZipFile
import json

from patrol.quiet_reset import changed_doors

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "archives/patrol-crossing-native.zip"
MAP = "deep_meet_on_the_battleground"
DIGEST = "5b55f2705c9aa28e77a5f9b5fe53b943c487fb5412a9a5d1397f55ece17336e8"
BUILDS = {"long": "aacbb2bc159523f16e5cb4f1066d1090acb4c4c232280226a7934b10b41720a4",
          "distance": "16e5a1e4c26c331e7e825aaec2ffc2f5ada6a4868e06141c83688238548bb92e"}
# Native starting hull, waypoint, first adjacent destination, waypoint coordinates.
ROUTES = {"far": (126, 1231, 128, -605, -223), "near": (126, 1245, 128, 895, -223),
          "control": (371, 1176, 124, 1943, 289)}
OFFSETS = {"long": (-17, 6, 17, -6, 12, -12, 2, -2), "distance": (15, -9, -15, 9, -4, 4, 19, -19)}
ARMS = {"long": ("stock", "progress", "open"), "distance": ("progress", "distance")}


def schedule(batch, worker, slot):
    route = (worker+slot) % 3
    repeat = worker+4*(slot//3)
    seed = (21500 if batch == "long" else 21540)+3*repeat+route
    arms = ARMS[batch]
    if (repeat+route) % 2:
        arms = arms[::-1]
    shift = (repeat+route) % 3 if batch == "long" else 0
    return list(ROUTES)[route], seed, OFFSETS[batch][repeat], arms[shift:]+arms[:shift]


def check_reuse(row):
    baseline = row["before"]
    resets, tracks = row["resets"], row["tracks"]
    if (baseline["chars"] or len(resets)+1 != len(tracks) or row["load"] <= 0 or
            row["wall"] < row["load"]+sum(t["seconds"] for t in tracks)+sum(a["elapsed"] for a in resets)):
        raise ValueError("Invalid scene, segment count or timing")
    for previous, reset, following in zip(tracks, resets, tracks[1:]):
        checks = reset["checks"]
        if (not reset["ready"] or not 2 <= len(checks) <= 12 or checks[-2:] != [baseline]*2 or
                any([a, b] == [baseline]*2 for a, b in zip(checks, checks[1:-1])) or
                reset["frames"] != 10*len(checks) or reset["elapsed"] <= 0 or
                following["start"] < previous["stop"]+reset["frames"]/60-.004 or
                reset["closed"] and not any(c["chars"] == 0 and changed_doors(baseline, c) == reset["closed"]
                                             for c in checks)):
            raise ValueError("Reused a scene without two matching checks")


def measure(t, key, dx, batch, *, route=None, spawn_height=(6,10)):
    origin, _, target, x, y = ROUTES[key] if route is None else route
    frames, arm, actor = t["frames"], t["arm"], t["actor"]
    if (len(frames) != 720 or any(len(f) != (22 if batch == "long" else 26) for f in frames)
            or abs(t["stop"]-t["start"]-12) >= .004 or t["seconds"] <= 0 or t["pages"] < 1 or
            f"after={origin} " not in t["spawn"] or "role=hunter " not in t["duty"] or
            f"DDAFIRST actor={actor} start={origin} goal={target} budget={arm}" not in t["goal"]):
        raise ValueError("Unverified start or duration")
    if (frames[0][0] != origin or abs(frames[0][1]-x-dx) > 2 or not y+spawn_height[0] <= frames[0][2] <= y+spawn_height[1]
            or [f[0] for f in frames[29::30]] != t["states"]):
        raise ValueError("Mismatched starting point or native hull samples")
    start = next((i for i, f in enumerate(frames) if f[18]), None)
    stop = next((i for i, f in enumerate(frames) if f[18] in (2, 3)), None)
    if (start is None or stop is None or start >= stop or abs(stop-start-frames[stop][20]) > 1 or
            any(f[18] != 1 or f[3] != target for f in frames[start:stop]) or
            any(f[18:21] != frames[stop][18:21] for f in frames[stop:])):
        raise ValueError("Incomplete first-leg decision history")
    confirmed = frames[stop][18] == 2
    first = next((i for i, f in enumerate(frames) if f[0] == target), None)
    if confirmed and (first is None or first > stop+1 or frames[stop][0] != target):
        raise ValueError("Controller confirmed without entering the target")
    extra, age = frames[stop][19:21]
    if (extra not in ((0, 2, 4) if arm == "progress" else (0,)) or
            not confirmed and (arm == "open" or arm in ("progress", "stock") and not 300+extra*60 <= age <= 318+extra*60)):
        raise ValueError("Unexpected first-leg deadline")
    limit = None
    if arm == "distance":
        # Remaining, limit in frames, exit reason, extension actually used.
        valid = next((f for f in frames[start:stop+1] if f[22] >= 0), None)
        limit, reason, used = frames[stop][23:26]
        if (not 300 <= limit <= 720 or reason not in range(4) or (reason == 0) != confirmed or
                used not in (0, 1) or used and limit == 300 or
                valid is not None and abs(limit-max(300, min(720, valid[20]+105+60*valid[22]/235))) > 2):
            raise ValueError("Distance estimate or expiry reason does not match")
    active = frames[start:stop+1]
    return dict(confirmed=confirmed, first=None if first is None else first+1,
                later=first is not None and first > stop and not confirmed,
                start=start+1, stop=stop+1, age=age, extra=extra, limit=limit,
                down=min(f[2] for f in active), climb=sum(f[7] for f in active),
                timedExit=frames[stop][3] if not confirmed else None)


def report(rows, batch):
    if [(r["worker"], r["slot"]) for r in rows] != [(i, j) for i in range(4) for j in range(6)]:
        raise ValueError("Incomplete or reordered blocks")
    records = {}
    cold, warm = [], []
    for row in rows:
        key, seed, dx, arms = schedule(batch, row["worker"], row["slot"])
        tracks = row["tracks"]
        if ((row["key"], row["seed"], row["dx"]) != (key, seed, dx) or row["layoutHash"] != DIGEST
                or row["build"] != BUILDS[batch] or tuple(t["arm"] for t in tracks) != arms or seed in records):
            raise ValueError("Opening, build or treatment order changed")
        # Inspect the first physics tick, after the spawn callback. Vertical settling
        # can move both actors by four units. Do not allow a different paired start.
        if any(max(t["frames"][0][k] for t in tracks)-min(t["frames"][0][k] for t in tracks)>1 for k in (1, 2)):
            raise ValueError("Different paired starts")
        check_reuse(row)
        records[seed] = (key, {t["arm"]: measure(t, key, dx, batch) for t in tracks})
        cold.append(row["load"]+tracks[0]["seconds"])
        warm.extend(a["elapsed"]+t["seconds"] for a, t in zip(row["resets"], tracks[1:]))
    result = dict(loadFirst=round(median(cold), 3), resetNext=round(median(warm), 3),
                  rounds=len(cold), repeats=len(warm), groups={})
    for key in ROUTES:
        sets = [data for route, data in records.values() if route == key]
        group = result["groups"][key] = {}
        for arm in ARMS[batch]:
            values = [d[arm] for d in sets]
            arrivals = [d["first"] for d in values if d["confirmed"]]
            group[arm] = dict(confirmed=len(arrivals), late=sum(d["later"] for d in values),
                              first=arrivals, medianSeconds=round(median(arrivals)/60, 3) if arrivals else None,
                              descent=sum(d["down"] < -420 and d["climb"] > 0 for d in values),
                              timeout=[d["age"] for d in values if not d["confirmed"]],
                              extensions=dict(Counter(d["extra"] for d in values)),
                              limits=[d["limit"] for d in values if d["limit"] is not None])
        control, test = ("stock", "open") if batch == "long" else ("progress", "distance")
        group["gained"] = [seed for seed, (k, d) in records.items()
                           if k == key and d[test]["confirmed"] and not d[control]["confirmed"]]
        group["lost"] = [seed for seed, (k, d) in records.items()
                         if k == key and d[control]["confirmed"] and not d[test]["confirmed"]]
    far = result["groups"]["far"]
    result["passed"] = (far[test]["confirmed"] >= 6 and len(far["gained"])-len(far["lost"]) >= 4 and
                        all(result["groups"][k][test]["confirmed"] >= result["groups"][k][control]["confirmed"]
                            for k in ("near", "control")))
    return result


def serialize(data):
    return (json.dumps(data, indent=2, sort_keys=True)+"\n").encode()


TASK_BUILD = "9a16831acd82ede537f87222c7c5f476b833a4435d291e8f2a075342b2dc02bc"
TASK_ARMS = ("patrol", "distance", "uniform")


def events(row):
    """Kind 0 permits more time. The stock arm logs eligibility but never waits."""
    if not len(row["budgets"]) == len(row["turns"]) == len(row["survey"]):
        raise ValueError("Missing budget frames")
    seen, pending, counts = set(), {}, {}
    result = []
    for slot, readings in enumerate(row["budgets"]):
        if set(readings) != set(row["turns"][slot]):
            raise ValueError("Deadline event missing for an actor")
        for actor, raw in readings.items():
            count, text = raw.split(":")
            changes = text.split(";") if text else []
            if int(count) != counts.get(actor, 0)+len(changes):
                raise ValueError("Lost or duplicated deadline event")
            counts[actor] = int(count)
            for event in changes:
                leg, room, goal, age, limit, remaining, kind = map(int, event.split(","))
                if (leg < 1 or not room or not goal or (room == goal) != (kind == 4) or age < 300
                        or not 300 <= limit <= 720 or remaining < -1 or kind not in range(5)
                        or kind == 0 and age > limit or kind == 1 and age < limit
                        or kind == 2 and remaining != -1):
                    raise ValueError("Inconsistent deadline state")
                key = actor, leg
                if key in pending:
                    prior = pending.pop(key)
                    if (kind == 0 or prior["goal"] != goal or prior["limit"] != limit or age < prior["age"]):
                        raise ValueError("Invalid post-extension decision")
                elif kind == 4 or key in seen:
                    raise ValueError("Unmatched arrival or duplicate expiry")
                seen.add(key)
                entry = dict(at=30*slot, actor=int(actor), leg=leg, room=room, goal=goal, age=age,
                             limit=limit, remaining=remaining, kind=kind)
                if kind == 0 and row["arm"] != "patrol":
                    pending[key] = entry
                result.append(entry)
    return result, len(pending)


def compare(pairs, arm, reference):
    from math import comb
    plus = [n for n, d in pairs.items() if d[arm]["win"] > d[reference]["win"]]
    minus = [n for n, d in pairs.items() if d[arm]["win"] < d[reference]["win"]]
    k = len(plus)+len(minus)
    prob = min(1., 2*sum(comb(k, i) for i in range(min(len(plus), len(minus))+1))/2**k)
    return dict(gained=plus, lost=minus, p=prob,
                gainedActive=[n for n in plus if pairs[n][arm]["used"]],
                lostActive=[n for n in minus if pairs[n][arm]["used"]])


def report_conflicts(row):
    """Count only new movement requests with the same fresh report on both actors."""
    from station.survey import samples
    from patrol.station_draws import mobile
    result = []
    for tick, state, nav, prior in samples(row):
        reports, goals = set(), []
        for actor in map(str, row["ids"][:2]):
            a = nav.get(actor)
            if (not a or not mobile(state[actor]) or not a.accepted or a.cue != "Report" or a.age >= 120
                    or not a.clue or a.clue != a.last_report or state[actor]["hull"] == a.clue
                    or a.action != "Patrol" or not a.patrol or a.patrol == a.clue
                    or actor not in prior or a.seeks <= prior[actor].seeks or a.issued != a.patrol):
                continue
            reports.add(a.clue)
            goals.append(a.patrol)
        if len(goals) == 2 and len(reports) == 1:
            room, = reports
            # Judge-only comparison after recording the actors' own observations.
            occupied = any(mobile(state[str(k)]) and state[str(k)]["hull"] == room for k in row["entrants"])
            result.append(dict(frame=tick, reported=room, goals=goals, occupied=occupied))
    return result


def tasks(rows):
    from station.survey import choices, describe
    groups, maps = {}, {}
    for row in rows:
        seed, arm = row["seed"], row["arm"]
        name = row["fixture"]["layout"]
        if (arm not in TASK_ARMS or row["build"] != TASK_BUILD or
                arm in groups.setdefault(seed, {}) or name != maps.setdefault(seed, name)):
            raise ValueError("Unexpected task build, arm or pairing")
        # All three use exactly the stock exit tie-break.
        turns = list(choices(dict(row, arm="patrol")))
        observations = [describe(row, guest)["first"] for guest in (0, 1)]
        decisions, unresolved = events(row)
        eligible = sum(d["kind"] == 0 for d in decisions)
        groups[seed][arm] = dict(end=row["end"], win=int(row["end"] in ("withdraw", "wipe")),
                                 turns=len(turns), eligible=eligible, used=eligible if arm != "patrol" else 0,
                                 arrived=sum(d["kind"] == 4 for d in decisions), pending=unresolved,
                                 tracked=int("tracked" in observations[1]), events=decisions,
                                 first=observations, conflicts=report_conflicts(row))
    if (set(groups) != set(range(21600, 21616)) or any(set(g) != set(TASK_ARMS) for g in groups.values())
            or Counter(maps.values()) != {MAP: 8, "deep_close_combat_4": 8}):
        raise ValueError("Expected 16 complete triples across both station layouts")

    def totals(pairs):
        return {arm: dict(wins=sum(d[arm]["win"] for d in pairs.values()),
                          active=[n for n, d in pairs.items() if d[arm]["used"]],
                          **{label: sum(d[arm][label] for d in pairs.values())
                             for label in ("eligible", "used", "arrived", "pending", "tracked")})
                for arm in TASK_ARMS}

    by_map = {m: totals({n: g for n, g in groups.items() if maps[n] == m}) for m in sorted(set(maps.values()))}
    total = totals(groups)
    tests = {}
    for arm, other in (("distance", "uniform"), ("uniform", "distance")):
        trial = compare(groups, arm, "patrol")
        trial["passed"] = (total[arm]["wins"] >= total["patrol"]["wins"]+2 and
                           total[arm]["wins"] >= total[other]["wins"] and bool(trial["gainedActive"]) and
                           all(m[arm]["wins"] >= m["patrol"]["wins"] for m in by_map.values()))
        tests[arm] = trial
    return dict(total=total, byMap=by_map, tests=tests,
                distanceVsUniform=compare(groups, "distance", "uniform"), cases=groups)


def fixed_deadlines(rows, seconds):
    """Prefix-only inference. No extrapolation past the first changed decision."""
    from math import isfinite
    if any(not isfinite(v) or v <= 0 or v > 12 for v in seconds):
        raise ValueError("Use finite positive deadlines up to the observed 12 seconds")
    report(rows, "long")
    # Age is logged on attempted timeout checks and rounded to a frame. The
    # arrival branch runs before the expiry test, so use the last prior check.
    last_checks = {k: [] for k in ROUTES}
    for row in rows:
        trace, = (t["frames"] for t in row["tracks"] if t["arm"] == "open")
        if trace[-1][18] != 2:
            raise ValueError("No complete unbounded first leg for deadline comparison")
        last_checks[row["key"]].append(max(f[20] for f in trace if f[18] == 1))
    return {f"{v:g}": {key: [sum(age+.5 <= v*60 for age in ages),
                             sum(age-.5 <= v*60 for age in ages)]
                       for key, ages in last_checks.items()} for v in seconds}


def replay(seconds):
    import subprocess
    import sys
    from tempfile import TemporaryDirectory
    if not __debug__:
        raise RuntimeError("Enable assertions for the archived game referee")
    if sha256((ROOT.parents[2]/"sub"/(MAP+".sub")).read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Authored map changed")
    with ZipFile(ARCHIVE) as z:
        for name, digest in {**BUILDS, "budget": TASK_BUILD}.items():
            if sha256(z.read("test/"+name+"-server.dll")).hexdigest() != digest:
                raise ValueError("Archive build changed")
        for batch in BUILDS:
            rows = list(map(json.loads, z.open(batch+".jsonl")))
            result = report(rows, batch)
            if serialize(result) != z.read(batch+"-report.json"):
                raise ValueError("First-leg report drift")
            print(batch, result["rounds"], "rounds,", result["repeats"], "reused segments")
            for key, group in result["groups"].items():
                print(key, *(f"{a}={group[a]['confirmed']}/8" for a in ARMS[batch]))
            if batch == "long":
                for limit, counts in fixed_deadlines(rows, seconds).items():
                    print(limit+"s", "prefix bounds", counts)
        with TemporaryDirectory(prefix="dda-crossing-audit-") as work:
            # Use the original mission verifier, fixtures and startup checks in
            # addition to replaying the deadline decisions and paired statistics.
            work = Path(work)
            with ZipFile(ROOT/"archives/crew-opposition-native.zip") as crew:
                crew.extractall(work/"crew")
            with ZipFile(ROOT/"archives/patrol-clock-native.zip") as clock:
                clock.extract("clock_trials.py", work)
            for filename in ("budget_trials.py", "budget-server.dll", "budget.jsonl",
                             "direction_trials.py", "survey_trials.py"):
                source = filename if filename == "budget.jsonl" else "test/"+filename
                (work/filename).write_bytes(z.read(source))
            subprocess.run([sys.executable, "-B", ROOT/"archives/legacy_imports.py", work/"imports"],
                           check=True, stdout=subprocess.DEVNULL)
            data = subprocess.check_output([sys.executable, "-B", work/"budget_trials.py", ROOT,
                                            "report", work/"budget.jsonl"], cwd=ROOT)
            if data != z.read("budget-report.json"):
                raise ValueError("Station task replay drift")
            summary = json.loads(data)
            print("station 48 rounds", summary["total"])
            print("paired changes", summary["tests"])


if __name__ == "__main__":
    from argparse import ArgumentParser
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", nargs="+", type=float, default=[5, 9, 10, 11, 12],
                        help="Compare fixed timeouts on the same recorded first-leg prefixes")
    started = monotonic()
    replay(parser.parse_args().seconds)
    print(f"Offline crossing replay took {monotonic()-started:.2f} seconds.")
