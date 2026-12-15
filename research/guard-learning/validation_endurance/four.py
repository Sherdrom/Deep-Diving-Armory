"""Offline audit of two *independent* 25-pair endurance chains."""
import argparse
from collections import defaultdict
import heapq
from itertools import groupby
import json
import math
from pathlib import Path
import re
import sys
import zipfile

if __package__:
    from . import audit
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import audit

check, fields = audit.check, audit.fields
CAP = 25
PUBLICATION = "d16036959e45b8dff9cd570c904ad2f9548f252bb48d28e99abd2f2ed1f4efe0"
CLOCK_TOL = 0.100   # Reject inconsistent clock witnesses. Never shift the recorded mono.
RSS_SKEW = 0.250    # Diagnostic only. No carry-forward beyond this window.


def sweep(lanes, begin, end):
    """Measure half-open intervals on one clock. Simultaneous edges form one change."""
    check(len(lanes) == 4 and begin < end, "four lanes and envelope")
    edges = defaultdict(int, {begin: 0, end: 0})
    lane_seconds = []
    for lane in lanes:
        prior = begin
        for start, stop in lane:
            check(prior <= start < stop <= end, "play order or envelope")
            edges[start] += 1
            edges[stop] -= 1
            prior = stop
        lane_seconds.append(math.fsum(t-s for s, t in lane))
    active, last = 0, begin
    buckets = [[] for _ in range(5)]
    full = []
    for t, change in sorted(edges.items()):
        buckets[active].append(t-last)
        if active == 4:
            if full and full[-1][1] == last:
                full[-1][1] = t
            else:
                full.append([last, t])
        active += change
        check(0 <= active <= 4, "concurrency")
        last = t
    seconds = list(map(math.fsum, buckets))
    check(active == 0, "open interval")
    audit.near(math.fsum(seconds), end-begin, "wall conservation")
    audit.near(math.fsum(i*s for i, s in enumerate(seconds)), math.fsum(lane_seconds),
               "worker time conservation")
    return dict(begin=begin, end=end, span_s=end-begin, secondsByCount=seconds,
                fractionByCount=[s/(end-begin) for s in seconds], laneSeconds=lane_seconds,
                allFour_s=seconds[4], any_s=math.fsum(seconds[1:]), fullIntervals=len(full),
                longestFull=max(full, key=lambda x: x[1]-x[0], default=None))


def rss_join(series, begin, end):
    """As-of sums of individual RSS samples, never add host.account combined values."""
    latest, best, count = {}, None, 0

    def tagged(i, samples):
        return ((t, i, value) for t, value in samples if begin <= t < end)

    rows = heapq.merge(*(tagged(i, s) for i, s in enumerate(series)))
    for t, changes in groupby(rows, key=lambda r: r[0]):
        for _, i, rss in changes:
            latest[i] = (t, rss)
        if len(latest) != 4:
            continue
        skew = t-min(x[0] for x in latest.values())
        if skew > RSS_SKEW:
            continue
        count += 1
        total = sum(x[1] for x in latest.values())
        if best is None or total > best["bytes"]:
            best = dict(bytes=total, spread_s=skew, samples=[latest[j] for j in range(4)])
    return dict(maxSkew_s=RSS_SKEW, eligibleSnapshots=count, peak=best)


def samples_for(obs, worker, offset):
    pid = worker["pid"]
    check(type(pid) is int and pid > 0, "PID")
    fields(obs, "observed", pid=pid, waitPid=pid, exit=0, gone=True, maxRSSBytes=worker["peakRSS"])
    start, made, stop = worker["start"], worker["created"], worker["reaped"]
    check(start <= made < stop <= worker["finish"], "lifetime")
    birth = obs["birth"]/1e6 - offset
    check(start-CLOCK_TOL <= birth <= made+CLOCK_TOL, "birth/complete clock")
    rows = []
    for s in obs["samples"]:
        if s["kind"] != "live":
            continue
        fields(s, "RSS owner", pid=pid, birth=obs["birth"], ip=0, children=0)
        t, rss = s["rssAt"], s["rss"]
        check(start <= t <= stop and (not rows or rows[-1][0] < t), "RSS sample clock")
        check(type(rss) is int and rss >= 0, "RSS bytes")
        rows.append((t, rss))
    check(rows and worker["peakRSS"] > 0, "missing RSS evidence")
    return rows


