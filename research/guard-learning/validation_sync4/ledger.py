"""Read-only numerical checks for ONE ordered four-episode update. No optimizer."""
import math
import re

from validation_endurance import audit as old
from validation_endurance.streams import check, fields, sha
from validation_series.summary import checkpoint, anchor, key, dot, vector

SLOTS = ("a", "b", "c", "d")
CAP = 5
WAVE = "wave-a-b-c-d"
SCOPE = "isolated-sync-four"
SCHEMA = "sync-four/1"
STATUS = "PASS_PRIVATE_SYNC4"
LIMITS = dict(process=600, total=900, perPidSamples=4872, combinedSamples=19488)
EPS = 2e-12


def tickets(start, counts):
    check(type(start) is int and len(counts) == 4 and
          all(type(x) is int and x >= 0 for x in counts), "four counts")
    stop = start + 4*max(counts)
    check(0 <= start <= stop < 2**53, "unsafe counter")
    used = sorted(start+s+4*k for s, n in enumerate(counts) for k in range(n))
    return stop, used, sorted(set(range(start, stop)).difference(used))


def forward(model, rows, draw):
    """Preserve the signed scalar reduction order of the 6→8→1 head."""
    w = model["theta"]
    h = [[math.tanh(dot(w[j:j+6], x)+w[j+6]) for j in range(0, 56, 7)] for x in rows]
    scores = [dot(model["base"], x)+dot(w[56:], z) for x, z in zip(rows, h)]
    top = max(scores, default=0.)
    e = [math.exp(v-top) for v in scores]
    total = math.fsum(e)
    p = [v/total for v in e]
    index = next((i for i in range(len(p)) if draw < math.fsum(p[:i+1])), len(p)-1)
    return scores, p, index, h


def log_gradient(w, rows, p, index, hidden):
    g = [0.]*64
    for i, (x, h) in enumerate(zip(rows, hidden)):
        a = float(i == index)-p[i]
        for j, t in enumerate(h):
            g[56+j] += a*t
            d = a*w[56+j]*(1-t*t)
            for l, y in enumerate(x+[1.]):
                g[7*j+l] += d*y
    return g


def episode(cp, domain, slot, ep, previous=None):
    fields(ep, "episode", start=cp["cursor"], slot=slot, model=cp["policy"])
    check(type(ep["reward"]) is int and ep["reward"] in (-1, 1), "reward")
    calls, grads = {"h0": 0, "h1": 0}, []
    empty = forced = changed = switched = 0
    errors = dict(score=0., probability=0.)
    for k, r in enumerate(ep["requests"]):
        counter = cp["cursor"]+4*k+slot
        at = f"{ep['game']} #{counter}"
        check(set(r) == {"counter", "seat", "call", "rows", "draw", "index", "probabilities", "scores"},
              at+" fields")
        draw = (int(sha(f"{domain}/110/{counter}".encode())[:13], 16)+.5)/2**52
        check(r["seat"] in calls and type(r["index"]) is int, at+" seat/index")
        calls[r["seat"]] += 1
        fields(r, at, counter=counter, call=calls[r["seat"]], draw=draw)
        rows = r["rows"]
        check(isinstance(rows, list) and len(rows) <= 64 and all(
            vector(row, 6) and all(0 <= x <= 1 for x in row) and
            row[3] in (1, .5, 1/3, .25, .2, 1/6) and row[5] in (.2, .4, .6, .8, 1)
            for row in rows), at+" six columns")
        scores, p, index, h = forward(cp["model"], rows, draw)
        fields(r, at, index=index)
        for name, wanted, label in (("scores", scores, "score"), ("probabilities", p, "probability")):
            check(vector(r[name], len(rows)), at+" "+name)
            err = max((abs(a-b) for a, b in zip(wanted, r[name])), default=0.)
            check(err <= EPS, at+" "+name)
            errors[label] = max(errors[label], err)
        check(not rows or all(0 < v <= 1 for v in r["probabilities"]) and
              abs(math.fsum(r["probabilities"])-1) <= EPS, at+" probability domain")
        if previous is not None:
            prior, _, prior_index, _ = forward(previous, rows, draw)
            changed += any(abs(a-b) > EPS for a, b in zip(prior, r["scores"]))
            switched += prior_index != index
        empty += not rows
        forced += len(rows) == 1
        if len(rows) > 1:
            grads.append(log_gradient(cp["model"]["theta"], rows, p, index, h))
    signed = [ep["reward"]*math.fsum(g[j] for g in grads) for j in range(64)]
    row = dict(game=ep["game"], slot=slot, calls=calls, draws=len(ep["requests"]),
               empty=empty, forced=forced, multi=len(grads), reward=ep["reward"],
               signedGradient=key(signed))
    return row, signed, errors, dict(differentScores=changed, sameDrawChanged=switched)


