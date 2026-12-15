"""Read-only long-wave diagnostics. No engine, optimizer, grant, or archive code."""
import argparse
import hashlib
import json
import math
import re
import sys
import zipfile
from contextlib import ExitStack
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from streams import Tape, canonical, check, decode, event_game, fields, open_tapes, runtime_game, sha
else:
    from .streams import Tape, canonical, check, decode, event_game, fields, open_tapes, runtime_game, sha

ROOT = "evidence/run/"
PARENT = "ed1941ef1ecc048314d64cee5c21f9b9f4351aca91bca5e33d15acf71cbd2393"
MODEL = "a4f838220c3c1df13d6622e856d9784f4bf8fd16bc4ab4cb4f4093c25294e91e"
SLOTS = ("a", "b")
PROCESS_25, TOTAL_25 = 1500, 2100
PER_PID_25 = 8*PROCESS_25 + 8*25 + 32


def near(x, y, label):
    check(abs(x-y) < 1e-5, label)


def digest(source):
    h = hashlib.sha256()
    for block in iter(lambda: source.read(1024*1024), b""):
        h.update(block)
    return h.hexdigest()


class Evidence:
    def __init__(self, z):
        self.z = z
        self.names = set(z.namelist())
        check(len(self.names) == len(z.infolist()), "ambiguous ZIP members")

    def read(self, path):
        raw = self.z.read(ROOT + path)
        return decode(raw), sha(raw)

    def obj(self, name):
        return self.read(name + ".json")[0]

    def directory(self, prefix, pattern, expected):
        found = {s[len(prefix):] for s in self.names if s.startswith(prefix)
                 and re.fullmatch(pattern, s[len(prefix):])}
        check(found == set(expected), f"numbered members {prefix}{pattern}")


def resources(src, signed):
    ledger, tag = src.read("wave-a-b/ledger.json")
    check(tag == signed["ledger"] and ledger["count"] == signed["checks"], "resource ledger")
    refs, peaks, sampled, warnings = {}, [], 0, 0
    with src.z.open(ROOT + "wave-a-b/resources.jsonl") as stream:
        tape = Tape(stream, "resources")
        for n in range(1, ledger["count"]+1):
            entry = tape.next()["data"]
            fields(entry, "resource", seq=n)
            warnings += entry["decision"] == "warning"
            if entry["site"] == "host.account":
                sampled = max(sampled, entry["combined"])
            if entry["site"] == "wait4.peak":
                peaks.append(entry["combined"])
            if entry["site"] == "gate.send":
                refs[n] = entry
        tape.finish()
        check(tape.mark()["sha256"] == ledger["digest"], "resource digest")
    check(len(peaks) == 2 and peaks[-1] == sum(m["peak"] for m in signed["members"]), "reap peaks")
    fields(signed, "pressure", samplePeak=sampled, peakSum=peaks[-1], warning=warnings)
    return refs


def live_sample(obs, number, at):
    samples = obs["samples"]
    check(type(number) is int and 1 <= number <= len(samples), "sample index")
    s = samples[number-1]
    fields(s, "sample", kind="live", pid=obs["pid"], ip=0, children=0)
    check(obs["stageSend"] <= s["at"] <= at < obs["hard"], "sample time")
    return s


def gate_check(i, game, obs, ev, rt, ack, gate, offer, prefix, frozen, decision, record, release):
    # gate.ready is not a canonical JSON encoding: the release cites its original bytes.
    fields(gate, "gate", index=i, episode=game, pid=obs["pid"], nonce=obs["nonce"],
           events=ev["sha256"], runtime=rt["sha256"])
    fields(prefix, "prefix", index=i, pid=obs["pid"], events=ev["sha256"], runtime=rt["sha256"],
           freeze=frozen, total=ev["lines"], beforeAck=True, offer=offer)
    fields(decision, "decision", index=i, job=game, offer=offer)
    fields(release, "release", offer=offer, record=record)
    fields(ack, "ack", index=i, offer=offer)


