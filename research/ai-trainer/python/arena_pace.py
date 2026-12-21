"""Compare aggregate 5v5 timeout causes. Only the pre-release snapshot enters a policy."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import hashlib
import json
from pathlib import Path
from statistics import mean

import torch

from calibrate_arena import opening_layout
from combat_block import eval_5v5, inputs, models, run_arena, write
from maps import build
from sim_env import Layout, ROOT, library


def category(row):
    if not row["timeout"]:
        return "finished"
    if row["sight"] is None:
        return "noContact"
    if min(row["alive0"], row["alive1"]) <= 2:
        return "remnants"
    return "stalemate"


def summary(rows):
    counts = Counter(map(category, rows))
    n = len(rows)
    if not n:
        raise ValueError("empty arena sample")
    timeouts = n - counts["finished"]
    result = dict(games=n, timeouts=timeouts, timeoutRate=timeouts / n,
                  meanSeconds=mean(r["seconds"] for r in rows),
                  **{k: counts[k] for k in ("noContact", "stalemate", "remnants")})
    for key in ("sight", "down"):
        times = [r[key] for r in rows if r[key] is not None]
        result[key] = dict(games=len(times), meanSeconds=mean(times) if times else None)
    return result


def compare(native, sim):
    if len(native) != len(sim):
        raise ValueError("incomplete comparison")
    a, b = summary(native), summary(sim)
    delta = b["meanSeconds"] - a["meanSeconds"]
    return dict(native=a, simulator=b, secondsDelta=delta,
                excess={k: b[k] - a[k] for k in ("noContact", "stalemate", "remnants")},
                passed=b["timeoutRate"] <= .30 and abs(delta) <= 10.)


def start(row):
    job = row["job"]
    if (job["arm"] != "mirror" or job["tier"] != 7 or not job.get("openingStats")
            or job["recordTraj"] or not job["team0Neural"] or not job["team1Neural"]
            or len(row["opening"]["units"]) != 10):
        raise ValueError("expected N7 mirror with opening-only telemetry")
    for side in (0, 1):
        if not int(row[f"neural{side}"]["inferences"]):
            raise ValueError("inactive neural team")
        for name, key in (("G1", "g1"), ("G2", "g2"), ("Combat", "cmb"), ("Tactics", "tac"), ("Cmd", "cmd")):
            if side == 1 and name == "Cmd":
                continue
            if Path(job.get(f"team{side}{name}") or "").name != f"t{side}_{key}.json":
                raise ValueError("unexpected native stack")
    params = {k: job[k] for k in ("map", "seed", "home", "target", "maxFrames",
                                  "team0Faction", "team1Faction", "tier")}
    if "layout" in job:
        params["layout"] = job["layout"]
    return params, row["opening"]


def outcome(row):
    def seconds(frame):
        return None if frame is None else frame / 60
    if row["winner"] == "timeout" and row["frames"] != row["job"]["maxFrames"]:
        raise ValueError("truncated timeout")
    return dict(timeout=row["winner"] == "timeout", seconds=seconds(row["frames"]),
                alive0=row["alive0"], alive1=row["alive1"],
                sight=seconds(row["firstSight"]), down=seconds(row["firstDown"]))


@lru_cache(maxsize=1)
def champion():
    torch.set_num_threads(1)
    return models(inputs()[0])


@lru_cache(maxsize=1)
def validation_layouts():
    return {(m.ship, m.name): m for m in library("validation")}


def layout_for(job, opening):
    if "layout" not in job:
        return opening_layout(job, opening)
    original = validation_layouts()[job["map"], job["layout"]]
    ship = ROOT.parents[1] / "sub" / (original.ship + ".sub")
    row, = build(ship, opening, window=original.ids)
    layout = Layout(dict(row, name=original.name))
    if not layout.reachable[layout.ids.index(job["home"]), layout.ids.index(job["target"])]:
        raise ValueError("disconnected opening in validation window")
    return layout


def play(fixture):
    job, opening = fixture
    layout = layout_for(job, opening)
    d, cmd, a, g2, base, tactics = champion()
    rows = []
    eval_5v5([layout], d, cmd, a, 1, job["seed"], "neural", g2, g2, tactics, tactics,
             combat_def_net=base, combat_atk_net=base, openings=[(job["home"], job["target"])],
             seconds=job["maxFrames"] / 60, factions=(job["team0Faction"], job["team1Faction"]),
             tier=job["tier"], opening_units=opening["units"], pace=rows)
    return rows[0]


def evaluate(report, workers):
    raw = report.read_bytes()
    data = json.loads(raw)
    _, manifest = inputs()
    if (data["weights"] != manifest["weights"] or data["weights"]["t0_cmb"] != data["weights"]["t1_cmb"]
            or data["weights"]["t0_g2"] != data["weights"]["t1_g2"]
            or data["weights"]["t0_tac"] != data["weights"]["t1_tac"]):
        raise ValueError("native champion and simulator differ")
    fixtures = [start(r) for r in data["rows"]]
    ids = [(j["map"], j["seed"]) for j, _ in fixtures]
    if len(fixtures) != data["games"] or len(set(ids)) != len(ids):
        raise ValueError("missing or repeated starts")
    if "maps" in data and set(ids) != {(m, s) for m in data["maps"] for s in data["seeds"]}:
        raise ValueError("incomplete map and seed schedule")
    with ProcessPoolExecutor(max_workers=workers) as pool:
        sim = list(pool.map(play, fixtures))
    if inputs()[1] != manifest:
        raise ValueError("simulator or champion changed during evaluation")
    native = [outcome(r) for r in data["rows"]]
    groups = {}
    for name in sorted(set(m for m, _ in ids)):
        indices = [i for i, (m, _) in enumerate(ids) if m == name]
        groups[name] = compare([native[i] for i in indices], [sim[i] for i in indices])
    digest = hashlib.sha256(json.dumps(fixtures, sort_keys=True).encode()).hexdigest()
    return dict(report=hashlib.sha256(raw).hexdigest(), openings=digest, inputs=manifest,
                overall=compare(native, sim), maps=groups)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--server-dll", type=Path)
    source.add_argument("--report", type=Path)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.output.exists():
        parser.error("use a new report name")
    report = args.report
    if args.server_dll:
        label = args.output.stem + "-native"
        report = args.output.with_name(label + ".json")
        if report.exists():
            parser.error("native report exists, use --report to reuse its openings")
        run_arena(args.output.parent, label, inputs()[0], list(range(49255, 49271)),
                  args.workers, server_dll=args.server_dll, opening_stats=True)
    result = evaluate(report, args.workers)
    write(args.output, result)
    print(json.dumps(result["overall"], indent=2))


if __name__ == "__main__":
    main()
