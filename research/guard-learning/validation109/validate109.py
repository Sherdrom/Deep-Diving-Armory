"""109-V / frozen N8 decisions. Standard library only. No game, engine or model imports."""
import hashlib
import io
import json
import math
import os
from pathlib import Path
import sys
import zipfile
from collections import Counter, defaultdict
from itertools import combinations

VERSION = "n8-candidate-audit/109-v1"
BASE = Path.home() / "Library/Application Support/Deep-Diving-Armory/ResearchArchives"
PINS = {
    "107": ("n8-adjudication-20261214-V8P4Knmk.zip",
            "7758a1d96ab3b2c76c438a7a85108303ff2e1d855343757c4eb76036c0709825",
            "receipt.json", "e70b64448810db1368cbe14ee10253f20adb3158d45b896c0e2252b5fe95c415"),
    "108": ("probe108-20261214-uj4IVRne.zip",
            "1330f381e6bd5c2a1ba0e744c3909a02eab2d702df1c34ce11aa6331cf0c9e46",
            "diagnostic.json", "c1ee34d1856ab487ac7fed346b3824c5d569caf96270ff84afc382518194051e"),
}
EPISODES = {"107": ["n107-v8p4knmk-1-27255", "n107-v8p4knmk-2-27262"],
            "108": ["p108-27255", "p108-27262"]}
COLUMNS = ("own_age24", "received_age24", "reservation_age5", "inverse_hops", "neighbor_age24", "degree5")
SEATS = ("h0", "h1")
CHANNELS = ("starts", "route_inputs", "ranks", "actions", "closure")
CODE = ("validate109.py", "audit109.py", "test109.py")


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(x):
    return (json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)+"\n").encode()


def unique(pairs):
    d = dict(pairs)
    check(len(d) == len(pairs), "duplicate key")
    return d


def decode(data):
    return json.loads(data, object_pairs_hook=unique)


def lock(out=None):
    """No transport, execution, arbitrary writes or imports from either archive."""
    check(sys.flags.isolated and sys.dont_write_bytecode, "use python3 -I -B")
    def gate(event, args):
        if event == "open" and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC):
            if out is None or Path(args[0]).resolve().parent != out or not args[2] & os.O_EXCL:
                raise PermissionError("results only")
        if event.startswith(("socket.", "subprocess.", "ctypes.", "os.exec", "os.spawn")) or event in (
                "os.system", "os.posix_spawn", "os.remove", "os.rename", "os.kill", "os.fork",
                "os.link", "os.symlink", "os.mkdir", "os.truncate", "os.chmod", "os.rmdir"):
            raise PermissionError("offline")
    sys.addaudithook(gate)


def sources():
    opened = {}
    for rnd, (name, sha, receipt, signature) in PINS.items():
        path = BASE / name
        check(path.is_file() and not path.is_symlink(), "source path")
        blob = path.read_bytes()
        check(digest(blob) == sha, "source digest")
        z = zipfile.ZipFile(io.BytesIO(blob))
        check(len(set(z.namelist())) == len(z.namelist()), "duplicate member")
        verdict = z.read(receipt)
        check(digest(verdict) == signature, "source receipt")
        report = decode(verdict)
        check(report["trainable"] is False, "eligibility changed")
        if rnd == "107":
            check(report["status"] == "ACCEPTED" and report["completeJudges"] == 2
                  and report["scope"] == "N8-development/107", "development receipt")
        else:
            check(report["status"] == "PARTIAL" and report["admitted"] is False
                  and report["resourceGate"] is False and report["frozenRejected"] == "external watch",
                  "diagnostic status")
        check([e.get("episode", e.get("game")) for e in report["episodes"]] == EPISODES[rnd], "allowlist")
        opened[rnd] = (z, report)
    return opened


def rows(z, member):
    return [decode(s) for s in z.read(member+".jsonl").splitlines()]


def split_files(z, directory, games):
    # Group by actual episode; absolute line references stay valid in the two-game formal file.
    output = {name: defaultdict(list) for name in games}
    for ch in CHANNELS + ("runtime",):
        for line, r in enumerate(rows(z, directory+ch), 1):
            name = decode(r["wire"])["context"]["game"] if ch == "route_inputs" else r["episode"]
            check(name in output, "foreign episode")
            output[name][ch].append((line, r))
    for name, data in output.items():
        tape = [r for _, r in data["runtime"]]
        for ch in CHANNELS:
            check([r["data"] for r in tape if r["channel"] == ch] == [r for _, r in data[ch]],
                  "sidecar mismatch "+name+"/"+ch)
    return output