def delta_check(cuts, prefix, required):
    names = ("events", "runtime")
    if "delta" not in prefix:
        check(not required, "missing delta receipt")
        return False
    delta = prefix["delta"]
    check(type(delta) is dict and set(delta) == set(names), "delta streams")
    for name in names:
        cut = cuts[name]
        row = delta[name]
        check(type(row) is dict and set(row) == {"start", "end", "first", "rows"}, "delta format")
        fields(row, "delta." + name, start=cut["before"]["bytes"], end=cut["end"]["bytes"],
               first=cut["before"]["lines"], rows=cut["deltaLines"])
    return True


def handoff(src, base, obs, ref, i, game, table, decision, record, result, refs, require_delta):
    ts, lines, data, retention, cuts = result
    gate, offer = src.read(base + f"gate{i}.ready")
    prefix = src.obj(base + f"prefix{i}")
    release = src.obj(base + f"release{i}")
    join = src.obj(base + f"clear-join{i}")
    gate_check(i, game, obs, cuts["events"]["end"], cuts["runtime"]["end"], data["ack"],
               gate, offer, prefix, table["freeze"], decision, record, release)
    checked_delta = delta_check(cuts, prefix, require_delta)
    check(ts["retention"] <= join["at"] <= ts["round_end"] <= release["begin"]
          <= release["sent"] <= ts["ack"], "gate timing")
    live_sample(obs, join["sample"], join["at"])
    sample = live_sample(obs, release["sample"], release["sent"])
    guard = refs.get(release["guard"])
    check(guard is not None, "missing release resource")
    # Resource monitor identity remains the first job for the life of this PID.
    fields(guard, "release resource", phase=ref, pid=obs["pid"], game=table["keys"][0],
           ordinal=SLOTS.index(ref), errors={})
    check(release["begin"] <= sample["at"] <= guard["at"] <= release["sent"] and
          guard["seq"] >= sample["guard"], "release resource time")
    trace = src.obj(base + f"trace{i}")
    fields(trace, "trace", index=i, errors=0, start=lines["retention_start"],
           line=lines["retention"], confirmed=[])
    check(len(trace["targets"]) == 6*(i+1) and all(t["after"] is False for t in trace["targets"]),
          "trace reference")
    stamp = sha(f"{obs['pid']}:{obs['nonce']}:{game}".encode())
    own = dict(pid=obs["pid"], stamp=stamp, prefix=retention["sha256"], ready=ts["retention"])
    return dict(join=join, own=own, offer=offer, guard=release["guard"], deltaChecked=checked_delta,
                sample=release["sample"], begin=release["begin"], sent=release["sent"],
                releaseRecord=record, approval_s=ts["ack"]-ts["round_end"],
                checkToSend_s=release["sent"]-release["begin"])


def observed25(obs):
    check(0 < len(obs["samples"]) <= PER_PID_25, "25 per-PID sample budget")
    check(0 < obs["reapedAt"]-obs["began"] <= PROCESS_25, "25 process budget")