def gradient4(signed):
    check(len(signed) == 4 and all(vector(g, 64) for g in signed), "four signed vectors")
    return [math.fsum(v)/4 for v in zip(*signed)]


def verify_delta(cp, child, grad, end):
    """Compare archived deltas, never form or serialize a new checkpoint."""
    checkpoint(child)
    fields(child, "child", step=cp["step"]+1, cursor=end, previous=key(cp))
    fields(child["model"], "model", parent=cp["policy"])
    errors = {"velocity": 0., "weight": 0.}
    for i, v in enumerate(child["velocity"]):
        dv = abs(v-(.5*cp["velocity"][i]+grad[i]))
        dw = abs((child["model"]["theta"][i]-cp["model"]["theta"][i])-.24*v)
        check(dv <= EPS, f"velocity[{i}]")
        check(dw <= EPS, f"weight[{i}]")
        errors["velocity"] = max(errors["velocity"], dv)
        errors["weight"] = max(errors["weight"], dw)
    return errors


def batch(src, directory, n, request, history, cp, games, domain, previous):
    def read(name):
        return src.read(directory+name+".json")

    check(len(games) == 4, "incomplete batch")
    state = key(cp)
    start = cp["cursor"]
    names = [g["game"] for g in games]
    check(len(set(names)) == 4, "reused episode")
    window, window_id = read("window")
    fields(window, "window", n=n, batch=f"pair-{n}", games=names, names=list(SLOTS), start=start, model=cp["policy"],
           state=state, step=219+n)
    fields(read("reserved")[0], "reservation", index=n, request=request, start=start,
           games=names, state=state, window=window_id)
    valid = sum(g["valid"] for g in games)
    inputs, input_id = read("input")
    fields(inputs, "four inputs", packets=[g["packetSHA"] for g in games],
           decisions=[g["release"]["record"] for g in games],
           episodes=[g["episode"] for g in games], valid=valid)
    fields(read("consumed")[0], "consumption", window=window_id, inputs=input_id)
    stats, vectors, switches = [], [], []
    worst = dict(score=0., probability=0.)
    for i, g in enumerate(games):
        fields(g, "shared packet", state=state, model=cp["policy"], step=cp["step"], domain=domain)
        fields(g["episode"], "slot binding", game=g["game"])
        row, vec, errors, shadow = episode(cp, domain, i, g["episode"], previous)
        stats.append(row)
        vectors.append(vec)
        if previous is not None:
            switches.append(shadow)
        for k in errors:
            worst[k] = max(worst[k], errors[k])
    counts, multi = ([s[k] for s in stats] for k in ("draws", "multi"))
    end, used, skipped = tickets(start, counts)
    grad = gradient4(vectors)
    metrics, mid = read("metrics")
    old.signal(multi, metrics)
    child, sid = read("child")
    check(sid == key(child), "child canonical digest")
    fields(metrics, "metrics", denominator=4, parentModel=cp["policy"], parentState=state,
           step=220+n, childState=sid, childModel=child["policy"], start=start, next=end,
           counts=counts, draws=sum(counts), multi=multi, used=used, skipped=skipped,
           slots=stats, gradient=key(grad))
    for k in ("maxScoreError", "maxProbabilityError", "maxThetaError",
              "maxVelocityError", "maxGradientError"):
        check(type(metrics[k]) in (int, float) and 0 <= metrics[k] <= EPS, "metrics."+k)
    worst.update(verify_delta(cp, child, grad, end))
    fields(history, "history", status="PASS", child=anchor(child), start=start, previous=state,
           batch=window["batch"], window=window_id, inputs=input_id, metrics=mid,
           draws=sum(counts), multi=sum(multi), retired=len(skipped), valid=valid)
    check(history.get("pairs", 1) == 1 and
          history["began"] <= history["prepared"] <= history["sealed"] <= history["ended"],
          "commit clock")
    return child, dict(batch=n+1, parent=anchor(cp), child=anchor(child), counts=counts,
                       used=used, skipped=skipped, multi=multi, valid=valid,
                       rewards=[s["reward"] for s in stats], gradient=key(grad),
                       slots=stats, shadow=switches, maxAbsError=worst,
                       collect_s=history["sealed"]-history["prepared"],
                       commit_s=history["ended"]-history["sealed"])