def project(envelope, registration):
    """Only the current pre-rank envelope and a binding. No label/receipt argument."""
    check(set(envelope) == {"wire", "binding"} and digest(envelope["wire"].encode()) == envelope["binding"],
          "wire digest")
    obj = decode(envelope["wire"])
    c, packet = obj["context"], obj["packet"]
    check(set(obj) == {"context", "packet"} and
          set(c) == set("game opening geometry frame seat seq call origin legal".split()), "context schema")
    check(all(c[k] == registration[k] for k in ("game", "opening", "geometry")), "cross game")
    check(c["seat"] in SEATS and all(type(c[k]) is int and c[k] > 0 for k in ("origin", "seq", "call"))
          and type(c["frame"]) is int and 0 <= c["frame"] <= 5400, "identity")
    legal = c["legal"]
    check(type(legal) is list and len(legal) == len(set(legal)) and
          all(type(i) is int and i > 0 and i != c["origin"] for i in legal), "illegal domain")
    check(isinstance(packet, dict) and set(packet) == {"version", "rows"} and
          packet["version"] == "route-descriptor/1" and len(packet["rows"]) == len(legal), "missing packet")
    X = []
    for i, item in zip(legal, packet["rows"]):
        check(set(item) == {"id", "values"} and type(item["id"]) is int and i == item["id"], "candidate order")
        v = item["values"]
        check(type(v) is list and len(v) == 6 and all(type(x) in (int, float) and math.isfinite(x)
              and 0 <= x <= 1 for x in v), "unknown or invalid column")
        check(v[3] in {1/n for n in range(1, 7)} and v[5] in {n/5 for n in range(1, 6)}, "structure")
        X.append(list(map(float, v)))
    return c, X


def pad(X, width):
    check(width >= len(X), "width")
    return {"values": X + [[None]*6 for _ in range(width-len(X))],
            "legal": [i < len(X) for i in range(width)]}


def unpad(batch):
    check(set(batch) == {"legal", "values"} and len(batch["legal"]) == len(batch["values"]),
          "tensor schema")
    n = sum(batch["legal"])
    check(all(type(b) is bool and b == (i < n) for i, b in enumerate(batch["legal"])) and
          all(v == [None]*6 for v in batch["values"][n:]) and
          all(len(v) == 6 and all(type(x) in (int, float) and math.isfinite(x) and 0 <= x <= 1
                                  for x in v) for v in batch["values"][:n]), "mask")
    return batch["values"][:n]


def selection(c, r, actor, prev):
    check(r["episode"] == c["game"] and r["id"] == actor and r["room"] == c["origin"] and
          r["previousSeq"] == prev and all(r[k] == c[k] for k in ("seat", "seq", "frame", "legal")),
          "rank mismatch")
    scores, target = r["scores"], r["pick"]["actual"]
    check(len(scores) == len(c["legal"]) and all(type(v) in (int, float) and math.isfinite(v)
          for v in scores), "bad scores")
    check(type(target) is int and r["original"] == target and
          (target in c["legal"] if scores else target == 0), "illegal choice")
    if not scores:
        return None
    index = c["legal"].index(target)
    check(index == scores.index(max(scores)), "rank winner")
    return index


def valid(k, action):
    return k > 1 and action["issued"] is not None and action["outcome"] != "censored"


def check_delivery(before, closed, frame):
    prior = before["previous"]
    check(prior == closed and (prior is None or prior["end"] <= frame and prior["outcome"] != "censored"),
          "wrong delivery")
    return None if prior is None else prior["seq"]


