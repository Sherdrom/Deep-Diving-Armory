"""Sequential evidence cursors. Never import from, or unpack, a supplied archive."""
import hashlib
import json
import math
from contextlib import ExitStack


def check(ok, label):
    if not ok:
        raise ValueError(label)


def unique(pairs):
    result = dict(pairs)
    check(len(result) == len(pairs), "duplicate key")
    return result


def invalid(_):
    raise ValueError("nonfinite JSON")


def number(s):
    v = float(s)
    check(math.isfinite(v), "float overflow")
    return v


DECODER = json.JSONDecoder(object_pairs_hook=unique, parse_constant=invalid, parse_float=number)


def decode(raw):
    return DECODER.decode(raw.decode("utf-8") if isinstance(raw, bytes) else raw)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(obj):
    return (json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False,
                       separators=(",", ":")) + "\n").encode()


def fields(obj, label, **expected):
    for k, value in expected.items():
        if k not in obj or type(obj[k]) is not type(value) or obj[k] != value:
            raise ValueError(f"{label}.{k}")


class Tape:
    """Track raw LF-inclusive offsets. Marks never seek or reread an old prefix."""
    def __init__(self, stream, name):
        self.stream, self.name = stream, name
        self.lines = self.size = 0
        self.h = hashlib.sha256()
        self.prior = self.mark()

    def next(self):
        line = self.stream.readline()
        check(line.endswith(b"\n"), f"{self.name}:{self.lines+1} truncated")
        self.lines += 1
        self.size += len(line)
        self.h.update(line)
        try:
            return decode(line)
        except ValueError as exc:
            raise ValueError(f"{self.name}:{self.lines} JSON") from exc

    def mark(self):
        return {"bytes": self.size, "lines": self.lines, "sha256": self.h.hexdigest()}

    def cut(self):
        old, self.prior = self.prior, self.mark()
        return {"before": old, "end": self.prior, "deltaLines": self.lines - old["lines"],
                "deltaBytes": self.size - old["bytes"]}

    def finish(self):
        check(not self.stream.read(1), self.name + " extra row")
        return self.cut()


TABLES = ("starts", "actions", "switches", "ranks", "closure", "positions", "route_inputs", "senses")
COHORTS = {"scripts", "components", "level", "bodies", "map", "submarines",
           "characters", "ai", "bridge", "managers", "coroutines"}
PHASE = ("binding", "load", "loaded", "stage", "life_start", "life_endpoint", "before_clear",
         "retired_callbacks", "script_close", "script_unloaded", "isolated", "cohorts",
         "clear_check", "clear", "retention_start", "retention", "round_end", "ack")


def cleared(d):
    counts = d["counts"]
    check({"session", "world", "entities", "characters", "clients", "coroutines", "events",
           "guardSession", "subscribed", "rosterRefs", "previous", "errors"} <= counts.keys()
          and all(type(x) is int and x == 0 for x in counts.values()), "active tables")
    table = d["table"]
    fields(table, "bridge", n=[0]*3, handles=[False]*4, bindings=[False]*3,
           counters=[0]*9, labels=[False]*5)


def released(items, n):
    check(type(items) is list and len(items) == n and all(x is False for x in items),
          "weak references missing/alive")


def cohorts(rows, i):
    wanted = {(j, k) for j in range(i+1) for k in COHORTS}
    check(len(rows) == len(wanted) and {(r["round"], r["kind"]) for r in rows} == wanted,
          "incomplete cohorts")
    check(all(r["alive"] == 0 and r["total"] >= 0 for r in rows), "live cohort")


