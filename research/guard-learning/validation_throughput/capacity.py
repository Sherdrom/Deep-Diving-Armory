"""Read-only wall-clock accounting for the signed 25-wave resident run."""
import argparse
import hashlib
import json
import math
import statistics
import zipfile
from pathlib import Path

LIBRARY = Path.home() / "Library/Application Support/Deep-Diving-Armory/ResearchArchives"
SOURCE = "resident-100verified-20261215-d16036959e45.zip"
PIN = "f9513a652a0abe31ce7f8f578ae205beafd5ea3f14e9bad51fd79e075a6abed5"
N = 25
MEAN = statistics.mean


def require(ok, label):
    if not ok:
        raise ValueError(label)


def equal(a, b, label, tolerance=1e-5):
    require(abs(a - b) <= tolerance, f"{label}: {a} != {b}")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def checked(root, name, pin):
    path = root / name
    require(Path(name).name == name and not path.is_symlink() and path.is_file(), name)
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for piece in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(piece)
    require(h.hexdigest() == pin, "digest " + name)
    return path


def inventory(entries):
    # Count distinct files. Multiple links outside the allowlist add no bytes.
    seen = set()
    sizes = {}
    allocated = linked = 0
    for kind, stat in entries:
        identity = (stat.st_dev, stat.st_ino)
        if identity in seen:
            continue
        seen.add(identity)
        linked += stat.st_nlink > 1
        sizes[kind] = sizes.get(kind, 0) + stat.st_size
        allocated += stat.st_blocks * 512
    logical = sum(sizes.values())
    return dict(files=len(seen), multi_link_files=linked, bytes_by_kind=sizes,
                logical_bytes=logical, stat_blocks_bytes=allocated,
                same_mix_MiB={str(g): logical * g / 100 / 2**20 for g in (1000, 10000, 20000)})


def spread(values):
    ordered = sorted(values)
    return dict(n=len(ordered), min=ordered[0], median=statistics.median(ordered),
                p90=ordered[math.ceil(.90 * len(ordered)) - 1],
                p95=ordered[math.ceil(.95 * len(ordered)) - 1],
                max=ordered[-1], mean=MEAN(ordered))


def split(intervals):
    """Durations over [earliest start, latest end), not sums of worker times."""
    (a, b), (c, d) = intervals
    require(a <= b and c <= d, "inverted interval")
    both = max(0, min(b, d) - max(a, c))
    solo = b - a + d - c - 2 * both
    return both, solo, max(0, max(a, c) - min(b, d))


def parts(steps, cap, fixed, variable):
    """Fixed per cold wave plus variable per accepted pair, rounding UP waves."""
    require(type(steps) is int and steps > 0 and type(cap) is int and cap > 0
            and fixed >= 0 and variable > 0, "invalid cost")
    waves = (steps + cap - 1) // cap
    return dict(waves=waves, games=2 * steps, updates=steps,
                hours=(fixed * waves + variable * steps) / 3600)


def scenario(wall, fixed, cap):
    # 50 observed updates over 25 cold waves. One update consumes a pair.
    start = fixed / N
    variable = (wall - fixed) / (2 * N)
    seconds = start + cap * variable
    targets = (500, 5000, 1000, 10000)
    return dict(cap=cap, full_wave_s=seconds, games_h=7200 * cap / seconds,
                updates_h=3600 * cap / seconds,
                targets=[parts(n, cap, start, variable) for n in targets])


