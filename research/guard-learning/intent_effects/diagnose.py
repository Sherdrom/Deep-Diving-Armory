"""One-decision PyTorch probes on the admitted four-game development capture only."""
import argparse
from collections import Counter
from dataclasses import dataclass, field
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "validation_modules")]
from intent_graph.network import Policy, choose
from intent_modules.module_model import Modules, ORDER, reduce_action
from native_report import lifecycle, custody, one, strict, pinned, fields, require
from modules_reader import PARENT, CHILD, tickets, index_runtime
from reference import domain, match, same

RECEIPT = "8b61d8315644b4ff770504b7497c1d800ba0a25fd3e03ee45fce1ad117d73166"
TOL = 1e-10
PROBES = ("history", "claim", "received_visit", "clue", "path", "progress")
DECISIONS = dict(point=("space", "choice"), request=("cooperation", "include"),
                 query=("state", "requested"), ladder=("interaction", "requested"))


def tensor(values):
    return torch.tensor([values], dtype=torch.float64)


def variants(x, adj, scene, extra, old):
    """Each mask starts from the original tensors. No modified state is committed."""
    if old.count_nonzero():
        yield "history", (x, adj, scene, extra, torch.zeros_like(old))
    for name, age in (("claim", 4), ("received_visit", 2)):
        if (x[0, :, age+1] == 1).any():
            nodes, aux = x.clone(), extra.clone()
            nodes[:, :, age] = 1
            nodes[:, :, age+1] = 0
            if name == "claim":
                aux[0, 5] = 0
            yield name, (nodes, adj, scene, aux, old)
    for name, start, end in (("clue", 10, 15), ("path", 6, 8), ("progress", 4, 6)):
        if scene[0, start] == 1:
            now = scene.clone()
            now[:, start:end] = 0
            nodes = x
            if name == "clue":
                nodes = x.clone()
                nodes[:, :, 10] = 0
            yield name, (nodes, adj, now, extra, old)


@dataclass
class Turn:
    ref: dict
    args: tuple
    ids: list
    legal: list
    mask: list
    keep: object
    eligible: list
    out: object
    node: int
    error: float
    heads: list = field(default_factory=list)


def replay(net, obs, proposal, ref):
    ids, keep = obs["ids"], obs["dest"] if obs["canKeep"] else None
    _, legal = domain(ids, obs["links"], obs["at"])
    mask = obs["mask"]
    rooms = [ids[i] for i in legal]
    require(same(rooms, obs["legal"]) and obs["origin"] == ids[obs["at"]], "named domain")
    require(keep is None or keep == obs["at"] or keep in legal, "keep outside domain")
    require(len(mask) == len(legal) and all(type(v) is bool for v in mask), "mask")
    eligible = [i for i, allowed in zip(legal, mask) if allowed]
    require(keep not in eligible and (not obs["scene"][8] or not eligible), "keep mask")
    if keep is not None:
        eligible.insert(0, keep)
    adj = torch.zeros((1, len(ids), len(ids)), dtype=torch.float64)
    for i, row in enumerate(obs["links"]):
        if row:
            adj[0, i, row] = 1 / len(row)
    args = (tensor(obs["x"]), adj, tensor(obs["scene"]), tensor(obs["extra"]), tensor(obs["before"]))
    out = net(*args)
    scores = out.scores[0]
    node = choose(scores, legal, mask, keep)
    if node is None:
        goal, index, action = None, -1, "empty"
    elif node == keep:
        goal, index, action = ids[node], None, "keep"
    else:
        goal, index = ids[node], legal.index(node)
        action = "investigate" if obs["x"][node][10] else "patrol"
    fields(proposal, "original actor", legal=rooms, mask=mask, source="graph", goal=goal,
           choice=action, index=index, viaRank=action != "keep")
    checks = dict(scores=scores[legal].tolist(), value=out.value.item(),
                  after=out.hidden[0].tolist(), fused=out.fused[0].tolist())
    if keep is None:
        require(proposal["keepScore"] is None, "unexpected keep score")
    else:
        checks["keepScore"] = scores[keep].item()
    err = max(match(proposal[k], v, k, TOL) for k, v in checks.items())
    return Turn(dict(ref, goal=goal, action=action, options=len(eligible)), args, ids,
                legal, mask, keep, eligible, out, node, err)