def match_episode(reg, data, endpoint):
    """Rebuild from native taps. Seq indexes executions, call indexes ranks, outer indexes Choose."""
    name = reg["game"]
    tape = data["runtime"]
    counts = Counter()
    issued, completed, calls, last, held = {}, {}, [], {}, {}
    deliveries = []
    cursor = frame = 0

    def peek():
        check(cursor < len(tape), "truncated runtime")
        return tape[cursor][1]["channel"]

    def take(channel, nested=True):
        nonlocal cursor, frame
        check(peek() == channel, "expected "+channel+" at "+str(cursor+1))
        line, row = tape[cursor]
        cursor += 1
        check(row["episode"] == name and row["ordinal"] == cursor and
              (frame == row["frame"] if nested else frame <= row["frame"] <= endpoint["ticks"]),
              "runtime scope/clock")
        frame = row["frame"]
        return line, row["data"]

    def start(s, origin, target, options, link=None, prior=None):
        line, event = take("execution")
        counts[s, "exec"] += 1
        seq = counts[s, "exec"]
        check(event == dict(seat=s, seq=seq, origin=origin, goal=target, legal=options), "execution")
        issued[s, seq] = dict(game=name, seat=s, seq=seq, start=frame, origin=origin,
                              target=target, legal=options, previousSeq=prior, rankRow=link,
                              executionLine=line, callbacks=[])

    def close(expected=None):
        line, a = take("actions", expected is not None)
        s, n = a["actor"], a["seq"]
        check(s in SEATS and expected in (None, s) and n == counts[s, "closed"]+1 and
              (s, n) in issued and a["episode"] == name and a["end"] == frame, "close order")
        x = issued[s, n]
        cb = x["callbacks"]
        check(all(x[k] == a[k] for k in ("start", "target", "origin", "legal", "previousSeq"))
              and len(cb) == a["requests"] and a["issued"] == (cb[0][0] if cb else None), "dispatch")
        status = {"completed": ("entered",), "failed": ("native_deadline",),
                  "interrupted": ("contact", "policy_change", "station", "safety", "entered_unissued",
                                  "expired_unissued", "actor_dead", "incapacitated", "retry", "reassigned",
                                  "other_destination"), "censored": ("episode_end", "record_lost")}
        check(a["reason"] in status[a["outcome"]] and (cb or a["outcome"] not in ("completed", "failed")),
              "outcome")
        x.update(end=frame, issued=a["issued"], outcome=a["outcome"], reason=a["reason"],
                 closeLine=line, actionLine=data["actions"][len(completed)][0],
                 localValid=valid(len(a["legal"] or []), a))
        completed[s, n] = a
        counts[s, "closed"] += 1

    _, actors = take("starts")
    check(actors["ids"] == reg["hunters"] and actors["episode"] == name and
          len(set(actors["ids"]+[reg["entrant"]])) == 3, "registration")
    while peek() != "closure":
        k = peek()
        if k == "actions":
            close()
            continue
        line, d = take(k, False)
        if k == "switches":
            check(d["episode"] == name and d["frame"] == frame and
                  (d["actor"], d["seq"]) in issued and (d["actor"], d["seq"]) not in completed, "switch")
            continue
        s = d["seat"]
        check(s in SEATS, "seat")
        n = counts[s, "exec"]
        active = n > counts[s, "closed"]
        if k == "seek_enter":
            goal = d["goal"]
            check(goal == held[s] == last[s] and d["active"] == (n if active else 0), "seek")
            if not active:
                start(s, d["origin"], goal, None)
                n += 1
            first, call = take("callback")
            back, answer = take("callback_return")
            end, ret = take("seek_return")
            check(call == answer == ret == dict(seat=s, seq=n, goal=goal), "callback identity")
            sent = issued[s, n]["callbacks"]
            check(not sent or frame > sent[-1][0], "duplicate callback")
            sent.append([frame, first, back, end])
            continue
        check(k == "enter", "unexpected tap")
        counts[s, "outer"] += 1
        check(d["call"] == counts[s, "outer"], "outer order")
        if peek() == "return":
            _, ret = take("return")
            check(ret == dict(seat=s, call=d["call"], target=held[s]), "cached return")
            continue
        if peek() == "actions":
            close(s)
        before_line, before = take("before")
        check(before["seat"] == s, "before seat")
        prev = check_delivery(before, completed.get((s, n)), frame)
        route_line, envelope = take("route_inputs")
        c, X = project(envelope, reg)
        counts[s, "call"] += 1
        check((s, frame, d["origin"], counts[s, "call"], n+1) ==
              tuple(c[key] for key in ("seat","frame","origin","call","seq")), "cross slot")
        rank_line, r = take("ranks")
        pick = selection(c, r, actors["ids"][SEATS.index(s)], prev)
        j = len(calls)
        ref = dict(**c, outer=d["call"], enterLine=line, routeLine=route_line, rankLine=rank_line,
                   routeRow=data["route_inputs"][j][0], rankRow=data["ranks"][j][0], binding=envelope["binding"])
        calls.append((ref, X, pick, r["scores"]))
        deliveries.append(dict(game=name, seat=s, call=c["call"], beforeLine=before_line, frame=frame,
                               previousSeq=prev, closeLine=issued[s, prev]["closeLine"] if prev else None))
        held[s] = c["legal"][pick] if pick is not None else None
        if pick is not None:
            last[s] = held[s]
            start(s, d["origin"], held[s], c["legal"], ref["rankRow"], prev)
            if (s, n) in issued and (s, n) not in completed:
                close(s)
        _, ret = take("return")
        check(ret == dict(seat=s, call=d["call"], target=held[s]), "return")
    _, closure = take("closure", False)
    check(closure["episode"] == name and closure["end"] == closure["sampled"] == frame == endpoint["ticks"]
          and closure["lost"] is False and closure["fallbacks"] == 0 and issued.keys() == completed.keys()
          and closure["counts"] == {s: counts[s,"closed"] for s in SEATS}, "final")
    for ch in ("senses", "positions"):
        _, meta = take(ch)
        check(meta["episode"] == name, "wrong telemetry")
    check(cursor == len(tape) and len(calls) == len(data["ranks"]), "coverage")
    return calls, list(issued.values()), deliveries