def ledger(path):
    with zipfile.ZipFile(path) as z:
        sums = {name: pin for pin, name in
                (line.split("  ", 1) for line in z.read("SHA256SUMS").decode().splitlines())}

        def get(key):
            name = key + ".json"
            data = z.read(name)
            require(sha(data) == sums[name], name)
            return json.loads(data)

        t, s, c, a, p, v, progress = map(get, (
            "timing", "startup", "clearance", "account", "plan", "verified", "progress"))
    require(all(doc["status"] == "MATCH" for doc in (s, c, a, v)), "accounting")
    require(progress["phase"] == "COMPLETE" and progress["pending"] is None, "incomplete")
    require(all(len(x) == N for x in (progress["history"], t["waves"], t["pairTiming"],
                                       s["waves"], c["archives"])), "wave count")
    require(len(a["segments"]) == 1 and a["segments"][0]["archives"] == c["archives"],
            "archive list")
    require(progress["id"] == sums["plan.json"] and
            all(d["plan"] == progress["id"] for d in (t, s, c, v)) and
            all(d["grant"] == progress["grant"] for d in (t, s, c)), "identity")
    require((p["batches"], p["pairsPerWindow"], p["topology"]["maxParallel"],
             p["topology"]["maxGamesPerProcess"]) == (25, 2, 2, 2), "topology")
    require(a["first"] == p["parent"] and a["final"] == progress["parent"] and
            a["final"]["step"] - a["first"]["step"] == a["updates"] ==
            v["updates"] == c["totals"]["updates"] == 50, "steps")
    require(a["attempted"] == a["accepted"] == v["accepted"] == c["totals"]["games"]
            == len(c["episodes"]) == 100 and a["rejected"] == 0, "accepted")
    wall = progress["changed"] - progress["started"]
    for q in (t["seconds"], c["seconds"], a["active"], a["elapsed"],
              v["seconds"], sum(t["stages"].values())):
        equal(q, wall, "wall")
    return t, s, c, a, progress


def wave(path, h, phase, startup, pair, episodes):
    # Only the timing/protocol metadata of the pinned wave is decoded.
    with zipfile.ZipFile(path) as z:
        def get(name):
            return json.loads(z.read("evidence/run/" + name + ".json"))

        window = get("window")
        slots = get("wave-a-b/signed")["members"]
        equal(get("pending/request")["buildSeconds"], phase["build"], "build")
        require(len(slots) == 2 and slots[0]["pid"] != slots[1]["pid"], "members")
        start, ready, reap, finish, cpu = [], [], [], [], []
        releases = [[], []]
        for k, lane in enumerate("ab"):
            prefix = "output/" + lane + "/"
            member = slots[k]
            worker = startup["workers"][lane]
            obs = get(prefix + "observed")
            done = get(prefix + "finish")
            join = get(prefix + "cold-join")["workers"][lane]
            require(member["status"] == "PASS" and member["pid"] == worker["pid"] ==
                    obs["pid"] == join["pid"] == done["pid"] and obs["exit"] == 0 and
                    obs["gone"] and done["deleted"], "worker " + lane)
            start.append(obs["started"])
            ready.append(join["ready"])
            reap.append(obs["reapedAt"])
            finish.append(done["at"])
            cpu.append(obs["systemCPU"])
            equal(start[k], worker["start"], "spawn")
            equal(ready[k] - start[k], worker["initSeconds"], "ready")
            require(len(member["intervals"]) == len(member["stage"]) == 2, "rounds")
            for j in range(2):
                releases[j].append(get(prefix + "release" + str(j))["sent"])
                info, ep = member["stage"][j], episodes[2 * k + j]
                require((info["key"], member["pid"], j, info["frames"]) ==
                        (ep["game"], ep["pid"], ep["roundIndex"], ep["frames"]),
                        "clearance round")
                equal(info["advance"], ep["play"], "advance")
                equal(info["setup"], ep["load"], "setup")
                require(0 <= info["mapLoad"] <= info["setup"], "load clock")
                begin, end = member["intervals"][j]
                # Local stopwatch slightly encloses the recorded stage/end instants.
                equal(end - begin, info["advance"], "worker clock", .001)

    begin, end = window["begin"], window["end"]
    duration = h["ended"] - h["began"]
    equal(duration, startup["seconds"], "startup wall")
    equal(duration, sum(phase.values()), "wave sum")
    equal(h["ended"] - h["sealed"], phase["verificationAndPublish"], "signature")
    equal(h["sealed"] - h["began"] - (end - begin) - phase["build"],
          phase["otherBeforeSeal"], "unassigned before seal")
    equal(start[1] - start[0], startup["stagger"], "stagger")
    last = begin
    detail = {"preSpawn": start[0] - begin, "stagger": start[1] - start[0],
              "toBothReady": max(ready) - start[1],
              "readyToBind": begin + phase["firstBind"] - max(ready)}
    play = 0
    for j, tag in enumerate(("first", "second")):
        intervals = [m["intervals"][j] for m in slots]
        first = min(left for left, _ in intervals)
        equal(first - last, phase[tag + "Bind"] + phase[tag + "Setup"], tag + " start")
        both, solo, gap = split(intervals)
        for key, value in zip(("Both", "Solo", "Between"), (both, solo, gap)):
            equal(value, phase[tag + key], tag + key)
        play += both + solo
        last = max(right for _, right in intervals)
        cleanup_key = "cleanup" if j == 0 else "secondCleanup"
        retention = max(stop + pair["slots"][lane][cleanup_key]
                        for (_, stop), lane in zip(intervals, "ab"))
        sent = max(releases[j])
        detail[tag + "ToRetention"] = retention - last
        detail[tag + "ToRelease"] = sent - retention
        if j == 0:
            detail["releaseToBind"] = last + phase["secondBind"] - sent
        else:
            detail["releaseToReap"] = max(reap) - sent
            detail["reapToFinish"] = max(finish) - max(reap)
            detail["finishToWindowEnd"] = end - max(finish)
    equal(end - last, phase["afterFinal"], "tail")
    require(min(detail.values()) >= 0 and min(phase.values()) >= 0, "clock order")
    equal(sum(detail.values()), phase["firstBind"] + phase["secondBind"] +
          phase["afterFinal"], "subdivision")
    require(h["frames"] == sum(ep["frames"] for ep in episodes), "frame count")
    return dict(seconds=duration, frames=h["frames"], anyPlay=play, stages=phase,
                detail=detail, init=[r - b for r, b in zip(ready, start)], systemCPU=cpu,
                mapLoad=[[stage["mapLoad"] for stage in m["stage"]] for m in slots],
                peakSampled=startup["peakSampled"], pair=pair)


