"""One sequential read of each worker's two streams and side tables."""
from contextlib import ExitStack

from validation_endurance import audit as old, streams as st
from validation_endurance.streams import check, fields, sha
from validation_series.summary import control, key
from validation_sync4.ledger import SLOTS, CAP, WAVE, SCOPE, LIMITS
from validation_sync4.timing import RESOURCE


def labeled(record, where, slot, **expected):
    # fields(obj, label, **expected) reserves "label" for the diagnostic.
    check(type(record.get("label")) is str and record["label"] == slot, where+".label")
    fields(record, where, **expected)


def memory_gate(data, tail, guard, first_heap):
    clear = data["clear"]["mem"]
    for k in ("clear", "retention", tail):
        mem = data[k]["mem"]
        base = clear["heap"] if k == tail and first_heap is None else first_heap
        check(0 < mem["rss"] <= RESOURCE["one"] and 0 < mem["heap"] <= RESOURCE["heap"]
              and (base is None or mem["heap"]-base <= RESOURCE["growth"]), "memory gate "+k)
    fields(guard, "heap growth", delta=None if first_heap is None else clear["heap"]-first_heap)


def events(tape, idx, last, pid, job, planjob, table, packet, decision, prefix, prior):
    game = job["episode"]
    phases = iter(("binding", "script_open")+st.PHASE[1:-1])
    ts, wall, data, lines = {}, {}, {}, {}
    time = prior
    worlds = None

    def take():
        nonlocal time, worlds
        x = tape.next()
        check(x["pid"] == pid and x["mono"] >= time, "event ownership/clock")
        time = x["mono"]
        check(type(x["worlds"]) is int and (worlds is None or x["worlds"] >= worlds), "world clock")
        worlds = x["worlds"]
        return x

    def mark(x):
        k = x["kind"]
        check(k not in ts, "duplicate "+k)
        ts[k], wall[k], data[k], lines[k] = time, x["wall"], x["data"], tape.lines

    if not idx:
        for expected in ("boot", "hook", "hook", "content", "ready"):
            x = take()
            check(not x["game"] and x["tick"] == 0 and x["kind"] == expected, "cold start")
            if expected == "boot":
                data["boot"] = x["data"]
        fields(x["data"], "ready", steam=False, clients=0, started=False, errors=[], peer=None)
        mark(x)
        data["coldPrefix"] = tape.mark()

    def rows():
        for_next = next(phases)
        while True:
            x = take()
            k, d = x["kind"], x["data"]
            if k in st.PHASE or k == "script_open":
                check(k == for_next, f"expected {for_next}, saw {k}")
                mark(x)
                for_next = next(phases, None)
            if k == "binding":
                data["bindingWorlds"] = x["worlds"]
            elif k == "load":
                fields(d, "load", seed=job["start"]["level_seed"], sub=job["start"]["sub_path"])
            elif k == "loaded":
                st.released(d["old"], 6*idx)
            elif k == "stage":
                data["stageWorlds"] = x["worlds"]
                check(0 < ts["stage"]-ts["binding"] < RESOURCE["load"], "setup budget")
            elif k in ("isolated", "clear_check"):
                st.cleared(d)
            elif k == "cohorts":
                st.cohorts(d["rows"], idx)
                check(d["rows"] == decision["cohorts"], "cohort copy")
            elif k == "clear":
                st.released(d["old"], 6*(idx+1))
            elif k == "retention":
                fields(d, k, index=idx, subscribers=0)
                for name in ("alive", "after"):
                    st.released(d[name], 6*(idx+1))
                data["retainedAt"] = tape.mark()
            elif k == "round_end":
                check(tape.lines == lines["retention"]+1, "offer boundary")
            elif k in ("between", "between_check", "final", "final_check"):
                raise ValueError("premature tail")
            yield tape.lines, x
            if k == "round_end":
                return

    # 107 termination from raw 30-frame samples and per-tick actor/death evidence.
    result = control(rows(), tape.h, pid, job, planjob, table, packet, decision, prefix)
    end = result["frames"]
    check(lines["life_endpoint"] == result["endpointLine"] and ts["life_endpoint"] > ts["stage"],
          "endpoint location")
    data["endWorlds"] = data["stageWorlds"]+end
    check(data["endWorlds"] == worlds, "world after terminal")
    cut = tape.cut()
    tail = "final" if last else "between"
    for expected in ("ack", tail+"_check", tail):
        x = take()
        fields(x, "after offer", game=game, kind=expected, tick=end, worlds=data["endWorlds"])
        mark(x)
    st.cleared(data[tail+"_check"])
    st.released(data[tail]["old"], 6*(idx+1))
    if last:
        x = take()
        fields(x, "last game", kind="done", game=game)
        fields(x["data"], "done", authorized=False, updates=0, requests=len(result["choices"]))
    fields(data["retired_callbacks"], "pending", round=idx, after=0, refusal="")
    fields(data["script_unloaded"], "script", index=idx, after=0, detached=True)
    fields(data["ack"], "ACK index", index=idx)
    check(0 <= data["ack"]["seconds"] < 25, "ACK budget")
    fields(data["script_open"], "script start", index=idx, active="Running", reinitialized=idx > 0,
           state="Unloaded" if idx else "Running")
    check(data["script_open"]["root"] == data["script_close"]["root"] ==
          data["script_unloaded"]["root"], "changed script owner")
    fields(decision, "cleanup", timers=data["script_unloaded"], deferred=data["retired_callbacks"],
           interval=[ts["stage"], ts["life_endpoint"]])
    fields(decision["conditionQueue"], "queue", round=idx, after=0)
    fields(decision["guard"], "guard", liveCount=0, after=0, fault="",
           heap=data["clear"]["mem"]["heap"], rss=data["clear"]["mem"]["rss"])
    ep = decision["episodeData"]
    fields(ep, "rejudged", reward=1 if result["win"] else -1)
    check(len(ep["requests"]) == len(result["choices"]), "consumed requests")
    votes = []
    for j, ((proposal, pick), req) in enumerate(zip(result["choices"], ep["requests"])):
        # Bind both streams here. The ledger checks the independent +4k+slot law.
        st.proposal(proposal, req, req["counter"],
                    proposal["ticket"]["frame"], game, packet["domain"])
        fields(pick, "choice", index=req["index"])
        votes.append((proposal["ticket"], pick["target"]))
    return ts, wall, data, lines, result["ids"], votes, cut


