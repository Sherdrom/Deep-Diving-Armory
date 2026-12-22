"""Anchored six-action PPO. Select on fresh offline starts, then check runtime safety separately."""
import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from functools import lru_cache
import hashlib
import json
import multiprocessing
from pathlib import Path
import shutil

import numpy as np
import torch

from combat_block import (ARMS, GATE_MAPS, CombatHead, checked_files, checkpoint, combat_score,
                          eval_5v5, fit_range, inputs, library, load_continuation, models, run_arena,
                          sha256_file, write)


# Keep 24 batches for selection. Preserve the original mining seeds in a
# separate diagnostic, including the legacy offsets for its five windows.
MAIN_SHIPS = ("deep_close_combat_2", "deep_frozen_armory", "deep_meet_on_the_battleground")
MINING_SHIP = "deep_redsun_mining"
MAIN_LAYOUTS = tuple(f"{ship}#0" for ship in MAIN_SHIPS)
MINING_LAYOUTS = tuple(f"{MINING_SHIP}#{i}" for i in range(5))
REPEATS = 8
MINING_REPEATS = 4
RUNTIME = ("maps.py", "combat_override.py", "selfplay_train.py", "graph_network.py", "graph_torch.py")
BATCHES = (24, 24, 12, 12, 12)
OFFSETS = (0, 0, 40, 50, 60)
STAGES = ("fixed", "fresh")


def read(path):
    return json.loads(path.read_bytes())


def validation_plan():
    train, validation = library("train"), library("validation")
    reserved = set(MAIN_SHIPS) | {MINING_SHIP}
    evaluation = [m.name for m in train + validation if m.ship in reserved]
    if sorted(evaluation) != sorted(MAIN_LAYOUTS + MINING_LAYOUTS):
        raise ValueError("unexpected validation ships or windows")
    return dict(mainShips=list(MAIN_SHIPS), miningShip=MINING_SHIP, miningRepeats=MINING_REPEATS,
                trainingLayouts=[m.name for m in train if m.ship not in reserved],
                batches=list(BATCHES), offsets=list(OFFSETS))


def initialize(out, args):
    cfg = dict(seed=args.seed, generations=args.generations, rounds=args.rounds, batch=args.batch,
               lr=args.lr, mainKL=args.kl, override=False, legacy=False, freezeThrough=0,
               validationSeeds=[args.seed + 1000000, args.seed + 2000000], repeats=REPEATS,
               validationPlan=validation_plan())
    if (args.generations < 3 or args.rounds < 2 or args.rounds % 2 or args.batch < 1 or
            args.seed < 0 or not (0 < args.lr < 1 and 0 < args.kl < float("inf"))):
        raise ValueError("need three or more generations, paired rounds, positive batch, learning rate and KL")
    if (out / "config.json").exists():
        if read(out / "config.json") != cfg:
            raise ValueError("main combat schedule changed")
        files = checked_files(out)
    else:
        if any(out.glob("gen[0-9]*")) or (out / "selection.json").exists():
            raise ValueError("missing main combat configuration")
        files, frozen = inputs()
        frozen["runtime"] = {name: sha256_file(Path(__file__).with_name(name)) for name in RUNTIME}
        if files["t0_cmb"].read_bytes() != files["t1_cmb"].read_bytes() or models(files)[4].weapons:
            raise ValueError("expected a shared six-action champion")
        write(out / "inputs.json", frozen)
        shutil.copyfile(files["t0_cmb"], out / "initial.json")
        write(out / "config.json", cfg)
    if sha256_file(out / "initial.json") != sha256_file(files["t0_cmb"]):
        raise ValueError("initial weights differ from the champion")
    return cfg


@lru_cache(maxsize=1)
def worker_models(out):
    torch.set_num_threads(1)
    layouts = {m.name: m for m in library("train") + library("validation")
               if m.name in MAIN_LAYOUTS + MINING_LAYOUTS}
    return models(checked_files(out)), layouts


@lru_cache(maxsize=2)
def candidate(path, digest):
    if sha256_file(path) != digest:
        raise ValueError("candidate changed")
    net = CombatHead.restore(path.read_bytes()).float().eval().requires_grad_(False)
    if net.weapons:
        raise ValueError("not a six-action checkpoint")
    return net