def projections(wall, st, any_play):
    # Both models retain build/review work unless explicitly amortised.
    first = st["firstBind"]
    # Replace a cold wave boundary by an observed middle boundary, using
    # secondSetup for warm starts. This is an assumption, not a lower bound.
    reusable = (first + st["firstSetup"] - st["secondSetup"] +
                st["afterFinal"] - st["secondBind"] + st["build"])
    caps = (2, 4, 8)
    primary = [scenario(wall, first, n) for n in caps]
    cuts = {"firstBindOnlyLimit": first, "playTwiceAsFast": any_play / 2,
            "playInstant": any_play, "setupHalf": .5 * (st["firstSetup"] + st["secondSetup"]),
            "buildHalf": .5 * st["build"], "afterFinalHalf": .5 * st["afterFinal"],
            "verificationHalf": .5 * st["verificationAndPublish"]}
    limit = 2 * wall / N / 1.10
    return dict(firstBindOnly=primary, reuseBoundaryFixedSecondsPerWave=reusable / N,
                reuseBoundary=[scenario(wall, reusable, n) for n in caps],
                isolated_changes_games_h={k: 360000 / (wall - delta) for k, delta in cuts.items()},
                four_per_worker=dict(target_games_h=1.10 * 360000 / wall,
                                     target_max_s=limit, margin_s=limit - primary[1]["full_wave_s"]))