def worker(src, ref, req, member, refs, scope):
    slot = SLOTS.index(ref)
    n, table = req["cap"], req["table"][ref]
    base = "output/" + ref + "/"
    for stem in ("gate", "release", "prefix", "clear-join", "trace", "packet", "decision"):
        ext = "ready" if stem == "gate" else "json"
        src.directory(ROOT+base, stem+r"[0-9]+\."+ext, [f"{stem}{i}.{ext}" for i in range(n)])
    js = {}
    for key in ("jobs", "plan", "permit", "freeze"):
        obj, tag = src.read(base+key+".json")
        check(tag == table[key] == req["expected"][ref+"/"+key+".json"], ref+" "+key)
        js[key] = obj
    games = table["keys"]
    plan, jobs = js["plan"], js["jobs"]
    obs, result, finish = [src.obj(base+k) for k in ("observed", "result", "finish")]
    pid = obs["pid"]
    created = src.obj(base+"created")
    fields(created, "created", pid=pid, name=ref, job=games[0], freeze=table["freeze"])
    fields(js["freeze"], "freeze", keys=games, name=ref, plan=table["plan"],
           permit=table["permit"], jobs=table["jobs"])
    fields(plan, "plan", cap=n, authorized=False, scope=scope)
    fields(obs, "exit", waitPid=pid, exit=0, gone=True, maxRSSBytes=member["peak"])
    if n == 25:
        observed25(obs)
    fields(finish, "finish", pid=pid, deleted=True)
    fields(finish["absent"], "absence", pid=0, children=0)
    fields(result, "worker", pid=pid, status="PASS", exit=0, authorized=False, updates=0, deleted=True)
    fields(member, "signed", pid=pid, jobs=n, status="PASS")
    check(pid > 0 and not obs["fault"] and all(len(v) == n for v in (
        jobs, plan["jobs"], games, result["decisions"], member["intervals"], member["heaps"],
        member["counts"])), "worker size")
    group = []
    prior = obs["started"]
    with ExitStack() as stack:
        events, runtime, sides = open_tapes(stack, src.z, ROOT+base+"capture/")
        for i, game in enumerate(games):
            try:
                last = i == n-1
                job, planjob = jobs[i], plan["jobs"][i]
                fields(job, "deployment", episode=game)
                fields(planjob, "planjob", ordinal=i, episode=game, authorized=False, trainable=False,
                       arm="L", source=req["model"], scope=scope)
                pkt, tag = src.read(base+f"packet{i}.json")
                fields(pkt, "packet", game=game, slot=slot, index=i, step=219+i,
                       domain=planjob["stream"]["domain"])
                fields(planjob["stream"], "stream", slot=slot)
                check(sha(pkt["weights"].encode()) == pkt["model"], "packet weights")
                fields(decode(pkt["weights"]), "packet step", step=pkt["step"])
                decision, record = src.read(base+f"decision{i}.json")
                check(decision == result["decisions"][i] and member["counts"][i] == decision["stats"],
                      "worker decision")
                fields(decision["episodeData"], "episode", game=game, slot=slot,
                       model=pkt["model"], start=pkt["start"])
                ts, lines, d, votes, ids, retain, cut = event_game(
                    events, pid, i, last, game, pkt, tag, decision, job, planjob)
                if i == 0:
                    join = src.obj(base+"cold-join")
                    fields(join, "cold grant", packet=tag)
                    check(type(join["sample"]) is int and 1 <= join["sample"] <= len(obs["samples"]),
                          "cold sample")
                    sample = obs["samples"][join["sample"]-1]
                    fields(sample, "cold sample", pid=pid, kind="live")
                    check(sample["at"] <= join["at"] <= ts["binding"] <= obs["stageSend"] < obs["cold"],
                          "cold clock")
                    cold = dict(join=join, own=dict(pid=pid, prefix=d["coldPrefix"]["sha256"],
                                                   ready=ts["ready"]))
                fields(d["binding"], "release identity", permit=table["permit"], plan=table["plan"])
                rt, tables = runtime_game(runtime, sides, game, ids, votes, decision)
                cuts = dict(events=cut, runtime=rt, **tables)
                gate = handoff(src, base, obs, ref, i, game, table, decision, record,
                               (ts, lines, d, retain, cuts), refs, req["schema"] != "long-wave/1")
                end = ts["final" if last else "between"]
                check(prior <= ts["binding"] < end <= obs["reapedAt"] <= finish["at"],
                      "worker chronology")
                check(member["intervals"][i] == decision["interval"] and
                      member["heaps"][i] == d["clear"]["mem"]["heap"], "worker timings")
                samples = [s["rss"] for s in obs["samples"] if ts["binding"] <= s["at"] <= end]
                stats, ep = decision["stats"], decision["episodeData"]
                multi = sum(len(x["rows"]) > 1 for x in ep["requests"])
                times = dict(fromPrior_s=ts["binding"]-prior, setup_s=ts["stage"]-ts["binding"],
                             mapLoad_s=ts["loaded"]-ts["load"], play_s=ts["life_endpoint"]-ts["stage"],
                             clear_s=ts["clear"]-ts["life_endpoint"],
                             scriptUnload_s=ts["script_unloaded"]-ts["script_close"],
                             diagnosis_s=ts["retention"]-ts["clear"], wait_s=ts["round_end"]-ts["retention"],
                             gate_s=ts["ack"]-ts["round_end"], postAck_s=end-ts["ack"])
                group.append(dict(game=game, pid=pid, episode=ep, packetSHA=tag, state=pkt["state"],
                                  callbacks=stats["callbackRows"], model=pkt["model"],
                                  step=pkt["step"], domain=pkt["domain"], gate=gate, cuts=cuts,
                                  restored=stats["resumed"], freshIssued=stats["freshIssued"],
                                  freshFeedback=stats["freshFeedback"], closed=stats["closed"],
                                  retention=retain, lines=lines, clock=ts, times=times,
                                  frames=decision["firstEndpoint"], multi=multi, new=len(votes),
                                  valid=stats["valid"], cache=stats["cache"], feedback=stats["feedback"],
                                  clearMemory=d["clear"]["mem"], postAckMemory=d["final" if last else "between"]["mem"],
                                  sampledPeak=max(samples, default=None), cohorts=len(decision["cohorts"]),
                                  live=decision["guard"]["liveCount"], pending=decision["deferred"]["after"],
                                  stopped=decision["deferred"]["stopped"]))
                prior = end
            except (ValueError, KeyError, TypeError, IndexError) as exc:
                raise ValueError(f"{ref}[{i}] events:{events.lines} runtime:{runtime.lines} {exc}") from exc
        tails = {k: t.finish() for k, t in dict(events=events, runtime=runtime, **sides).items()}
        fields(result["handoff"]["tail"], "tail", done=events.lines, rows=runtime.lines,
               events=events.mark()["sha256"], runtime=runtime.mark()["sha256"])
    return dict(pid=pid, start=obs["started"], created=created["at"], reaped=obs["reapedAt"], finish=finish["at"],
                peakRSS=obs["maxRSSBytes"], cold=cold, streams=tails, games=group)


