"""Bounded N7 movement experiment. Train, seal, evaluate once, then check a scratch server."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import hashlib
import json
import multiprocessing
from pathlib import Path
from collections import Counter

import numpy as np
import torch

import combat_main as main
import combat_intent as gate
import selfplay_train as st
from combat_main import read, write, sha256_file

BATCH = 24
SEEDS = (127452821, 158906381)
WINDOW = 8
ROUNDS = 6
LR = .055
TRAIN_SEED = 53489113
MODES = ("original", "fixed1s", "fixed", "learned")


def schedule():
    return [(batch, layout, start + 1000 * rep + offset * 100)
            for batch, start in enumerate(SEEDS) for rep in range(8)
            for offset, layout in enumerate(main.MAIN_LAYOUTS)]


def plan(source):
    files = main.checked_files(source)
    inputs = read(source / "inputs.json")
    if (inputs["champion"] != 78 or files["t0_cmb"].read_bytes() != files["t1_cmb"].read_bytes()
            or main.validation_plan() != read(source / "config.json")["validationPlan"]):
        raise ValueError("unexpected anchor or split")
    train = main.validation_plan()["trainingLayouts"]
    if len(train) != 9 or set(train).intersection(main.MAIN_LAYOUTS):
        raise ValueError("unexpected training pool")
    return dict(source=str(source), inputs=inputs, train=train, trainSeed=TRAIN_SEED, lr=LR, rounds=ROUNDS,
                window=WINDOW, controlWindow=4, modes=list(MODES),
                initial=gate.INITIAL.tolist(), columns=list(gate.COLUMNS), episodesPerBatch=BATCH,
                batches=[list(j) for j in schedule()], tier=7, seconds=120, teamSize=5, targetPP=3,
                policy="last update, equal attack and defense, paired by opening; no selection",
                files={p.name: sha256_file(p) for p in map(Path, [__file__, gate.__file__, main.__file__])})


@lru_cache(maxsize=1)
def frozen(source):
    torch.set_num_threads(1)
    layouts = {m.name: m for m in main.library("train") + main.library("validation")}
    return main.models(main.checked_files(source)), layouts


def advantages(credit, live, outcome, dt):
    gamma = .996 ** (dt / 1.5)
    reward, bounds = st.ordered_returns(torch.tensor(np.stack(credit)), torch.tensor(np.stack(live)),
                                        torch.tensor(outcome), gamma)
    returns = reward.double().numpy()
    for i in range(len(returns)-2, -1, -1):
        returns[i] += gamma * returns[i+1]
    return returns, bounds


@torch.no_grad()
def play(source, layout, seed, policy=None, side=None, train=False, batch=BATCH):
    """One symmetric rollout loop for training and evaluation. Only the gated side can change."""
    (defender, cmd, attacker, modules, combat, tactics), layouts = frozen(source)
    m = layouts[layout]
    env = st.PolicyArena(m, batch, seed, atk_archetype="neural", tactics0=tactics, tactics1=tactics,
                         n0=5, n1=5, sparring=True, seconds=120, tier=7)
    digest = hashlib.sha256()
    for array in (env.core, env.entry, env.actor_id, env.roles, env.speed, env.has_thermal,
                  env.locked, env.fire, env.breach, env.water):
        digest.update(np.ascontiguousarray(array).tobytes())
    actors = [gate.Intent(5*batch, policy if s == side else None, train and s == side) for s in range(2)]
    adj = torch.as_tensor(m.adj, dtype=torch.float32)
    memory = [torch.zeros((batch*5, 64)) for _ in actors]
    idx = torch.arange(5*batch)
    lead = idx[::5]
    if train:
        credit = st.CombatCredit(env, side)
        live, rewards = [], []
    while env.live.any():
        orders, g2, actions = [], [], []
        for s, net in enumerate((defender, attacker)):
            obs = env.observe_attacker() if s else env.observe_defender()
            x, loc, e, mask = st.tensors(obs, "cpu")
            out = net(x, adj, loc, e, memory[s])
            memory[s] = st.next_memory(memory[s], out.hidden, loc, mask)
            patrol = st.patrol_decide(env, s, out.scores, x, loc, mask)
            orders.append(patrol.numpy())
            if not s:
                feats = torch.as_tensor(env.defender_cmd_features(patrol[lead].numpy()), dtype=torch.float32)
                c = cmd(out.fused[lead], out.g[lead, patrol[lead]], feats).argmax(1).numpy()
            g2.append(st.g2_decide(modules, out.fused, out.g[idx, patrol], obs, orders[s], env=env, side=s)[0])
            f, legal, _ = env.policy_features(s, combat)
            proposed = st.combat_decide(combat, memory[s], f, legal, env=env, side=s)[0]
            actions.append(actors[s].decide(env, s, proposed, f, legal) if s == side or side is None else proposed)
        if train:
            live.append(env.live.copy())
        env.step(orders[0], c, orders[1], *g2, *actions)
        if train:
            rewards.append(credit.step(env, live[-1])[::5])
    row = dict(layout=layout, seed=seed, opening=digest.hexdigest(), side=side, games=batch,
               defense=int((env.winner == 1).sum()), attack=int((env.winner == -1).sum()),
               timeouts=int((env.winner == 0).sum()), seconds=float(env.elapsed.mean()),
               stats=[dict(a.stats) for a in actors])
    if not train:
        return row
    outcome = np.where(env.alive[side].any(1), env.winner * (1 - 2 * side), -1)
    returns, row["rewardBounds"] = advantages(rewards, live, outcome, env.dt)
    # Exact score function of the Bernoulli used at runtime. No gradient for an
    # identical proposal, expired window, forced break, or an opponent decision.
    grad = np.zeros_like(gate.INITIAL)
    samples = 0
    for t, slots, x, interrupt, prob in actors[side].samples:
        grad += x.T @ ((interrupt - prob) * returns[t, slots // 5])
        samples += len(slots)
    if samples != actors[side].stats["choices"] or not samples:
        raise ValueError("invalid gate samples")
    row.update(gradientSum=grad.tolist(), samples=samples)
    return row


def train_job(args):
    return play(*args, train=True)


def train(out, source, pool):
    cfg = plan(source)
    path = out / "plan.json"
    if path.exists():
        raise ValueError("use a new training directory")
    write(path, cfg)
    weights = torch.tensor(gate.INITIAL, requires_grad=True)
    opt = torch.optim.Adam([weights], lr=LR)
    records = []
    for i in range(ROUNDS):
        policy = gate.config("learned", weights.detach().numpy(), WINDOW)
        jobs = [(source, cfg["train"][(3*i+j) % 9], TRAIN_SEED + i * 1000 + j*100 + s*25, policy, s)
                for j in range(3) for s in (0, 1)]
        rows = list(pool.map(train_job, jobs))
        total = sum(r["samples"] for r in rows)
        opt.zero_grad()
        weights.grad = -torch.tensor([r["gradientSum"] for r in rows], dtype=weights.dtype).sum(0) / total
        opt.step()
        records.append(dict(step=i+1, samples=total, weights=weights.tolist(), rows=rows))
        write(out / "training.json", records)
        print("Step", i+1, total, "gate samples, weights", weights.tolist(), flush=True)
    if plan(source) != cfg or np.array_equal(weights.detach().numpy(), gate.INITIAL):
        raise ValueError("frozen inputs changed or gate did not train")
    base = main.checked_files(source)["t0_cmb"]
    for mode in MODES[1:]:
        bundle = read(base)
        bundle["movementIntent"] = (gate.config("fixed") if mode == "fixed1s" else
                                    gate.config(mode, weights.tolist() if mode == "learned" else None, WINDOW))
        write(out / (mode + ".json"), bundle)
    write(out / "locked.json", {p: sha256_file(out / p) for p in
                                ("plan.json", "training.json", "fixed1s.json", "fixed.json", "learned.json")})
    print("Locked", read(out / "locked.json"), flush=True)


def locked(out, source):
    cfg = read(out / "plan.json")
    sealed = read(out / "locked.json")
    if plan(source) != cfg or any(sha256_file(out / p) != h for p, h in sealed.items()):
        raise ValueError("changed candidate or evaluation plan")
    policies = {}
    for mode in MODES[1:]:
        data = read(out / (mode + ".json"))
        policy = data.pop("movementIntent")
        if (data != read(source / "initial.json") or policy["mode"] != ("fixed" if mode == "fixed1s" else mode)
                or policy.get("window", 4) != (4 if mode == "fixed1s" else WINDOW)):
            raise ValueError("changed champion")
        policies[mode] = policy
    return policies


def eval_job(job):
    source, batch, layout, seed, side, mode, policy = job
    return dict(play(source, layout, seed, policy, side), mode=mode, batch=batch)


def evaluate(out, source, pool):
    policies = locked(out, source)
    jobs = [(source, b, m, seed, s, mode, policies.get(mode))
            for b, m, seed in schedule() for mode in MODES
            for s in ([None] if mode == "original" else [0, 1])]
    with (out / "results.jsonl").open("x") as stream:
        for i, row in enumerate(pool.map(eval_job, jobs)):
            if i % (2 * len(MODES) - 1) == 0:
                opening = row["opening"]
            if opening != row["opening"]:
                raise ValueError("unpaired opening")
            print(json.dumps(row, allow_nan=False), file=stream, flush=True)
            if (i+1) % 10 == 0:
                print(i+1, "/", len(jobs), flush=True)
    locked(out, source)


def native(out, source, dll, workers):
    from combat_block import run_arena
    from intent_report import summarize
    locked(out, source)
    if summarize(out) != read(out / "report.json") or (out / "native.json").exists():
        raise ValueError("need completed offline results and a fresh native check")
    candidate = out / "learned.json"
    files = dict(main.checked_files(source), t0_cmb=candidate, t1_cmb=candidate)
    data, _ = run_arena(out, "native", files, [41552741, 41552847], workers, server_dll=dll, record_traj=False)
    locked(out, source)
    totals = Counter()
    for r in data["rows"]:
        for team in ("neural0", "neural1"):
            counters = r[team]
            for k in ("inferences", "combatDec", "intentChoices", "intentHeld", "intentEarly", "intentForced",
                      "intentSafety", "intentIllegal", "sameFrameSafetyYield"):
                totals[k] += int(counters[k])
            if min(int(counters[k]) for k in ("inferences", "combatDec", "intentHeld", "intentEarly")) <= 0:
                raise ValueError("inactive gate")
    if (len(data["rows"]) != 6 or totals["intentIllegal"] or totals["sameFrameSafetyYield"]
            or totals["intentHeld"] + totals["intentEarly"] != totals["intentChoices"]
            or not totals["intentForced"]):
        raise ValueError("native intent check failed")
    write(out / "safety.json", dict(games=6, model=sha256_file(candidate), dll=sha256_file(dll), **totals))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("train", "evaluate", "native"))
    parser.add_argument("out", type=Path)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--workers", default=6, type=int)
    parser.add_argument("--server-dll", type=Path)
    args = parser.parse_args()
    torch.set_num_threads(1)
    args.out.mkdir(exist_ok=True, parents=True)
    if args.phase == "native":
        if not args.server_dll or not args.server_dll.is_file():
            parser.error("supply a scratch --server-dll")
        native(args.out.resolve(), args.source.resolve(), args.server_dll.resolve(), args.workers)
    else:
        with ProcessPoolExecutor(args.workers, mp_context=multiprocessing.get_context("spawn")) as pool:
            (train if args.phase == "train" else evaluate)(args.out.resolve(), args.source.resolve(), pool)