def play_batch(out, weights, digest, arm, index, seed, batch):
    (d, cmd, a, modules, base, tactics), layouts = worker_models(out)
    net = candidate(weights, digest)
    neural = arm in ("defense", "attack")
    start = hashlib.sha256()
    row = eval_5v5([layouts[index]], d, cmd, a if neural else None, batch, seed,
                   "neural" if neural else arm, modules, modules if neural else None,
                   tactics, tactics, combat_def_net=base if arm == "attack" else net,
                   combat_atk_net=(net if arm == "attack" else base) if neural else None,
                   start_hash=start)
    return dict(layout=index, seed=seed, opening=start.hexdigest(), games=row["games"],
                defense=round(row["games"] * row["defWinRate"]),
                attack=round(row["games"] * row["atkWinRate"]),
                timeouts=round(row["games"] * row["timeoutRate"]), seconds=row["meanSeconds"])


def schedule(seed, mining=False):
    layouts = MINING_LAYOUTS if mining else MAIN_LAYOUTS
    repeats = MINING_REPEATS if mining else REPEATS
    indices = range(1, 6) if mining else (0, 6, 7)
    arms = ARMS[:2] if mining else ARMS
    return {arm: [(name, seed + repeat * 1000 + i * 100 + offset, batch)
                  for repeat in range(repeats) for name, i in zip(layouts, indices, strict=True)]
            for arm, batch, offset in zip(arms, BATCHES, OFFSETS)}


def summarize(gen, seed, digest, batches, reference, mining=False):
    arms = {}
    jobs = schedule(seed, mining)
    if set(batches) != set(jobs) or (reference and reference["seed"] != seed):
        raise ValueError("mismatched evaluation group")
    for arm, plan in jobs.items():
        rows = batches[arm]
        if [(r["layout"], r["seed"], r["games"]) for r in rows] != plan:
            raise ValueError("missing or mismatched evaluation batches")
        for i, r in enumerate(rows):
            outcomes = [r[k] for k in ("defense", "attack", "timeouts")]
            if min(outcomes) < 0 or sum(outcomes) != r["games"]:
                raise ValueError("invalid batch results")
            if reference and r["opening"] != reference["batches"][arm][i]["opening"]:
                raise ValueError("different starting conditions")
            if arm == "attack" and r["opening"] != batches["defense"][i]["opening"]:
                raise ValueError("roles have different openings")
        n = sum(r["games"] for r in rows)
        arms[arm] = dict(games=n, defWinRate=sum(r["defense"] for r in rows) / n,
                         atkWinRate=sum(r["attack"] for r in rows) / n,
                         timeoutRate=sum(r["timeouts"] for r in rows) / n,
                         meanSeconds=sum(r["seconds"] * r["games"] for r in rows) / n)
    defense, attack = arms["defense"], arms["attack"]
    wins = sum(r[arm] for arm in ("defense", "attack") for r in batches[arm])
    timeouts = sum(r["timeouts"] for arm in ("defense", "attack") for r in batches[arm])
    games = defense["games"] + attack["games"]
    result = dict(gen=gen, seed=seed, sha256=digest, arms=arms, batches=batches,
                games=sum(a["games"] for a in arms.values()) - (0 if gen else attack["games"]),
                neuralGames=games, neuralEpisodes=games if gen else defense["games"],
                wins=wins, timeouts=timeouts, losses=games-wins-timeouts,
                neuralTimeout=timeouts/games, neuralWin=wins/games,
                neuralSeconds=(defense["meanSeconds"] + attack["meanSeconds"]) / 2)
    if not mining:
        result["score"] = combat_score(*(arms[k] for k in ARMS))
    return result