def graph_turns(net, game, actors, graph, ev, rt):
    calls, _ = index_runtime(rt, game, actors)
    tickets(game, graph, rt, ev, None)
    layout = one(list(enumerate(ev)), "graph")[1]["data"]
    turns, opened, pending, completed = {}, {}, {}, set()
    last = {s: [0.]*64 for s in actors}
    seq = Counter()
    for line, row in enumerate(graph, 1):
        s, k, d = row["seat"], row["kind"], row["data"]
        seq[s] += 1
        fields(row, "graph identity", schema="intent-graph/1", game=game, seat=s,
               actor=actors[s], mode="active", event=seq[s])
        key = s, row["call"]
        if k == "observation":
            require(s not in opened and key not in completed, "duplicate observation")
            fields(calls[key], "native call", origin=d["origin"], frame=row["frame"])
            fields(d, "loaded geometry", ids=layout["ids"], links=layout["links"])
            match(d["before"], last[s], "personal history", TOL)
            opened[s] = line, row
        elif k == "proposal":
            obs_line, o = opened.pop(s)
            fields(row, "proposal owner", **{a: o[a] for a in ("call","frame","taskId","seq")})
            ref = {a: row[a] for a in ("game","seat","actor","frame","event","call","taskId","seq")}
            ref.update(observationLine=obs_line, proposalLine=line)
            turn = replay(net, o["data"], d, ref)
            call = calls[key]
            require(s not in pending and (call["target"] or None) == d["goal"]
                    and ("wire" in call) == d["viaRank"], "native target")
            if d["viaRank"]:
                fields(call["wire"], "runtime rooms", legal=d["legal"])
            turns[s, row["event"]] = turn
            pending[s] = row
        elif k == "return":
            p = pending.pop(s)
            fields(row, "return identity", frame=p["frame"], call=p["call"])
            fields(d, "return", proposal=p["event"], goal=p["data"]["goal"], ranked=p["data"]["viaRank"])
            completed.add(key)
            last[s] = p["data"]["after"]
        elif k == "end" and d["reason"] == "retired":
            last[s] = [0.]*64
    require(not opened and not pending and completed == set(calls) and len(turns) == len(calls),
            "incomplete graph stream")
    return turns


def bind_heads(heads, turns, modules, game, actors, mode):
    worst = 0.
    for line, r in enumerate(modules, 1):
        s, kind, d = r["seat"], r["kind"], r["data"]
        fields(r, "module identity", schema="intent-modules/1", game=game, mode=mode,
               actor=actors[s], ordinal=line)
        if kind not in DECISIONS:
            continue
        name, field_name = DECISIONS[kind]
        require(name == r["module"], "wrong head")
        space = name == "space"
        if d["reason"] is not None:
            default = False if name == "state" else None
            empty = d["scores"] == [] if space else d["score"] is None and d["local"] is None
            require(d[field_name] is default and empty, "ineligible score")
            continue
        t = turns[s, r["proposal"]]
        require(r["proposal"] <= r["graphEvent"] and r["frame"] >= t.ref["frame"]
                and d["goal"] == t.ref["goal"] and t.node is not None, "G2 anchor")
        local = tensor(d["rows"] if space else d["local"])
        g = t.out.g[:, t.node]
        scores = heads[name](t.out.fused, g, local)[0]
        actual = reduce_action(name, scores, True)
        require(actual is not None and same(actual, d[field_name]), "G2 suggestion")
        worst = max(worst, match(d["scores" if space else "score"], scores.tolist(), name, TOL))
        info = dict(moduleLine=line, moduleFrame=r["frame"], moduleEvent=r["event"])
        if space:
            require(len(set(d["ids"])) == len(d["ids"]) == len(scores), "point IDs")
            info["pointIDs"] = d["ids"]
        t.heads.append((name, local, actual, scores.tolist(), info))
    return worst


def checked(path, digest, net, heads):
    raw = pinned(path.read_bytes(), digest)
    with ZipFile(BytesIO(raw)) as z:
        require(len(set(z.namelist())) == len(z.namelist()) and z.testzip() is None, "ZIP")
        receipt = strict(pinned(z.read("evidence/receipt.json"), RECEIPT))
        fields(receipt, "development only", schema="patrol-modules-audit/1",
               status="MODULES_DEVELOPMENT_ONLY", trainingDraws=0, updates=0,
               trainable=False, trainingEligible=False, authorized=False, holdout=False)
        fields(receipt["study"], "models", graph=PARENT, modules=CHILD, parentDraws=0)
        require(set(receipt["arms"]) == {"a","b"}, "arms")
        pids, games = set(), {}
        for slot in "ab":
            root = "evidence/run/output/" + slot + "/"
            pids.add(custody(z, root)["pid"])
            arm = receipt["arms"][slot]

            def read(key, seal=None):
                filename = key + ".jsonl"
                pin = arm["raw"][filename]
                data = pinned(z.read(root+"capture/"+filename), pin)
                rows = list(map(strict, data.splitlines()))
                if seal:
                    fields(seal, key, name=filename, rows=len(rows), sha=pin)
                return rows

            events, runtime = read("events"), read("runtime")
            require(len(arm["rounds"]) == 2, "rounds")
            for i, seed in enumerate((27255, 27262)):
                tag = slot + str(i)
                mode = "shadow" if tag in ("a0","b1") else "active"
                audit = arm["rounds"][i]["intent"]["review"]
                game = audit["game"]
                require(game.endswith(f"-{slot}-{i}-L") and audit["mode"] == mode, "round identity")
                ev = [(j,r) for j,r in enumerate(events, 1) if r["game"] == game]
                rt = [r for r in runtime if r["episode"] == game]
                meta, _ = lifecycle(ev, seed, i)
                ids = meta["ids"][:2]
                seal = one(ev, "intent_seal")[1]["data"]
                fields(seal, "seal", actors=ids, episode=game, index=i, detached=True, parentDraws=0)
                fields(seal["graph"], "G1", mode="active", policy=PARENT)
                fields(seal["modules"], "G2", mode=mode, policy=CHILD)
                actors = dict(zip(("h0","h1"), ids))
                graph = read("graph"+str(i), seal["graph"])
                turns = graph_turns(net, game, actors, graph, [r for _,r in ev], rt)
                require(len(turns) == audit["graph"]["proposal"] > 0, "proposal count")
                modules = read("modules"+str(i), seal["modules"])
                worst = bind_heads(heads, turns, modules, game, actors, mode)
                games[tag] = (game, mode, list(turns.values()), worst)
                del graph, modules
        require(len(pids) == 2 and len({v[0] for v in games.values()}) == 4, "incomplete capture")
        return games


