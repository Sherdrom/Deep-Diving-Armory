"""Reconstruct the original item hashes and audit private two-actor scene resets."""
from argparse import ArgumentParser
from base64 import b64decode
from hashlib import sha256
import json
from math import isfinite
from time import monotonic
from zipfile import ZipFile

from patrol import duet, native_projection, quiet_reset

ARCHIVE = duet.ROOT/"archives/patrol-scene-roster.zip"
BUILDS = {
    "roster": "63ddffc0e83b4106784bfa685291f02c7604c5313eca9c2cdaf335300a480634",
    "reference": "620ed536c6f487da3a80429e6ce3ddc0ce0786f1ab6a6c6154a5e2c98f5c328e",
}


def inventory(part, references):
    """Rebuild each digest from an initial bit set and independently recorded deltas."""
    obs = part["observations"]
    bits = b64decode(obs[0]["initial"], validate=True)
    baseline = {8*i+j for i, n in enumerate(bits) for j in range(8) if n & (1 << j)}
    if (not baseline or min(baseline) < 1 or max(baseline) > 65535 or
            obs[0]["scene"] != part["before"] or obs[0]["phase"] != "empty" or
            obs[0]["added"] or obs[0]["lost"]):
        raise ValueError("Inconsistent initial roster")
    for index, o in enumerate(obs):
        added, lost, away = (set(o[k]) for k in ("added", "lost", "away"))
        if (not isfinite(o["time"]) or bool(o["initial"]) != (index == 0) or
                not lost <= baseline or not away <= lost or added & baseline or
                any(not 0 < k <= 65535 for k in added) or
                any(o[k] != sorted(set(o[k])) for k in ("added", "lost", "away"))):
            raise ValueError("Invalid per-step roster differences")
        contents = ",".join(map(str, sorted(baseline - lost | added)))
        if sha256(contents.encode()).hexdigest().upper() != o["scene"]["items"]:
            raise ValueError("Roster digest does not match recorded changes")
        if references:
            if (o["original"] not in (0, 1) or o["original"] and lost or
                    index == 0 and not o["original"] or o["extra"] and
                    (not o["original"] or added != {o["extra"]} or not index or
                     obs[index-1]["added"] != o["added"] or o["scene"]["chars"])):
                raise ValueError("Invalid object reference proof")
    return obs


def schedule(obs, phases, start):
    if len(obs) != len(phases):
        raise ValueError("Missing scene sample")
    for o, (phase, frames) in zip(obs, phases):
        start += frames / 60
        if o["phase"] != phase or abs(o["time"]-start) > .004:
            raise ValueError("Incorrect scene sample phase or tick")


def clean(part, track, references):
    """Check the ordinary reset first, then any extra work before accepting reuse."""
    reset, before = part["reset"], part["before"]
    obs = [o for o in part["observations"] if o["phase"] == "reset"]
    checks = reset["checks"]
    schedule(obs, [("reset", 0)]+[("reset", 10)]*len(checks), track["stop"])
    if obs[0]["scene"]["chars"] != 2 or [o["scene"] for o in obs[1:]] != checks:
        raise ValueError("Different actor count or reset observations")
    matches = [i for i in range(1, len(checks)) if checks[i-1] == checks[i] == before]
    old = reset["old"] if references else reset["ready"]
    changed = next((quiet_reset.changed_doors(before, s) for s in checks
                    if not s["chars"] and quiet_reset.changed_doors(before, s)), [])
    if (not 2 <= len(checks) <= 12 or reset["frames"] != 10*len(checks) or
            not 0 < reset["elapsed"] < float("inf") or reset["closed"] != changed or
            (matches != [len(checks)-1] if old else bool(matches) or len(checks) != 12)):
        raise ValueError("Unverified ordinary cleanup")
    if not references:
        return
    ready = old and all(o["original"] for o in obs[-2:])
    extra = obs[-1]["extra"]
    permitted = (not old and extra and all(
        o["original"] and o["added"] == [extra] and not o["lost"] and
        dict(o["scene"], items=before["items"]) == before for o in obs[-2:]))
    again = [o for o in part["observations"] if o["phase"] == "verify"]
    if reset["queued"] != ([extra] if permitted else []):
        raise ValueError("Missing proof of a unique new, unattached object")
    if permitted:
        valid = [o["scene"] == before and o["original"] for o in again]
        pairs = [i for i in range(1, len(again)) if valid[i-1] and valid[i]]
        if (not 2 <= len(again) <= 12 or
                (pairs != [len(again)-1] if pairs else len(again) != 12)):
            raise ValueError("Missing repeated confirmation after removal")
        ready = bool(pairs)
    elif again:
        raise ValueError("Unexpected second cleanup")
    if bool(ready) != reset["ready"]:
        raise ValueError("Reuse does not match object and scene checks")