def validate(out, pool, stage, seed, gen, reference, mining=False):
    path = (out / "mining" if mining else out) / stage / f"gen{gen}.json"
    weights = checkpoint(out, gen)
    digest = sha256_file(weights)
    if path.exists():
        row = read(path)
        if row != summarize(gen, seed, digest, row["batches"], reference, mining):
            raise ValueError("cached evaluation changed")
        return row
    jobs = {arm: [pool.submit(play_batch, out, weights, digest, arm, *job) for job in plan]
            for arm, plan in schedule(seed, mining).items() if gen or arm != "attack"}
    batches = {arm: [j.result() for j in tasks] for arm, tasks in jobs.items()}
    if not gen:
        batches["attack"] = batches["defense"]
    checked_files(out)
    if digest != sha256_file(checkpoint(out, gen)):
        raise ValueError("checkpoint changed during evaluation")
    row = summarize(gen, seed, digest, batches, reference, mining)
    write(path, row)
    label = f"mining/{stage}" if mining else stage
    score = "" if mining else f' score={row["score"]:.5f}'
    print(f'{label} gen {gen} n={row["games"]} timeout={row["neuralTimeout"]:.4f} '
          f'win={row["neuralWin"]:.4f}{score}', flush=True)
    return row


def improved(row, base):
    return (row["neuralTimeout"] < base["neuralTimeout"] and row["neuralWin"] >= base["neuralWin"]
            and row["score"] >= base["score"])


def rank(rows, base):
    # A quick loss must not beat a win just because the game ended sooner.
    return sorted(rows, key=lambda r: (r["neuralWin"] < base["neuralWin"] or r["score"] < base["score"],
                                       r["neuralTimeout"], -r["score"], -r["neuralWin"], r["gen"]))


def compact(row):
    return {k: v for k, v in row.items() if k not in ("arms", "batches")}


def select(fixed, fresh):
    finalists = rank(fixed[1:], fixed[0])[:3]
    if [r["gen"] for r in fresh[1:]] != [r["gen"] for r in finalists]:
        raise ValueError("retest must include exactly the original top three")
    if fresh[0]["seed"] == fixed[0]["seed"]:
        raise ValueError("retest needs fresh starts")
    for a, b in zip([fixed[0], *finalists], fresh):
        if a["sha256"] != b["sha256"]:
            raise ValueError("model changed before retest")
    passed = {r["gen"] for r in finalists if improved(r, fixed[0])}
    ranking = rank(fresh[1:], fresh[0])
    qualified = [r for r in ranking if r["gen"] in passed and improved(r, fresh[0])]
    best = (qualified or ranking)[0]
    return dict(fixed=[compact(r) for r in fixed], topThree=[r["gen"] for r in finalists],
                fresh=[compact(r) for r in fresh], selected=best["gen"], sha256=best["sha256"],
                eligible=bool(qualified), published=False)


def offline(out, cfg, workers, *, until=None):
    """Only completed checkpoints go to the workers, never scores back into training."""
    for stage in STAGES:
        (out / stage).mkdir(exist_ok=True)
        (out / "mining" / stage).mkdir(parents=True, exist_ok=True)
    last = max([int(g.name[3:]) for g in out.glob("gen[0-9]*") if g.name[3:].isdigit()], default=0)
    after = cfg.get("startAfter", 0)
    target = cfg["generations"]
    if not after <= last <= target:
        raise ValueError("incomplete or unexpected checkpoint history")
    fixed_seed, fresh_seed = cfg["validationSeeds"]
    with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("spawn")) as pool, \
            ThreadPoolExecutor(max_workers=1) as reader:
        mine = {stage: [] for stage in STAGES}

        def evaluate(stage, seed, gen, reference):
            primary = validate(out, pool, stage, seed, gen, reference)
            mine[stage].append(validate(out, pool, stage, seed, gen, mine[stage][0] if gen else None, mining=True))
            return primary

        results = []
        ref = reader.submit(evaluate, "fixed", fixed_seed, 0, None)

        def enqueue(gen):
            if ref.done():
                ref.result()
            for job in results:
                if job.done():
                    job.result()
            results.append(reader.submit(lambda: evaluate("fixed", fixed_seed, gen, ref.result())))
            write(out / "progress.json", dict(trained=gen, target=target, stage="training" if gen < target else "fixed"))

        for gen in range(after+1, last+1):
            enqueue(gen)
        if last < target:
            nets = models(checked_files(out))
            torch.manual_seed(cfg["seed"])
            initial = load_continuation(out, last) if last else (nets[4], {}, sha256_file(out / "initial.json"))
            fit_range(out, last+1, target, nets, *initial, on_generation=enqueue, until=until)
        fixed = [ref.result(), *(job.result() for job in results)]
        if after + len(results) < target:
            # All completed generations have fixed and mining results. Resume this
            # window later without running a partial top-three or native check.
            write(out / "progress.json", dict(trained=after+len(results), target=target, stage="paused"))
            return None
        finalists = rank(fixed[1:], fixed[0])[:3]
        write(out / "progress.json", dict(trained=target, target=target, stage="fresh",
                                          topThree=[r["gen"] for r in finalists]))
        base = evaluate("fresh", fresh_seed, 0, None)
        fresh = [base] + [evaluate("fresh", fresh_seed, r["gen"], base) for r in finalists]
    checked_files(out)
    result = select(fixed, fresh)
    write(out / "mining.json", {stage: [compact(r) for r in rows] for stage, rows in mine.items()})
    path = out / "selection.json"
    if path.exists() and read(path) != result:
        raise ValueError("offline selection changed")
    if not path.exists():
        write(path, result)
    print(f'Offline selection: {result["selected"]} eligible={result["eligible"]}', flush=True)
    return result