def episode_inputs(rnd, z, report):
    names = EPISODES[rnd]
    if rnd == "107":
        for name, old in zip(names, report["episodes"]):
            d = name+"/"
            reg = decode(z.read(d+"registration.json"))
            ref = decode(z.read(d+"referee.json"))
            judge = ref["judge"]
            check(reg["game"] == ref["episode"] == judge["episode"] == name and
                  reg["source"] == "native-development" and ref["verified"] is True and ref["mode"] == "N" and
                  reg["hunters"] == judge["hunters"] == ref["actors"] and reg["entrant"] == judge["entrant"]
                  and digest(encode(reg)) == ref["registration"] and reg["pid"] == ref["pid"], "native registration")
            endpoint = {k: judge["at90"][k] for k in ("ticks", "win")}
            check(endpoint == old["at90"], "native endpoint")
            yield reg, split_files(z, d, [name])[name], dict(endpoint, game=name, geometry=reg["geometry"],
                  scope="accepted-development", trainable=False, missingHunterTicks=0, source=d+"referee.json")
    else:
        tapes = split_files(z, "formal/", names)
        events = rows(z, "formal/events")
        for name, job, old in zip(names, decode(z.read("jobs.json")), report["episodes"]):
            group = [(i, r) for i, r in enumerate(events, 1) if r["game"] == name]
            (_, stage), = [(i, r) for i, r in group if r["kind"] == "stage"]
            (end_line, end), = [(i, r) for i, r in group if r["kind"] == "endpoint"]
            ids = stage["data"]["ids"]
            judge = old["judgment"]
            check(job["episode"] == judge["episode"] == name and job["mode"] == "N" and
                  ids == old["ids"] == judge["hunters"]+[judge["entrant"]] and
                  end["data"]["terminal"] is True and end["tick"] == judge["at90"]["ticks"] and
                  end["data"]["win"] is judge["at90"]["win"], "formal binding")
            reg = dict(game=name, geometry=job["geometry"], opening=job["opening"], hunters=ids[:2], entrant=ids[2])
            yield reg, tapes[name], dict(game=name, geometry=reg["geometry"], ticks=end["tick"],
                  win=end["data"]["win"], scope="PARTIAL-formal-diagnostic", trainable=False,
                  missingHunterTicks=old["short"], source="formal/events.jsonl:"+str(end_line))


def collisions(X, pick, scores):
    groups = defaultdict(list)
    for i, values in enumerate(X):
        groups[tuple(values)].append(i)
    duplicates = [group for group in groups.values() if len(group)>1]
    tied = next((group for group in duplicates if pick in group), [])
    pairs = [(i,j) for group in duplicates for i,j in combinations(group, 2)]
    different = [(i,j) for i,j in pairs if scores[i] != scores[j]]
    return dict(distinct=len(groups), duplicateGroups=duplicates, identicalPairs=len(pairs),
                differentScorePairs=len(different), others=[j for j in tied if j!=pick],
                earlier=bool(tied and tied[0] < pick))


