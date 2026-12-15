"""Cross-check four-worker timing and resource witnesses without host access."""
import math
from collections import Counter

from validation_endurance import audit as old, streams as st
from validation_endurance.four import sweep
from validation_endurance.streams import check, fields
from validation_series.summary import key
from validation_sync4.ledger import CAP, LIMITS, SLOTS, WAVE


ADMISSION = {"preseal", "batch.before", "private.start", "private.ready", "intent",
             "host.before_open", "dispatch", "peer.account", "gate.send"}
RESOURCE = dict(cap=5, process=600, total=900, watch=565, load=177, gate=24, grace=5,
                disk=12 << 30, physical=12 << 30, one=1536 << 20, pairRSS=2560 << 20,
                rss=4 << 30, heap=512 << 20, growth=64 << 20,
                pressure="4e922531499faae19953d3b31d850bfd21c10ea2de7e6105bc6ed99a82b4a95e")


def pressure(level, at, site, since):
    check(type(level) is int and level in (1, 2, 4), "pressure flag")
    if level != 4:
        return ("normal" if level == 1 else "warning"), None
    start = at if since is None else since
    check(site not in ADMISSION and 0 <= at-start < RESOURCE["grace"], "critical pressure")
    return "critical-grace", start


def rss_limits(basis):
    sizes = [basis.get(str(i), {}).get("bytes") for i in range(4)]
    check(set(basis) <= {"0", "1", "2", "3"} and all(
        type(x["bytes"]) is int and 0 < x["bytes"] <= RESOURCE["one"] for x in basis.values()),
        "single RSS")
    pairs = [sum(pair) if None not in pair else None for pair in (sizes[:2], sizes[2:])]
    check(all(p is None or p <= RESOURCE["pairRSS"] for p in pairs), "pair RSS")
    check(sum(x["bytes"] for x in basis.values()) <= RESOURCE["rss"], "four RSS")
    return pairs