def counters(start, counts):
    check(type(start) is int and len(counts) == 2 and all(type(x) is int and x >= 0 for x in counts),
          "draw count")
    end = start + 2*max(counts)
    check(0 <= start <= end < 2**53, "unsafe counter")
    used = sorted(start + 2*k + i for i, n in enumerate(counts) for k in range(n))
    return end, used, sorted(set(range(start, end)).difference(used))


def join_check(pair):
    proof = {name: g["gate"]["own"] for name, g in zip(SLOTS, pair)}
    ready = [v["ready"] for v in proof.values()]
    for game in pair:
        join = game["gate"]["join"]
        check(join["workers"] == proof and min(ready) <= max(ready) <= join["at"] < min(ready)+120,
              "cleanup rendezvous")


def signal(multi, metrics):
    check(sum(multi) > 0, "NO_SIGNAL missing multi")
    check(metrics["updated"] is True and type(metrics["updates"]) is int and
          metrics["updates"] == 1 and metrics["status"] == "PASS",
          "NO_UPDATE private pair")


def checkpoint(child, parent, end):
    fields(child, "child", previous=parent["state"], step=parent["step"]+1, cursor=end, seed=110)
    fields(child["model"], "model", parent=parent["model"], step=child["step"])
    fields(child["optimizer"], "optimizer", momentum=0.5, rate=0.24, name="momentum-ascent/1")
    check(child["policy"] == sha(canonical(child["model"])), "child policy hash")
    for v in (child["model"]["theta"], child["velocity"]):
        check(len(v) == 64 and all(type(x) in (int, float) and math.isfinite(x) for x in v),
              "checkpoint shape")