def summarize(indices, features, labels, actions, delivery):
    stats = {}
    order = defaultdict(list)
    slots = {(q["game"], q["seat"], q["seq"]): q for q in actions}
    for row,(ref,X,pick,prev) in enumerate(zip(indices,features,labels,delivery), 1):
        action = slots[ref["game"],ref["seat"],ref["seq"]]
        multi, sent, effective = len(X)>1, action["issued"] is not None, action["localValid"]
        st = ref["collision"]
        buckets = [ref["round"], ref["game"], ref["game"]+"/"+ref["seat"]]
        for key in buckets:
            c, uniqueX, status = stats.setdefault(key, (Counter(), set(), Counter()))
            uniqueX.update(map(tuple, X))
            status[action["outcome"]] += 1
            c.update(ranked=1, candidates=len(X), unselected=len(X)-1, multi=int(multi),
                     distinctWithin=st["distinct"], duplicateCalls=int(bool(st["duplicateGroups"])),
                     duplicateGroups=len(st["duplicateGroups"]), duplicateItems=sum(map(len,st["duplicateGroups"])),
                     identicalPairs=st["identicalPairs"], differentScorePairs=st["differentScorePairs"],
                     delivered=int(prev["previousSeq"] is not None), unsent=int(not sent),
                     sent=int(sent), valid=int(effective), chosenTwin=int(bool(st["others"])),
                     twinSent=int(sent and bool(st["others"])), twinValid=int(effective and bool(st["others"])),
                     earlier=int(st["earlier"]), earlierSent=int(sent and st["earlier"]),
                     earlierValid=int(effective and st["earlier"]))
        order[tuple(map(tuple,X))].append((row,pick))
    groups = {key: dict(c, distinctUnion=len(u), closures=dict(s)) for key,(c,u,s) in stats.items()}
    identical = [v for v in order.values() if len(v)>1]
    return dict(groups=groups, repeatedOrderedInputs=identical,
                differentPickForSameOrderedInputs=[v for v in identical if len({p for _,p in v})>1])


def run(opened):
    index, features, picks, actions, delivery, endpoints = [], [], [], [], [], []
    examples = {}
    for rnd,(z, report) in opened.items():
        for reg,data,endpoint in episode_inputs(rnd,z,report):
            seq,acts,seen = match_episode(reg,data,endpoint)
            actions.extend(acts)
            delivery.extend(seen)
            endpoints.append(endpoint)
            for ref,X,pick,scores in seq:
                check(pick is not None, "empty not in frozen ranked cohort")
                ref.update(round=rnd, collision=collisions(X,pick,scores))
                features.append(X)
                index.append(ref)
                picks.append(pick)
                for group in ref["collision"]["duplicateGroups"]:
                    for i,j in combinations(group,2):
                        if scores[i] != scores[j]:
                            category = "selectedLater" if pick == j else "selectedEarlier" if pick == i else "nonwinner"
                            examples.setdefault(rnd+"/"+category, dict(row=len(index), indices=[i,j], values=X[i],
                                scores=[scores[i],scores[j]], choice=pick, category=category))
    summary = summarize(index, features, picks, actions, delivery)
    for rnd,expected in [("107", (29,435,26)), ("108",(10,238,9))]:
        agg = summary["groups"][rnd]
        check(tuple(agg[k] for k in ("ranked","candidates","valid")) == expected, "unexpected counts "+rnd)
        for old,game in zip(opened[rnd][1]["episodes"], EPISODES[rnd]):
            c = summary["groups"][game]
            for k,a in (("ranked","nonempty"),("candidates","options"),("valid","valid"),
                        ("sent","ranked_sent"),("delivered","delivered")):
                check(c[k] == old["counts"][a], game+"/"+k)
    width = 64  # Fixed validation ceiling, independent of all other samples. No truncation.
    tensors = [pad(X,width) for X in features]
    check([unpad(t) for t in tensors] == features, "irreversible padding")
    summary.update(examples=examples, rankedRows=len(index), width=width, columns=COLUMNS,
                   trainable=0, executionCount=len(actions), restored=sum(q["legal"] is None for q in actions))
    return {"report.json": encode(summary), "terminals.json":encode(endpoints),
            **{name+".jsonl": b"".join(map(encode, items)) for name,items in
               [("tensor",tensors),("index",index),("choice",picks),("execution",actions),("delivery",delivery)]}}


def code_pin():
    return {name:digest(Path(__file__).with_name(name).read_bytes()) for name in CODE}


def main():
    check(len(sys.argv)==3 and sys.argv[1]=="build", "build NEW_EXTERNAL_DIRECTORY")
    out = Path(sys.argv[2]).resolve()
    check(out.parent.is_dir() and not out.exists() and Path("/private/tmp") in out.parents, "fresh external output")
    out.mkdir(mode=0o700)
    lock(out)
    artifacts = run(sources())
    receipt = dict(version=VERSION, code=code_pin(), sources=PINS, trainable=False,
                   outcomes={"107":"ACCEPTED-development", "108":"PARTIAL-diagnostic"},
                   outputs={name:digest(body) for name,body in artifacts.items()})
    for name, body in {**artifacts, "receipt.json":encode(receipt)}.items():
        with (out/name).open("xb") as fd:
            fd.write(body)
    print(VERSION, "receipt", digest(encode(receipt)))


if __name__ == "__main__":
    main()