def resources(src, signed, jobs):
    ledger, tag = src.read(WAVE+"/ledger.json")
    fields(signed, "ledger", scope=WAVE, ledger=tag, checks=ledger["count"])
    counts, refs, peaks = Counter(), {}, {}
    prev, last = "0"*64, signed["begin"]
    warning = grace = peak = spread = 0
    minimum = since = None
    latest, retired, guarded = {}, {}, set()
    pair_peaks = [None, None]
    count_slots = [Counter() for _ in SLOTS]
    process_ids = [m["pid"] for m in signed["members"]]
    prefixes = {s: src.obj(f"output/{s}/resource-prefix") for s in SLOTS}
    service = 0.
    with src.z.open(old.ROOT+WAVE+"/resources.jsonl") as raw:
        tape = st.Tape(raw, "resources")
        for n in range(1, ledger["count"]+1):
            item = tape.next()
            fields(item, "ledger row", kind="guard")
            e = item["data"]
            i = e["ordinal"]
            check(type(i) is int and 0 <= i < 4 and e["pid"] in (None, process_ids[i]),
                  f"resource {n} ownership")
            fields(e, f"resource {n}", scope=WAVE, seq=n, previous=prev, errors={},
                   hit=[], injected=None, keys=jobs, game=jobs[i])
            fields(e["thresholds"], "resource thresholds", **RESOURCE)
            check(last <= e["begin"] <= e["at"] <= signed["end"], f"resource {n} time")
            service += e["at"]-e["begin"]
            status, since = pressure(e["raw"]["pressure"], e["at"], e["site"], since)
            check(e["decision"] == status and all(
                type(e["raw"][k]) is int and e["raw"][k] >= RESOURCE[k] for k in ("physical", "disk")
            ), f"resource {n} decision")
            prev, last = key(e), e["at"]
            site = e["site"]
            counts[site] += 1
            count_slots[i][site] += 1
            warning += e["decision"] == "warning"
            grace += e["decision"] == "critical-grace"
            disk = e["raw"]["disk"]
            minimum = disk if minimum is None else min(disk, minimum)
            if site == "sign.primary":
                fields(prefixes[SLOTS[i]], "resource prefix", count=n, digest=tape.mark()["sha256"],
                       size=tape.mark()["bytes"], last=prev)
                guarded.add(i)
            if site in ("host.account", "peer.account"):
                check(str(i) not in retired, "sample after reap")
                at = e["basis"][str(i)]["at"]
                check(at <= last, "future RSS")
                latest[str(i)] = dict(at=at, bytes=e["one"], pid=e["pid"])
            elif site == "wait4.peak":
                retired[str(i)] = dict(bytes=e["one"], pid=e["pid"])
                latest.pop(str(i), None)
            basis = retired if site == "wait4.peak" else latest
            total = sum(x["bytes"] for x in basis.values()) if basis else None
            check(basis == e["basis"] and total == e["combined"], "resource basis or sum")
            if site in ("dispatch", "host.before_sample"):
                refs[n] = e
            if site not in ("host.account", "peer.account", "wait4.peak", "gate.send"):
                continue
            if site != "gate.send":
                pair = rss_limits(basis)
                if site == "host.account":
                    for k, value in enumerate(pair):
                        if value is not None:
                            pair_peaks[k] = max(pair_peaks[k] or 0, value)
                fields(basis[str(e["ordinal"])], "resource owner", pid=e["pid"], bytes=e["one"])
                if site == "wait4.peak":
                    check(e["pid"] not in peaks, "repeat reap")
                    peaks[e["pid"]] = e["one"]
                    check(e["combined"] == sum(peaks.values()), "reap sum")
                if site == "host.account" and e["combined"] > peak:
                    peak = e["combined"]
                    spread = last-min(s["at"] for s in basis.values())
            refs[n] = e
        tape.finish()
        fields(ledger, "resource digest", digest=tape.mark()["sha256"], last=prev)
    check(len(peaks) == len(guarded) == 4 and counts["peer.account"] == 3 and
          counts["host.account"] <= LIMITS["combinedSamples"], "guard/reap/peer count")
    check(ledger["service"] >= service, "service time")
    for slot in count_slots:
        check(all(slot[k] == 1 for k in ADMISSION-{"peer.account", "preseal", "gate.send"} |
                  {"sign.primary", "batch.after", "host.before_release", "wait4.peak"}),
              "resource phase coverage")
    fields(signed, "resource totals", samplePeak=peak, peakSum=sum(peaks.values()), warning=warning,
           grace=grace, diskMin=minimum)
    return refs, dict(sites=dict(counts), samples=counts["host.account"], diskMinBytes=minimum,
                      wait4ByPid=peaks, sumOfPeaksBytes=sum(peaks.values()), warnings=warning,
                      sampledCombinedPeakBytes=peak, oldestAtPeak_s=spread, checks=ledger["count"],
                      pairSamplePeaksBytes=dict(zip(("ab", "cd"), pair_peaks)), grace=grace,
                      service_s=ledger["service"])


def peer_check(peer, refs, previous, worker, ordinal, gap):
    check(set(peer) == {"source", "sample", "recipient", "guard"}, "peer fields")
    source, target = previous["created"], worker["created"]
    check(peer["source"] == source and peer["recipient"] == target["job"], "peer source/recipient")
    fields(peer["sample"], "peer alive", pid=source["pid"], birth=previous["birth"],
           parent=previous["owner"], ip=0, children=0, code=0, exe=previous["exe"])
    check(peer["sample"]["state"] in (2, 3) and peer["sample"]["fds"] > 0, "peer state")
    guard = refs[peer["guard"]]
    fields(guard, "peer guard", site="peer.account", phase="peer", ordinal=ordinal-1, pid=source["pid"],
           game=source["job"], one=peer["sample"]["rss"])
    fields(guard["basis"][str(ordinal-1)], "peer time", at=peer["sample"]["at"])
    actual = target["at"]-source["at"]
    old.near(gap, actual, "launch gap")
    dispatch = [x for x in refs.values() if x["site"] == "dispatch" and x["ordinal"] == ordinal]
    check(len(dispatch) == 1 and actual >= 4 and source["at"]+4 <= peer["sample"]["at"]
          <= guard["at"] <= dispatch[0]["at"] <= target["at"] < previous["reaped"],
          "stagger or stale peer")
    return actual