def audit(root, verbose=False):
    source = checked(root, SOURCE, PIN)
    t, s, c, a, prog = ledger(source)
    stats = [("summary", source.stat())]
    rows = []
    prev, prior_end = a["first"], prog["started"]
    for i, h in enumerate(prog["history"]):
        ref, child = c["archives"][i], h["child"]
        require(h["status"] == "PASS" and h["pairs"] == 2 and h["previous"] == prev["state"]
                and child["step"] == prev["step"] + 2 and h["start"] == prev["cursor"]
                and h["start"] + h["draws"] + h["retired"] == child["cursor"], "continuity")
        require(prior_end <= h["began"] <= h["prepared"] <= h["sealed"] <= h["ended"],
                "publication order")
        stem = f"{300 + 2*i:04}-{t['plan'][:16]}"
        require(ref["name"] == s["waves"][i]["name"] == f"resident-wave-{stem}.zip"
                and child["file"] == f"resident-finished-{stem}.json"
                and h["archive"] == dict(file=ref["name"], sha256=ref["sha256"]), "file binding")
        path = checked(root, ref["name"], ref["sha256"])
        publication = checked(root, child["file"], child["pin"])
        stats.extend([("wave", path.stat()), ("publication", publication.stat())])
        row = wave(path, h, t["waves"][i], s["waves"][i], t["pairTiming"][i],
                   c["episodes"][4*i:4*i+4])
        rows.append(dict(row, index=i+1, archive=ref["name"]))
        prev, prior_end = child, h["ended"]
    require(prior_end <= prog["changed"] and prev == a["final"], "last publication")
    wall, st, eps = a["elapsed"], t["stages"], c["episodes"]
    for key, value in st.items():
        if key != "outsideWaves":
            equal(sum(row["stages"][key] for row in rows), value, key)
    signed = sum(row["seconds"] for row in rows)
    equal(signed, a["signed"], "signed")
    equal(wall - signed, st["outsideWaves"], "outside")
    frames = sum(row["frames"] for row in rows)
    require(frames == a["frames"] == c["totals"]["frames"] and
            len({ep["game"] for ep in eps}) == 100 and
            sum(ep["frames"] < 5400 for ep in eps) == c["totals"]["early"], "games")
    require(sum(h["multi"] for h in prog["history"]) == c["totals"]["multi"] and
            sum(h["valid"] for h in prog["history"]) == a["valid"] == c["totals"]["valid"],
            "decision counts")
    play = sum(r["anyPlay"] for r in rows)
    both = st["firstBoth"] + st["secondBoth"]
    equal(play, t["anyPlay"], "union")
    equal(both, t["bothPlay"], "both")
    equal(wall - play, t["neitherPlay"], "neither")
    equal(360000 / wall, t["perHour"], "rate")
    full = [r for r in rows if r["frames"] == 4 * 5400]
    tail = max(rows, key=lambda r: r["seconds"])
    loads = [dict(setup=MEAN(ep["load"] for ep in eps[j::2]),
                  mapLoad=MEAN(slot[j] for r in rows for slot in r["mapLoad"]))
             for j in (0, 1)]
    long_slots = [eps[i:i+2] for i in range(0, len(eps), 2)
                  if eps[i]["frames"] == eps[i+1]["frames"] == 5400]
    lane_means = [{k: MEAN(pair[j][k] for pair in long_slots)
                   for k in ("play", "load", "cleanup")} for j in (0, 1)]
    stage_stats = {k: spread([r["stages"][k] for r in rows]) for k in (
        "firstBind", "firstSetup", "secondBind", "secondSetup", "afterFinal", "build",
        "otherBeforeSeal", "verificationAndPublish")}
    observed = dict(seconds=wall, games=a["accepted"], steps=a["updates"], frames=frames,
                    early=c["totals"]["early"], frames_s=frames / wall, games_h=360000 / wall,
                    updates_h=180000 / wall, multi=c["totals"]["multi"], valid=a["valid"],
                    multi_h=c["totals"]["multi"] * 3600 / wall, valid_h=a["valid"] * 3600 / wall,
                    peakSampledBytes=s["peakSampled"], minimumHeadroom_s=s["minHeadroom"],
                    maxWorkerStartupWait_s=s["maxPairWait"], signed_s=signed,
                    window_s=signed - sum(st[k] for k in (
                        "build", "otherBeforeSeal", "verificationAndPublish")),
                    phases_s=st, detail_s={k: sum(r["detail"][k] for r in rows)
                                           for k in rows[0]["detail"]},
                    play_s=dict(both=both, solo=play-both, neither=wall-play, union=play,
                                sumOfWorkers=play+both, workerTimers=sum(e["play"] for e in eps)),
                    wave_s=spread([r["seconds"] for r in rows]), phase_s=stage_stats,
                    fullWave_s=spread([r["seconds"] for r in full]),
                    fullSlotPairs=len(long_slots), fullSlotMeans_s=lane_means,
                    allSlotLoadMeans_s=loads, slowest=tail)
    what_if = projections(wall, st, play)
    if tail["frames"] == 21600:
        typical = observed["fullWave_s"]["median"]
        what_if["slowestAtFullMedian_games_h"] = 360000 / (wall - tail["seconds"] + typical)
    four = what_if["four_per_worker"]
    extra = stage_stats["secondBind"]["max"] - stage_stats["secondBind"]["median"]
    four["extraSlowTransition_s"] = extra
    four["withOneExtraSlowTransition_games_h"] = 28800 / (what_if["firstBindOnly"][1]["full_wave_s"] + extra)
    result = dict(source=SOURCE, sha256=PIN, plan=t["plan"], measured=observed,
                  storage=inventory(stats), hypothetical=what_if)
    if verbose:
        result["waves"] = rows
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, default=LIBRARY)
    parser.add_argument("--waves", action="store_true", help="include per-wave timing metadata")
    options = parser.parse_args()
    print(json.dumps(audit(options.library, options.waves), indent=2, allow_nan=False))