def history(src, req, pin, receipt, workers, domain):
    hot = src.obj("hot/result")
    ident = hot["id"]
    check(re.fullmatch("[0-9a-f]{64}", ident) and old.ROOT+"hot/in-flight.json" not in src.names,
          "private id or incomplete")
    root = "hot/"+ident+"/"
    paths = [x[len(old.ROOT):] for x in src.names if x.startswith(old.ROOT+"hot/") and "/batch-" in x]
    check(all(x.startswith(root) for x in paths) and
          {x.split("/")[2] for x in paths} == {f"batch-{j+1:05d}" for j in range(CAP)},
          "private batch set")
    plan, tag = src.read(root+"plan.json")
    check(tag == ident, "private plan hash")
    fields(plan, "plan", release=pin, batches=CAP, scope=SCOPE, seconds=LIMITS["total"])
    state = src.obj(root+"state")
    fields(state, "state", id=ident, phase="COMPLETE", pending=None)
    old.near(state["deadline"]-state["started"], LIMITS["total"], "private deadline")
    check(len(state["history"]) == len(receipt["batches"]) == CAP, "five commits")
    cp, fork = src.read("pending/fork.json")
    checkpoint(cp)
    check(fork == key(cp) == req["fork"] == req["files"]["fork.json"] and
          2**52 <= cp["cursor"] < 2**53 and key(dict(cp, cursor=12441)) == old.PARENT and
          cp["policy"] == old.MODEL and cp["step"] == 219, "published parent or private fork")
    check(plan["parent"] == anchor(cp) and src.obj("pending/study")["cursor"] == cp["cursor"],
          "private start")
    previous, last, base = None, state["started"], cp["cursor"]
    totals = dict(draws=0, retired=0, valid=0, multi=0)
    batches = []
    for n, h in enumerate(state["history"]):
        try:
            check(last <= h["began"], "commit order")
            games = [w["games"][n] for w in workers]
            child, r = batch(src, root+f"batch-{n+1:05d}/", n, pin, h, cp, games, domain, previous)
            fields(receipt["batches"][n], "receipt batch", parent=219+n, child=220+n,
                   counts=r["counts"], rewards=r["rewards"], switches=r["shadow"])
            check(child["cursor"] < base+2**23, "private counter range")
            totals["draws"] += len(r["used"])
            totals["retired"] += len(r["skipped"])
            totals["valid"] += r["valid"]
            totals["multi"] += sum(r["multi"])
            batches.append(r)
            last, previous, cp = h["ended"], cp["model"], child
        except (KeyError, TypeError, IndexError, ValueError) as exc:
            raise ValueError(f"commit {n+1}: {exc}") from exc
    fields(state["completed"], "commit tail", index=CAP, run=ident, window=h["window"])
    check(cp["cursor"]-base == totals["draws"]+totals["retired"], "cursor conservation")
    check(last <= state["changed"] <= state["deadline"] and state["parent"] == anchor(cp)
          and last <= src.obj("complete")["at"], "final commit")
    fields(hot, "private result", phase="COMPLETE", accepted=20, batches=CAP, updates=CAP,
           error=None, current=None, parent=anchor(cp), started=state["started"],
           deadline=state["deadline"], **totals)
    fields(receipt, "private receipt", privateHead=key(cp), training=hot, slotsSwitched=16,
           changedScores=sum(s["differentScores"] for b in batches for s in b["shadow"]),
           sameDrawChanged=sum(s["sameDrawChanged"] for b in batches for s in b["shadow"]),
           sealedDraws=totals["draws"]+totals["retired"])
    return batches, totals