def rendezvous(workers, joins, label):
    ready = {s: grant["own"] for s, grant in zip(SLOTS, joins)}
    at = [r["ready"] for r in ready.values()]
    check(len(ready) == len(workers) == len(joins) == 4 and
          all(g["own"]["pid"] == w["pid"] and g["join"]["workers"] == ready and
              g["join"]["at"] >= max(at) and (label == "cold" or g["join"]["at"] < min(at)+120)
              for w, g in zip(workers, joins)), label+" rendezvous")


def owners(src, signed, workers, refs, resource):
    check(len({w["pid"] for w in workers}) == 4, "PID reuse")
    check(len({w["nonce"] for w in workers}) == 4 and len({w["owner"] for w in workers}) == 1,
          "nonce reuse or owner mismatch")
    check(type(signed["launchGap"]) is list and len(signed["launchGap"]) == 3
          and "launchGaps" not in signed, "three launch gaps")
    src.directory(old.ROOT+WAVE+"/", r"peer[0-9]*\.json", [f"peer{i}.json" for i in (1, 2, 3)])
    gaps = [peer_check(src.obj(f"{WAVE}/peer{i}"), refs, workers[i-1], workers[i],
                       i, signed["launchGap"][i-1]) for i in (1, 2, 3)]
    live = set()
    for w in workers:
        check(signed["begin"] <= w["began"] < w["finish"] <= signed["end"]
              and w["peakRSS"] == resource["wait4ByPid"][w["pid"]], "resource lifetime")
        live.update(w.pop("sampleGuards"))
    check(live == {n for n, e in refs.items() if e["site"] == "host.account"}, "missing host sample")
    for e in refs.values():
        if e["site"] == "gate.send":
            continue
        for k, row in e["basis"].items():
            check(k in ("0", "1", "2", "3") and row["pid"] == workers[int(k)]["pid"],
                  "RSS basis PID")
    rendezvous(workers, [w["cold"] for w in workers], "cold")
    sends = set()
    for j in range(CAP):
        entries = [w["games"][j]["release"] for w in workers]
        rendezvous(workers, entries, f"clear {j}")
        check(max(e["begin"] for e in entries) <= min(e["sent"] for e in entries),
              "release before fourth decision")
        if j:
            check(max(w["games"][j-1]["mono"]["round_end"] for w in workers) <
                  min(w["games"][j]["mono"]["binding"] for w in workers),
                  "early next binding")
        sends.update(e["guard"] for e in entries)
    check(len(sends) == 20, "reused release guard")
    return gaps


SPANS = dict(setup=("binding", "stage"), mapLoad=("load", "loaded"),
             beforeMap=("binding", "load"), afterMap=("loaded", "stage"),
             advance=("stage", "life_endpoint"), clear=("life_endpoint", "clear"),
             diagnosis=("clear", "retention"), pairWait=("retention", "round_end"),
             gate=("round_end", "ack"))


def stage_intervals(workers, endpoints):
    a, b = endpoints
    out = []
    for w in workers:
        lane = []
        for g in w["games"]:
            x, y = g["mono"][a], g["mono"][b]
            check(x <= y, a+" after "+b)
            if x < y:
                lane.append((x, y))
        out.append(lane)
    return out


def active_intervals(workers, window):
    out = {}
    for name, endpoints in SPANS.items():
        s = sweep(stage_intervals(workers, endpoints), window["begin"], window["end"])
        s["workerSum_s"] = math.fsum(s["laneSeconds"])
        out[name] = s
    old.near(out["setup"]["workerSum_s"], math.fsum(
        out[k]["workerSum_s"] for k in ("beforeMap", "mapLoad", "afterMap")), "setup partition")
    return out


