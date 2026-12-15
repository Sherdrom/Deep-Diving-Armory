"""G2 history regression. Read the frozen generator only for its synthetic inputs and eligibility."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from math_reader import (ROOT, FEATURES, binary_features, context, pinned, proposal, score)
from reference import ZERO, forward, match, require, same, strict
from training import read_package

TEST = "c606ea33a61b2e0712e48887d0a30c68495875a4dc3fbe96bc29a7ea35ba9ab4"


def frames_for(generate, parent, graph, batch, split, flip):
    n = 0
    def capture(x, adj, scene, extra, h):
        nonlocal n
        n += 1
        if flip and n == 2:
            # scene shares the generator's input array. Regenerate the gates as well.
            scene[:, 7] = scene[:, 6] - scene[:, 7]
        return parent(x, adj, scene, extra, h)
    rows = list(generate(capture, graph, batch, split))
    require(n == len(rows) == 3, "frame count")
    return rows


def view(frame, row):
    x, matrix, scene, extra = (t[row].tolist() for t in frame.observation)
    ids = list(range(1, len(x)+1))
    here, = (i for i, node in enumerate(x) if node[8])
    keep = next((i for i, node in enumerate(x) if node[9]), None)
    legal = [i for i, node in enumerate(x) if node[6]]
    links = [[i for i, edge in enumerate(line) if edge] for line in matrix]
    return dict(x=x, scene=scene, links=links, ids=ids, at=here, goal=keep,
                legal=[ids[i] for i in legal], mask=[i != keep for i in legal],
                vitality=extra[0] if extra[1] else None, maximum=1.,
                oxygen=extra[2]*100 if extra[3] else None)


def evaluate(heads, frame, row, obs, result):
    f, g, _ = context(obs, result)
    actions = {}
    for name, desc in heads.items():
        item = frame.heads[name]
        if not bool(item.eligible[row]):
            continue
        local = item.local[row].tolist()
        if name in ("state", "cooperation"):
            match(local, binary_features(name, obs, result), "local " + name)
        if name == "interaction":
            require(result["choice"] == "keep" and obs["scene"][6:8] == [1., 0.], "ladder gate")
            match(local[:4], result["extra"][:4], "vitals")
            match(local[7], obs["scene"][5] if obs["scene"][4] else 0., "last progress")
        if name == "space":
            require(result["choice"] != "keep", "repeated point")
            values = [score(desc, f, g, position) for position in local]
        else:
            values = score(desc, f, g, local)
        actions[name] = (proposal(name, values), values, local)
    return actions


def replay(weights, heads, seq, row):
    hidden, previous, worst = ZERO, None, 0.
    history = []
    for frame in seq:
        obs = view(frame, row)
        require(obs["goal"] == previous, "old task")
        match(frame.before[row].tolist(), hidden, "old hidden")
        result = forward(weights, obs, hidden)
        previous = obs["ids"].index(result["goal"])
        require(previous == int(frame.goal[row]), "parent choice")
        hidden = result["after"]
        f, g, _ = context(obs, result)
        worst = max(worst, match(frame.returned[row].tolist(), hidden, "hidden"))
        for h in frame.heads.values():
            worst = max(worst, match(h.fused[row].tolist(), f, "fusion"), match(h.g[row].tolist(), g, "node"))
        history.append((obs, result, evaluate(heads, frame, row, obs, result)))
    return history, worst


def assess(split, generate, net, graph, weights, heads):
    counters = {"paired": Counter(), "strict": Counter()}
    changes = {}
    error = 0.
    for batch in range(8):
        left, right = [frames_for(generate, net, graph, batch, split, side) for side in (False, True)]
        for row in range(64):
            if not left[1].observation[2][row, 6]:
                continue
            paired, subset = counters["paired"], counters["strict"]
            paired["previousKnown"] += 1
            if left[1].goal[row] != right[1].goal[row]:
                paired["previousDecisionChanged"] += 1
                continue
            a, da = replay(weights, heads, left, row)
            b, db = replay(weights, heads, right, row)
            error = max(error, da, db)
            require(a[0] == b[0] and a[2][0] == b[2][0], "shared prefix and last input")
            mid = a[1][0]
            swap = list(mid["scene"])
            swap[7] = 1.-swap[7]
            require(dict(mid, scene=swap) == b[1][0], "intervention")
            A, B = a[1][2], b[1][2]
            groups = ["paired"]
            if set(A) != set(B):
                subset["excludedGate"] += 1
            elif any(A[n][0] != B[n][0] for n in A):
                subset["excludedChoiceAfterGateMatch"] += 1
            else:
                groups.append("strict")
            _, first, c = a[2]
            _, second, d = b[2]
            require(first["nodes"] == second["nodes"], "GNN changed")
            same_target = first["goal"] == second["goal"]
            for key in groups:
                counts = counters[key]
                counts["pairs"] += 1
                counts["currentSameGoal"] += int(same_target)
                counts["actorChanged"] += int(not same_target)
            if not same_target:
                goals = [v["goal"]-1 for v in (first, second)]
                changes[batch, row, "actor"] = (groups, *goals,
                    [[v["allScores"][idx] for idx in goals] for v in (first, second)])
                continue
            require(c.keys() == d.keys(), "terminal gate")
            for name in FEATURES:
                if name not in c:
                    continue
                require(c[name][2] == d[name][2], "terminal features")
                changed = c[name][0] != d[name][0]
                for key in groups:
                    counters[key][name+"WithSameGoal"] += 1
                    counters[key][name+"Changed"] += int(changed)
                if changed:
                    changes[batch, row, name] = (groups, int(c[name][0]), int(d[name][0]),
                                                  [c[name][1], d[name][1]])
    return counters, changes, error


def main():
    p = argparse.ArgumentParser()
    p.add_argument("training", type=Path)
    args = p.parse_args()
    weights, raw, _ = read_package(args.training)
    source = ROOT / "intent_modules"
    supplemental = source / "test_memory_path.py"
    pinned(supplemental.read_bytes(), TEST)
    sys.path.insert(0, str(source))
    from fit_modules import deterministic, frames, load_parent
    deterministic()
    net, graph = load_parent()
    results = {s: assess(s, frames, net, graph, weights, raw["heads"]) for s in ("development", "check")}
    # The producer's totals and examples cannot determine which pairs are replayed.
    response = subprocess.check_output([sys.executable, "-I", "-B", str(supplemental)], timeout=120)
    report = strict(response)
    require(report["parent"] == raw["parent"] and report["model"] == sha256(
            (source / "model.json").read_bytes()).hexdigest(), "returned model")
    summary = dict(test=TEST, report=sha256(response).hexdigest(), scope="synthetic-history-only")
    for split, (counts, differences, error) in results.items():
        require(all(same(counts[k], report[split][k]) for k in counts), "subsets")
        cases = report[split]["differences"]
        require(len(cases) == len(differences), "difference count")
        for d in cases:
            groups, old, new, scores = differences.pop((d["batch"], d["row"], d["module"]))
            require([old, new] == [d["old"], d["new"]] and
                    ("strict" in groups) == d["strict"], "reported actions")
            error = max(error, match(d["scores"], scores, "decision boundary", 2e-12))
        summary[split] = dict(counts=counts, changed=len(cases), maxAbs=error)
    print(json.dumps(summary, sort_keys=True, separators=(",", ":"), allow_nan=False))


if __name__ == "__main__":
    main()