def durations(t):
    return dict(setup=t["stage"]-t["binding"], mapLoad=t["loaded"]-t["load"],
                advance=t["life_endpoint"]-t["stage"], clear=t["clear"]-t["life_endpoint"],
                retention=t["retention"]-t["clear"], gate=t["ack"]-t["round_end"])


def map_witness(loaded):
    """Optional internal counters are additional evidence, never a timing substitute."""
    if "mapSetup" not in loaded:
        return None
    setup = loaded["mapSetup"]
    check(type(setup) is dict and setup, "mapSetup object")
    return dict(digest=key(setup), fields=len(setup))


def handoff(src, base, obs, ref, i, game, table, decision, record, prefix, ts, lines, data, cuts, refs):
    gate, offer = src.read(base+f"gate{i}.ready")
    release = src.obj(base+f"release{i}")
    join = src.obj(base+f"clear-join{i}")
    old.gate_check(i, game, obs, cuts["events"]["end"], cuts["runtime"]["end"], data["ack"],
                   gate, offer, prefix, table["freeze"], decision, record, release)
    old.delta_check(cuts, prefix, True)
    check(ts["retention"] <= join["at"] <= ts["round_end"] <= release["begin"]
          <= release["sent"] <= ts["ack"] and release["sent"]-release["begin"] < RESOURCE["gate"]
          and release["sent"] < obs["hard"], "gate timing")
    old.live_sample(obs, join["sample"], join["at"])
    sample = old.live_sample(obs, release["sample"], release["sent"])
    guard = refs[release["guard"]]
    fields(guard, "release guard", site="gate.send", phase=ref, pid=obs["pid"],
           game=table["keys"][0], ordinal=SLOTS.index(ref), errors={})
    check(release["begin"] <= sample["at"] <= guard["at"] <= release["sent"]
          and guard["seq"] >= sample["guard"], "release resource time")
    trace = src.obj(base+f"trace{i}")
    fields(trace, "trace", index=i, errors=0, start=lines["retention_start"],
           line=lines["retention"], confirmed=[])
    check(len(trace["targets"]) == 6*(i+1) and all(t["after"] is False for t in trace["targets"]),
          "trace reference")
    fields(trace["diagnostic"], "retention diagnosis", blocked=False, line=lines["retention"])
    stamp = sha(f"{obs['pid']}:{obs['nonce']}:{game}".encode())
    own = dict(pid=obs["pid"], stamp=stamp, prefix=data["retainedAt"]["sha256"], ready=ts["retention"])
    return dict(join=join, own=own, offer=offer, guard=release["guard"], record=record,
                begin=release["begin"], sent=release["sent"])