def update(src, directory, i, pin, history, parent, games):
    def read(name):
        return src.read(directory + name + ".json")
    join_check(games)
    counts = [g["new"] for g in games]
    multi = [g["multi"] for g in games]
    if not sum(multi):
        raise ValueError("NO_SIGNAL missing multi")
    start = parent["cursor"]
    end, used, retired = counters(start, counts)
    names = [g["game"] for g in games]
    window, win_id = read("window")
    fields(window, "window", n=i, games=names, names=list(SLOTS), start=start, model=parent["model"],
           state=parent["state"], step=parent["step"])
    fields(read("reserved")[0], "reserve", index=i, request=pin, start=start, games=names,
           state=parent["state"], window=win_id)
    for slot, g in enumerate(games):
        check(g["state"] == parent["state"] and g["step"] == parent["step"], "packet state")
        fields(g["episode"], "packet lineage", model=parent["model"], start=start)
        check([r["counter"] for r in g["episode"]["requests"]] ==
              list(range(start+slot, start+slot+counts[slot]*2, 2)), "consumption")
    valid = sum(g["valid"] for g in games)
    inputs, input_id = read("input")
    fields(inputs, "paired inputs", packets=[g["packetSHA"] for g in games],
           decisions=[g["gate"]["releaseRecord"] for g in games],
           episodes=[g["episode"] for g in games], valid=valid)
    fields(read("consumed")[0], "consumed", window=win_id, inputs=input_id)
    met, metric_id = read("metrics")
    signal(multi, met)
    child, state_id = read("child")
    checkpoint(child, parent, end)
    new = dict(cursor=end, step=child["step"], state=state_id, model=child["policy"])
    fields(met, "metrics", parentState=parent["state"], parentModel=parent["model"], step=new["step"],
           start=start, next=end, multi=multi, counts=counts, draws=sum(counts), used=used,
           skipped=retired, denominator=2, childState=state_id, childModel=child["policy"])
    check(len(met["slots"]) == 2 and re.fullmatch("[a-f0-9]{64}", met["gradient"]), "metric slots")
    for s, g in enumerate(games):
        empty = sum(not rq["rows"] for rq in g["episode"]["requests"])
        fields(met["slots"][s], "metric slot", slot=s, game=g["game"], draws=counts[s],
               empty=empty, forced=counts[s]-multi[s]-empty,
               multi=multi[s], reward=g["episode"]["reward"])
    fields(history, "history", status="PASS", child=new, start=start, previous=parent["state"],
           batch=window["batch"], window=win_id, inputs=input_id, metrics=metric_id,
           draws=sum(counts), multi=sum(multi), retired=len(retired), valid=valid)
    check(history["began"] <= history["prepared"] <= history["sealed"] <= history["ended"], "commit clock")
    return new, dict(start=start, next=end, used=used, retired=retired, counts=counts, multi=multi,
                     parent=parent, child=new, gradientDigest=met["gradient"],
                     commit_s=history["ended"]-history["sealed"],
                     preparedToSeal_s=history["sealed"]-history["prepared"])


def throughput(seconds, games, multi, frames):
    check(math.isfinite(seconds) and seconds > 0, "duration")
    return dict(seconds=seconds, games=games, privateUpdates=games//2, frames=frames, multi=multi,
                gamesPerHour=3600*games/seconds, updatesPerHour=1800*games/seconds,
                framesPerSecond=frames/seconds, multiPerHour=3600*multi/seconds)


def phases(pair, end):
    ts = [g["clock"] for g in pair]
    left, right = sorted(t["stage"] for t in ts)
    early, late = sorted(t["life_endpoint"] for t in ts)
    bind = min(t["binding"] for t in ts)
    retained, offer, ack = (max(t[k] for t in ts) for k in ("retention", "round_end", "ack"))
    check(end >= min(t["ack"] for t in ts), "overlapping release cycles")
    overlap = max(0, early - right)
    gap = max(0, right - early)
    # Critical-path boundaries; the faster slot can clear while its peer plays.
    # A late ack can overlap its peer's next setup. Do not bill that part twice.
    split = dict(setup=left-bind, playBoth=overlap, playSolo=late-left-gap-overlap,
                 playGap=gap, toBothRetained=retained-late, toBothOffers=offer-retained,
                 toBothAck=min(end, ack)-offer, toNextBindingOrFinal=max(0, end-ack))
    check(min(split.values()) >= 0, "overlapping release cycles")
    near(sum(split.values()), end-bind, "pair wall")
    return split


def totals(segments):
    return {k: math.fsum(row[k] for row in segments) for k in segments[0]}


def band(group):
    stages = totals([row["stages_s"] for row in group])
    count = len(group)
    data = throughput(sum(stages.values()), 2*count, sum(sum(p["multi"]) for p in group),
                      sum(p["frames"] for p in group))
    data.update(firstPair=group[0]["pair"], lastPair=group[-1]["pair"], stages_s=stages,
                valid=sum(p["valid"] for p in group), early=sum(p["early"] for p in group),
                commit_s=sum(p["commit_s"] for p in group))
    data["work"] = work([g for p in group for g in p["slots"].values()])
    data["slots"] = {}
    for name in SLOTS:
        games = [p["slots"][name] for p in group]
        data["slots"][name] = dict(
            seconds=totals([g["times"] for g in games]),
            heap=[g["clearMemory"]["heap"] for g in games],
            rss=[g["clearMemory"]["rss"] for g in games],
            sampledPeak=max((g["sampledPeak"] for g in games if g["sampledPeak"] is not None),
                            default=None),
            stopped=sum(g["stopped"] for g in games))
    return data