def probe_turn(net, heads, t):
    """Only history may flow on to G2 here, and only through f for the same target."""
    tests, suggestions = {}, []
    if len(t.eligible) < 2:
        return tests, suggestions
    y = t.out.scores[0]
    for name, args in variants(*t.args):
        alt = net(*args)
        z = alt.scores[0]
        require(torch.isfinite(z).all(), "nonfinite perturbation")
        other = choose(z, t.legal, t.mask, t.keep)
        delta = (z-y)[t.eligible]
        rival = other if other != t.node else max((j for j in t.eligible if j != t.node),
                                                   key=lambda j: float(y[j]))
        pair = [t.node, rival]
        tests[name] = dict(goal=t.ids[other], scoreIDs=[t.ids[j] for j in pair],
                           original=y[pair].tolist(), modified=z[pair].tolist(),
                           spread=float(delta.max()-delta.min()))
        if name != "history":
            continue
        require(torch.equal(t.out.g, alt.g), "GRU changed node representation")
        if other != t.node:
            continue
        for head, local, old, scores, info in t.heads:
            new_scores = heads[head](alt.fused, t.out.g[:, t.node], local)[0]
            new = reduce_action(head, new_scores, True)
            require(new is not None, "changed G2 domain")
            suggestions.append(dict(info, head=head, before=old, after=new,
                                    original=scores, modified=new_scores.tolist()))
    return tests, suggestions


def summarize(rows):
    result = dict(calls=len(rows), multi=sum(r["options"] >= 2 for r in rows),
                  maxError=max(r["error"] for r in rows), g1={}, g2={})
    for name in PROBES:
        known = [r for r in rows if name in r["tests"]]
        changes = [r for r in known if r["tests"][name]["goal"] != r["goal"]]
        spreads = [r["tests"][name]["spread"] for r in known]
        result["g1"][name] = dict(eligible=len(known), flips=len(changes),
                                  relative=sum(x > 1e-9 for x in spreads),
                                  maxSpread=max(spreads, default=None))
    for name in ORDER:
        counts = [sum(v["head"] == name for v in r["suggestions"]) for r in rows]
        changes = [sum(v["head"] == name and v["before"] != v["after"]
                       for v in r["suggestions"]) for r in rows]
        result["g2"][name] = dict(legal=sum(r["legalG2"][name] for r in rows),
                                  eligible=sum(counts), flips=sum(changes),
                                  proposals=sum(bool(x) for x in counts),
                                  changedProposals=sum(bool(x) for x in changes))
    return result


@torch.inference_mode()
def diagnose(path, digest):
    net = Policy.restore(pinned((ROOT/"intent_graph/model.json").read_bytes(), PARENT)).eval()
    heads = Modules.restore(pinned((ROOT/"intent_modules/model.json").read_bytes(), CHILD)).eval()
    # Collect and validate the full factual pass before computing any conditional score.
    games = checked(path, digest, net, heads)
    rows, by_game = [], {}
    for tag, (game, mode, turns, worst) in games.items():
        current = []
        for t in turns:
            tests, suggestions = probe_turn(net, heads, t)
            current.append(dict(t.ref, tag=tag, mode=mode, error=t.error, tests=tests,
                                legalG2=Counter(v[0] for v in t.heads), suggestions=suggestions))
        by_game[tag] = dict(summarize(current), game=game, mode=mode, maxG2Error=worst)
        rows.extend(current)
    by_mode = {m: summarize([r for r in rows if r["mode"] == m]) for m in ("shadow","active")}
    summary = summarize(rows)
    for r in rows:
        r["suggestions"] = [v for v in r["suggestions"] if v["before"] != v["after"]]
        r["flips"] = [k for k, v in r["tests"].items() if v["goal"] != r["goal"]]
    return dict(schema="intent-effects/1", source=digest, receipt=RECEIPT, graph=PARENT,
                modules=CHILD, summary=summary, modes=by_mode, games=by_game, observations=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("sha256")
    args = parser.parse_args()
    torch.set_num_threads(1)
    print(json.dumps(diagnose(args.archive, args.sha256), sort_keys=True,
                     allow_nan=False, separators=(",", ":")))