def proposal(p, expected, counter, tick, game, domain):
    ticket, sample = p["ticket"], p["sample"]
    fields(ticket, "ticket", game=game, seat=expected["seat"], call=expected["call"], frame=tick)
    k = len(expected["rows"])
    check(0 <= k <= 64 and p["mask"] == [True]*k and all(x is True for x in p["mask"]),
          "mask")
    fields(expected, "request", counter=counter)
    fields(sample, "sample", **{f: expected[f] for f in
                               ("counter", "draw", "probabilities", "index", "scores")})
    check(0 <= sample["draw"] < 1 and len(sample["probabilities"]) == len(sample["scores"]) == k,
          "draw shape")
    check((k == 0 and sample["index"] == -1) or 0 <= sample["index"] < k, "index")
    draw = (int(sha(f"{domain}/110/{counter}".encode())[:13], 16) + .5) / 2**52
    check(draw == sample["draw"], "draw domain")
    if k:
        total, selected = 0.0, k - 1
        for j, p_j in enumerate(sample["probabilities"]):
            check(0 <= p_j <= 1, "probability")
            total += p_j
            if total > draw and selected == k-1:
                selected = j
        check(abs(total-1) <= 2e-12 and selected == sample["index"], "inverse CDF")


def event_game(tape, pid, i, last, game, packet, packet_sha, decision, job, planjob):
    tail = "final" if last else "between"
    order = PHASE + (tail + "_check", tail)
    times, lines, records = {}, {}, {}
    proposals, requests = [], decision["episodeData"]["requests"]
    ticks = {"eligibility": 0, "life_motion": 0, "life_sample": 0}
    triplet, j, ids, phase = None, 0, None, 0
    prev = -1
    while phase < len(order):
        x = tape.next()
        kind, when, tick, d = x["kind"], x["mono"], x["tick"], x["data"]
        check(when >= prev and x["pid"] == pid, "event clock or pid")
        prev = when
        if i == 0 and not x["game"] and phase == 0:
            cold = ("boot", "hook", "hook", "content", "ready")
            check(tick == 0 and tape.lines <= len(cold) and kind == cold[tape.lines-1], "foreign startup")
            if kind in ("boot", "ready"):
                check(kind not in times, "duplicate startup")
                times[kind] = when
            if kind == "ready":
                fields(d, "ready", steam=False, clients=0, started=False, errors=[], peer=None)
                records["coldPrefix"] = tape.mark()
            continue
        check(x["game"] == game and (phase or kind == "binding"), f"event owner:{tape.lines}")
        if kind in order:
            check(order[phase] == kind, f"expected {order[phase]} at {tape.lines}")
            phase += 1
            times[kind], lines[kind], records[kind] = when, tape.lines, d
        elif kind in ("final", "between", "final_check", "between_check", "done", "boot", "ready"):
            raise ValueError("premature boundary")
        if kind == "binding":
            check(tick == 0 and (i or times["boot"] <= times["ready"] <= when), "reset")
            fields(d, "binding", episode=game, index=i, packet=packet_sha, cursor=0,
                   job=sha(canonical(planjob)), deployment=sha(canonical(job)),
                   source=planjob["source"], authorized=False)
        elif kind == "loaded":
            released(d["old"], 6*i)
        elif kind == "stage":
            ids = d["ids"]
            check(tick == 0 and len(set(ids)) == len(ids) == 3, "roster")
        elif kind == "life_start":
            fields(d, "life", episode=game, ids=ids)
        elif kind in ticks:
            check("stage" in times and "life_endpoint" not in times and tick == ticks[kind],
                  kind + " frame gap")
            ticks[kind] += 30 if kind == "life_sample" else 1
            if kind == "eligibility":
                fields(d, kind, clients=0, sandbox=True, declared=True)
        elif kind == "life_request":
            check(triplet is None and j < len(requests) and "life_endpoint" not in times,
                  "request order")
            slot = d["slot"]
            check(slot in (0, 1) and ids[slot] == d["id"], "request seat")
            triplet = (tick, "h" + str(slot), d["seq"])
        elif kind == "proposal":
            check(triplet == (tick, d["ticket"]["seat"], d["ticket"]["seq"]), "proposal order")
            proposal(d, requests[j], packet["start"] + 2*j + packet["slot"], tick, game,
                     packet["domain"])
            triplet = d["ticket"]
        elif kind == "choice":
            check(isinstance(triplet, dict) and triplet == d["ticket"] and
                  tick == triplet["frame"] and "life_endpoint" not in times, "choice order")
            fields(d, "choice", index=requests[j]["index"], source=planjob["source"])
            proposals.append((triplet, d["target"]))
            j += 1
            triplet = None
        elif kind == "life_endpoint":
            check(0 < tick <= 5400 and tick % 30 == 0 and tick == decision["firstEndpoint"]
                  and ticks == dict(eligibility=tick+1, life_motion=tick+1, life_sample=tick+30),
                  "terminal completeness")
            fields(d, "endpoint", terminal=True, decisions=j)
            check(type(d["win"]) is bool and decision["episodeData"]["reward"] == (1 if d["win"] else -1),
                  "endpoint reward")
        elif kind in ("isolated", "clear_check", tail + "_check"):
            cleared(d)
        elif kind == "cohorts":
            cohorts(d["rows"], i)
            check(d["rows"] == decision["cohorts"], "cohort copy")
        elif kind in ("clear", tail):
            released(d["old"], 6*(i+1))
        elif kind == "retention":
            fields(d, kind, index=i, subscribers=0)
            for k in ("alive", "after"):
                released(d[k], 6*(i+1))
            retention = tape.mark()
        elif kind == "round_end":
            check(tape.lines == lines["retention"]+1 and triplet is None and j == len(requests),
                  "offer boundary")
            fields(d, kind, index=i, episode=game, requests=j, cursor=j, authorized=False, updates=0)
            cut = tape.cut()
        elif kind == "ack":
            check(tape.lines == lines["round_end"]+1, "ack is not first after offer")
    if last:
        end = tape.next()
        fields(end, "done", kind="done", game=game, pid=pid)
        fields(end["data"], "done", authorized=False, updates=0, requests=j)
        check(end["mono"] >= when, "done clock")
    fields(records["retired_callbacks"], "pending", round=i, after=0, refusal="")
    fields(records["script_unloaded"], "timers", index=i, after=0, detached=True)
    check(decision["deferred"] == records["retired_callbacks"] and
          decision["timers"] == records["script_unloaded"], "cleanup copies")
    fields(decision["conditionQueue"], "condition queue", round=i, after=0)
    fields(decision["guard"], "guard", liveCount=0, after=0, fault="", **{
        k: records["clear"]["mem"][k] for k in ("heap", "rss")})
    fields(decision, "decision", retained=0, interval=[times["stage"], times["life_endpoint"]])
    return times, lines, records, proposals, ids, retention, cut