def work(games):
    result = {}
    for name in ("events", "runtime"):
        cuts = [g["cuts"][name] for g in games]
        full = sum(c["end"]["lines"] for c in cuts)
        inc = sum(c["deltaLines"] for c in cuts)
        result[name] = dict(prefixRows=full, deltaRows=inc, repeatedRows=full-inc,
                            prefixBytes=sum(c["end"]["bytes"] for c in cuts),
                            deltaBytes=sum(c["deltaBytes"] for c in cuts))
    result["both"] = {k: result["events"][k]+result["runtime"][k] for k in result["events"]}
    return result


def limits25(study, state):
    fields(study["limits"], "25 limits", process=PROCESS_25, total=TOTAL_25,
           perPidSamples=PER_PID_25, combinedSamples=2*PER_PID_25)
    near(state["deadline"] - state["started"], TOTAL_25, "25 private deadline")
    check(state["started"] <= state["changed"] <= state["deadline"], "25 private end")


def verify_history(src, req, pin, receipt, workers, scope):
    n = req["cap"]
    result = src.obj("hot/result")
    key = result["id"]
    check(re.fullmatch("[a-f0-9]{64}", key), "private id")
    hot = "hot/" + key + "/"
    directories = {x.split("/")[4] for x in src.names if x.startswith(ROOT+"hot/") and
                   len(x.split("/")) > 5 and x.split("/")[4].startswith("batch-")}
    check(directories == {f"batch-{i+1:05d}" for i in range(n)} and
          all(x.startswith(ROOT+hot) for x in src.names if x.startswith(ROOT+"hot/") and
              "/batch-" in x), "private directories")
    plan, tag = src.read(hot+"plan.json")
    check(tag == key, "private plan digest")
    fields(plan, "private plan", release=pin, batches=n, scope=scope)
    state = src.obj(hot+"state")
    fields(state, "private state", id=key, phase="COMPLETE", pending=None)
    check(len(state["history"]) == len(receipt["batches"]) == n, "private history")
    parent = plan["parent"]
    study, study_pin = src.read("pending/study.json")
    fork, fork_pin = src.read("pending/fork.json")
    fields(study, "study", parent=PARENT, model=MODEL, step=219, seed=110, cap=n, games=2*n,
           scope=scope, engineStarts=2, retries=0, training=False, officialUpdates=0, privateUpdates=n)
    if n == 25:
        limits25(study, state)
    check(study_pin == req["study"] == req["files"]["study.json"] and
          fork_pin == req["fork"] == req["files"]["fork.json"], "study/fork pins")
    check(sha(canonical(dict(fork, cursor=12441))) == PARENT and
          sha(canonical(fork["model"])) == MODEL, "fork differs from published parent")
    fields(parent, "private fork", state=req["fork"], step=219, model=MODEL, cursor=study["cursor"])
    fields(fork, "private start", cursor=parent["cursor"])
    check(2**52 <= parent["cursor"] < 2**53 and parent["state"] != req["parent"], "private start")
    pairs = []
    games = [w["games"] for w in workers]
    previous = state["started"]
    for i, h in enumerate(state["history"]):
        try:
            pair = [slot[i] for slot in games]
            check(previous <= h["began"] and len({g["domain"] for g in pair}) == 1 and
                  pair[0]["domain"] == study["domain"], "domain or commit order")
            previous = h["ended"]
            parent, row = update(src, hot+f"batch-{i+1:05d}/", i, pin, h, parent, pair)
            fields(receipt["batches"][i], "batch", parent=219+i, child=220+i, counts=row["counts"],
                   rewards=[g["episode"]["reward"] for g in pair])
            end = (min(w[i+1]["clock"]["binding"] for w in games) if i+1 < n
                   else max(g["clock"]["final"] for g in pair))
            for g in pair:
                del g["episode"]
            split = phases(pair, end)
            row["ackOverlapNext_s"] = max(0, max(g["clock"]["ack"] for g in pair)-end)
            pair_rates = throughput(sum(split.values()), 2, sum(row["multi"]), sum(g["frames"] for g in pair))
            pairs.append(dict(row, pair=i+1, stages_s=split, rates=pair_rates, frames=pair_rates["frames"],
                              early=sum(g["frames"] < 5400 for g in pair), valid=sum(g["valid"] for g in pair),
                              work=work(pair), slots=dict(zip(SLOTS, pair))))
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            raise ValueError(f"pair {i+1}: {exc}") from exc
    fields(state["completed"], "commit", index=n, run=key, window=state["history"][-1]["window"])
    check(state["parent"] == parent and previous <= state["changed"], "private final")
    draws = sum(len(p["used"]) for p in pairs)
    retired = sum(len(p["retired"]) for p in pairs)
    fields(result, "hot", parent=parent, accepted=2*n, batches=n, updates=n, phase="COMPLETE",
           error=None, current=None, draws=draws, retired=retired,
           multi=sum(sum(p["multi"]) for p in pairs), valid=sum(p["valid"] for p in pairs))
    fields(receipt, "head", privateHead=parent["state"], sealedDraws=draws+retired,
           slotsSwitched=2*(n-1), training=result)
    return pairs


