"""Independent scalar audit of a single pinned, post-signature diagnostic. No engine or torch."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "validation_graph"), str(ROOT / "validation_modules")]
from reference import ZERO, domain, forward, fraction, match, model, require, same, strict
from stream import observation
from math_reader import CHILD, PARENT, FEATURES, pinned, proposal, score, weights
from modules_reader import local_points

ZIP = "92b38012bb4eb9d58d98c7584700ea2d2b97d2262108ebb7ae68bbd2b95e48f7"
RECEIPT = "8b61d8315644b4ff770504b7497c1d800ba0a25fd3e03ee45fce1ad117d73166"
TRACE = "9e2d3f6e35656d137b260b89575d1b71c4754d1d832631d6c4297b566c7b71d7"
PROBES = ("history", "claim", "received_visit", "clue", "path", "progress")
HEADS = {"point": ("space", "choice"), "request": ("cooperation", "include"),
         "query": ("state", "requested"), "ladder": ("interaction", "requested")}


def equal(a, b, label):
    require(same(a, b), label)


def options(o):
    _, legal = domain(o["ids"], o["links"], o["at"])
    keep = o["goal"]
    # In these four games the recorded mask has no additional removed/invalid representatives.
    # This stronger equality is specific to this archive, not a universal in-engine mask rule.
    allow = [i != keep and keep != o["at"] for i in legal]
    equal(o["mask"], allow, "current room, duplicate keep or final approach")
    return ([keep] if keep is not None else []) + [i for i, enabled in zip(legal, allow) if enabled]


def edits(o):
    # Use availability in the source primitives. Never infer missingness from a zero magnitude.
    if any(o["before"]):
        yield "history", o, ZERO
    for field, name, column in (("claim", "claim", 4), ("peer", "received_visit", 2)):
        if any(v is not None for v in o[field]):
            nodes = [r[:column] + [1., 0.] + r[column+2:] for r in o["x"]]
            yield name, dict(o, x=nodes), o["before"]
    s = o["scene"]
    if o["signal"] is not None:
        nodes = [r[:10] + [0.] + r[11:] for r in o["x"]]
        yield "clue", dict(o, scene=s[:10]+[0.]*5+s[15:], x=nodes), o["before"]
    if o["path"] is not None:
        yield "path", dict(o, scene=s[:6]+[0., 0.]+s[8:]), o["before"]
    if o["canKeep"] and o["task"]["gap"] is not None:
        yield "progress", dict(o, scene=s[:4]+[0., 0.]+s[6:]), o["before"]


def replay(w, o, turn, reported, errors):
    d = turn["data"]
    keys = options(o)
    equal(len(keys), reported["options"], "legal count")
    y = forward(w, o, o["before"])
    errors.append(match(o["extra"], y["extra"], "extras"))
    for k in ("after", "fused", "scores", "value", "keepScore"):
        if y[k] is None:
            require(d[k] is None, k)
        else:
            errors.append(match(d[k], y[k], k))
    equal([d[k] for k in ("choice", "index", "goal", "mask", "legal")],
          [y["choice"], y["index"], y["goal"], o["mask"], o["legal"]], "proposal")
    equal([reported["goal"], reported["action"]], [y["goal"], y["choice"]], "factual choice")
    probes = list(edits(o)) if len(keys) >= 2 else []
    equal(sorted(reported["tests"]), sorted(p[0] for p in probes), "eligible masks")
    flips, cleared = [], None
    rank = sorted(keys, key=lambda i: -y["allScores"][i])
    for name, alt, memory in probes:
        z = forward(w, alt, memory)
        if name == "claim":
            require(z["extra"][-1] == 0, "fresh claim")
        if name == "history":
            equal(y["nodes"], z["nodes"], "memory must not enter GNN")
            if y["goal"] == z["goal"]:
                cleared = z["fused"]
        new = max(keys, key=z["allScores"].__getitem__)
        if new != rank[0]:
            flips.append(name)
        pair = [rank[0], new if new != rank[0] else rank[1]]
        test = reported["tests"][name]
        equal([test["goal"], test["scoreIDs"]], [z["goal"], [o["ids"][i] for i in pair]], "winner/rival")
        delta = [z["allScores"][i]-y["allScores"][i] for i in keys]
        for k, a in (("original", y), ("modified", z)):
            errors.append(match(test[k], [a["allScores"][i] for i in pair], k))
        errors.append(match(test["spread"], max(delta)-min(delta), "legal spread"))
    equal(reported["flips"], flips, "discrete G1 change")
    return y, cleared


def advice(r, o, out, cleared, heads, points, errors):
    d = r["data"]
    h, field = HEADS[r["kind"]]
    equal([r["module"], d["goal"]], [h, out["goal"]], "head identity")
    i = o["ids"].index(out["goal"])
    x = o["x"][i]
    if h == "space":
        v = points[r["seat"], d["rankSeq"]]
        equal(v["binding"], d["binding"], "spatial binding")
        ids, local = local_points(v, out["goal"])
        equal(ids, d["ids"], "point IDs")
        errors.append(match(d["rows"], local, "spatial rows"))
    else:
        if h == "cooperation":
            local = [x[0], *x[2:7], *o["scene"][13:15]]
        else:
            require(h == "state", "unexpected scored interaction in fixed archive")
            v, m, air = d["status"]
            local = fraction(v, m)+fraction(air, 100)+[x[13], x[6], o["scene"][7], o["scene"][13]]
        errors.append(match(d["local"], local, "local inputs"))
        local = [local]

    def compute(fused):
        values = [score(heads[h], fused, out["nodes"][i], a) for a in local]
        values = values if h == "space" else values[0]
        return values, proposal(h, values)

    before, b = compute(out["fused"])
    equal(b, d[field], "original suggestion")
    errors.append(match(d["scores" if h == "space" else "score"], before, "original head"))
    if cleared is not None:
        after, a = compute(cleared)
        return b, a, before, after


def check_game(read, tag, rows, trace, w, heads, errors):
    pending, previous, clock, sent = {}, {}, {}, set()
    lookup = {}
    mode = "shadow" if tag in ("a0", "b1") else "active"
    game, i = rows[0]["game"], tag[1]
    require(game.endswith("-"+tag[0]+"-"+i+"-L"), "game")
    points = {(r["seat"], r["seq"]):r["data"] for r in read("spatial"+i) if r["kind"] == "choice"}
    changes, reroutes = [], []
    for n, r in enumerate(read("graph"+i), 1):
        d, s = r["data"], r["seat"]
        equal([r["game"], r["mode"]], [game, "active"], "graph source")
        if r["kind"] == "seek" and d["sent"] and not d["final"]:
            sent.add((s, r["seq"]))
        elif r["kind"] == "end" and d["reason"] == "retired":
            previous[s] = ZERO
        elif r["kind"] == "observation":
            require(s not in pending, "open observation")
            match(d["before"], previous.get(s, ZERO), "actual personal prefix")
            task = d["task"]
            o = observation(d, task, clock.get(s), task["gap"] if task else None, (s, r["seq"]) in sent)
            clock[s] = d["now"]
            pending[s] = n, o, r["call"]
        elif r["kind"] == "proposal":
            line, o, call = pending.pop(s)
            row = rows[len(lookup)]
            keys = ("game","seat","actor","frame","event","call","taskId","seq")
            equal([row[k] for k in keys], [r[k] for k in keys], "decision owner")
            equal([row["observationLine"],row["proposalLine"],row["mode"],call], [line,n,mode,r["call"]], "origin")
            base, alt = replay(w, o, r, row, errors)
            previous[s] = d["after"]
            key = (game, s, r["actor"], r["event"])
            require(key not in lookup, "duplicate decision")
            lookup[key] = (o, base, alt, row)
            def compare(name):
                v = row["tests"][name]
                return [n, s, r["actor"], r["frame"], call, base["goal"], v["goal"]]
            if "history" in row["flips"]:
                changes.append(compare("history"))
            if o["canKeep"] and d["viaRank"]:
                reroutes.append(compare("path"))
    require(not pending and len(lookup)==len(rows)==trace["observations"], "graph completeness")
    for actual, label, key in ((changes,"changes","zero"), (reroutes,"reassignments","hiddenPathGoal")):
        equal(actual, [[x[c] for c in ("proposal","seat","actor","frame","call","actual", key)]
                       for x in trace[label]], "prior TRACE "+label)
    accepted, changed = Counter(), Counter()
    eligible = []
    for n, r in enumerate(read("modules"+i), 1):
        d, k = r["data"], r["kind"]
        equal([r["game"],r["mode"],r["ordinal"]], [game,mode,n], "module order")
        if k not in HEADS:
            continue
        h, field = HEADS[k]
        if d["reason"] is not None:
            equal(d[field], False if h == "state" else None, "blocked default")
            require(not d["scores"] if h == "space" else d["score"] is None, "blocked score")
            continue
        key = game, r["seat"], r["actor"], r["proposal"]
        o, base, alt, row = lookup[key]
        require(r["graphEvent"] >= key[-1] and row["frame"] <= r["frame"], "future proposal")
        accepted[key, h] += 1
        result = advice(r, o, base, alt, heads, points, errors)
        if result is None:
            continue
        b, a, before, after = result
        eligible.append((h, key, b != a))
        if b != a:
            rec = row["suggestions"][changed[key]]
            changed[key] += 1
            equal([rec["head"], rec["moduleLine"], rec["moduleFrame"], rec["moduleEvent"],rec["before"],rec["after"]],
                  [h,n,r["frame"],r["event"],b,a], "changed head")
            if h == "space":
                equal(rec["pointIDs"], d["ids"], "point identity")
            for m, v in (("original",before), ("modified",after)):
                errors.append(match(rec[m], v, "head score"))
    for key, (_, _, _, row) in lookup.items():
        equal(row["legalG2"], {h: accepted[key,h] for h in FEATURES if accepted[key,h]}, "eligible queries")
        equal(len(row["suggestions"]), changed[key], "flips per anchor")
    return eligible


def review(path, report):
    require(sha256(path.read_bytes()).hexdigest() == ZIP, "archive pin")
    doc = strict(report.read_bytes())
    equal([doc[k] for k in ("schema","source","receipt","graph","modules")],
          ["intent-effects/1",ZIP,RECEIPT,PARENT,CHILD], "report binding")
    trace = strict(pinned((ROOT/"validation_modules/trace_memory.json").read_bytes(), TRACE))
    games, log, errors = {}, defaultdict(list), []
    tags = {"a0","a1","b0","b1"}
    require(set(doc["games"]) == tags and set(doc["modes"]) == {"active", "shadow"} and
            all(r["tag"] in tags for r in doc["observations"]), "groups")
    with ZipFile(path) as z:
        pinned(z.read("evidence/receipt.json"), RECEIPT)
        w = model(z.read("evidence/run/pending/graph.json"), PARENT)
        heads = weights(strict(pinned(z.read("evidence/run/pending/modules.json"), CHILD)))
        for tag in ("a0","a1","b0","b1"):
            def read(name):
                raw = z.read("evidence/run/output/"+tag[0]+"/capture/"+name+".jsonl")
                return map(strict, raw.splitlines())
            rows = [r for r in doc["observations"] if r["tag"] == tag]
            info = doc["games"][tag]
            equal([info["game"], info["mode"]], [rows[0]["game"], rows[0]["mode"]], "group identity")
            require(0 <= info["maxG2Error"] <= 1e-10, "factual head error")
            games[tag] = check_game(read, tag, rows, trace["games"][tag], w, heads, errors)
            for group in ("all",rows[0]["mode"],tag):
                log[group].extend(games[tag])
    summary = {}
    for group, events in log.items():
        rows = [r for r in doc["observations"] if group in ("all", r["tag"], r["mode"])]
        ref = (doc["summary"] if group=="all" else doc["games" if group in games else "modes"][group])
        equal([ref["calls"],ref["multi"]],[len(rows),sum(r["options"]>=2 for r in rows)], "denominator")
        require(max(r["error"] for r in rows)==ref["maxError"]<=1e-10,"baseline error")
        for name in PROBES:
            active = [r for r in rows if name in r["tests"]]
            spread = [r["tests"][name]["spread"] for r in active]
            equal(ref["g1"][name], dict(eligible=len(active), flips=sum(name in r["flips"] for r in rows),
                  relative=sum(v>1e-9 for v in spread), maxSpread=max(spread, default=None)), "G1 summary")
        for h in FEATURES:
            calls = [(anchor, flip) for name, anchor, flip in events if name == h]
            equal(ref["g2"][h], dict(legal=sum(r["legalG2"].get(h,0) for r in rows), eligible=len(calls),
                  flips=sum(v for _,v in calls), proposals=len(set(a for a,_ in calls)),
                  changedProposals=len(set(a for a,v in calls if v))), "G2 summary")
        summary[group] = {k:ref[k] for k in ("calls", "multi", "g2")}
    return dict(archive=ZIP, report=sha256(report.read_bytes()).hexdigest(), trace=TRACE,
                checked=len(errors), maxAbsoluteError=max(errors), g1=doc["summary"]["g1"],
                g2=summary["all"]["g2"], calls=summary["all"]["calls"], multi=summary["all"]["multi"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("archive", type=Path)
    p.add_argument("report", type=Path)
    args = p.parse_args()
    print(json.dumps(review(args.archive, args.report), indent=2, sort_keys=True, allow_nan=False))