def read_group(path, pin, cap=CAP):
    """The smaller caps are for regression tests of this adapter only."""
    with path.open("rb") as f:
        check(audit.digest(f) == pin, "external archive SHA256")
        f.seek(0)
        with zipfile.ZipFile(f) as z:
            src = audit.Evidence(z)
            result = audit.report(src, cap, "endurance/1", "PASS_PRIVATE_ENDURANCE",
                                  "isolated-endurance", None, None)
            study, done = src.obj("pending/study"), src.obj("complete")
            run = study["run"]
            check(re.fullmatch(r"en[0-9a-f]{12}", run), "run id")
            fields(study, "publication", batch=348, publication=PUBLICATION, opening=27255,
                   domain="endurance/1/"+run, groups=[["a", "b"]], holdout=False)
            fields(src.obj("claim"), "claim", run=run)
            window = src.obj("window")
            offset = done["at"] - done["end"]
            samples = [samples_for(src.obj("output/"+s+"/observed"), result["workers"][s],
                                   offset) for s in audit.SLOTS]
            return dict(audit=result, samples=samples, pin=pin, offset=offset, run=run,
                        window=(window["begin"], window["end"]), complete=(done["begin"], done["end"]),
                        privateID=src.obj("hot/result")["id"])


def chain(group, cap=CAP):
    r = group["audit"]
    fields(r, "incomplete group", status="TIMING_AND_BOUNDARIES_MATCH",
           sourceStatus="PASS_PRIVATE_ENDURANCE", schema="endurance/1",
           scope="isolated-endurance", cap=cap, deltaReceipts=2*cap, switches=2*(cap-1),
           domain="endurance/1/"+group["run"])
    pairs, c = r["pairs"], r["cycles"]
    check(len(pairs) == cap and len(group["samples"]) == 2, "pair count")
    fields(c, "cycle count", games=2*cap, privateUpdates=cap)
    fork = pairs[0]["parent"]
    fields(fork, "private parent", step=219, model=audit.MODEL)
    check(fork["state"] != audit.PARENT, "not forked")
    previous = fork
    for i, p in enumerate(pairs, 1):
        check(p["pair"] == i and p["parent"] == previous and p["child"]["step"] == 219+i,
              f"broken private chain {i}")
        previous = p["child"]
    check(r["head"] == previous and previous["cursor"]-fork["cursor"] ==
          r["consumed"]+r["retired"], "chain boundary")
    start, end = group["window"]
    left, right = group["complete"]
    check(left <= start < end <= right and right-left <= audit.TOTAL_25, "window bounds")
    lanes, workers, games = [], {}, []
    for j, slot in enumerate(audit.SLOTS):
        w = r["workers"][slot]
        check(start <= w["start"] <= w["created"] < w["reaped"] <= w["finish"] <= end,
              "worker outside window")
        series = [p["slots"][slot] for p in pairs]
        for i, g in enumerate(series):
            fields(g, "lane", pid=w["pid"], domain=r["domain"], step=219+i,
                   pending=0, live=0)
            check(w["created"] <= g["clock"]["stage"] < g["clock"]["life_endpoint"]
                  <= w["reaped"], "stage outside worker")
        games.extend(g["game"] for g in series)
        lanes.append([(g["clock"]["stage"], g["clock"]["life_endpoint"]) for g in series])
        workers[slot] = dict(pid=w["pid"], created=w["created"], reaped=w["reaped"],
                             cleanRounds=len(series), stoppedCallbacks=sum(g["stopped"] for g in series),
                             liveAtClear=sum(g["live"] for g in series),
                             pendingAfter=sum(g["pending"] for g in series),
                             reapedAndDeleted=True, wait4PeakBytes=w["peakRSS"],
                             liveSamples=len(group["samples"][j]),
                             clearHeapPeakBytes=max(g["clearMemory"]["heap"] for g in series),
                             clearRSSPeakBytes=max(g["clearMemory"]["rss"] for g in series))
    totals = {k: c[k] for k in ("games", "privateUpdates", "frames", "multi", "valid", "early")}
    totals.update({k: r[k] for k in ("switches", "consumed", "retired", "checks", "warnings")})
    summary = dict(archiveSHA256=group["pin"], request=r["request"], receiptSHA256=r["receiptSHA256"],
                   domain=r["domain"], privateID=group["privateID"], fork=fork, head=r["head"],
                   complete=group["complete"], window=group["window"], totals=totals,
                   workers=workers, groupSampledPeakBytes=r["sampledCombinedPeak"],
                   sumOfWait4PeaksBytes=r["sumOfPeaks"])
    return summary, lanes, games