def timing(receipt, workers, batches, window, signed, complete, resource):
    measured = receipt["measurements"]
    fields(measured, "measurements", cap=CAP, processLimit=LIMITS["process"], totalLimit=LIMITS["total"],
           sampleLimit=LIMITS["perPidSamples"], combinedSampleLimit=LIMITS["combinedSamples"],
           samples=sum(w["samples"] for w in workers), pressureWarnings=resource["warnings"],
           sampledCombinedPeak=resource["sampledCombinedPeakBytes"], sumOfPeaks=resource["sumOfPeaksBytes"],
           launchGap=signed["launchGap"], frames=sum(g["frames"] for w in workers for g in w["games"]))
    check(len(measured["workers"]) == 4 and len(measured["pairs"]) == CAP, "measurement dimensions")
    old.near(complete["end"]-complete["begin"], measured["runSeconds"], "run time")
    old.near(window["end"]-window["begin"], receipt["runtime"], "window time")
    switches = []
    for s, w, group in zip(SLOTS, workers, measured["workers"]):
        fields(group, "time worker", slot=s, pid=w["pid"], sampleCount=w["samples"], peak=w["peakRSS"])
        check(len(group["games"]) == CAP, "measurement game count")
        w["lifecycle_s"] = dict(preparation=w["start"]-w["began"],
                                preBind=w["games"][0]["mono"]["binding"]-w["start"],
                                exit=w["reaped"]-w["games"][-1]["mono"]["final"],
                                cleanup=w["finish"]-w["reaped"], total=w["finish"]-w["began"])
        for k, duration in w["lifecycle_s"].items():
            old.near(group[k], duration, "lifecycle "+k)
        for i, (g, ref) in enumerate(zip(w["games"], group["games"])):
            ts, times = g["mono"], g["times_s"]
            tail = "final" if i == CAP-1 else "between"
            times.update(pairWait=ts["round_end"]-ts["retention"], postGate=ts[tail]-ts["ack"],
                         toBinding=ts["binding"]-g["previousBoundary"],
                         throughBoundary=ts[tail]-g["previousBoundary"])
            fields(ref, "game clock", game=g["game"], index=i, step=g["step"], frames=g["frames"],
                   retired=g["stopped"],
                   managedHeap=g["clearMemory"]["heap"], postGcRSS=g["clearMemory"]["rss"],
                   new=g["stats"]["new"], samples=g["sampleCount"], sampledPeak=g["sampledPeak"])
            for k in ("binding", "load", "loaded", "stage", "life_endpoint", "before_clear", "clear",
                      "retention", "round_end", "ack", tail+"_check", tail):
                check(ref["mono"][k] == ts[k] and ref["lines"][k] == g["lines"][k], "mono/line "+k)
            for k, duration in times.items():
                name = {"clear": "unloadAndGC", "retention": "diagnosis"}.get(k, k)
                old.near(ref[name], duration, "duration "+k)
            times.update(beforeMap=ts["load"]-ts["binding"], afterMap=ts["stage"]-ts["loaded"])
            if i:
                prev = w["games"][i-1]
                check(prev["step"]+1 == g["step"] and prev["state"] != g["state"], "switch identity")
                switches.append(dict(worker=s, pid=w["pid"], index=i,
                                     gap=ts["binding"]-prev["mono"]["round_end"]))
    check(len(switches) == len(receipt["switches"]) == 16, "16 switches")
    for ref, expected in zip(receipt["switches"], switches):
        fields(ref, "switch", **expected)
    stages = active_intervals(workers, window)
    overlaps = []
    for i, (batch, entry) in enumerate(zip(batches, measured["pairs"])):
        stamps = [w["games"][i]["mono"] for w in workers]
        full = max(0., min(t["life_endpoint"] for t in stamps)-max(t["stage"] for t in stamps))
        fields(entry, "batch clock", index=i, start=batch["parent"]["cursor"],
               next=batch["child"]["cursor"], step=219+i)
        old.near(entry["overlap"], full, "batch overlap")
        old.near(entry["verifyUpdateCommit"], batch["commit_s"], "commit time")
        old.near(entry["collected"], batch["collect_s"], "collect time")
        batch["allFourAdvance_s"] = full
        batch["envelope_s"] = {name: max(t[b] for t in stamps)-min(t[a] for t in stamps)
                               for name, (a, b) in SPANS.items()}
        overlaps.append(full)
    for v in (signed["overlap"], measured["overlap"], stages["advance"]["allFour_s"]):
        old.near(v, math.fsum(overlaps), "four-way overlap")
    return stages, switches