def diagnose(rows):
    if len(rows) != 8:
        raise ValueError("Incomplete roster series")
    results = []
    for index, row in enumerate(rows):
        i, j = divmod(index, 2)
        k = (i+j) % 4
        if (row["worker"], row["slot"], row["seed"]) != (i, j, 24000+index):
            raise ValueError("Wrong roster series order")
        duet.check_scene(dict(row, resets=[]), BUILDS["roster"], k)
        t, = row["tracks"]
        native_projection.track_result(t, duet.STARTS[k][1], "base", None)
        obs = inventory(row, False)
        reset = row["reset"]
        spawn = [o for o in obs if o["phase"] == "spawn"]
        if (not spawn or spawn[-1]["scene"]["chars"] != 2 or
                abs(spawn[-1]["time"]-t["start"]) > .004 or
                any(o["scene"]["chars"] != 2 for o in obs if o["phase"] == "walk")):
            raise ValueError("Inconsistent staging or missing pair")
        schedule(obs[1:], [("spawn", 2)]*len(spawn)+[("walk", 30)]*24+
                 [("reset", 0)]+[("reset", 10)]*len(reset["checks"])+
                 ([("late", 60)]*10 if not reset["ready"] else []), obs[0]["time"])
        clean(row, t, False)
        last = obs[-1]["added"]
        results.append(dict(seed=row["seed"], key=row["key"], ready=reset["ready"],
                            frames=reset["frames"], samples=len(obs), extra=last,
                            lostEver=sorted({v for o in obs for v in o["lost"]}),
                            recycled=sorted(set(last) & set(t["ids"])),
                            first=[next(o["phase"] for o in obs if v in o["added"]) for v in last],
                            persistent=all(o["added"] == last for o in obs if o["phase"] == "late")
                            and obs[-1]["scene"] == reset["checks"][-1]))
    return results