def safety(out, result, workers, dll):
    """Six mirror games check execution and safety. They cannot affect the offline selection."""
    files = checked_files(out)
    weights = checkpoint(out, result["selected"])
    if sha256_file(weights) != result["sha256"] or read(out / "selection.json") != result:
        raise ValueError("safety check requires the selected checkpoint")
    seeds = [read(out / "config.json")["seed"] + 3000000 + i for i in range(2)]
    candidate_files = dict(files, t0_cmb=weights, t1_cmb=weights)
    report = out / "native.json"
    if report.exists():
        data = read(report)
    else:
        if (out / "safety.json").exists():
            raise ValueError("missing native evidence")
        data, _ = run_arena(out, "native", candidate_files, seeds, workers, server_dll=dll, record_traj=False)
    checked_files(out)
    starts = {(m, s) for m in GATE_MAPS for s in seeds}
    rows = data["rows"]
    if (data["dll"] != sha256_file(dll) or data["games"] != 6 or len(rows) != 6 or
            data["weights"] != {k: sha256_file(v) for k, v in candidate_files.items()} or
            {(r["job"]["map"], r["job"]["seed"]) for r in rows} != starts or
            any(r["job"]["arm"] != "mirror" or r["job"]["recordTraj"] or
                not r["job"]["team0Neural"] or not r["job"]["team1Neural"] for r in rows)):
        raise ValueError("unexpected safety inputs")
    faults = sum(int(r[side]["sameFrameSafetyYield"]) for r in rows for side in ("neural0", "neural1"))
    active = all(int(r[side]["inferences"]) > 0 for r in rows for side in ("neural0", "neural1"))
    decisions = [sum(int(r[side]["combatDec"]) for r in rows) for side in ("neural0", "neural1")]
    check = dict(selected=result["selected"], sha256=result["sha256"], serverDLL=data["dll"],
                 games=6, safetyFaults=faults, active=active, combatDecisions=decisions,
                 passed=not faults and active and all(decisions))
    write(out / "safety.json", check)
    print("Safety", check, flush=True)
    return check


def main():
    import fcntl
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--generations", type=int, default=10)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--seed", type=int, default=91783)
    parser.add_argument("--rounds", type=int, default=16)
    parser.add_argument("--batch", type=int, default=32)
    parser.add_argument("--lr", type=float, default=.0001)
    parser.add_argument("--kl", type=float, default=.2)
    parser.add_argument("--server-dll", type=Path)
    parser.add_argument("--offline-only", action="store_true")
    args = parser.parse_args()
    if args.workers < 1 or (not args.offline_only and (not args.server_dll or not args.server_dll.is_file())):
        parser.error("use positive workers and provide --server-dll or --offline-only")
    torch.set_num_threads(1)
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    with (out / ".main.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        cfg = initialize(out, args)
        result = offline(out, cfg, args.workers)
        if not args.offline_only:
            safety(out, result, args.workers, args.server_dll)
        write(out / "progress.json", dict(trained=cfg["generations"], stage="complete",
                                           selected=result["selected"], safetyRun=not args.offline_only))


if __name__ == "__main__":
    main()