def lane(src, ref, req, member, refs, domain):
    slot, table = SLOTS.index(ref), req["table"][ref]
    base = "output/"+ref+"/"
    for stem in ("gate", "release", "prefix", "clear-join", "trace", "packet", "decision"):
        ext = "ready" if stem == "gate" else "json"
        src.directory(old.ROOT+base, stem+r"[0-9]+\."+ext, [f"{stem}{i}.{ext}" for i in range(CAP)])
    js = {}
    for k in ("jobs", "plan", "permit", "freeze"):
        obj, tag = src.read(base+k+".json")
        check(tag == table[k] == req["expected"][ref+"/"+k+".json"], ref+" "+k)
        js[k] = obj
    names, jobs, plan = table["keys"], js["jobs"], js["plan"]
    engine = src.obj("pending/engine")
    build = engine["LocalMods/Deep-Diving-Armory/bin/Mac/Server/Deep-Diving-ArmoryServer.dll"]
    scenario = plan["scenario"]
    fields(scenario, "opening", seed=27255, tier=8, rooms=[71, 71, 40],
           geometry="deep_meet_on_the_battleground:71:40", opening="dda-duty-27255")
    fields(js["freeze"], "freeze", keys=names, name=ref, plan=table["plan"],
           permit=table["permit"], jobs=table["jobs"])
    fields(plan, "plan", schema="sync-four-worker/1", cap=CAP, authorized=False, scope=SCOPE,
           training=[], updates=0, model="hot/1")
    labeled(js["permit"], "permit", ref, schema="resident-scope/1", scope=SCOPE,
           plan=table["plan"], jobs=table["jobs"], jobDigests=list(map(key, plan["jobs"])),
           engineStarts=1, retries=0, maxGames=CAP, authorized=False, training=False,
           updates=0, model="hot/1")
    obs, result, finish, created = [src.obj(base+k) for k in ("observed", "result", "finish", "created")]
    pid = obs["pid"]
    fields(src.obj(base+"manifest"), "manifest", pid=pid, parent=obs["owner"], nonce=obs["nonce"],
           birth=obs["birth"], **{k: js["freeze"][k] for k in ("entry", "plan", "exe", "image")})
    fields(created, "created", pid=pid, name=ref, job=names[0], freeze=table["freeze"], scope=WAVE)
    fields(obs, "exit", waitPid=pid, exit=0, gone=True, maxRSSBytes=member["peak"])
    fields(obs["after"], "PID absence", code=1)
    fields(finish, "finish", pid=pid, deleted=True)
    fields(finish["absent"], "absence", pid=0, children=0)
    fields(result, "worker", pid=pid, status="PASS", exit=0, authorized=False, updates=0, deleted=True)
    fields(member, "signed", pid=pid, jobs=CAP, status="PASS")
    check(type(pid) is int and pid > 0 and not obs["fault"] and all(len(v) == CAP for v in (
        jobs, plan["jobs"], names, result["decisions"], member["intervals"], member["heaps"],
        member["counts"], member["stage"])), "worker size")
    check(not obs.get("storageFault") and 0 < len(obs["samples"]) <= LIMITS["perPidSamples"] and
          obs["began"] <= obs["started"] <= created["at"] <= obs["samples"][0]["at"]
          < obs["reapedAt"] <= finish["at"] and 0 < obs["elapsed"] <= obs["limit"] <= 565
          and obs["hard"] <= obs["began"]+553.000001
          and obs["reapedAt"]-obs["began"] <= LIMITS["process"], "process budget")
    old.near(obs["hard"]+12-obs["started"], obs["limit"], "watch deadline")
    ready = obs["ready"]
    check(len(ready) == 4 and int(ready[0]) == pid and obs["started"] <= float(ready[1]) <= obs["stageSend"]
          <= obs["started"]+obs["staged"] < obs["cold"] <= obs["started"]+177
          and obs["started"]+obs["elapsed"] <= obs["reapedAt"]+1e-6, "process clock")
    for label, expected in zip(("cold", "hard"), ready[2:4]):
        old.near(float(expected), obs[label], "ready "+label)
    seen, polls = set(), set()
    last_at = obs["started"]
    exe = js["freeze"]["exe"]
    check(obs["birth"] > 0 and obs["samples"][-1]["exe"] == exe, "final process executable")
    for number, sample in enumerate(obs["samples"], 1):
        fields(sample, "live sample", kind="live", pid=pid, birth=obs["birth"], children=0, ip=0,
               parent=obs["owner"], code=0)
        guard = refs[sample["guard"]]
        fields(guard, "sample account", site="host.account", pid=pid, phase=ref, ordinal=slot,
               game=names[0], one=sample["rss"], combined=sample["combined"],
               at=sample["rssAt"], number=number, decision=sample["decision"],
               raw={k: sample[k] for k in ("physical", "disk", "pressure")}, errors={})
        fields(guard["basis"][str(slot)], "sample time", at=sample["at"])
        if sample["poll"] is not None:
            poll = refs[sample["poll"]]
            fields(poll, "pre-sample", site="host.before_sample", pid=pid, ordinal=slot,
                   number=len(polls)+1)
            check(poll["at"] <= sample["at"] <= guard["begin"], "pre-sample time")
            polls.add(poll["seq"])
        check(last_at < sample["at"] <= sample["rssAt"] <= obs["reapedAt"]
              and sample["state"] in (2, 3) and sample["fds"] > 0
              and sample["exe"] in (exe, "/usr/bin/sandbox-exec")
              and sample["guard"] not in seen, "sample time or duplicate")
        last_at = sample["at"]
        seen.add(sample["guard"])
    here = [e for e in refs.values() if e["ordinal"] == slot]
    check(polls == {e["seq"] for e in here if e["site"] == "host.before_sample"} and
          len(seen) == len(polls)+1+sum(e["site"] == "gate.send" for e in here),
          "missing sample guard")
    group, prior = [], created["at"]
    with ExitStack() as stack:
        ev, rt, sides = st.open_tapes(stack, src.z, old.ROOT+base+"capture/")
        for i, name in enumerate(names):
            try:
                last = i == CAP-1
                job, planjob = jobs[i], plan["jobs"][i]
                check(job == dict(scenario, episode=name, build=build), "deployment")
                fields(job, "job", episode=name, seed=27255, tier=8, rooms=[71, 71, 40],
                       lifeRule="n8-single-life/1")
                fields(planjob, "planjob", ordinal=i, episode=name, arm="L", authorized=False,
                       trainable=False, source=req["model"], scope=SCOPE, scenario=key(scenario))
                fields(planjob["stream"], "stream", domain=domain, slot=slot)
                packet, tag = src.read(base+f"packet{i}.json")
                fields(packet, "packet", game=name, slot=slot, index=i, domain=domain, step=219+i)
                check(sha(packet["weights"].encode()) == packet["model"], "packet model")
                decision, record = src.read(base+f"decision{i}.json")
                check(decision == result["decisions"][i] and member["counts"][i] == decision["stats"],
                      "worker decision")
                ep = decision["episodeData"]
                fields(ep, "episode", game=name, slot=slot, model=packet["model"], start=packet["start"])
                prefix = src.obj(base+f"prefix{i}")
                ts, wall, data, lines, ids, votes, cut = events(
                    ev, i, last, pid, job, planjob, table, packet, decision, prefix, prior)
                check(data["bindingWorlds"] == (group[-1]["endWorlds"] if i else 0),
                      "world discontinuity")
                if not i:
                    fields(data["boot"], "cold image", entry=js["freeze"]["entry"], exe=exe,
                           sha=engine["DedicatedServer.dll"])
                    join = src.obj(base+"cold-join")
                    fields(join, "cold grant", packet=tag)
                    check(1 <= join["sample"] <= len(obs["samples"]), "cold sample number")
                    sample = obs["samples"][join["sample"]-1]
                    fields(sample, "cold sample", pid=pid, kind="live")
                    check(sample["at"] <= join["at"] <= ts["binding"] <= obs["stageSend"] < obs["cold"],
                          "cold clock")
                    cold = dict(join=join, own=dict(pid=pid, prefix=data["coldPrefix"]["sha256"],
                                                   ready=ts["ready"]))
                raw, tables = st.runtime_game(rt, sides, name, ids, votes, decision)
                cuts = dict(events=cut, runtime=raw, **tables)
                release = handoff(src, base, obs, ref, i, name, table, decision, record,
                                  prefix, ts, lines, data, cuts, refs)
                tail = "final" if last else "between"
                memory_gate(data, tail, decision["guard"], group[0]["clearMemory"]["heap"] if i else None)
                previous, prior = prior, ts[tail]
                sample_rows = [x["rss"] for x in obs["samples"] if ts["binding"] <= x["at"] <= prior]
                check(prior <= obs["reapedAt"] and member["intervals"][i] == decision["interval"]
                      and member["heaps"][i] == data["clear"]["mem"]["heap"], "worker timing")
                signed = member["stage"][i]
                fields(signed, "stage", key=name, frames=decision["firstEndpoint"])
                for k, v in durations(wall).items():
                    if k not in ("retention", "clear"):
                        old.near(signed[k], v, "wall."+k)
                old.near(signed["clear"], data["clear"]["seconds"], "engine clear")
                stats = decision["stats"]
                group.append(dict(game=name, pid=pid, episode=ep, packetSHA=tag, state=packet["state"],
                                  sampleCount=len(sample_rows), sampledPeak=max(sample_rows, default=None),
                                  previousBoundary=(obs["started"] if not i else previous),
                                  step=packet["step"], model=packet["model"], domain=domain, release=release,
                                  stats={k: v for k, v in stats.items() if type(v) is int},
                                  reward=ep["reward"], valid=stats["valid"], frames=decision["firstEndpoint"],
                                  mono=ts, lines=lines, times_s=durations(ts), engineClear_s=signed["clear"],
                                  setupWorlds=data["stageWorlds"]-data["bindingWorlds"],
                                  mapSetup=map_witness(data["loaded"]),
                                  endWorlds=data["endWorlds"],
                                  clearMemory=data["clear"]["mem"], postAckMemory=data[tail]["mem"],
                                  pending=data["retired_callbacks"]["after"], stopped=data["retired_callbacks"]["stopped"],
                                  live=decision["guard"]["liveCount"], cuts=cuts))
            except (KeyError, ValueError, IndexError, TypeError) as exc:
                raise ValueError(f"{ref}[{i}] events:{ev.lines} runtime:{rt.lines} {exc}") from exc
        for tape in (ev, rt, *sides.values()):
            tape.finish()
        fields(result["handoff"]["tail"], "tail", done=ev.lines, rows=rt.lines,
               events=ev.mark()["sha256"], runtime=rt.mark()["sha256"])
    fields(member, "worker totals", frames=sum(g["frames"] for g in group),
           rss=[g["clearMemory"]["rss"] for g in group])
    fields(member["cpu"], "cpu", **{k: obs[k] for k in ("pageIns", "systemCPU", "userCPU")})
    check(obs["userCPU"] > 0 and obs["systemCPU"] >= 0 and obs["pageIns"] >= 0, "CPU totals")
    return dict(pid=pid, created=created, birth=obs["birth"], start=obs["started"], exe=exe,
                owner=obs["owner"], nonce=obs["nonce"],
                began=obs["began"], sampleGuards=seen,
                reaped=obs["reapedAt"], finish=finish["at"], cpu=member["cpu"],
                peakRSS=obs["maxRSSBytes"], samples=len(obs["samples"]), cold=cold, games=group)
