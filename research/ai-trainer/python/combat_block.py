"""Train combat from a frozen champion and screen every five generations. No publication."""
import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import json
from pathlib import Path
import shutil
from time import perf_counter

import numpy as np
import torch

from evolve import native_verdict, run_arena, stack_files
from graph_torch import CombatHead, CommandHead, ModuleHeads, Policy
from ppo_train import save
from selfplay_env import clamp_tactics, replay_partitions
from selfplay_train import LEAGUE, combat_score, ensure_league, eval_5v5, fit_combat, sha256_file
from sim_env import DATA, ROOT, library


BLOCK = 5
PILOTS = {"legacy": (True, .0012), "new": (False, .0012), "small": (False, .0003)}
SIM_FILES = ("selfplay_env.py", "guard_runtime.py", "sim_env.py", "ballistics.py")


def write(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n")
    tmp.replace(path)


def inputs():
    manifest = ensure_league(preview=True)
    files = stack_files(manifest)
    frozen = [ROOT / "python" / name for name in SIM_FILES] + [LEAGUE / "manifest.json"]
    frozen.extend(p for p in DATA.rglob("*") if p.is_file() and p.suffix in (".json", ".jsonl"))
    return files, dict(champion=manifest["generation"],
                       weights={k: sha256_file(p) for k, p in files.items()},
                       frozen={str(p.relative_to(ROOT)): sha256_file(p) for p in sorted(frozen)})


def checked_files(out):
    files, now = inputs()
    if now != json.loads((out / "inputs.json").read_bytes()):
        raise ValueError("frozen simulator or champion changed")
    return files


def models(files):
    def load(cls, key):
        return cls.restore(files[key].read_bytes()).float().eval().requires_grad_(False)
    return (load(Policy, "t0_g1"), load(CommandHead, "t0_cmd"), load(Policy, "t1_g1"),
            load(ModuleHeads, "t0_g2"), load(CombatHead, "t0_cmb"),
            clamp_tactics(json.loads(files["t0_tac"].read_bytes())))


def train(out, seed, rounds, batch, generations=BLOCK, after_block=None, *, pilot=None, resume=None,
          override=False, on_generation=None):
    if rounds < 2 or rounds % 2 or batch <= 0:
        raise ValueError("use paired attack and defense rounds and a positive batch")
    if override and resume is None:
        if generations != 1 or not override_gate(out, 0):
            raise ValueError("untrained override failed acceptance")
    elif pilot:
        if pilot not in PILOTS or generations != 1 or after_block is not None:
            raise ValueError("a pilot trains one generation without a server screen")
    elif generations < BLOCK or generations % BLOCK:
        raise ValueError("training requires complete five-generation blocks")
    offset = int(resume is not None)
    if resume is not None:
        if pilot or generations != BLOCK:
            raise ValueError("resume exactly five generations after the pilot")
        checked_files(resume)
    legacy, lr = PILOTS["small" if override else resume.name if resume is not None else pilot or "new"]
    if override and resume is not None and not override_gate(resume, 1):
        raise ValueError("override regressed before continuation")
    prepared = override and resume is None
    if not prepared:
        out.mkdir(parents=True, exist_ok=False)
    files, frozen = inputs()
    if not prepared:
        write(out / "inputs.json", frozen)
        write(out / "config.json", dict(seed=seed, rounds=rounds, batch=batch, generations=generations + offset,
                                        resumedFrom=resume.name if resume is not None else None, override=override,
                                        pilot=pilot, legacy=legacy, lr=lr, freezeThrough=BLOCK + int(override)))
    if override:
        cfg = json.loads(((resume or out) / "config.json").read_bytes())
        if (cfg["seed"], cfg["rounds"], cfg["batch"], cfg["lr"]) != (seed, rounds, batch, lr):
            raise ValueError("override schedule changed")
    d, cmd, a, modules, base, tactics = models(files)
    maps = library("train")
    replays, _ = replay_partitions()
    torch.manual_seed(seed)
    learner = base if base.weapons else base.upgrade(fallback=override)
    if not prepared:
        save(learner, out / "initial.json", CombatHead)
    else:
        learner = CombatHead.restore((out / "initial.json").read_bytes()).float()
    prior = sha256_file(out / "initial.json")
    state = {}
    if resume is not None:
        shutil.copytree(resume / "gen1", out / "gen1")
        weights = checkpoint(out, 1)
        check_frozen(out, weights)
        info = json.loads((out / "gen1/fit.json").read_bytes())
        snapshot = out / "gen1/continuation.pt"
        if info["continuation"] != sha256_file(snapshot):
            raise ValueError("pilot optimizer state changed")
        saved = torch.load(snapshot, weights_only=True, map_location="cpu")
        state = saved["adam"]
        learner = CombatHead.restore(weights.read_bytes()).float()
        prior = sha256_file(weights)
        torch.set_rng_state(saved["rng"])
    for gen in range(1 + offset, generations + offset + 1):
        checked_files(out)
        path = out / f"gen{gen}"
        path.mkdir()
        start = perf_counter()
        sd = seed + gen * 10000
        history = []

        def report(row):
            history.append(row)
            with (path / "rounds.jsonl").open("a") as f:
                f.write(json.dumps(row, allow_nan=False) + "\n")
            if row["round"] % 4 == 0:
                print(f'gen {gen} round {row["round"]}/{rounds} elapsed={perf_counter()-start:.1f}s', flush=True)

        learner, dist, samples = fit_combat(base, d, cmd, a, modules, maps, np.random.default_rng(sd),
                                            sd, rounds, batch, tactics, replays, initial=learner,
                                            continuation=state, report=report, freeze_original=override or gen <= BLOCK,
                                            legacy_reward=legacy, lr=lr)
        if not all(samples) or len(history) != rounds:
            raise ValueError("incomplete combat training")
        checked_files(out)
        save(learner, path / "combat.json", CombatHead)
        learner = CombatHead.restore((path / "combat.json").read_bytes()).float()
        digest = sha256_file(path / "combat.json")
        if digest == prior:
            raise ValueError("combat parameters did not change")
        if override or gen <= BLOCK:
            check_frozen(out, path / "combat.json")
        if pilot or override:
            torch.save(dict(adam=state, rng=torch.get_rng_state()), path / "continuation.pt")
        steps = max(int(row["step"]) for row in state["state"].values())
        result = dict(gen=gen, seed=sd, parent=prior, sha256=digest, samples=samples, actions=dist,
                      optimizerSteps=steps, wallSeconds=round(perf_counter()-start, 2),
                      **{k: sum(row[k] for row in history) for k in ("games", "wins", "timeouts")})
        if pilot or override:
            result["continuation"] = sha256_file(path / "continuation.pt")
        write(path / "fit.json", result)
        print(f'gen {gen} samples={samples} steps={steps} sha={digest[:12]}', flush=True)
        prior = digest
        if on_generation is not None:
            on_generation(gen)
        if after_block is not None and (gen - offset) % BLOCK == 0:
            # Validation and the server must never perturb the learner's sampler or Adam state.
            with torch.random.fork_rng(devices=[]):
                after_block(gen)


def check_frozen(out, weights):
    before, after = [json.loads(p.read_bytes())["layers"] for p in (out / "initial.json", weights)]
    if before["hidden"] != after["hidden"] or before["logits"][:6] != after["logits"][:6]:
        raise ValueError("incumbent combat outputs changed")
    if "override" in before:
        if before["logits"] != after["logits"] or any(a[32:38] == b[32:38] for a, b in
                                                        zip(before["override"], after["override"])):
            raise ValueError("frozen backbone changed or inactive weapon channel")
    elif any(a == b for a, b in zip(before["logits"][6:], after["logits"][6:])):
        raise ValueError("inactive weapon output")


ARMS = ("defense", "attack", "airlock_bait", "smoke_kite", "grenade_siege")


def checkpoint(out, gen):
    if gen == -1 and json.loads((out / "config.json").read_bytes()).get("override"):
        return out / "initial.json"
    if not 0 <= gen <= json.loads((out / "config.json").read_bytes()).get("generations", BLOCK):
        raise ValueError("invalid generation")
    if gen == 0:
        return checked_files(out)["t0_cmb"]
    weights = out / "initial.json"
    for index in range(1, gen + 1):
        path = out / f"gen{index}"
        info = json.loads((path / "fit.json").read_bytes())
        if (info["gen"] != index or not all(info["samples"]) or info["parent"] != sha256_file(weights)
                or info["sha256"] != sha256_file(path / "combat.json")):
            raise ValueError("invalid combat checkpoint chain")
        weights = path / "combat.json"
    return weights


def validation_arm(out, gen, arm, seed):
    torch.set_num_threads(1)
    d, cmd, a, modules, base, tactics = models(checked_files(out))
    net = CombatHead.restore(checkpoint(out, gen).read_bytes()).float().eval()
    neural = arm in ("defense", "attack")
    offset = dict(zip(ARMS, (0, 0, 40, 50, 60)))[arm]
    stats = eval_5v5(library("validation"), d, cmd, a if neural else None, 24 if neural else 12,
                     seed + offset, "neural" if neural else arm, modules, modules if neural else None,
                     tactics, tactics, combat_def_net=base if arm == "attack" else net,
                     combat_atk_net=(net if arm == "attack" else base) if neural else None)
    return {key: stats[key] for key in ("games", "defWinRate", "atkWinRate", "timeoutRate",
                                        "meanSeconds", "weaponSwitches", "reloads", "knifeHits", "throws",
                                        "weaponOverrides")}


def block_info(out, end):
    config = json.loads((out / "config.json").read_bytes())
    if config.get("override") and end == 1:
        return out, config["seed"] + 100000, (0, -1, 1)
    if end == 1 and config.get("pilot") in PILOTS:
        return out, config["seed"] + 100000, (0, 1)
    if config.get("resumedFrom") in PILOTS or (config.get("override") and config.get("resumedFrom")):
        if end != BLOCK + 1 or end != config["generations"]:
            raise ValueError("invalid resumed screen boundary")
        return out, config["seed"] + 101000, (0, *range(2, end + 1))
    if end < BLOCK or end % BLOCK or end > config.get("generations", BLOCK):
        raise ValueError("invalid screen boundary")
    folder = out if end == BLOCK else out / f"gate{end}"
    return folder, config["seed"] + 100000 + (end // BLOCK - 1) * 1000, (0, *range(end - BLOCK + 1, end + 1))


def validate(out, gen, workers, end=BLOCK):
    # Fixed, disjoint starts for every checkpoint. No validation result feeds back into PPO.
    folder, seed, members = block_info(out, end)
    if gen not in members:
        raise ValueError("generation outside this block")
    folder.mkdir(exist_ok=True)
    digest = sha256_file(checkpoint(out, gen))
    arms = ARMS if gen else tuple(k for k in ARMS if k != "attack")
    with ProcessPoolExecutor(max_workers=min(workers, len(arms))) as pool:
        jobs = {arm: pool.submit(validation_arm, out, gen, arm, seed) for arm in arms}
        rows = {arm: job.result() for arm, job in jobs.items()}
    checked_files(out)
    if sha256_file(checkpoint(out, gen)) != digest:
        raise ValueError("checkpoint changed during validation")
    games = sum(row["games"] for row in rows.values())
    if not gen:
        rows["attack"] = rows["defense"]  # Same two incumbent teams, same seed.
    result = dict(gen=gen, seed=seed, sha256=digest, games=games, arms=rows,
                  score=combat_score(*(rows[k] for k in ARMS)),
                  neuralTimeout=(rows["defense"]["timeoutRate"] + rows["attack"]["timeoutRate"]) / 2)
    write(folder / ("untrained.json" if gen == -1 else f"validation{gen}.json"), result)
    print(f'gen {gen} validation games={games} score={result["score"]:.4f} timeout={result["neuralTimeout"]:.3f}', flush=True)
    return result


def select(out, end=BLOCK, *, baseline=None):
    """One offline ranking after the whole block, with the parent kept as the reference."""
    files = checked_files(out)
    parent = models(files)[4]
    override = json.loads((out / "config.json").read_bytes()).get("override", False)
    initial = parent if parent.weapons else parent.upgrade(fallback=override)
    if initial.double().export() != (out / "initial.json").read_bytes():
        raise ValueError("not initialized from the incumbent")
    folder, seed, members = block_info(out, end)
    rows = []
    for gen in members:
        weights = checkpoint(out, gen)
        source = baseline if gen == 0 and baseline is not None else folder
        row = json.loads((source / f"validation{gen}.json").read_bytes())
        if (row["gen"] != gen or row["seed"] != seed or
                row["sha256"] != sha256_file(weights) or
                row["neuralTimeout"] != (row["arms"]["defense"]["timeoutRate"] + row["arms"]["attack"]["timeoutRate"]) / 2 or
                row["score"] != combat_score(*(row["arms"][k] for k in ARMS))):
            raise ValueError("mismatched validation inputs")
        rows.append(row)
    best = max(rows[1:], key=lambda row: (row["score"], -row["neuralTimeout"], row["gen"]))
    return best, rows[0]


def prepare_override(out, seed, rounds, batch, workers):
    out.mkdir(parents=True, exist_ok=False)
    files, frozen = inputs()
    write(out / "inputs.json", frozen)
    write(out / "config.json", dict(seed=seed, rounds=rounds, batch=batch, generations=1, override=True,
                                    lr=PILOTS["small"][1], legacy=False, freezeThrough=BLOCK + 1))
    base = models(files)[4]
    save(base.upgrade(fallback=True), out / "initial.json", CombatHead)
    for gen in (0, -1):
        validate(out, gen, workers, 1)
    return override_gate(out, 0)


def override_gate(out, gen):
    if gen not in (0, 1):
        raise ValueError("invalid override gate")
    base = models(checked_files(out))[4]
    if base.weapons or base.upgrade(fallback=True).double().export() != (out / "initial.json").read_bytes():
        raise ValueError("override not initialized from the six-action champion")
    _, seed, members = block_info(out, 1)
    if members != (0, -1, 1):
        raise ValueError("not an override trial")
    scores = {}
    for i in members[:2 + gen]:
        weights = checkpoint(out, i)
        row = json.loads((out / ("untrained.json" if i < 0 else f"validation{i}.json")).read_bytes())
        arms = row["arms"]
        if (row["gen"] != i or row["seed"] != seed or row["sha256"] != sha256_file(weights)
                or row["score"] != combat_score(*(arms[k] for k in ARMS))
                or row["games"] != (360 if i == 0 else 504)
                or [arms[k]["games"] for k in ARMS] != [144, 144, 72, 72, 72]):
            raise ValueError("mismatched override validation")
        if i == 1:
            check_frozen(out, weights)
        scores[i] = row["score"]
    # Use inclusive endpoints so floating-point subtraction cannot reject a boundary.
    passed = all(.203 <= scores[i] <= .213 for i in (-1, 0))
    if gen:
        passed &= scores[1] >= max(scores[0], scores[-1])
    result = dict(champion=scores[0], untrained=scores[-1], generation1=scores.get(1), passed=passed)
    write(out / f"gate{gen}.json", result)
    print("override gate", gen, result, flush=True)
    return passed


def first_override(out, workers):
    cfg = json.loads((out / "config.json").read_bytes())
    if not override_gate(out, 0):
        return False
    train(out, cfg["seed"], cfg["rounds"], cfg["batch"], generations=1, override=True)
    validate(out, 1, workers, 1)
    return override_gate(out, 1)


def compare_pilots(root):
    """Compare the three first generations, with one shared incumbent evaluation."""
    reference = root / "new"
    rows = {}
    conditions = None
    for name, (legacy, lr) in PILOTS.items():
        out = root / name
        cfg = json.loads((out / "config.json").read_bytes())
        if (cfg["pilot"], cfg["legacy"], cfg["lr"], cfg["generations"]) != (name, legacy, lr, 1):
            raise ValueError("wrong pilot settings")
        matched = (cfg["seed"], cfg["batch"], cfg["rounds"], (out / "inputs.json").read_bytes(),
                   (out / "initial.json").read_bytes())
        if conditions is not None and conditions != matched:
            raise ValueError("unmatched pilot conditions")
        conditions = matched
        check_frozen(out, checkpoint(out, 1))
        best, old = select(out, 1, baseline=reference)
        if (best["games"] != sum(r["games"] for r in best["arms"].values()) or
                any(best["arms"][k]["games"] != old["arms"][k]["games"] for k in ARMS)):
            raise ValueError("unmatched pilot games")
        rows[name] = dict(score=best["score"], delta=best["score"] - old["score"],
                          timeout=best["neuralTimeout"], sha256=best["sha256"])
    winner = max(rows, key=lambda k: (rows[k]["score"], -rows[k]["timeout"]))
    result = dict(champion=old["score"], seed=old["seed"], pilots=rows,
                  continueFrom=winner if rows[winner]["delta"] >= 0 else None, published=False)
    write(root / "comparison.json", result)
    return result


def extend_override(root, workers):
    source, out = root / "pilot", root / "continued"
    if not override_gate(source, 1):
        return False
    cfg = json.loads((source / "config.json").read_bytes())
    end = BLOCK + 1
    # Validation workers read complete immutable checkpoints. No scores feed back into fitting.
    with ThreadPoolExecutor(max_workers=1) as pool:
        evaluations = []
        def enqueue(gen):
            if gen == 2:
                evaluations.append(pool.submit(validate, out, 0, workers, end))
            evaluations.append(pool.submit(validate, out, gen, workers, end))
        train(out, cfg["seed"], cfg["rounds"], cfg["batch"], resume=source,
              override=True, on_generation=enqueue)
        for result in evaluations:
            result.result()
    best, old = select(out, end)
    print("completed block", best["gen"], best["score"], old["score"], flush=True)
    return True


def run_override(args):
    """Only a fully trained and validated block can start the dedicated server."""
    pilot = args.out / "pilot"
    if args.phase in ("override", "precheck"):
        if not prepare_override(pilot, args.seed, args.rounds, args.batch, args.workers):
            raise SystemExit("untrained model failed acceptance")
    if args.phase in ("override", "first"):
        if not first_override(pilot, args.workers):
            raise SystemExit("stopped before generation 2")
    if args.phase in ("override", "extend"):
        if not extend_override(args.out, args.workers):
            raise SystemExit("first generation failed acceptance")
    if args.phase == "override":
        screen(args.out / "continued", args.workers, args.server_dll, BLOCK + 1)


def continue_pilots(root, workers, server_dll):
    # Recompute the gate from the linked files. A stale comparison cannot authorize more training.
    name = compare_pilots(root)["continueFrom"]
    if name is None:
        print("All first generations regressed. Stopped before generation 2.", flush=True)
        return
    source, out = root / name, root / "continued"
    cfg = json.loads((source / "config.json").read_bytes())
    train(out, cfg["seed"], cfg["rounds"], cfg["batch"], resume=source)
    end = BLOCK + 1
    for gen in block_info(out, end)[2]:
        validate(out, gen, workers, end)
    screen(out, workers, server_dll, end)


def screen(out, workers, server_dll, end=BLOCK):
    if end < BLOCK:
        raise ValueError("no server screen before a complete block")
    folder, _, _ = block_info(out, end)
    best, old = select(out, end)
    files = checked_files(out)
    selected = checkpoint(out, best["gen"])
    candidate = dict(files, t0_cmb=selected, t1_cmb=selected)
    seeds = [best["seed"] + 10000 + i for i in range(2)]
    if (folder / "paired.json").exists():
        raise ValueError("this block already has a dedicated-server report")
    print(f'block complete, screening gen {best["gen"]} on seeds {seeds}', flush=True)
    data, _ = run_arena(folder, "paired", candidate, seeds, workers, files,
                        server_dll=server_dll, record_traj=False)
    checked_files(out)
    if (any(data["weights"][key] != best["sha256"] for key in ("t0_cmb", "t1_cmb")) or
            any(r["job"]["recordTraj"] for r in data["rows"])):
        raise ValueError("unexpected gate inputs")
    verdict = native_verdict(data)
    eligible = (best["score"] > old["score"] and verdict["passed"] and
                (verdict["candidateActions"] or {}).get("combatDec", 0) > 0)
    result = dict(generations=end, selected=best["gen"], sha256=best["sha256"],
                  incumbentScore=old["score"], score=best["score"], native=verdict,
                  games=data["games"], seeds=seeds, serverDLL=data["dll"],
                  eligible=eligible, published=False)
    write(folder / "decision.json", result)
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--phase", choices=["train", "validate", "screen", "all", "compare", "continue",
                                           "override", "precheck", "first", "extend"], default="override")
    parser.add_argument("--server-dll", type=Path)
    parser.add_argument("--pilot", choices=PILOTS, help="one generation, train or validate only")
    parser.add_argument("--generations", type=int, default=BLOCK, help="multiple of five, or block end in split phases")
    parser.add_argument("--index", type=int)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--seed", type=int, default=81753)
    parser.add_argument("--rounds", type=int, default=16)
    parser.add_argument("--batch", type=int, default=32)
    args = parser.parse_args()
    torch.set_num_threads(1)
    if args.pilot:
        if args.phase not in ("train", "validate"):
            parser.error("pilot requires --phase train or validate")
        args.generations = 1
    if args.index is not None and args.phase != "validate":
        parser.error("--index is only used with --phase validate")
    if args.workers < 1:
        parser.error("workers must be positive")
    if args.phase in ("override", "precheck", "first", "extend") and args.generations != BLOCK:
        parser.error("override uses one trial generation followed by five generations")

    def evaluate(end):
        if args.phase in ("validate", "all"):
            members = block_info(args.out, end)[2]
            for gen in ([args.index] if args.index is not None else members):
                validate(args.out, gen, args.workers, end)
        if args.phase in ("screen", "all"):
            screen(args.out, args.workers, args.server_dll, end)

    if args.phase in ("override", "precheck", "first", "extend"):
        run_override(args)
    elif args.phase == "compare":
        print(json.dumps(compare_pilots(args.out), indent=2))
    elif args.phase == "continue":
        continue_pilots(args.out, args.workers, args.server_dll)
    elif args.phase in ("train", "all"):
        train(args.out, args.seed, args.rounds, args.batch, args.generations,
              after_block=evaluate if args.phase == "all" else None, pilot=args.pilot)
    else:
        evaluate(args.generations)