def report(src, cap, schema, status, scope, work_seconds, elapsed_seconds):
    receipt = decode(src.z.read("evidence/receipt.json"))
    req, pin = src.read("pending/request.json")
    fields(req, "request", schema=schema, cap=cap, groups=[["a", "b"]], parent=PARENT,
           privateUpdates=cap, officialUpdates=0, training=False, updates=0)
    check("authorization" not in req and (schema != "long-wave/1" or cap == 4), "study mode")
    check(req["delay"] == 4 and len(set(req["table"]["a"]["keys"]+req["table"]["b"]["keys"])) == 2*cap,
          "stagger or duplicated jobs")
    fields(receipt, "receipt", status=status, request=pin, parent=PARENT, distinctGames=2*cap,
           approvedForTraining=False, privateUpdates=cap, officialUpdates=0, study=req["study"])
    clock, clock_id = src.read("window.json")
    claim, claim_id = src.read("claim.json")
    fields(claim, "claim", approval=receipt["approval"], request=pin, keys=req["table"], study=req["study"])
    done = src.obj("complete")
    fields(done, "complete", claim=claim_id, window=clock_id)
    summary, summary_id = src.read("summary.json")
    fields(clock, "window", request=pin, summary=summary_id)
    fields(summary, "summary", status="PASS", authorized=False, training=False, updates=0,
           jobs=2*cap, request=pin)
    fields(receipt, "engine", engine=summary)
    signed = src.obj("wave-a-b/signed")
    check(done["begin"] <= done["consumed"] <= clock["begin"] <= signed["begin"] <
          signed["end"] <= clock["end"] <= done["end"], "timing envelope")
    refs = resources(src, signed)
    check(len(signed["members"]) == 2, "signed members")
    workers = [worker(src, name, req, m, refs, scope) for name, m in zip(SLOTS, signed["members"])]
    pids = [w["pid"] for w in workers]
    ready = {s: w["cold"]["own"] for s, w in zip(SLOTS, workers)}
    check(all(w["cold"]["join"]["workers"] == ready and
              w["cold"]["join"]["at"] >= max(v["ready"] for v in ready.values())
              for w in workers), "cold rendezvous")
    check(len(set(pids)) == 2 and pids == summary["workers"] and
          all(signed["begin"] <= w["start"] < w["finish"] <= signed["end"] for w in workers),
          "process ownership")
    stagger = workers[1]["created"]-workers[0]["created"]
    near(stagger, signed["launchGap"], "stagger")
    check(stagger >= 4, "short stagger")
    pairs = verify_history(src, req, pin, receipt, workers, scope)
    all_games = [g for p in pairs for g in p["slots"].values()]
    check(len({g["gate"]["guard"] for g in all_games}) == 2*cap, "duplicate guard")
    cycle = band(pairs)
    measured = receipt["measurements"]
    fields(measured, "measurements", frames=cycle["frames"], sampledCombinedPeak=signed["samplePeak"],
           sumOfPeaks=signed["peakSum"], pressureWarnings=signed["warning"])
    near(cycle["stages_s"]["playBoth"], signed["overlap"], "overlap")
    internal = clock["end"]-clock["begin"]
    cold = min(w["games"][0]["clock"]["binding"] for w in workers)-clock["begin"]
    tail = clock["end"]-max(w["games"][-1]["clock"]["final"] for w in workers)
    near(cold+cycle["seconds"]+tail, internal, "window decomposition")
    near(receipt["runtime"], internal, "receipt time")
    run = done["end"]-done["begin"]
    if cap == 25:
        check(run <= TOTAL_25, "25 total budget")
    rates = {}
    for name, seconds in (("window", internal), ("run", run), ("work", work_seconds),
                          ("elapsed", elapsed_seconds)):
        rates[name] = (None if seconds is None else
                       throughput(seconds, 2*cap, cycle["multi"], cycle["frames"]))
    if work_seconds is not None:
        check(work_seconds >= run, "work below run")
    if elapsed_seconds is not None:
        check(elapsed_seconds >= (work_seconds or run), "elapsed below work")
    deltas = sum(g["gate"]["deltaChecked"] for g in all_games)
    check(deltas in (0, 2*cap), "partial delta coverage")
    fields(receipt["counts"], "receipt counts", callbackRows=sum(g["callbacks"] for g in all_games),
           **{k: sum(g[k] for g in all_games)
           for k in ("cache", "freshIssued", "freshFeedback", "closed")})
    for w in workers:
        del w["games"]
    return dict(status="TIMING_AND_BOUNDARIES_MATCH", sourceStatus=status, schema=schema, scope=scope,
                request=pin, receiptSHA256=sha(src.z.read("evidence/receipt.json")), cap=cap,
                domain=all_games[0]["domain"], head=pairs[-1]["child"], deltaReceipts=deltas,
                firstBind_s=cold, lastBoundaryToWindowEnd_s=tail, build_s=req["buildSeconds"],
                launchGap_s=stagger, checks=signed["checks"], warnings=signed["warning"],
                retired=sum(len(p["retired"]) for p in pairs), consumed=sum(len(p["used"]) for p in pairs),
                perGameTotals={k: sum(g[k] for g in all_games) for k in
                              ("valid", "cache", "restored", "freshIssued", "freshFeedback", "closed", "callbacks")},
                switches=2*(cap-1), externalGap_s=(elapsed_seconds-work_seconds
                    if work_seconds is not None and elapsed_seconds is not None else None),
                sampledCombinedPeak=signed["samplePeak"], sumOfPeaks=signed["peakSum"],
                workers=dict(zip(SLOTS, workers)), rates=rates, work=work(all_games),
                afterLastAdvance_s=clock["end"]-max(
                    g["clock"]["life_endpoint"] for g in all_games[-2:]),
                cycles=cycle, first5=band(pairs[:5]), last5=band(pairs[-5:]),
                sharedPairs=max(0, 2*min(5, cap)-cap), pairs=pairs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--cap", type=int, required=True, choices=(4, 5, 10, 20, 25))
    parser.add_argument("--schema")
    parser.add_argument("--status")
    parser.add_argument("--scope")
    parser.add_argument("--work-seconds", type=float, help="external sum of six commands, excluding waits")
    parser.add_argument("--elapsed-seconds", type=float, help="external end-to-end wall including waits")
    parser.add_argument("--compact", action="store_true", help="omit individual pairs after checking")
    args = parser.parse_args()
    old = args.cap == 4
    try:
        with args.archive.open("rb") as f:
            check(digest(f) == args.sha256, "external archive SHA256")
            f.seek(0)
            with zipfile.ZipFile(f) as z:
                result = report(Evidence(z), args.cap, args.schema or ("long-wave/1" if old else "endurance/1"),
                                args.status or ("PASS_PRIVATE_LONG_WAVE" if old else "PASS_PRIVATE_ENDURANCE"),
                                args.scope or ("isolated-long-wave" if old else "isolated-endurance"),
                                args.work_seconds, args.elapsed_seconds)
        result["sha256"] = args.sha256
        if args.compact:
            del result["pairs"]
        print(json.dumps(result, indent=2, allow_nan=False))
    except (OSError, ValueError, TypeError, KeyError, IndexError, OverflowError, zipfile.BadZipFile) as exc:
        print(json.dumps(dict(status="BLOCKED", firstDifference=str(exc))), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