def runtime_game(tape, sides, game, ids, votes, decision):
    """Reset actor-local references at starts, not at an arbitrary byte count."""
    req = decision["episodeData"]["requests"]
    T = decision["firstEndpoint"]
    stats, seen = decision["stats"], set()
    calls, actions, runs = {"h0": 0, "h1": 0}, {}, {}
    seq, target_by_seat = {"h0": 0, "h1": 0}, {}
    fresh, received, dispatched = {}, set(), {}
    pending = previous_seq = None
    ranked = {"h0": 0, "h1": 0}
    current = before = wire = callback = None
    ordinal = j = feedback = callbacks = issued = 0
    frame, closed = -1, False
    while True:
        x = tape.next()
        ordinal += 1
        fields(x, "runtime", episode=game, ordinal=ordinal)
        check(frame <= x["frame"] <= T, "runtime clock")
        frame, kind, d = x["frame"], x["channel"], x["data"]
        if kind in TABLES:
            check(kind in sides, "missing side table " + kind)
            check(sides[kind].next() == d, "side table " + kind)
            if kind != "route_inputs":
                fields(d, kind, episode=game)
        if ordinal == 1:
            check(kind == "starts" and frame == 0 and d["ids"] == ids[:2], "runtime reset")
        if kind in ("starts", "closure", "senses", "positions"):
            check(kind not in seen, "duplicate terminal/start")
            seen.add(kind)
        if kind == "enter":
            s = d["seat"]
            calls[s] += 1
            check(current is None and calls[s] == d["call"], "call reset")
            current = (s, d["call"], frame)
        elif kind == "before":
            s = d["seat"]
            prior = actions.get((s, seq[s]))
            check(current and current[0] == s and before is None and d["previous"] == prior,
                  "previous receipt")
            previous_seq = None if prior is None else seq[s]
            if prior is not None:
                check((s, seq[s]) not in received, "duplicate feedback")
                received.add((s, seq[s]))
            before = s
            feedback += d["previous"] is not None
        elif kind == "route_inputs":
            check(before and wire is None, "context order")
            check(j < len(votes) and sha(d["wire"].encode()) == d["binding"] == votes[j][0]["binding"],
                  "wire digest")
            wire = decode(d["wire"])
        elif kind == "ranks":
            check(wire is not None and j < len(votes), "rank count")
            ticket, target = votes[j]
            seat = ticket["seat"]
            # enter counts cache hits too. ticket.call only numbers new rankings.
            ranked[seat] += 1
            check(current == (seat, calls[seat], frame) and before == seat and
                  ticket["call"] == ranked[seat], "rank owner")
            ctx = wire["context"]
            fields(ctx, "context", **{k: ticket[k] for k in ("game", "seat", "seq", "call", "frame")})
            items = wire["packet"]["rows"]
            legal = [item["id"] for item in items]
            fields(d, "rank", seat=seat, id=ids[int(seat[1])], seq=seq[seat]+1, frame=frame,
                   legal=legal, previousSeq=previous_seq)
            check(d["seq"] == ticket["seq"] and d["pick"]["status"] == "external", "rank sequence")
            check(ctx["legal"] == legal and [it["values"] for it in items] == req[j]["rows"]
                  and (not legal or legal[req[j]["index"]] == d["pick"]["actual"] == target),
                  "candidate mapping")
            target_by_seat[seat] = target
            pending = (seat, d["seq"], legal, frame) if legal else None
            j += 1
            before = wire = None
        elif kind == "return":
            check(current == (d["seat"], d["call"], frame) and not before and not wire
                  and pending is None and (d["target"] is None or
                  d["target"] == target_by_seat.get(d["seat"])), "call return")
            current = None
        elif kind == "execution":
            key = d["seat"], d["seq"]
            seat = key[0]
            seq[seat] += 1
            check(key not in runs and key[1] == seq[seat] and seat in target_by_seat and
                  target_by_seat[seat] == d["goal"], "execution without current game ticket")
            if d["legal"] is not None:
                check(pending == (*key, d["legal"], frame), "execution ticket")
                fresh[key] = len(d["legal"])
                pending = None
            runs[key] = d["goal"]
        elif kind in ("callback", "callback_return"):
            key = d["seat"], d["seq"]
            check(key in runs and key not in actions and runs[key] == d["goal"], "callback binding")
            if kind == "callback":
                check(callback is None, "callback nesting")
                callback = (key, frame)
                dispatched.setdefault(key, []).append(frame)
                callbacks += 1
            else:
                check(callback == (key, frame), "callback return")
                callback = None
        elif kind == "actions":
            key = d["actor"], d["seq"]
            check(key in runs and key not in actions and d["target"] == runs[key]
                  and d["end"] == frame, "action closure")
            times = dispatched.get(key, [])
            check(d["requests"] == len(times) and d["issued"] == (times[0] if times else None),
                  "request accounting")
            actions[key] = d
            issued += d["issued"] is not None
        elif kind == "closure":
            fields(d, "closure", end=T, sampled=T, lost=False, fallbacks=0)
            closed = True
        elif kind == "positions":
            check(closed and frame == T and "senses" in seen, "terminal tables")
            break
    check(current is callback is None and runs.keys() == actions.keys() and j == len(votes),
          "unmatched runtime")
    valid = sum(n > 1 and key in dispatched and actions[key]["outcome"] != "censored"
                for key, n in fresh.items())
    fields(stats, "stats", draws=j, new=j, choose=sum(calls.values()), cache=sum(calls.values())-j,
           resumed=len(runs)-len(fresh), freshIssued=len(fresh.keys() & dispatched.keys()),
           freshFeedback=len(fresh.keys() & received), valid=valid,
           executions=len(runs), closed=len(actions), dispatched=issued, feedback=feedback,
           callbackRows=callbacks)
    return tape.cut(), {k: t.cut() for k, t in sides.items()}


def open_tapes(stack: ExitStack, archive, prefix):
    def stream(name):
        return Tape(stack.enter_context(archive.open(prefix + name + ".jsonl")), name)
    return stream("events"), stream("runtime"), {k: stream(k) for k in TABLES if prefix + k + ".jsonl" in archive.NameToInfo}
