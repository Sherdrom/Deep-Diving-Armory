"""Recompute paired, map-stratified metrics from sealed movement-intent trials."""
from collections import Counter, defaultdict
from pathlib import Path
import json
import sys

import numpy as np
import torch

from combat_main import read, write, sha256_file
from combat_intent import INITIAL
from intent_experiment import BATCH, ROUNDS, LR, MODES, locked, schedule

METRICS = ["winPP", "lossPP", "timeoutPP", "seconds"]


def training_evidence(out):
    records = read(out / "training.json")
    weights = torch.tensor(INITIAL, requires_grad=True)
    opt = torch.optim.Adam([weights], lr=LR)
    allstats = Counter()
    samples = Counter()
    layouts = set()
    games = 0
    cfg = read(out / "plan.json")
    if len(records) != ROUNDS:
        raise ValueError("missing training updates")
    for step, r in enumerate(records, 1):
        if r["step"] != step or len(r["rows"]) != 6:
            raise ValueError("incomplete update")
        for j, row in enumerate(r["rows"]):
            stats = row["stats"][row["side"]]
            if (row["side"] != j % 2 or row["samples"] != stats["choices"] or
                    stats["choices"] != stats["early"] + stats["heldChanges"] or
                    stats["illegal"] or stats["safetyFault"] or row["games"] != BATCH):
                raise ValueError("invalid training trace")
            samples[row["side"]] += row["samples"]
            allstats.update(stats)
            layouts.add(row["layout"])
            games += row["games"]
        if r["samples"] != sum(row["samples"] for row in r["rows"]):
            raise ValueError("sample count")
        weights.grad = -torch.tensor([row["gradientSum"] for row in r["rows"]], dtype=torch.float64).sum(0) / r["samples"]
        opt.step()
        if weights.tolist() != r["weights"]:
            raise ValueError("optimizer replay mismatch")
    if (layouts != set(cfg["train"]) or not all(samples[s] for s in (0, 1)) or
            weights.tolist() != read(out / "learned.json")["movementIntent"]["weights"]):
        raise ValueError("wrong candidate or split")
    diff = weights.detach().numpy() - INITIAL
    return dict(games=games, steps=len(records), samples=[samples[0], samples[1]], stats=dict(allstats),
                changed=int(np.count_nonzero(diff)), l2=float(np.linalg.norm(diff)), gradientReplay=True)


def metrics(row, side):
    return np.array([row["attack" if side else "defense"], row["defense" if side else "attack"],
                     row["timeouts"], row["seconds"]], float)


def paired(delta):
    # Each stratum is one map in one batch. Resample its eight opening seeds;
    # all 24 games and both roles of each opening stay together.
    rng = np.random.default_rng(391728)
    n, reps, _ = delta.shape
    draws = np.zeros((20000, 4))
    for group in delta:
        draws += rng.multinomial(reps, np.ones(reps) / reps, size=len(draws)) @ group
    bounds = np.percentile(draws / (n * reps), [2.5, 97.5], axis=0)
    return dict(delta=dict(zip(METRICS, delta.mean(axis=(0, 1)).tolist())),
                ci95=dict(zip(METRICS, bounds.T.tolist())))


def group(rows, keys, sides):
    totals = {}
    arrays = {}
    for mode in MODES:
        by_seed = []
        stats = Counter()
        for key in keys:
            group_rows = []
            for seed in sorted(rows[key]):
                current = rows[key][seed]
                pair = []
                for side in sides:
                    row = current[mode, None if mode == "original" else side]
                    pair.append(metrics(row, side))
                    stats.update(row["stats"][side])
                group_rows.append(pair)
            by_seed.append(group_rows)
        data = np.asarray(by_seed)
        games = len(keys) * 8 * len(sides) * BATCH
        counts = data.sum(axis=(0, 1, 2))
        if (sum(counts[:3]) != games or stats["illegal"] or stats["safetyFault"] or
                stats["heldChanges"] + stats["early"] != stats["choices"]):
            raise ValueError("inconsistent match or decision counts")
        totals[mode] = dict(games=games, wins=int(counts[0]), losses=int(counts[1]), timeouts=int(counts[2]),
                            seconds=float(data[..., 3].mean()), stats=dict(stats),
                            switchRate=stats["switches"] / stats["sameTarget"])
        arrays[mode] = data.mean(axis=2) * [100/BATCH, 100/BATCH, 100/BATCH, 1.]
    for name, ref in (("fixed1s", "original"), ("fixed", "original"), ("learned", "original"),
                      ("fixed", "fixed1s"), ("learned", "fixed1s"), ("learned", "fixed")):
        result = paired(arrays[name] - arrays[ref])
        totals[name + "Vs" + ref.capitalize()] = result
    return totals


def summarize(out):
    cfg = read(out / "plan.json")
    locked(out, Path(cfg["source"]))
    rows = defaultdict(lambda: defaultdict(dict))
    expected = {(b, m, seed) for b, m, seed in schedule()}
    openings = set()
    for line in (out / "results.jsonl").read_text().splitlines():
        r = json.loads(line)
        b, m, seed = r["batch"], r["layout"], r["seed"]
        bucket = rows[b, m][seed]
        k = r["mode"], r["side"]
        if ((b, m, seed) not in expected or k in bucket or r["games"] != BATCH or
                r["defense"] + r["attack"] + r["timeouts"] != BATCH):
            raise ValueError("unexpected batch")
        if bucket and r["opening"] != next(iter(bucket.values()))["opening"]:
            raise ValueError("mismatched openings")
        bucket[k] = r
        openings.add(r["opening"])
    if len(openings) != len(expected):
        raise ValueError("missing or reused openings")
    for b, m, seed in expected:
        if set(rows[b, m][seed]) != {("original", None)} | {(k, side) for k in MODES[1:] for side in (0, 1)}:
            raise ValueError("incomplete pair")
    groups = {}
    for batch in [None, 0, 1]:
        for layout in [None, *sorted({m for b, m in rows})]:
            keys = sorted(k for k in rows if (batch is None or k[0] == batch) and (layout is None or k[1] == layout))
            label = ("both" if batch is None else f"batch{batch+1}") + "/" + (layout or "all")
            groups[label] = {name: group(rows, keys, sides) for name, sides in
                             [("both", [0, 1]), ("defense", [0]), ("attack", [1])]}
    summary = groups["both/all"]["both"]
    checks = {mode: summary[mode+"VsOriginal"]["delta"]["winPP"] >= cfg["targetPP"] for mode in MODES[1:]}
    if not summary["learned"]["stats"].get("changedVsInit") or not summary["learned"]["stats"]["early"]:
        raise ValueError("no learned behavior change")
    return dict(criteria=checks, training=training_evidence(out), games=len(expected) * (2 * len(MODES) - 1) * BATCH,
                rawSHA256=sha256_file(out / "results.jsonl"), groups=groups)


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    result = summarize(root)
    write(root / "report.json", result)
    print(result["criteria"], result["training"])
    for name, row in result["groups"]["both/all"].items():
        print(name, row["fixedVsOriginal"], row["learnedVsOriginal"])