def envelope(intervals):
    start = min(a for a, b in intervals)
    end = max(b for a, b in intervals)
    lo = max(a for a, b in intervals)
    hi = min(b for a, b in intervals)
    check(lo < hi, "no common window or PID lifetime")
    return dict(begin=start, end=end, span_s=end-start, intersection=[lo, hi],
                intersection_s=hi-lo)


def combine(first, second, work, elapsed, same_clock):
    check(same_clock is True, "common monotonic clock not confirmed")
    gap = abs(first["offset"]-second["offset"])
    check(gap <= CLOCK_TOL, "inconsistent complete clocks")
    a, lanes_a, games_a = chain(first)
    b, lanes_b, games_b = chain(second)
    for key in ("archiveSHA256", "request", "receiptSHA256", "domain", "privateID"):
        check(a[key] != b[key], "duplicate "+key)
    check(a["fork"]["state"] != b["fork"]["state"] and
          (a["head"]["cursor"] <= b["fork"]["cursor"] or
           b["head"]["cursor"] <= a["fork"]["cursor"]), "shared fork or overlapping reservations")
    check(len(set(games_a+games_b)) == 4*CAP, "duplicate game")
    workers = [r["workers"][s] for r in (a, b) for s in audit.SLOTS]
    check(len({w["pid"] for w in workers}) == 4, "duplicate PID")
    window = envelope([a["window"], b["window"]])
    run = envelope([a["complete"], b["complete"]])
    life = envelope([(w["created"], w["reaped"]) for w in workers])
    check(math.isfinite(work) and math.isfinite(elapsed) and elapsed >= work >= run["span_s"],
          "external work or elapsed time")
    play = sweep(lanes_a+lanes_b, window["begin"], window["end"])
    check(play["allFour_s"] <= life["intersection_s"]+1e-5, "play outside common lifetime")
    rss = rss_join(first["samples"]+second["samples"], *life["intersection"])
    totals = {k: a["totals"][k]+b["totals"][k] for k in a["totals"]}
    fields(totals, "total", games=100, privateUpdates=50, switches=96)
    totals.update(officialUpdates=0, cleanRounds=sum(w["cleanRounds"] for w in workers),
                  reapedProcesses=len(workers))
    rates = {k: audit.throughput(t, totals["games"], totals["multi"], totals["frames"])
             for k, t in (("window", window["span_s"]), ("run", run["span_s"]),
                          ("work", work), ("elapsed", elapsed))}
    return dict(status="FOUR_BOUNDARIES_MATCH", groups={"A": a, "B": b}, totals=totals,
                publicParent=dict(step=219, model=audit.MODEL, state=audit.PARENT,
                                  cursor=12441, publication=PUBLICATION),
                commonClockAttested=True, completeOffsetDifference_s=gap,
                window=window, run=run, createdToReap=life, play=play,
                fourWayPlayObserved=play["allFour_s"] > 0,
                laneOrder=["A.a", "A.b", "B.a", "B.b"], nearTimeRSS=rss,
                sumOfWait4PeaksBytes=sum(w["wait4PeakBytes"] for w in workers),
                rates=rates, externalGap_s=elapsed-work)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("a", type=Path)
    parser.add_argument("b", type=Path)
    parser.add_argument("--sha-a", required=True)
    parser.add_argument("--sha-b", required=True)
    parser.add_argument("--work-seconds", type=float, required=True,
                        help="one wall clock for six joint phases, excluding gaps")
    parser.add_argument("--elapsed-seconds", type=float, required=True,
                        help="whole joint elapsed wall including gaps")
    parser.add_argument("--same-clock", action="store_true",
                        help="operator attests both runs share one host boot and monotonic clock")
    args = parser.parse_args(argv)
    where = "inputs"
    try:
        check(args.same_clock, "common monotonic clock not confirmed")
        check(args.sha_a != args.sha_b, "duplicate archive SHA256")
        groups = []
        for where, path, pin in (("A", args.a, args.sha_a), ("B", args.b, args.sha_b)):
            groups.append(read_group(path, pin))
        where = "joint"
        result = combine(*groups, args.work_seconds, args.elapsed_seconds, args.same_clock)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (OSError, ValueError, TypeError, KeyError, IndexError, ArithmeticError,
            AttributeError, zipfile.BadZipFile, EOFError, RuntimeError) as exc:
        print(json.dumps(dict(status="BLOCKED", stage=where, firstDifference=str(exc))),
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