def check_pair(row, k, timers, build=BUILDS["reference"]):
    tracks, runs = row["tracks"], row["rounds"]
    if (len(tracks) != 2 or len(runs) not in (1, 2) or
            row["load"] != sum(p["load"] for p in runs) or
            not 0 <= row["wall"]-sum(p["wall"] for p in runs) < .1):
        raise ValueError("Missing track or reload cost")
    reset = runs[0]["reset"]
    if (bool(reset) != (row["mode"] == "reuse") or
            (len(runs) == 1) != bool(reset and reset["ready"])):
        raise ValueError("Missing fallback after failed cleanup")
    for index, part in enumerate(runs):
        r = part["reset"]
        if (part["index"] != index or part["count"] != 3-len(runs) or r and index or
                min(part["empty"], part["ending"]) <= 0):
            raise ValueError("Unexpected segment order")
        group = tracks[index:index+part["count"]]
        duet.check_scene(dict(row, **part, tracks=group, resets=[]), build, k)
        obs = inventory(part, True)
        if not 0 < group[0]["start"]-obs[0]["time"] < 2:
            raise ValueError("Invalid spawn interval")
        cost = sum(part[t] for t in ("load", "empty", "ending")) + sum(t["seconds"] for t in group)
        if r:
            again = sum(o["phase"] == "verify" for o in obs)
            schedule(obs[1:], [("reset", 0)]+[("reset", 10)]*len(r["checks"])+
                     [("verify", 10)]*again, group[0]["stop"])
            clean(part, group[0], True)
            if len(group) == 2 and not 0 < group[1]["start"]-obs[-1]["time"] < 2:
                raise ValueError("Second start preceded the checks")
            cost += r["elapsed"]
        elif len(obs) != 1:
            raise ValueError("Unexpected checks during fresh load")
        if not 0 <= part["wall"]-cost < 1:
            raise ValueError("Unaccounted wall time")
    outcomes = []
    for t in tracks:
        result, timers = native_projection.track_result(t, duet.STARTS[k][1], "base", timers)
        outcomes.append(result)
    a, b = outcomes
    return dict(seed=row["seed"], key=row["key"], wall=row["wall"], loads=len(runs),
                old=bool(reset and reset["old"]), ready=bool(reset and reset["ready"]),
                queued=bool(reset and reset["queued"]), sameFirst=a["first"] == b["first"],
                sameSet=a["covered"] == b["covered"],
                deviation=abs(len(a["covered"])-len(b["covered"])),
                covered=[a["covered"], b["covered"]]), timers


def protocol():
    for i in range(4):
        order = ("reuse", "fresh") if i % 2 == 0 else ("fresh", "reuse")
        for j in range(2):
            for m, mode in enumerate(order):
                yield i, 2*j+m, 24020+2*i+j, (i+j) % 4, mode


def compare(cases):
    stats = {}
    for mode in ("fresh", "reuse"):
        group = [g[mode] for g in cases]
        stats[mode] = {key: sum(r[key] for r in group) for key in
                       ("loads", "wall", "old", "ready", "queued", "sameFirst", "sameSet", "deviation")}
    a, b = stats["fresh"], stats["reuse"]
    return dict(**stats, saved=a["wall"]-b["wall"], fraction=1-b["wall"]/a["wall"],
                faster=sum(g["fresh"]["wall"] > g["reuse"]["wall"] for g in cases),
                stable=b["sameFirst"] >= a["sameFirst"] and b["sameSet"] >= a["sameSet"] and
                       b["deviation"] <= a["deviation"])


def pairs(rows):
    if len(rows) != 16:
        raise ValueError("Missing paired opening")
    timers, cases = {}, {}
    for row, (worker, slot, seed, k, mode) in zip(rows, protocol()):
        if (row["worker"], row["slot"], row["seed"], row["mode"]) != (worker, slot, seed, mode):
            raise ValueError("Changed order of paired openings")
        record, timers[seed] = check_pair(row, k, timers.get(seed))
        cases.setdefault(seed, {})[mode] = record
    maps = {key: compare([g for g in cases.values() if g["fresh"]["key"] == key]) for key in "AB"}
    overall = compare(list(cases.values()))
    passed = overall["stable"] and all(m["saved"] > 0 for m in maps.values())
    return dict(maps=maps, overall=overall, passed=passed), cases


def load(name):
    with ZipFile(ARCHIVE) as z:
        duet.verify_archive(z, BUILDS)
        rows = list(map(json.loads, z.open(name+".jsonl")))
        report, cases = pairs(rows) if name == "reference" else (diagnose(rows), {})
        if duet.serialize(report) != z.read(name+"-report.json"):
            raise ValueError("Changed scene audit report")
        return rows, report, cases


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--diagnose", action="store_true")
    options.add_argument("--details", action="store_true")
    args = parser.parse_args()
    start = monotonic()
    _, report, cases = load("roster" if args.diagnose else "reference")
    print(json.dumps(cases if args.details else report))
    print("seconds", round(monotonic()-start, 3))
