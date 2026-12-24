"""5v5 Co-Evolutionary Self-Play PPO + Historical Champion League Pool.

Alternates training Defender (Sector GNN v2 + 4-action CommandHead) and Attacker (Hunter GNN v2)
against mixed opponents: current mirror policy + historical League snapshots + 8 scripted archetypes and opt-in player traces.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from functools import lru_cache, partial
from inspect import signature
import hashlib
import json
import multiprocessing as mp
import pickle
import tempfile
from pathlib import Path
from typing import NamedTuple
from time import perf_counter

import numpy as np
import torch
from torch.nn.utils import clip_grad_norm_

from ballistics import knife_profile
from combat_intent import Intent
from combat_override import PolicyArena, choose_override, override_logits
from eval_sim import RUNS, check_model, decode, g2_alignment, logits, next_memory, tensors
from graph_torch import CombatHead, CommandHead, ModuleHeads, Policy
from ppo_train import gae, save
from selfplay_env import (DEFAULT_TACTICS, HUMAN_ARCHETYPES, REMNANT_PENALTY, TACTICS_BOUNDS,
                          clamp_tactics, g2_local_features, replay_partitions)
from sim_env import ROOT, library
from guard_runtime import exploration_bonus, native_choice

LEAGUE = ROOT / "league"
LEARNER_TEMPERATURE = .35  # N7. Rollout and PPO replay must use the same distribution.
WEIGHTS = ROOT.parents[1] / ".AssemblyCSharpSource/DDACsSource/SharedProject/SharedSource/EnemyAI/Weights"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ensure_league(*, preview=False):
    mf = LEAGUE / "manifest.json"
    if preview:
        # A fresh checkout may have no league yet. Use the deployed bytes in place.
        def initial(label, name, cmd=None):
            path = WEIGHTS / name
            row = dict(id=label, gen=0, elo=1000., g1=str(path), sha256=sha256_file(path))
            if cmd:
                row["cmd"] = str(WEIGHTS / cmd)
            return row
        m = json.loads(mf.read_bytes()) if mf.exists() else dict(
            generation=0, championDef="def_gen0", championAtk="atk_gen0",
            defenders=[initial("def_gen0", "sector_g1_model.json", "sector_cmd.json")],
            attackers=[initial("atk_gen0", "g1_model.json")])
        m.setdefault("matchups", {})
        for key, fname, fallback in (("championG2", "g2_gen0.json", "g2_model.json"),
                                     ("championTactics", "tactics_gen0.json", "tactics.json"),
                                     ("championCombat", "combat_gen0.json", "combat_model.json")):
            m.setdefault(key, fname if (LEAGUE / fname).exists() else str(WEIGHTS / fallback))
        return m
    LEAGUE.mkdir(exist_ok=True)
    g2_0 = LEAGUE / "g2_gen0.json"
    tac_0 = LEAGUE / "tactics_gen0.json"
    cmb_0 = LEAGUE / "combat_gen0.json"
    if not g2_0.is_file():
        g2_0.write_bytes((WEIGHTS / "g2_model.json").read_bytes())
    if not tac_0.is_file():
        src_tac = WEIGHTS / "tactics.json"
        tac_0.write_text(src_tac.read_text() if src_tac.is_file() else json.dumps(DEFAULT_TACTICS, indent=2) + "\n")
    if not cmb_0.is_file():
        src_cmb = WEIGHTS / "combat_model.json"
        if src_cmb.is_file():
            cmb_0.write_bytes(src_cmb.read_bytes())
        else:
            save(CombatHead(fallback=True), cmb_0, CombatHead)
    if mf.is_file():
        m = json.loads(mf.read_text())
        m.setdefault("matchups", {})
        m.setdefault("championG2", g2_0.name)
        m.setdefault("championTactics", tac_0.name)
        m.setdefault("championCombat", cmb_0.name)
        return m
    def_g1 = LEAGUE / "def_gen0_g1.json"
    def_cmd = LEAGUE / "def_gen0_cmd.json"
    atk_g1 = LEAGUE / "atk_gen0_g1.json"
    def_g1.write_bytes((WEIGHTS / "sector_g1_model.json").read_bytes())
    def_cmd.write_bytes((WEIGHTS / "sector_cmd.json").read_bytes())
    atk_g1.write_bytes((WEIGHTS / "g1_model.json").read_bytes())
    manifest = dict(
        generation=0,
        championDef="def_gen0",
        championAtk="atk_gen0",
        championG2=g2_0.name,
        championTactics=tac_0.name,
        championCombat=cmb_0.name,
        defenders=[dict(id="def_gen0", gen=0, elo=1000.0, g1=def_g1.name, cmd=def_cmd.name, sha256=sha256_file(def_g1))],
        attackers=[dict(id="atk_gen0", gen=0, elo=1000.0, g1=atk_g1.name, sha256=sha256_file(atk_g1))],
        matchups={},
    )
    mf.write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def matchup_key(def_id: str, atk_id: str) -> str:
    return f"{def_id}_vs_{atk_id}"


def record_matchup(manifest, def_id: str, atk_id: str, sc: dict):
    manifest.setdefault("matchups", {})[matchup_key(def_id, atk_id)] = dict(
        defWinRate=round(float(sc["defWinRate"]), 4),
        atkWinRate=round(float(sc["atkWinRate"]), 4),
        timeoutRate=round(float(sc["timeoutRate"]), 4),
        score0=round(float(sc["defWinRate"] + 0.5 * sc["timeoutRate"]), 4),
    )


def select_anchors(pool, champ_id: str, my_id: str, matchups: dict, side: str, max_k: int = 8):
    """Select up to max_k anti-forgetting anchors: Gen-0 + champion + latest 3 + top-2 Elo + top-2 nemeses."""
    if len(pool) <= max_k:
        return list(pool)
    by_id = {x["id"]: x for x in pool}
    picks = []
    def add(item):
        if item and item["id"] not in [p["id"] for p in picks]:
            picks.append(item)
    add(pool[0])
    add(by_id.get(champ_id))
    for item in pool[-3:]:
        add(item)
    for item in sorted(pool, key=lambda x: -float(x.get("elo", 1000.0)))[:2]:
        add(item)
    def my_score(opp):
        k = matchup_key(my_id, opp["id"]) if side == "def" else matchup_key(opp["id"], my_id)
        m = matchups.get(k)
        if not m:
            return 0.5
        return m["score0"] if side == "def" else (1.0 - m["score0"])
    for item in sorted(pool, key=my_score)[:2]:
        add(item)
    for item in reversed(pool):
        if len(picks) >= max_k:
            break
        add(item)
    return picks[:max_k]


def pfsp_probs(pool, my_id: str, matchups: dict, side: str) -> np.ndarray:
    """AlphaStar-style Prioritized Fictitious Self-Play: focus training on historical nemeses."""
    weights = []
    for opp in pool:
        k = matchup_key(my_id, opp["id"]) if side == "def" else matchup_key(opp["id"], my_id)
        m = matchups.get(k)
        sc = (m["score0"] if side == "def" else 1.0 - m["score0"]) if m else 0.5
        weights.append((1.0 - sc) ** 2 + 0.08)
    w = np.asarray(weights, dtype=np.float64)
    return w / w.sum()


def recompute_elo(manifest, iters: int = 80, k_step: float = 20.0):
    """Anchored Bradley-Terry / iterative Elo across all recorded Defender x Attacker league matchups."""
    ratings = {d["id"]: float(d.get("elo", 1000.0)) for d in manifest["defenders"]}
    ratings.update({a["id"]: float(a.get("elo", 1000.0)) for a in manifest["attackers"]})
    matchups = manifest.get("matchups", {})
    pairs = []
    for key, val in matchups.items():
        if "_vs_" not in key:
            continue
        did, aid = key.split("_vs_", 1)
        if did in ratings and aid in ratings:
            pairs.append((did, aid, float(val["score0"])))
    if not pairs:
        return ratings
    for _ in range(iters):
        delta = {k: 0.0 for k in ratings}
        cnt = {k: 0 for k in ratings}
        for did, aid, s0 in pairs:
            exp0 = 1.0 / (1.0 + 10.0 ** ((ratings[aid] - ratings[did]) / 400.0))
            err = s0 - exp0
            delta[did] += err
            delta[aid] -= err
            cnt[did] += 1
            cnt[aid] += 1
        for k in ratings:
            if cnt[k] > 0:
                ratings[k] += k_step * (delta[k] / cnt[k])
        # Anchor Gen-0 pair mean at 1000.0 so Elo scale never drifts across generations
        if "def_gen0" in ratings and "atk_gen0" in ratings:
            shift = 1000.0 - 0.5 * (ratings["def_gen0"] + ratings["atk_gen0"])
            for k in ratings:
                ratings[k] += shift
    for d in manifest["defenders"]:
        d["elo"] = round(ratings[d["id"]], 1)
    for a in manifest["attackers"]:
        a["elo"] = round(ratings[a["id"]], 1)
    return ratings


def _restore_rows(value, rows, total):
    if value is None:
        return None
    return value.new_zeros((total, *value.shape[1:])).index_copy_(0, rows, value)


def g2_decide(g2_net, fused, g_node, obs, act_idx_np, sample=False, env=None, side: int = 0, *, actors=None):
    index = None
    if actors is None and env is not None and not env.live.all():
        actors = np.flatnonzero(env.live.repeat(env.n1 if side else env.n0))
        index = torch.from_numpy(actors)
        total = len(fused)
        fused, g_node = fused.index_select(0, index), g_node.index_select(0, index)
        obs = tuple(v[actors] for v in obs)
        act_idx_np = act_idx_np[actors]
    sp, sp_mask, coop, st, inter, breach = g2_local_features(obs, act_idx_np, env=env, side=side, actors=actors)
    sp_t = torch.as_tensor(sp, dtype=torch.float32)
    sp_m = torch.as_tensor(sp_mask, dtype=torch.bool)
    co_t = torch.as_tensor(coop, dtype=torch.float32)
    st_t = torch.as_tensor(st, dtype=torch.float32)
    in_t = torch.as_tensor(inter, dtype=torch.float32)
    br_t = torch.as_tensor(breach, dtype=torch.float32)
    K = sp_t.size(1)
    if K > 16:
        # Large hulls pad every other room. Preserve the original linear reduction on valid points.
        row, col = map(torch.from_numpy, np.nonzero(sp_mask))
        sp_l = sp_t.new_full(sp_m.shape, -1e9)
        sp_l[row, col] = g2_net.score_head("space", fused.index_select(0, row),
                                          g_node.index_select(0, row), sp_t[row, col])
    else:
        sp_l = g2_net.score_head("space", fused[:, None, :].expand(-1, K, -1),
                                 g_node[:, None, :].expand(-1, K, -1), sp_t).masked_fill(~sp_m, -1e9)
    co_l = g2_net.score_head("cooperation", fused, g_node, co_t)
    st_l = g2_net.score_head("state", fused, g_node, st_t)
    in_l = g2_net.score_head("interaction", fused, g_node, in_t) + 0.25  # matches C# threshold > -0.25
    br_l = g2_net.score_head("interaction", fused, g_node, br_t) + 0.15  # matches C# ShouldBreachDoor > -0.15
    if index is not None:
        # Sample at full size so a finished episode never shifts a live actor's RNG stream.
        sp_l, co_l, st_l, in_l, br_l = (_restore_rows(v, index, total) for v in (sp_l, co_l, st_l, in_l, br_l))
        sp_t, sp_m, co_t, st_t, in_t, br_t = (_restore_rows(v, index, total) for v in (sp_t, sp_m, co_t, st_t, in_t, br_t))
    if not sample:
        sl_np = sp_l.argmax(-1).numpy()
        acts = dict(
            slot=sl_np,
            cover=(sl_np == 0).astype(np.float32),
            claim=(co_l > 0).float().numpy(),
            run=(st_l > 0).float().numpy(),
            seal=(in_l > 0).float().numpy(),
            breach=(br_l > 0).float().numpy(),
        )
        return acts, None, (sp_t, sp_m, co_t, st_t, in_t, br_t)
    d_sp = torch.distributions.Categorical(logits=sp_l)
    d_co = torch.distributions.Bernoulli(logits=co_l)
    d_st = torch.distributions.Bernoulli(logits=st_l)
    d_in = torch.distributions.Bernoulli(logits=in_l)
    d_br = torch.distributions.Bernoulli(logits=br_l)
    a_sp, a_co, a_st, a_in, a_br = d_sp.sample(), d_co.sample(), d_st.sample(), d_in.sample(), d_br.sample()
    logp = d_sp.log_prob(a_sp) + d_co.log_prob(a_co) + d_st.log_prob(a_st) + d_in.log_prob(a_in) + d_br.log_prob(a_br)
    sl_np = a_sp.numpy()
    acts = dict(slot=sl_np, cover=(sl_np == 0).astype(np.float32), claim=a_co.numpy(), run=a_st.numpy(), seal=a_in.numpy(), breach=a_br.numpy())
    return acts, (logp, a_sp, a_co, a_st, a_in, a_br), (sp_t, sp_m, co_t, st_t, in_t, br_t)


def _patrol_bonus(env, side, scene, actors=None):
    own, peer = (env.own0, env.peer0) if side == 0 else (env.own1, env.peer1)
    if actors is not None:
        own, peer = own[actors], peer[actors]
    return torch.from_numpy(exploration_bonus(own, peer, env.t * env.dt, scene[:, 10].numpy().astype(bool)))


def patrol_decide(env, side, scores, x, scene, mask, actors=None):
    keep = x[:, :, 9].bool().numpy()
    k = env.n0 if side == 0 else env.n1
    ids = env.actor_id[side, :, :k].ravel()
    picked = native_choice((scores + _patrol_bonus(env, side, scene, actors)).numpy(), mask.numpy() | keep,
                           ids if actors is None else ids[actors], env.t * env.dt, env.tier, keep=keep)
    return torch.from_numpy(np.where(picked >= 0, picked, x[:, :, 8].argmax(1).numpy()))


def executable_weapons(feats, legal, env, side):
    """Narrow the actor's choices without changing the arena's mask or its weapon timers."""
    mask = legal.copy()
    k = env.n1 if side else env.n0
    idx = side, slice(None), slice(0, k)
    ready = env.throw_stun[idx].reshape(-1) <= 0
    contact = ready & (feats[:, 17] > 0)
    mask[:, 6] &= contact & (feats[:, 19] > 0)
    mask[:, 7] &= contact
    # The arena swaps immediately. A melee command can include a short walk
    # towards the visible target before striking. Never assume the enemy moves closer.
    if not mask[:, 8].any():
        return mask
    reach = knife_profile()[0]
    xy, room = env.unit_world_xy(side)
    dy = np.abs(xy[:, 1] - env.last_xy[idx].reshape(-1, 2)[:, 1])
    ep = np.repeat(env.ep, k)
    can_walk = ((env.stall[idx].reshape(-1) <= 0) & (env.speed[idx].reshape(-1) > 0) &
                (env.fire[ep, room] <= 0) & (env.breach[ep, room] <= 0) &
                (env.water[ep, room] < .25) & (dy <= reach) & (feats[:, 11] <= .16))
    end = (env.t + 1) * env.dt
    mask[:, 8] &= (contact & (feats[:, 23] > 0) & (feats[:, 12] == 0) &
                   ((feats[:, 11] <= reach / 1000.) | can_walk) &
                   (env.knife_at[idx].reshape(-1) <= end) & (env.fire_at[idx].reshape(-1) <= end))
    # After a successful swipe the arena advances knife_at beyond next_combat.
    # Before that acknowledgement, a still-feasible command owns the next tick.
    pending = mask[:, 8] & (env.combat_act[idx].reshape(-1) == 8) & (
        env.knife_at[idx].reshape(-1) <= env.next_combat[idx].reshape(-1))
    mask[pending, :8] = False
    return mask


def combat_decide(combat_net, gru_h, feats_np, legal_np, sample=False, *, env=None, side=0):
    if combat_net.weapons and env is not None:
        legal_np = executable_weapons(feats_np, legal_np, env, side)
    ft = torch.as_tensor(feats_np, dtype=torch.float32)
    lg = torch.as_tensor(legal_np, dtype=torch.bool)
    if env is not None and not env.live.all():
        # Masked-out actors must still take part in the original full-size RNG draw.
        rows = torch.from_numpy(np.flatnonzero(legal_np.any(1)))
        live = combat_net(gru_h.index_select(0, rows), ft.index_select(0, rows))
        raw = _restore_rows(live, rows, len(ft))
    else:
        raw = combat_net(gru_h, ft)
    if combat_net.fallback:
        actions, taken = choose_override(raw, lg, sample, env, side)
        return actions, taken, ft, lg
    taken = None
    if sample:
        dist = combat_distribution(raw, lg)
        pick = dist.sample()
        # PPO replays the proposal and its own log probability. Only execution
        # passes through the frozen, stateful intent gate.
        taken = dist.log_prob(pick), pick
        picked = np.where(legal_np.any(1), pick.numpy(), -1)
    elif env is None:
        picked = np.where(legal_np.any(1), raw.masked_fill(~lg, -1e9).argmax(-1).numpy(), -1)
    else:
        k = env.n0 if side == 0 else env.n1
        picked = native_choice(raw.numpy(), legal_np, env.actor_id[side, :, :k],
                               env.t * env.dt, env.tier, combat=True)
    if env is not None and env.tier == 7 and combat_net.movement_intent is not None:
        intent = env.movement_intents[side]
        if intent is None:
            intent = env.movement_intents[side] = Intent(len(picked), combat_net.movement_intent)
        picked = intent.decide(env, side, picked, feats_np, legal_np)
    return picked, taken, ft, lg


def sample_roster(rng) -> tuple[int, int]:
    """Randomize squad sizes: 50% 5v5, 30% large-outpost (6-8 vs 4-5), 20% small skirmish (3-4 vs 3-5)."""
    u = rng.random()
    if u < 0.50:
        return 5, 5
    if u < 0.80:
        return int(rng.integers(6, 9)), int(rng.integers(4, 6))
    return int(rng.integers(3, 5)), int(rng.integers(3, 6))


def _compact_policy(net, x, adj, scene, extra, h, total, *, actor=True):
    # Accelerate switches the float32 matrix reduction below 16 rows. Repeat one
    # live row for that tail only, and discard padding before committing memory.
    pad = min(16, total) - len(x)
    if pad <= 0:
        return net(x, adj, scene, extra, h, actor=actor, critic=False)
    def padded(v):
        return torch.cat((v, v[:1].expand(pad, *v.shape[1:])))
    out = net(padded(x), adj, padded(scene), padded(extra), padded(h), actor=actor, critic=False)
    return type(out)(*(v[:len(x)] if v is not None else None for v in out))


def _inference_side(env, side, net, cmd, g2, adj, memory):
    """Only due patrols commit memory. Orders can expire before commit, and leaders also issue commands."""
    k = env.n1 if side else env.n0
    due = env.patrol_due(side)
    if not side:
        due |= (env.until[0, :, :k] > 0) & env.awake[0, :, :k]
        due[:, 0] |= env.live
    actors = np.flatnonzero(due)
    actions = env.at[side, :, :k].flatten()
    commands = decisions = None
    if len(actors):
        obs = env._build_obs(side, actors)
        x, scene, extra, mask = tensors(obs, "cpu")
        index = torch.from_numpy(actors)
        h = memory.index_select(0, index)
        out = _compact_policy(net, x, adj, scene, extra, h, len(actions))
        memory.index_copy_(0, index, next_memory(h, out.hidden, scene, mask))
        choice = patrol_decide(env, side, out.scores, x, scene, mask, actors)
        actions[actors] = choice.numpy()
        node = out.g[torch.arange(len(actors)), choice]
        if cmd is not None:
            leaders = torch.from_numpy(actors % k == 0)
            cf = torch.from_numpy(env.defender_cmd_features(actions[::k])[env.live])
            commands = np.zeros(env.b, dtype=int)
            commands[env.live] = cmd(out.fused[leaders], node[leaders], cf).argmax(1).numpy()
        if g2 is not None:
            local = g2_decide(g2, out.fused, node, obs, choice.numpy(), env=env, side=side, actors=actors)[0]
            decisions = {}
            for key, value in local.items():
                decisions[key] = np.zeros(len(actions), dtype=value.dtype)
                decisions[key][actors] = value
    return actions, commands, decisions


def _rollout_policy(net, x, adj, scene, extra, memory, env, side, *, reference=False):
    """Keep sampling tensors in original actor order, even after an episode terminates."""
    if env.live.all():
        return net(x, adj, scene, extra, memory, actor=not reference, critic=not reference)
    rows = torch.from_numpy(np.flatnonzero(env.live.repeat(env.n1 if side else env.n0)))
    out = _compact_policy(net, x.index_select(0, rows), adj, scene.index_select(0, rows),
                          extra.index_select(0, rows), memory.index_select(0, rows), len(x), actor=not reference)
    full = type(out)(*(_restore_rows(v, rows, len(x)) for v in out))
    if reference:
        return full
    # The small scalar critic is sensitive to row alignment. Keep its original shape for GAE.
    value = net.value(torch.tanh(net.critic(full.fused))).squeeze(-1)
    return full._replace(value=value)


@torch.no_grad()
def _eval_maps(layouts, def_net, def_cmd, atk_net, batch, seed, atk_archetype="neural",
             g2_def_net=None, g2_atk_net=None, tactics0=None, tactics1=None, n0=5, n1=5, replays=None,
             combat_def_net=None, combat_atk_net=None, sparring=True, openings=None, seconds=120, factions=None,
             tier=7, opening_units=None, start_hash=None, pace=None):
    if openings is not None and len(layouts) != 1:
        raise ValueError("paired openings require one layout")
    for idx, m in enumerate(layouts):
        env = PolicyArena(m, batch, seed + 100 * idx, atk_archetype=atk_archetype,
                       tactics0=tactics0, tactics1=tactics1, n0=n0, n1=n1, replays=replays,
                       sparring=sparring, openings=openings, seconds=seconds, factions=factions,
                       tier=tier, opening_units=opening_units)
        if start_hash is not None:
            # Fingerprint the actual seeded opening before either policy takes an action.
            for array in (env.core, env.entry, env.actor_id, env.roles, env.speed, env.has_thermal,
                          env.locked, env.fire, env.breach, env.water):
                start_hash.update(np.ascontiguousarray(array).tobytes())
        adj = torch.as_tensor(m.adj, dtype=torch.float32)
        h0 = torch.zeros((n0 * batch, 64))
        h1 = torch.zeros((n1 * batch, 64))
        if pace is not None:
            first_sight = np.full(batch, np.inf)
        while env.live.any():
            env.begin_decision()
            g2_d = g2_a = cmb_d = cmb_a = None
            if def_net is not None:
                a0_np, c0, g2_d = _inference_side(env, 0, def_net, def_cmd, g2_def_net, adj, h0)
                if combat_def_net is not None:
                    cf0, cl0, _ = env.policy_features(0, combat_def_net)
                    cmb_d, _, _, _ = combat_decide(combat_def_net, h0, cf0, cl0, sample=False, env=env, side=0)
            else:
                a0_np = np.where((env.clue[0] >= 0) & env.confirmed[0], env.clue[0], env.core)
                c0 = None

            if atk_archetype == "neural" and atk_net is not None:
                a1_np, _, g2_a = _inference_side(env, 1, atk_net, None, g2_atk_net, adj, h1)
                if combat_atk_net is not None:
                    cf1, cl1, _ = env.policy_features(1, combat_atk_net)
                    cmb_a, _, _, _ = combat_decide(combat_atk_net, h1, cf1, cl1, sample=False, env=env, side=1)
            else:
                a1_np = None
            env.step(a0_np, c0, a1_np, g2_def=g2_d, g2_atk=g2_a, combat_def=cmb_d, combat_atk=cmb_a)
            if pace is not None:
                seen = (env.visual >= 0).any(axis=(0, 2))
                first_sight[seen] = np.minimum(first_sight[seen], env.elapsed[seen])
        if pace is not None:
            alive = env.alive.sum(axis=2)
            for i in range(batch):
                pace.append(dict(seconds=float(env.elapsed[i]), timeout=bool(env.winner[i] == 0),
                                 alive0=int(alive[0, i]), alive1=int(alive[1, i]),
                                 sight=float(first_sight[i]) if np.isfinite(first_sight[i]) else None,
                                 down=float(env.first_down[i]) if np.isfinite(env.first_down[i]) else None))
        yield (batch, env.metrics, getattr(env, "overrides", 0), float(env.steps.sum()), float(env.elapsed.sum()),
               env.first_injury[np.isfinite(env.first_injury)], env.first_down[np.isfinite(env.first_down)])


def _aggregate_maps(parts):
    # Reduce raw map totals in layout order, never reconstruct counts from rounded averages.
    wins_d = wins_a = timeouts = total = 0
    patrol = combat = 0
    overrides = np.zeros(3, dtype=int)
    replay_events = replay_shots = replay_fired = 0
    elapsed = hp_lost = contact_seconds = 0.
    rounds_fired = launcher_shots = impacts = knife_hits = switches = reloads = throws = 0
    injury_times, down_times = [], []
    alive_d = alive_a = steps_sum = ow0 = ow1 = haz0 = haz1 = 0.0
    for batch, metrics, override, steps, seconds, injuries, downs in parts:
        total += batch
        overrides += override
        replay_events += metrics["replayEvents"]
        replay_shots += metrics["replayShotEvents"]
        replay_fired += metrics["replayShotsFired"]
        patrol += metrics["patrolDecisions"]
        combat += metrics["combatDecisions"]
        wins_d += metrics["defWins"]
        wins_a += metrics["atkWins"]
        timeouts += metrics["timeouts"]
        alive_d += metrics["defAlive"] * batch
        alive_a += metrics["atkAlive"] * batch
        steps_sum += steps
        elapsed += seconds
        rounds_fired += metrics["roundsFired"]
        launcher_shots += metrics["launcherShots"]
        impacts += metrics["impacts"]
        knife_hits += metrics["knifeHits"]
        switches += metrics["weaponSwitches"]
        reloads += metrics["reloads"]
        throws += metrics["throws"]
        injury_times.extend(injuries)
        down_times.extend(downs)
        hp_lost += metrics["hpLost"]
        contact_seconds += metrics["contactSeconds"]
        ow0 += metrics["owCross0"]
        ow1 += metrics["owCross1"]
        haz0 += metrics["haz0"]
        haz1 += metrics["haz1"]
    return dict(
        games=total, meanSeconds=elapsed / total, hpLost=hp_lost, contactSeconds=contact_seconds,
        roundsFired=rounds_fired, launcherShots=launcher_shots, impacts=impacts, knifeHits=knife_hits,
        weaponSwitches=switches, reloads=reloads, throws=throws,
        weaponOverrides=overrides.tolist(),
        injuryGames=len(injury_times), firstInjurySeconds=float(np.mean(injury_times)) if injury_times else 0.,
        downGames=len(down_times), firstDownSeconds=float(np.mean(down_times)) if down_times else 0.,
        patrolDecisions=patrol, combatDecisions=combat, replayEvents=replay_events,
        replayShotEvents=replay_shots, replayShotsFired=replay_fired,
        defWinRate=wins_d / total, atkWinRate=wins_a / total, timeoutRate=timeouts / total,
        defAlive=alive_d / total, atkAlive=alive_a / total,
        owCross0=ow0 / max(1.0, steps_sum), owCross1=ow1 / max(1.0, steps_sum),
        haz0=haz0 / max(1.0, steps_sum), haz1=haz1 / max(1.0, steps_sum),
    )


def eval_5v5(*args, **kwargs):
    return _aggregate_maps(_eval_maps(*args, **kwargs))


_eval_signature = eval_5v5.__signature__ = signature(_eval_maps)
_original_eval = eval_5v5
_eval_executor = ContextVar("eval_executor", default=None)
_original_arena = PolicyArena
DEFAULT_EVAL_WORKERS = 8


class _Pool(NamedTuple):
    executor: ProcessPoolExecutor
    workers: int
    folder: Path
    paths: dict


@contextmanager
def eval_pool(workers):
    """One spawn pool per generation. Keep learner threads and RNG in the parent."""
    if workers <= 1 or eval_5v5 is not _original_eval or PolicyArena is not _original_arena:
        token = _eval_executor.set(None)
        try:
            yield
        finally:
            _eval_executor.reset(token)
        return
    with tempfile.TemporaryDirectory(prefix="dda-layouts-") as folder, ProcessPoolExecutor(
            workers, mp_context=mp.get_context("spawn"), initializer=torch.set_num_threads, initargs=(1,)) as executor:
        token = _eval_executor.set(_Pool(executor, workers, Path(folder), {}))
        try:
            yield
        finally:
            _eval_executor.reset(token)


def _layout_path(pool, layout):
    if layout in pool.paths:
        return pool.paths[layout]
    # Include the full layout, not just ship name (variants can share that name).
    raw = pickle.dumps(layout, protocol=pickle.HIGHEST_PROTOCOL)
    path = pool.folder / hashlib.sha256(raw).hexdigest()
    if not path.exists():
        path.write_bytes(raw)
    pool.paths[layout] = path
    return path


@lru_cache(maxsize=32)
def _worker_layout(path):
    return pickle.loads(path.read_bytes())


def _eval_worker(payload):
    path, params = pickle.loads(payload)
    part, = _eval_maps([_worker_layout(path)], **params)
    return part, params.get("pace")


def _match(*args, **kwargs):
    return args, kwargs


def _active_pool():
    if eval_5v5 is _original_eval and PolicyArena is _original_arena:
        return _eval_executor.get()


def eval_group(jobs):
    pool = _active_pool()
    if pool is None:
        return [eval_5v5(*args, **kwargs) for args, kwargs in jobs]
    tasks, results, parts, paces = [], [None] * len(jobs), {}, {}
    for i, (args, kwargs) in enumerate(jobs):
        params = _eval_signature.bind(*args, **kwargs).arguments
        layouts = params.pop("layouts")
        paces[i] = params.get("pace")
        if params.get("start_hash") is not None or params.get("openings") is not None:
            # Keep order-dependent observers in the parent, including a shared pace list.
            params["pace"] = [] if paces[i] is not None else None
            results[i] = eval_5v5(layouts, **params)
            parts[i] = [(None, params["pace"])]
            continue
        parts[i] = [None] * len(layouts)
        for j, layout in enumerate(layouts):
            spec = dict(params, seed=params["seed"] + 100 * j, pace=[] if paces[i] is not None else None)
            tasks.append((params["batch"] * layout.n, i, j, (_layout_path(pool, layout), spec)))
    tasks.sort(key=lambda task: -task[0])
    # Serialize immutable snapshots rather than sharing optimizer parameters with workers.
    for (_, i, j, _), result in zip(tasks, pool.executor.map(_eval_worker, (pickle.dumps(t[3]) for t in tasks))):
        parts[i][j] = result
    for i, rows in parts.items():
        if results[i] is None:
            results[i] = _aggregate_maps(part for part, _ in rows)
        if paces[i] is not None:
            for _, pace in rows:
                paces[i].extend(pace)
    return results


def _score_groups(groups, score=None):
    """Batch independent comparisons, then apply the original score to each ordered slice."""
    rows = iter(eval_group([job for group in groups for job in group]))
    slices = [[next(rows) for _ in group] for group in groups]
    return [score(*group) for group in slices] if score else slices


_PPO_CHUNK = 4


def _policy_chunk(net, x, adj, s, e, mask, h):
    """Batch graph and actor computations, keeping the GRU and commit mask in time order."""
    n = x.size(1)
    if len(x) == 1:
        # Separate slices preserve full-BPTT's original gradient accumulation order.
        out = net(x[0], adj, s[0], e[0], h[:n], detach_value=True)
        return out, next_memory(h[:n], out.hidden, s[0], mask[0])
    h = h[:n]
    flat = x.flatten(0, 1)
    weights, encoded = net.encode(flat, s.flatten(0, 1), e.flatten(0, 1))
    states = []
    for frame, scene, legal in zip(encoded.unflatten(0, x.shape[:2]), s, mask):
        proposed = net.recurrent(frame, h)
        states.append(proposed)
        h = next_memory(h, proposed, scene, legal)
    out = net.readout(flat, adj, weights, encoded, torch.cat(states), detach_value=True, legal=mask.flatten(0, 1))
    return out, h


def ppo_update(net, base, opt, actor_params, critic_params, adj, traj, epochs=3, anchor=0.6, clip=0.2,
               ent_coef=0.005, cmd_head=None, cmd_ent=0.04, critic_only=False, bptt_window=128):
    if bptt_window < 0:
        raise ValueError("bptt_window must be nonnegative")
    lengths, data = traj
    rng = np.random.default_rng(1337)
    if critic_only:
        # Actor and recurrent state are fixed throughout warmup. Replay once, with no actor graph.
        x, s, e, mask = data[:4]
        with torch.no_grad():
            h = torch.zeros((len(lengths), 64))
            fused = torch.zeros_like(data[8])
            for t in range(len(x)):
                # Padded observations have no "here" node and cannot be pooled.
                live = torch.from_numpy(np.flatnonzero(lengths > t))
                scene = s[t].index_select(0, live)
                prior = h.index_select(0, live)
                out = net(x[t].index_select(0, live), adj, scene, e[t].index_select(0, live),
                          prior, actor=False, critic=False)
                h.index_copy_(0, live, next_memory(prior, out.hidden, scene, mask[t].index_select(0, live)))
                fused[t].index_copy_(0, live, out.fused)
    for _ in range(epochs):
        for ids in np.array_split(rng.permutation(len(lengths)), 2):
            ids = ids[np.argsort(-lengths[ids])]
            sizes = np.bincount(lengths[ids])[::-1].cumsum()[::-1][1:]
            index = torch.as_tensor(ids)
            opt.zero_grad(set_to_none=True)
            if critic_only:
                features = fused.index_select(1, index)
                target = data[7].index_select(1, index)
                err = []
                for t, n in enumerate(sizes):
                    v = net.value(torch.tanh(net.critic(features[t, :n]))).flatten()
                    err.append((v - target[t, :n]).square())
                (0.5 * torch.cat(err).mean()).backward()
            else:
                horizon = len(sizes)
                width = bptt_window or horizon
                chunk = _PPO_CHUNK if width < horizon else 1
                # Scale each fragment by the SAME denominators as the unsplit trajectory.
                valid = torch.arange(horizon)[:, None] < torch.as_tensor(lengths[ids])
                live = valid & (data[2][:horizon, index, 0] > 0)
                acting = live & (data[3][:horizon, index].any(2) | data[1][:horizon, index, 0].bool())
                denom = acting.float().sum().clamp_min(1.0)
                if cmd_head is not None:
                    idle = live & (data[11][:horizon, index, 0] > .5)
                    cden = idle.float().sum().clamp_min(1.0)
                total = int(sizes.sum())
                h = torch.zeros((len(ids), 64))
                for start in range(0, horizon, width):
                    end = min(horizon, start + width)
                    batch = [z[start:end].index_select(1, index) for z in data]
                    pol, ent, cpol, cent, err, anc = [], [], [], [], [], []
                    t = start
                    while t < end:
                        n = sizes[t]
                        stop = min(end, t + chunk)
                        while sizes[stop - 1] != n:
                            stop -= 1
                        sl = slice(t - start, stop - start)
                        x, s, e, mask = (z[sl, :n] for z in batch[:4])
                        out, h = _policy_chunk(net, x, adj, s, e, mask, h)
                        pick, old, adv, target, rf, rg, act_idx, cfeat, cpick, cold, bonus = (
                            z[sl, :n].flatten(0, 1) for z in batch[4:])
                        err.append((out.value - target).square())
                        if anchor > 0:
                            # One equally weighted anchor penalty per frame, even as the roster shrinks.
                            if stop == t + 1:
                                anc.append(((out.fused - rf).square().mean() + (out.g - rg).square().mean()).view(1))
                            else:
                                anc.append((out.fused - rf).square().view(stop - t, -1).mean(1) +
                                           (out.g - rg).square().view(stop - t, -1).mean(1))
                        lp = (logits(out.scores + bonus, x.flatten(0, 1), mask.flatten(0, 1)) /
                              LEARNER_TEMPERATURE).log_softmax(1)
                        logp = lp.gather(1, pick).flatten()
                        ent_t = -(lp.exp() * lp.masked_fill(torch.isinf(lp), 0.0)).sum(1) * ent_coef
                        act = acting[t:stop, :n].flatten().float()
                        ratio = (logp - old).exp()
                        pol.append(torch.minimum(ratio * adv, ratio.clamp(1 - clip, 1 + clip) * adv) * act)
                        ent.append(ent_t * act)
                        if cmd_head is not None:
                            has_idle = idle[t:stop, :n].flatten().float()
                            nodes = out.g.detach()[torch.arange(len(act_idx)), act_idx]
                            clp = cmd_head(out.fused.detach(), nodes, cfeat).log_softmax(1)
                            cratio = (clp.gather(1, cpick).flatten() - cold).exp()
                            cpol.append(torch.minimum(cratio * adv, cratio.clamp(1 - clip, 1 + clip) * adv) * has_idle)
                            cent.append(-(clp.exp() * clp).sum(1) * (cmd_ent * has_idle))
                        t = stop
                    value_loss = torch.cat(err).sum() / total if width < horizon else torch.cat(err).mean()
                    loss = -(torch.cat(pol).sum() / denom) - (torch.cat(ent).sum() / denom) + 0.5 * value_loss
                    if cmd_head is not None:
                        loss = loss - (torch.cat(cpol).sum() / cden) - (torch.cat(cent).sum() / cden)
                    if anc:
                        loss = loss + anchor * (torch.cat(anc).sum() / horizon if width < horizon else torch.cat(anc).mean())
                    loss.backward()
                    h = h.detach()
            if not critic_only:
                clip_grad_norm_(actor_params, 0.5)
                if cmd_head is not None:
                    clip_grad_norm_(cmd_head.parameters(), 0.5)
            clip_grad_norm_(critic_params, 1.0)
            opt.step()
            with torch.no_grad():
                for p in net.parameters():
                    p.clamp_(-32, 32)
                if cmd_head is not None:
                    for p in cmd_head.parameters():
                        p.clamp_(-32, 32)


def _sample_worker(job):
    payload, count, seed = job
    path, options, collect, models = pickle.loads(payload)
    torch.manual_seed(seed)
    env = PolicyArena(_worker_layout(path), count, seed, **options)
    data, stats = collect(env, *models)
    return data, stats, env.dt


def _stitch(columns):
    """Zero-pad stopped shards, including their live masks, to the longest rollout."""
    steps = max(map(len, columns))
    if all(len(x) == steps for x in columns):
        return torch.cat(columns, dim=1)
    width = sum(x.size(1) for x in columns)
    result = columns[0].new_zeros((steps, width, *columns[0].shape[2:]))
    offset = 0
    for x in columns:
        result[:len(x), offset:offset + x.size(1)] = x
        offset += x.size(1)
    return result


def _sample_batch(collect, layout, batch, seed, options, *models):
    """Share one rollout's domain scales and normalize advantages only after stitching."""
    pool = _active_pool()
    if pool is None or batch < 8:
        env = PolicyArena(layout, batch, seed, **options)
        data, stats = collect(env, *models)
        return data, [stats], env.dt
    shards = min(4, pool.workers)
    size, extra = divmod(batch, shards)
    options = dict(options, domain_seed=seed)
    payload = pickle.dumps((_layout_path(pool, layout), options, collect, models), protocol=pickle.HIGHEST_PROTOCOL)
    # Arena assigns factions by seed parity. Preserve the alternating order of the unsplit batch.
    jobs = []
    offset = 0
    for i, draw in enumerate(np.random.SeedSequence(seed).generate_state(shards)):
        count = size + (i < extra)
        shard_seed = (int(draw) & ~1) | ((seed + offset) & 1)
        jobs.append((payload, count, shard_seed))
        offset += count
    data, stats, dt = zip(*pool.executor.map(_sample_worker, jobs))
    return tuple(map(_stitch, zip(*data))), stats, dt[0]


def _g1_trajectory(layout, data, lengths, dt):
    x, s, e, m, p, o, v, al, rw, rf, rg, ai, cf, cp, co, bonus = data
    adv, ret = gae(rw, v, al, 0.996 ** (dt / 1.5), 0.97 ** (dt / 1.5))
    adj = torch.as_tensor(layout.adj, dtype=torch.float32)
    return adj, (lengths, (x, s, e, m, p, o, adv, ret, rf, rg, ai, cf, cp, co, bonus))


def _collect_g1(collect, layout, batch, seed, options, *models):
    data, lengths, dt = _sample_batch(partial(collect, raw=True), layout, batch, seed, options, *models)
    return _g1_trajectory(layout, data, np.concatenate(lengths), dt)


@torch.no_grad()
def collect_defender(env, def_net, def_base, def_cmd, opp_atk_net, g2_net=None, combat_net=None, *, raw=False):
    adj = torch.as_tensor(env.map.adj, dtype=torch.float32)
    B, n0, n1 = env.b, env.n0, env.n1
    h0 = torch.zeros((n0 * B, 64))
    h0_ref = torch.zeros((n0 * B, 64))
    h1 = torch.zeros((n1 * B, 64))
    r0_idx = torch.arange(n0 * B)
    lead_rows = torch.arange(0, n0 * B, n0)
    hist = []
    while env.live.any():
        env.begin_decision()
        alive = torch.as_tensor(env.live.repeat(n0))
        obs0 = env.observe_defender()
        x0, s0, e0, m0 = tensors(obs0, "cpu")
        o0 = _rollout_policy(def_net, x0, adj, s0, e0, h0, env, 0)
        h0 = next_memory(h0, o0.hidden, s0, m0)
        r0 = _rollout_policy(def_base, x0, adj, s0, e0, h0_ref, env, 0, reference=True)
        h0_ref = next_memory(h0_ref, r0.hidden, s0, m0)
        bonus = _patrol_bonus(env, 0, s0)
        lp = (logits(o0.scores + bonus, x0, m0) / LEARNER_TEMPERATURE).log_softmax(1)
        pick = torch.multinomial(lp.exp(), 1)
        chosen = lp.gather(1, pick).flatten()
        act_idx = decode(pick.flatten(), x0)
        act_np = act_idx.numpy()

        lead_act = act_idx[lead_rows]
        cfeat_lead = torch.as_tensor(env.defender_cmd_features(lead_act.numpy()), dtype=torch.float32)
        clp = def_cmd(o0.fused[lead_rows], o0.g[lead_rows, lead_act], cfeat_lead).log_softmax(1)
        cpick_lead = torch.multinomial(clp.exp(), 1)
        cchosen_lead = clp.gather(1, cpick_lead).flatten()
        cmd_np = cpick_lead.flatten().numpy()

        # Scatter CommandHead tensors to full [n0*B] buffer; non-leader rows have cfeat[:,0]=0 so masked out of cmd loss.
        cfeat = torch.zeros((n0 * B, 12))
        cpick = torch.zeros((n0 * B, 1), dtype=torch.long)
        cchosen = torch.zeros(n0 * B)
        cfeat[lead_rows] = cfeat_lead
        cpick[lead_rows] = cpick_lead
        cchosen[lead_rows] = cchosen_lead

        g2_d = g2_decide(g2_net, o0.fused, o0.g[r0_idx, act_idx], obs0, act_np, sample=False, env=env, side=0)[0] if g2_net is not None else None
        cmb_d = None
        if combat_net is not None:
            cf0, cl0, _ = env.policy_features(0, combat_net)
            cmb_d = combat_decide(combat_net, h0, cf0, cl0, sample=False, env=env, side=0)[0]

        if env.atk_archetype == "neural" and opp_atk_net is not None:
            a1_np, _, g2_a = _inference_side(env, 1, opp_atk_net, None, g2_net, adj, h1)
            cmb_a = None
            if combat_net is not None:
                cf1, cl1, _ = env.policy_features(1, combat_net)
                cmb_a = combat_decide(combat_net, h1, cf1, cl1, sample=False, env=env, side=1)[0]
        else:
            a1_np, g2_a, cmb_a = None, None, None
        def_r, _ = env.step(act_np, cmd_np, a1_np, g2_def=g2_d, g2_atk=g2_a, combat_def=cmb_d, combat_atk=cmb_a)
        hist.append((x0, s0, e0, m0, pick, chosen, o0.value, alive, torch.as_tensor(def_r),
                     r0.fused, r0.g, act_idx, cfeat, cpick, cchosen, bonus))
    data = tuple(map(torch.stack, zip(*hist)))
    lengths = env.steps.repeat(n0)
    return (data, lengths) if raw else _g1_trajectory(env.map, data, lengths, env.dt)


@torch.no_grad()
def collect_attacker(env, atk_net, atk_base, opp_def_net, opp_def_cmd, g2_net=None, combat_net=None, *, raw=False):
    adj = torch.as_tensor(env.map.adj, dtype=torch.float32)
    B, n0, n1 = env.b, env.n0, env.n1
    h0 = torch.zeros((n0 * B, 64))
    h1 = torch.zeros((n1 * B, 64))
    h1_ref = torch.zeros((n1 * B, 64))
    r1_idx = torch.arange(n1 * B)
    hist = []
    while env.live.any():
        env.begin_decision()
        alive = torch.as_tensor(env.live.repeat(n1))
        if opp_def_net is not None:
            a0_np, c0_np, g2_d = _inference_side(env, 0, opp_def_net, opp_def_cmd, g2_net, adj, h0)
            cmb_d = None
            if combat_net is not None:
                ccf0, ccl0, _ = env.policy_features(0, combat_net)
                cmb_d = combat_decide(combat_net, h0, ccf0, ccl0, sample=False, env=env, side=0)[0]
        else:
            a0_np = np.where((env.clue[0] >= 0) & env.confirmed[0], env.clue[0], env.core)
            c0_np, g2_d, cmb_d = None, None, None

        obs1 = env.observe_attacker()
        x1, s1, e1, m1 = tensors(obs1, "cpu")
        o1 = _rollout_policy(atk_net, x1, adj, s1, e1, h1, env, 1)
        h1 = next_memory(h1, o1.hidden, s1, m1)
        r1 = _rollout_policy(atk_base, x1, adj, s1, e1, h1_ref, env, 1, reference=True)
        h1_ref = next_memory(h1_ref, r1.hidden, s1, m1)
        bonus = _patrol_bonus(env, 1, s1)
        lp = (logits(o1.scores + bonus, x1, m1) / LEARNER_TEMPERATURE).log_softmax(1)
        pick = torch.multinomial(lp.exp(), 1)
        chosen = lp.gather(1, pick).flatten()
        act_idx = decode(pick.flatten(), x1)
        act_np = act_idx.numpy()
        g2_a = g2_decide(g2_net, o1.fused, o1.g[r1_idx, act_idx], obs1, act_np, sample=False, env=env, side=1)[0] if g2_net is not None else None
        cmb_a = None
        if combat_net is not None:
            ccf1, ccl1, _ = env.policy_features(1, combat_net)
            cmb_a = combat_decide(combat_net, h1, ccf1, ccl1, sample=False, env=env, side=1)[0]
        _, atk_r = env.step(a0_np, c0_np, act_np, g2_def=g2_d, g2_atk=g2_a, combat_def=cmb_d, combat_atk=cmb_a)
        zeros_cf = torch.zeros((n1 * B, 12))
        zeros_cp = torch.zeros((n1 * B, 1), dtype=torch.long)
        zeros_co = torch.zeros(n1 * B)
        hist.append((x1, s1, e1, m1, pick, chosen, o1.value, alive, torch.as_tensor(atk_r),
                     r1.fused, r1.g, act_idx, zeros_cf, zeros_cp, zeros_co, bonus))
    data = tuple(map(torch.stack, zip(*hist)))
    lengths = env.steps.repeat(n1)
    return (data, lengths) if raw else _g1_trajectory(env.map, data, lengths, env.dt)


def make_opt(net, lr=4e-4, cmd_head=None):
    actor, critic = [], []
    for name, p in net.named_parameters():
        (critic if name.startswith(("critic.", "value.")) else actor).append(p)
    groups = [dict(params=actor, lr=lr), dict(params=critic, lr=lr * 4.0)]
    if cmd_head is not None:
        groups.append(dict(params=list(cmd_head.parameters()), lr=lr * 3.0))
    return torch.optim.Adam(groups, eps=1e-5), actor, critic


@torch.no_grad()
def _collect_g2(env, learner, g2_base, g2_net, def_net, def_cmd, atk_net, combat_net):
    mp, b_ep, n0, n1, arch = env.map, env.b, env.n0, env.n1, env.atk_archetype
    clr_sum = dd_sum = 0.0
    sp_tot = coop_sum = coop_tot = 0
    adj = torch.as_tensor(mp.adj, dtype=torch.float32)
    h0 = torch.zeros((n0 * b_ep, 64))
    h1 = torch.zeros((n1 * b_ep, 64))
    r0_idx = torch.arange(n0 * b_ep)
    r1_idx = torch.arange(n1 * b_ep)
    lead_rows = torch.arange(0, n0 * b_ep, n0)
    hist = []
    while env.live.any():
        env.begin_decision()
        alive = torch.as_tensor(env.live.repeat(n1 if learner else n0))
        obs0 = env.observe_defender()
        x0, s0, e0, m0 = tensors(obs0, "cpu")
        o0 = _rollout_policy(def_net, x0, adj, s0, e0, h0, env, 0)
        h0 = next_memory(h0, o0.hidden, s0, m0)
        a0 = patrol_decide(env, 0, o0.scores, x0, s0, m0)
        a0_np = a0.numpy()
        g0_node = o0.g[r0_idx, a0]
        lead_act = a0[lead_rows]
        cf = torch.as_tensor(env.defender_cmd_features(lead_act.numpy()), dtype=torch.float32)
        c0 = def_cmd(o0.fused[lead_rows], o0.g[lead_rows, lead_act], cf).argmax(1).numpy()
        g2_d, sample, feats = g2_decide(
            g2_base if learner else g2_net, o0.fused, g0_node, obs0, a0_np,
            sample=not learner, env=env, side=0)
        if arch == "neural":
            obs1 = env.observe_attacker()
            x1, s1, e1, m1 = tensors(obs1, "cpu")
            o1 = _rollout_policy(atk_net, x1, adj, s1, e1, h1, env, 1)
            h1 = next_memory(h1, o1.hidden, s1, m1)
            a1 = patrol_decide(env, 1, o1.scores, x1, s1, m1)
            a1_np = a1.numpy()
            g2_a, atk_sample, atk_feats = g2_decide(
                g2_net if learner else g2_base, o1.fused, o1.g[r1_idx, a1], obs1, a1_np,
                sample=bool(learner), env=env, side=1)
        else:
            a1_np, g2_a = None, None
        cf0, cl0, _ = env.policy_features(0, combat_net)
        cmb_d = combat_decide(combat_net, h0, cf0, cl0, env=env, side=0)[0]
        cmb_a = None
        if arch == "neural":
            cf1, cl1, _ = env.policy_features(1, combat_net)
            cmb_a = combat_decide(combat_net, h1, cf1, cl1, env=env, side=1)[0]
        if learner:
            out, node, action, g2, scene, mask = o1, o1.g[r1_idx, a1], a1_np, g2_a, s1, m1
            sample, feats = atk_sample, atk_feats
        else:
            out, node, action, g2, scene, mask = o0, g0_node, a0_np, g2_d, s0, m0
        acting = mask.any(1) | scene[:, 0].bool()
        rows = acting.numpy()
        picked_sl, picked_rm = g2["slot"][rows], action[rows]
        clr_sum += float(mp.pt_clear[picked_rm, picked_sl].sum())
        dd_sum += float(mp.pt_door_dist[picked_rm, picked_sl].sum())
        sp_tot += int(rows.sum())
        coop_sum += int((g2["claim"][rows] > .5).sum())
        coop_tot += int(rows.sum())
        rewards = env.step(a0_np, c0, a1_np, g2_def=g2_d, g2_atk=g2_a, combat_def=cmb_d, combat_atk=cmb_a)
        hist.append((out.fused, node, *feats, *sample, out.value, alive, torch.as_tensor(rewards[learner]), acting))
    return tuple(map(torch.stack, zip(*hist))), (clr_sum, dd_sum, sp_tot, coop_sum, coop_tot)


def fine_tune_g2(g2_base, def_net, def_cmd, atk_net, train_maps, val_maps, gate_maps, rng, seed, rounds=12, batch=32,
                 tactics=None, *, combat_net, domain_randomization=False, lr=1e-4):
    """Unfreeze and PPO fine-tune G2 4 specialist heads (space/cooperation/state/interaction) on detached G1 latents."""
    g2_net = deepcopy(g2_base).float()
    for p in g2_net.parameters():
        p.requires_grad_(True)
    opt = torch.optim.Adam(g2_net.parameters(), lr=lr, eps=1e-5)

    def comparisons(gn, maps, b_sz, sd):
        return [
            _match(maps, def_net, def_cmd, atk_net, b_sz, sd, "neural", g2_base, gn, tactics, tactics,
                        combat_def_net=combat_net, combat_atk_net=combat_net),
            _match(maps, def_net, def_cmd, atk_net, b_sz, sd, "neural", gn, g2_base, tactics, tactics,
                        combat_def_net=combat_net, combat_atk_net=combat_net),
            _match(maps, def_net, def_cmd, None, max(12, b_sz // 2), sd + 50, "rush_breach", gn, None, tactics, tactics,
                        combat_def_net=combat_net),
            _match(maps, def_net, def_cmd, None, max(12, b_sz // 2), sd + 60, "grenade_siege", gn, None, tactics, tactics,
                        combat_def_net=combat_net),
        ]

    def score(sc_a, sc_m, sc_h, sc_g):
        return 0.35 * (sc_m["defWinRate"] + sc_a["atkWinRate"]) + 0.15 * (sc_h["defWinRate"] + sc_g["defWinRate"])

    def _score_g2(model, maps, b_sz, sd):
        return score(*eval_group(comparisons(model, maps, b_sz, sd)))

    best_sc = _score_g2(g2_net, val_maps, 16, seed + 68000)
    best_state = deepcopy(g2_net.state_dict())
    clr_sum, dd_sum, sp_tot = 0.0, 0.0, 0
    coop_sum, coop_tot = 0, 0
    trained = [0, 0]
    for r_i in range(1, rounds + 1):
        mp = train_maps[int(rng.integers(len(train_maps)))]
        learner = int(r_i % 2 == 0)
        arch = "neural" if learner or r_i % 3 != 0 else HUMAN_ARCHETYPES[int(rng.integers(len(HUMAN_ARCHETYPES)))]
        n0, n1 = sample_roster(rng)
        b_ep = max(12, int(batch * 5 / max(n0, n1)))
        options = dict(atk_archetype=arch, tactics0=tactics, tactics1=tactics, n0=n0, n1=n1,
                       sparring=r_i % 4 != 0, domain_randomization=domain_randomization)
        data, stats, dt = _sample_batch(_collect_g2, mp, b_ep, seed + r_i, options,
                                        learner, g2_base, g2_net, def_net, def_cmd, atk_net, combat_net)
        for clear, distance, points, claims, count in stats:
            clr_sum += clear
            dd_sum += distance
            sp_tot += points
            coop_sum += claims
            coop_tot += count
        fu, gn_t, fsp, fspm, fco, fst, fin, fbr, olp, asp, aco, ast, ain, abr, val, al, rw, acting = data
        adv, _ = gae(rw, val, al, 0.996 ** (dt / 1.5), 0.97 ** (dt / 1.5))
        mask = (al & acting).reshape(-1)
        if not mask.any():
            continue
        trained[learner] += int(mask.sum())
        fu, gn_t = fu.reshape(-1, 64)[mask], gn_t.reshape(-1, 32)[mask]
        fsp, fspm = fsp.reshape(-1, mp.k_space, 8)[mask], fspm.reshape(-1, mp.k_space)[mask]
        fco, fst, fin, fbr = (fco.reshape(-1, 8)[mask], fst.reshape(-1, 8)[mask],
                              fin.reshape(-1, 8)[mask], fbr.reshape(-1, 8)[mask])
        olp, adv = olp.reshape(-1)[mask], adv.reshape(-1)[mask]
        asp, aco, ast, ain, abr = (asp.reshape(-1)[mask], aco.reshape(-1)[mask], ast.reshape(-1)[mask],
                                   ain.reshape(-1)[mask], abr.reshape(-1)[mask])
        fu_k = fu[:, None, :].expand(-1, mp.k_space, -1)
        gn_k = gn_t[:, None, :].expand(-1, mp.k_space, -1)
        for _ in range(3):
            sp_l = g2_net.score_head("space", fu_k, gn_k, fsp).masked_fill(~fspm, -1e9)
            co_l = g2_net.score_head("cooperation", fu, gn_t, fco)
            st_l = g2_net.score_head("state", fu, gn_t, fst)
            in_l = g2_net.score_head("interaction", fu, gn_t, fin) + 0.25
            br_l = g2_net.score_head("interaction", fu, gn_t, fbr) + 0.15
            d_sp, d_co = torch.distributions.Categorical(logits=sp_l), torch.distributions.Bernoulli(logits=co_l)
            d_st, d_in = torch.distributions.Bernoulli(logits=st_l), torch.distributions.Bernoulli(logits=in_l)
            d_br = torch.distributions.Bernoulli(logits=br_l)
            lp = d_sp.log_prob(asp) + d_co.log_prob(aco) + d_st.log_prob(ast) + d_in.log_prob(ain) + d_br.log_prob(abr)
            ent = (d_sp.entropy() + d_co.entropy() + d_st.entropy() + d_in.entropy() + d_br.entropy()).mean()
            ratio = (lp - olp).exp()
            loss = -torch.minimum(ratio * adv, ratio.clamp(0.8, 1.2) * adv).mean() - 0.015 * ent
            opt.zero_grad(set_to_none=True)
            loss.backward()
            clip_grad_norm_(g2_net.parameters(), 0.5)
            opt.step()
            with torch.no_grad():
                for p in g2_net.parameters():
                    p.clamp_(-32, 32)
        if r_i % 6 == 0 or r_i == rounds:
            sc = _score_g2(g2_net, val_maps, 16, seed + 68000)
            if sc > best_sc:
                best_sc, best_state = sc, deepcopy(g2_net.state_dict())
    g2_net.load_state_dict(best_state)
    old_gate, new_gate = _score_groups([comparisons(net, gate_maps, 24, seed + 76000)
                                         for net in (g2_base, g2_net)], score)
    g2_stats = dict(
        samplesBySide=trained,
        meanClear=round(clr_sum / max(1, sp_tot), 3),
        meanDoorPx=round(dd_sum / max(1, sp_tot), 1),
        coopRate=round(float(coop_sum) / max(1, coop_tot), 3),
    )
    return g2_net, old_gate, new_gate, g2_stats


@torch.no_grad()
def _collect_cmd(env, cmd_net, def_net, atk_net, g2_net, combat_net):
    mp, b_ep, n0, n1, arch = env.map, env.b, env.n0, env.n1, env.atk_archetype
    act_counts = np.zeros(4, dtype=np.int64)
    adj = torch.as_tensor(mp.adj, dtype=torch.float32)
    h0 = torch.zeros((n0 * b_ep, 64))
    h1 = torch.zeros((n1 * b_ep, 64))
    r0_idx = torch.arange(n0 * b_ep)
    r1_idx = torch.arange(n1 * b_ep)
    lead_rows = torch.arange(0, n0 * b_ep, n0)
    hist = []
    while env.live.any():
        env.begin_decision()
        alive_l = torch.as_tensor(env.live.copy())
        obs0 = env.observe_defender()
        x0, s0, e0, m0 = tensors(obs0, "cpu")
        o0 = _rollout_policy(def_net, x0, adj, s0, e0, h0, env, 0)
        h0 = next_memory(h0, o0.hidden, s0, m0)
        a0 = patrol_decide(env, 0, o0.scores, x0, s0, m0)
        a0_np = a0.numpy()
        lead_act = a0[lead_rows]
        lf, lg = o0.fused[lead_rows], o0.g[lead_rows, lead_act]
        cf = torch.as_tensor(env.defender_cmd_features(lead_act.numpy()), dtype=torch.float32)
        clp = cmd_net(lf, lg, cf).log_softmax(1)
        cpick = torch.multinomial(clp.exp(), 1)
        c_old = clp.gather(1, cpick).flatten()
        c0 = cpick.flatten().numpy()
        for c_id, ok in zip(c0, (cf[:, 0] > 0.5).numpy() & env.live):
            if ok:
                act_counts[int(c_id)] += 1
        g2_d = g2_decide(g2_net, o0.fused, o0.g[r0_idx, a0], obs0, a0_np, sample=False, env=env, side=0)[0]
        cf0, cl0, _ = env.policy_features(0, combat_net)
        cmb_d = combat_decide(combat_net, h0, cf0, cl0, sample=False, env=env, side=0)[0]
        if arch == "neural":
            obs1 = env.observe_attacker()
            x1, s1, e1, m1 = tensors(obs1, "cpu")
            o1 = _rollout_policy(atk_net, x1, adj, s1, e1, h1, env, 1)
            h1 = next_memory(h1, o1.hidden, s1, m1)
            a1 = patrol_decide(env, 1, o1.scores, x1, s1, m1)
            a1_np = a1.numpy()
            g2_a = g2_decide(g2_net, o1.fused, o1.g[r1_idx, a1], obs1, a1_np, sample=False, env=env, side=1)[0]
            cf1, cl1, _ = env.policy_features(1, combat_net)
            cmb_a = combat_decide(combat_net, h1, cf1, cl1, sample=False, env=env, side=1)[0]
        else:
            a1_np, g2_a, cmb_a = None, None, None
        dr, _ = env.step(a0_np, c0, a1_np, g2_def=g2_d, g2_atk=g2_a, combat_def=cmb_d, combat_atk=cmb_a)
        dr_l = torch.as_tensor(dr.reshape(b_ep, n0).mean(axis=1), dtype=torch.float32)
        hist.append((lf, lg, cf, cpick, c_old, o0.value[lead_rows], alive_l, dr_l))
    return tuple(map(torch.stack, zip(*hist))), act_counts


def fine_tune_cmd(cmd_base, def_net, atk_net, g2_net, combat_net, train_maps, val_maps, gate_maps,
                  rng, seed, rounds=10, batch=32, tactics=None, replays=None, *, domain_randomization=False, lr=1.5e-4):
    """Standalone PPO fine-tuning for 4-action CommandHead with entropy bonus to prevent Hold/Push collapse."""
    cmd_net = deepcopy(cmd_base).float()
    for p in cmd_net.parameters():
        p.requires_grad_(True)
    opt = torch.optim.Adam(cmd_net.parameters(), lr=lr, eps=1e-5)

    def comparisons(cn, maps, b_sz, sd):
        return [
            _match(maps, def_net, cn, atk_net, b_sz, sd, "neural", g2_net, g2_net, tactics, tactics,
                        combat_def_net=combat_net, combat_atk_net=combat_net),
            _match(maps, def_net, cn, None, max(10, b_sz // 2), sd + 40, "rush_breach", g2_net, None,
                        tactics, tactics, combat_def_net=combat_net),
            _match(maps, def_net, cn, None, max(10, b_sz // 2), sd + 50, "grenade_siege", g2_net, None,
                        tactics, tactics, combat_def_net=combat_net),
        ]

    def score(sc_m, sc_r, sc_g):
        return 0.40 * sc_m["defWinRate"] + 0.30 * sc_r["defWinRate"] + 0.30 * sc_g["defWinRate"]

    def _score_cmd(model, maps, b_sz, sd):
        return score(*eval_group(comparisons(model, maps, b_sz, sd)))

    best_sc = _score_cmd(cmd_net, val_maps, 16, seed + 68200)
    best_state = deepcopy(cmd_net.state_dict())
    act_counts = np.zeros(4, dtype=np.int64)
    for r_i in range(1, rounds + 1):
        mp = train_maps[int(rng.integers(len(train_maps)))]
        arch = "neural" if r_i % 2 == 0 else HUMAN_ARCHETYPES[int(rng.integers(len(HUMAN_ARCHETYPES)))]
        n0, n1 = sample_roster(rng)
        b_ep = max(12, int(batch * 5 / max(n0, n1)))
        options = dict(atk_archetype=arch, tactics0=tactics, tactics1=tactics, n0=n0, n1=n1, replays=replays,
                       sparring=r_i % 4 != 0, domain_randomization=domain_randomization)
        data, stats, dt = _sample_batch(_collect_cmd, mp, b_ep, seed + r_i, options,
                                        cmd_net, def_net, atk_net, g2_net, combat_net)
        act_counts += np.sum(stats, axis=0)
        lf_s, lg_s, cf_s, cp_s, co_s, val_s, al_s, rw_s = data
        adv, _ = gae(rw_s, val_s, al_s, 0.996 ** (dt / 1.5), 0.97 ** (dt / 1.5))
        mask = (al_s & (cf_s[:, :, 0] > 0.5)).reshape(-1)
        if int(mask.sum()) >= 16:
            lf_m, lg_m, cf_m = lf_s.reshape(-1, 64)[mask], lg_s.reshape(-1, 32)[mask], cf_s.reshape(-1, 12)[mask]
            cp_m, co_m, adv_m = cp_s.reshape(-1)[mask], co_s.reshape(-1)[mask], adv.reshape(-1)[mask]
            adv_m = (adv_m - adv_m.mean()) / (adv_m.std() + 1e-6)
            for _ in range(3):
                clp = cmd_net(lf_m, lg_m, cf_m).log_softmax(1)
                lp = clp.gather(1, cp_m[:, None]).flatten()
                ratio = (lp - co_m).exp()
                ent = -(clp.exp() * clp).sum(1).mean()
                loss = -torch.minimum(ratio * adv_m, ratio.clamp(0.8, 1.2) * adv_m).mean() - 0.045 * ent
                opt.zero_grad(set_to_none=True)
                loss.backward()
                clip_grad_norm_(cmd_net.parameters(), 0.5)
                opt.step()
                with torch.no_grad():
                    for p in cmd_net.parameters():
                        p.clamp_(-32, 32)
        if r_i % 5 == 0 or r_i == rounds:
            sc = _score_cmd(cmd_net, val_maps, 16, seed + 68200)
            if sc > best_sc:
                best_sc, best_state = sc, deepcopy(cmd_net.state_dict())
    cmd_net.load_state_dict(best_state)
    old_gate, new_gate = _score_groups([comparisons(net, gate_maps, 24, seed + 76200)
                                         for net in (cmd_base, cmd_net)], score)
    tot_c = max(1, int(act_counts.sum()))
    dist = [round(float(act_counts[i]) / tot_c, 3) for i in range(4)]
    return cmd_net, old_gate, new_gate, dist


def combat_score(defense, attack, bait, smoke, siege):
    return (.35 * (defense["defWinRate"] + attack["atkWinRate"]) +
            .10 * (bait["defWinRate"] + smoke["defWinRate"] + siege["defWinRate"]))


def fine_tune_combat(combat_base, def_net, def_cmd, atk_net, g2_net, train_maps, val_maps, gate_maps,
                     rng, seed, rounds=16, batch=32, tactics=None, replays=None, *, domain_randomization=False, lr=1.5e-4):
    """Select by validation and gate against the frozen parent, including v1 parents."""
    def comparisons(cn, maps, b_sz, sd):
        return [
            _match(maps, def_net, def_cmd, atk_net, b_sz, sd, "neural", g2_net, g2_net, tactics, tactics,
                        combat_def_net=cn, combat_atk_net=combat_base),
            _match(maps, def_net, def_cmd, atk_net, b_sz, sd, "neural", g2_net, g2_net, tactics, tactics,
                          combat_def_net=combat_base, combat_atk_net=cn),
            _match(maps, def_net, def_cmd, None, max(12, b_sz // 2), sd + 40, "airlock_bait", g2_net, None,
                        tactics, tactics, combat_def_net=cn),
            _match(maps, def_net, def_cmd, None, max(12, b_sz // 2), sd + 50, "smoke_kite", g2_net, None,
                        tactics, tactics, combat_def_net=cn),
            _match(maps, def_net, def_cmd, None, max(12, b_sz // 2), sd + 60, "grenade_siege", g2_net, None,
                        tactics, tactics, combat_def_net=cn),
        ]

    def score(sc_m, sc_atk, sc_a, sc_s, sc_g):
        return combat_score(sc_m, sc_atk, sc_a, sc_s, sc_g)

    def _score_c(model, maps, b_sz, sd):
        return score(*eval_group(comparisons(model, maps, b_sz, sd)))

    c_net, dist_info, trained = fit_combat(combat_base, def_net, def_cmd, atk_net, g2_net, train_maps,
                                          rng, seed, rounds, batch, tactics, replays, lr=lr, domain_randomization=domain_randomization,
                                          score=lambda cn: _score_c(cn, val_maps, 16, seed + 68500))
    old_gate, new_gate = _score_groups([comparisons(net, gate_maps, 24, seed + 76500)
                                         for net in (combat_base, c_net)], score)
    return c_net, old_gate, new_gate, dist_info, trained


class CombatCredit:
    """Training-only team returns. Never add outcome information to actor inputs."""
    def __init__(self, env, side):
        self.side = side
        self.started = (env.visual >= 0).any(axis=(0, 2))
        self.low = self._health(env)
        self.progress = np.zeros(env.b)
        self.delay = np.zeros(env.b)
        self.terminal = np.zeros(env.b)

    @staticmethod
    def _health(env):
        return np.where(env.alive, np.clip(env.hp / np.maximum(env.max_hp, 1e-6), 0., 1.), 0.)

    def step(self, env, was_live):
        # Replace repeatable positioning bonuses for this head only. Healing or
        # reviving a target cannot renew the credit for prior damage.
        low = np.minimum(self.low, self._health(env))
        delta = (self.low - low).sum(axis=2) / np.array([[env.n0], [env.n1]])
        self.low = low
        progress = 1.5 * (delta[1 - self.side] - delta[self.side])
        self.started |= (env.visual >= 0).any(axis=(0, 2))
        # Charge elapsed time, not decision count. Breaking sight cannot stop the clock.
        # The final quarter also costs time if a team never initiates contact.
        fraction = min(1., env.t / env.horizon)
        delay = (self.started | (fraction > .75)) * (1.2 / env.horizon)
        ended = was_live & ~env.live
        won = env.winner == (1 if self.side == 0 else -1)
        survived = env.alive[self.side].any(axis=1)
        timeout = -2. - REMNANT_PENALTY * env.remnant_timeout
        terminal = np.where(ended, np.where(won & survived, 6.5 + 2. * (1. - fraction),
                                            np.where(env.winner == 0, timeout, -5.5)), 0.)
        self.progress += progress * was_live
        self.delay += delay * was_live
        self.terminal += terminal
        team = (progress - delay) * was_live + terminal
        return np.repeat(team, env.n1 if self.side else env.n0).astype(np.float32)


def ordered_returns(rewards, live, outcome, gamma):
    """Preserve shaping, correcting the final live tick to order both plain and discounted returns."""
    # One column per game. The same team reward is broadcast to the squad after correction.
    r = rewards.double()
    last = live.long().sum(0) - 1
    discount = gamma ** torch.arange(len(r), dtype=r.dtype)
    end = discount[last]
    total = r.sum(0)
    discounted = discount @ r
    # A large early bonus followed by a penalty can make a terminal-only correction
    # impossible. Shrink just those timeout traces until the two intervals overlap.
    gap = discounted - end * total
    timeout_min, timeout_max = -4.8, -.5
    # A terminal correction leaves gap unchanged. Both totals must fit
    # [min, max], so min - end*max <= gap <= max - end*min.
    limit = torch.where(gap > 0, timeout_max - end * timeout_min, end * timeout_max - timeout_min)
    scale = torch.where(outcome == 0, (limit / gap.abs().clamp_min(1e-12)).clamp_max(1.), 1.)
    r = r * scale
    total, discounted = total * scale, discounted * scale
    low = torch.where(outcome > 0, 2., torch.where(outcome == 0, timeout_min, -torch.inf))
    high = torch.where(outcome < 0, -5.5, torch.where(outcome == 0, timeout_max, torch.inf))
    lower = torch.maximum(low - total, (low - discounted) / end)
    upper = torch.minimum(high - total, (high - discounted) / end)
    correction = torch.zeros_like(total).clamp(lower, upper)
    r[last, torch.arange(r.shape[1])] += correction
    r = r.float()
    stats = dict(adjusted=int(((correction != 0) | (scale != 1)).sum()))
    for name, values in (("return", r.double().sum(0)), ("discounted", discount @ r.double())):
        if not ((values >= low - 1e-4) & (values <= high + 1e-4)).all():
            raise ValueError("invalid combat return")
        stats[name] = {key: [float(v.min()), float(v.max())]
                       for i, key in ((1, "win"), (0, "timeout"), (-1, "loss"))
                       if (v := values[outcome == i]).numel()}
    return r, stats


def combat_distribution(raw, legal):
    """The same N7 distribution used to sample and replay the six-action policy."""
    return torch.distributions.Categorical(logits=raw.masked_fill(~legal, -1e9) / LEARNER_TEMPERATURE)


@torch.no_grad()
def _collect_combat(env, learner, c_net, def_net, def_cmd, atk_net, g2_net, combat_base, legacy_reward):
    mp, b_ep, n0, n1, arch = env.map, env.b, env.n0, env.n1, env.atk_archetype
    act_counts = np.zeros(len(c_net.actions), dtype=np.int64)
    credit = CombatCredit(env, learner)
    adj = torch.as_tensor(mp.adj, dtype=torch.float32)
    h0 = torch.zeros((n0 * b_ep, 64))
    h1 = torch.zeros((n1 * b_ep, 64))
    r0_idx = torch.arange(n0 * b_ep)
    r1_idx = torch.arange(n1 * b_ep)
    lead_rows = torch.arange(0, n0 * b_ep, n0)
    hist = []
    while env.live.any():
        env.begin_decision()
        was_live = env.live.copy()
        alive = torch.as_tensor(was_live.repeat(n1 if learner else n0))
        obs0 = env.observe_defender()
        x0, s0, e0, m0 = tensors(obs0, "cpu")
        o0 = _rollout_policy(def_net, x0, adj, s0, e0, h0, env, 0)
        h0 = next_memory(h0, o0.hidden, s0, m0)
        a0 = patrol_decide(env, 0, o0.scores, x0, s0, m0)
        a0_np = a0.numpy()
        lead_act = a0[lead_rows]
        cf = torch.as_tensor(env.defender_cmd_features(lead_act.numpy()), dtype=torch.float32)
        c0 = def_cmd(o0.fused[lead_rows], o0.g[lead_rows, lead_act], cf).argmax(1).numpy()
        g2_d, _, _ = g2_decide(g2_net, o0.fused, o0.g[r0_idx, a0], obs0, a0_np, sample=False, env=env, side=0)
        cf0, cl0, ca0 = env.policy_features(0, (combat_base if learner else c_net))
        cmb_d, sample, ft, lg = combat_decide(
            combat_base if learner else c_net, h0, cf0, cl0, sample=not learner, env=env, side=0)
        if arch == "neural":
            obs1 = env.observe_attacker()
            x1, s1, e1, m1 = tensors(obs1, "cpu")
            o1 = _rollout_policy(atk_net, x1, adj, s1, e1, h1, env, 1)
            h1 = next_memory(h1, o1.hidden, s1, m1)
            a1 = patrol_decide(env, 1, o1.scores, x1, s1, m1)
            a1_np = a1.numpy()
            g2_a, _, _ = g2_decide(g2_net, o1.fused, o1.g[r1_idx, a1], obs1, a1_np, sample=False, env=env, side=1)
            cf1, cl1, ca1 = env.policy_features(1, (c_net if learner else combat_base))
            cmb_a, atk_sample, atk_ft, atk_lg = combat_decide(
                c_net if learner else combat_base, h1, cf1, cl1, sample=bool(learner), env=env, side=1)
        else:
            a1_np, g2_a, cmb_a = None, None, None
        if learner:
            memory, value, actions, active = h1, o1.value, cmb_a, ca1
            sample, ft, lg = atk_sample, atk_ft, atk_lg
        else:
            memory, value, actions, active = h0, o0.value, cmb_d, ca0
        active = active & (actions >= 0) & alive.numpy()
        # A forced continuation is execution, not a fresh PPO choice.
        active &= ~((actions == 8) & (env.combat_act[learner, :, :n1 if learner else n0].reshape(-1) == 8) &
                    (lg.sum(1).numpy() == 1))
        act_counts += np.bincount(actions[active], minlength=len(act_counts))
        rewards = env.step(a0_np, c0, a1_np, g2_def=g2_d, g2_atk=g2_a, combat_def=cmb_d, combat_atk=cmb_a)
        shaped = credit.step(env, was_live)
        hist.append((memory, ft, lg, *sample, torch.as_tensor(active, dtype=torch.bool),
                     value, alive, torch.as_tensor(rewards[learner] if legacy_reward else shaped)))
    outcome = np.where(env.alive[learner].any(1), env.winner * (1 - 2 * learner), -1)
    return tuple(map(torch.stack, zip(*hist))), (act_counts, outcome, env.elapsed, credit.progress, credit.delay, credit.terminal)


def fit_combat(combat_base, def_net, def_cmd, atk_net, g2_net, train_maps, rng, seed, rounds, batch,
               tactics=None, replays=None, *, score=None, initial=None, continuation=None, report=None,
               freeze_original=False, legacy_reward=False, lr=1.2e-3, main_kl=None, domain_randomization=False):
    """Alternating defender/attacker PPO. Only the learner's combat head receives gradients."""
    c_net = deepcopy(initial if initial is not None else combat_base).float()
    # GuardNeuralModel only accepts movementIntent on the original six actions.
    if c_net.movement_intent is not None and main_kl is None:
        main_kl = .12
    if main_kl is not None:
        if (not np.isfinite(main_kl) or main_kl <= 0 or freeze_original or legacy_reward
                or combat_base.weapons or c_net.weapons):
            raise ValueError("main PPO requires a six-action learner, matching champion and positive KL weight")
    elif not c_net.weapons:
        c_net = c_net.upgrade(fallback=True)
    c_net.requires_grad_(not c_net.fallback)
    if c_net.fallback:
        c_net.override.requires_grad_(True)
    if freeze_original and not c_net.fallback:
        c_net.hidden.requires_grad_(False)
        original = [p[:6].detach().clone() for p in c_net.logits.parameters()]
    opt = torch.optim.Adam(c_net.override.parameters() if c_net.fallback else c_net.parameters(), lr=lr, eps=1e-5)
    if continuation is not None:
        if score is not None:
            raise ValueError("cannot continue an optimizer across validation rollback")
        if continuation:
            opt.load_state_dict(continuation)
            if opt.param_groups[0]["lr"] != lr:
                raise ValueError("learning rate changed during continuation")
    best_sc, best_state = -np.inf, None
    if score is not None and (combat_base.weapons or c_net.movement_intent is not None):
        best_sc, best_state = score(c_net), deepcopy(c_net.state_dict())
    act_counts = np.zeros(len(c_net.actions), dtype=np.int64)
    trained = [0, 0]
    for r_i in range(1, rounds + 1):
        mp = train_maps[int(rng.integers(len(train_maps)))]
        u = rng.random()
        learner = int(r_i % 2 == 0)
        if learner or u < 0.35:
            arch = "neural"
        elif replays and u < 0.50:
            arch = "player_replay"
        else:
            arch = HUMAN_ARCHETYPES[int(rng.integers(len(HUMAN_ARCHETYPES)))]
        n0, n1 = sample_roster(rng)
        b_ep = max(12, int(batch * 5 / max(n0, n1)))
        options = dict(atk_archetype=arch, tactics0=tactics, tactics1=tactics, n0=n0, n1=n1, replays=replays,
                       sparring=r_i % 4 != 0, domain_randomization=domain_randomization)
        data, stats, dt = _sample_batch(_collect_combat, mp, b_ep, seed + r_i, options,
                                        learner, c_net, def_net, def_cmd, atk_net, g2_net, combat_base, legacy_reward)
        counts, outcomes, elapsed, progress, delay, terminal = zip(*stats)
        act_counts += np.sum(counts, axis=0)
        outcome = torch.as_tensor(np.concatenate(outcomes))
        hh, ft, lg, olp, pk, act_m, val, al, rw = data
        gamma = 0.996 ** (dt / 1.5)
        size = n1 if learner else n0
        team, bounds = ordered_returns(rw[:, ::size], al[:, ::size], outcome, gamma)
        rw = team.repeat_interleave(size, dim=1)
        adv, _ = gae(rw, val, al, gamma, 0.97 ** (dt / 1.5))
        mask = (al & act_m).reshape(-1)
        diagnostics = {}
        if int(mask.sum()) >= 16:
            trained[learner] += int(mask.sum())
            hh_m, ft_m, lg_m = hh.reshape(-1, 64)[mask], ft.flatten(0, 1)[mask], lg.flatten(0, 1)[mask]
            olp_m, pk_m, adv_m = olp.reshape(-1)[mask], pk.reshape(-1)[mask], adv.reshape(-1)[mask]
            adv_m = (adv_m - adv_m.mean()) / (adv_m.std() + 1e-6)
            if main_kl is not None:
                # The anchor is always the original champion, never the previous PPO iterate.
                with torch.no_grad():
                    anchor = combat_distribution(combat_base(hh_m, ft_m), lg_m)
            for _ in range(3):
                raw = c_net(hh_m, ft_m)
                dist = (torch.distributions.Categorical(logits=override_logits(raw, lg_m))
                        if c_net.fallback else combat_distribution(raw, lg_m))
                lp = dist.log_prob(pk_m)
                ratio = (lp - olp_m).exp()
                loss = -torch.minimum(ratio * adv_m, ratio.clamp(0.8, 1.2) * adv_m).mean() - 0.022 * dist.entropy().mean()
                if main_kl is not None:
                    loss = loss + main_kl * torch.distributions.kl_divergence(anchor, dist).mean()
                else:
                    # Changing a loaded gun restarts native aim.
                    loss = loss + .5 * (dist.probs[:, 1 if c_net.fallback else 6] * ft_m[:, 18]).mean()
                opt.zero_grad(set_to_none=True)
                loss.backward()
                if freeze_original and not c_net.fallback:
                    for p in c_net.logits.parameters():
                        p.grad[:6].zero_()
                clip_grad_norm_(c_net.parameters(), 0.5)
                opt.step()
                with torch.no_grad():
                    for p in c_net.parameters():
                        if p.requires_grad:
                            p.clamp_(-32, 32)
                    if freeze_original and not c_net.fallback:
                        # Stale Adam momentum or clipping must never move the incumbent rows.
                        for p, prior in zip(c_net.logits.parameters(), original):
                            p[:6].copy_(prior)
            if main_kl is not None:
                with torch.no_grad():
                    updated = combat_distribution(c_net(hh_m, ft_m), lg_m)
                    kl = torch.distributions.kl_divergence(anchor, updated)
                    diagnostics = dict(championKL=float(kl.mean()), decisions=len(kl))
        if report is not None:
            report(dict(round=r_i, games=b_ep, side=learner, ship=mp.ship, opponent=arch,
                        wins=int((outcome == 1).sum()), timeouts=int((outcome == 0).sum()),
                        meanSeconds=float(np.concatenate(elapsed).mean()), **bounds, **diagnostics,
                        progress=float(np.concatenate(progress).mean()), timeCost=float(np.concatenate(delay).mean()),
                        terminal=float(np.concatenate(terminal).mean())))
        if score is not None and (r_i % 8 == 0 or r_i == rounds):
            sc = score(c_net)
            if sc > best_sc:
                best_sc, best_state = sc, deepcopy(c_net.state_dict())
    if best_state is not None:
        c_net.load_state_dict(best_state)
    if continuation is not None:
        continuation.clear()
        continuation.update(opt.state_dict())
    tot_a = max(1, int(act_counts.sum()))
    dist_info = {key: round(float(n) / tot_a, 5) for key, n in zip(c_net.actions, act_counts)}
    return c_net, dist_info, trained


def evolve_tactics(base_tac: dict, def_net, def_cmd, atk_net, g2_net, val_maps, gate_maps, rng, *, combat_net, seed=0):
    """Evolutionary Gaussian hill-climbing over the 10 fairness-clamped tactics.json CQB parameters."""
    def _eval_tac(t_cand, maps, b_sz, sd):
        return [
            _match(maps, def_net, def_cmd, atk_net, b_sz, sd, "neural", g2_net, g2_net, t_cand, base_tac,
                        combat_def_net=combat_net, combat_atk_net=combat_net),
            _match(maps, def_net, def_cmd, atk_net, b_sz, sd, "neural", g2_net, g2_net, base_tac, t_cand,
                          combat_def_net=combat_net, combat_atk_net=combat_net),
            _match(maps, def_net, def_cmd, None, max(12, b_sz // 2), sd + 30, "rush_breach", g2_net, None, t_cand, base_tac,
                        combat_def_net=combat_net),
            _match(maps, def_net, def_cmd, None, max(12, b_sz // 2), sd + 40, "grenade_siege", g2_net, None, t_cand, base_tac,
                        combat_def_net=combat_net),
        ]

    def score(rows):
        sc_m, sc_atk, sc_h, sc_g = rows
        return 0.35 * (sc_m["defWinRate"] + sc_atk["atkWinRate"]) + 0.15 * (sc_h["defWinRate"] + sc_g["defWinRate"])

    candidates = [dict(base_tac)]
    for _ in range(4):
        mut = dict(base_tac)
        for k, (lo, hi) in TACTICS_BOUNDS.items():
            if rng.random() < 0.45:
                mut[k] = float(base_tac[k]) + float(rng.normal(0.0, 0.12 * (hi - lo)))
        candidates.append(clamp_tactics(mut))
    rows = eval_group([job for candidate in candidates
                       for job in _eval_tac(candidate, val_maps, 16, seed + 69000)])
    best = max(range(len(candidates)), key=lambda i: score(rows[4*i:4*i+4]))
    best_cand = candidates[best]
    rows = eval_group(_eval_tac(base_tac, gate_maps, 24, seed + 77000) +
                      _eval_tac(best_cand, gate_maps, 24, seed + 77000))
    old_gate, new_gate = score(rows[:4]), score(rows[4:])
    return best_cand, old_gate, new_gate


def alignment_gate(candidate, parent, layouts, seed, mode, g2_path, max_flip):
    """Measure deployed G2 on the same reachable decisions for both G1 encoders."""
    results = [g2_alignment(candidate, parent, m, seed + i, mode=mode, g2_path=g2_path)
               for i, m in enumerate(layouts)]
    digest = sha256_file(g2_path)
    if not results or any(r["g2Sha256"] != digest for r in results):
        raise ValueError("missing or inconsistent G2 reference")
    samples, flips = {}, {}
    for name in ("space", "cooperation", "state", "interaction", "breach"):
        count = sum(r["samples"][name] for r in results)
        samples[name] = count
        flips[name] = (sum(r["flips"][name] * r["samples"][name] for r in results if r["samples"][name])
                       / count if count else None)
    fused = float(np.min([r["fusedCos"] for r in results]))
    nodes = float(np.min([r["gCos"] for r in results]))
    passed = (fused >= .90 and nodes >= .90 and
              all(f is not None and 0. <= f <= max_flip for f in flips.values()))
    return dict(g2Sha256=digest, fusedCos=fused, gCos=nodes, samples=samples, flips=flips,
                maxFlip=max_flip, passed=passed)


def validation_matchups(manifest):
    # Never use legacy holdout scores for PFSP, anchor selection or Elo.
    if manifest.get("matchupSplit") != "validation":
        manifest["legacyMatchups"] = manifest.get("matchups", {})
        manifest["matchups"] = {}
        manifest["matchupSplit"] = "validation"
        for entry in manifest["defenders"] + manifest["attackers"]:
            entry["elo"] = 1000.


def train_generation(args, *, proposal=None, output=None):
    """Build a proposal in a private directory. Only evolve publishes it after native acceptance."""
    with eval_pool(getattr(args, "eval_workers", DEFAULT_EVAL_WORKERS)):
        return _train_generation(args, proposal, output)


def _train_generation(args, proposal, output):
    if args.promote and (proposal is None or output is None):
        raise ValueError("promotion requires a staged league and native gate")
    RUNS.mkdir(exist_ok=True)
    if output is None:
        output = Path(tempfile.mkdtemp(prefix="sp-preview-", dir=RUNS))
    staged = output / "league"
    staged.mkdir()
    def source(name):
        path = staged / name
        return path if path.exists() else LEAGUE / name

    torch.set_num_threads(args.threads)
    torch.manual_seed(args.seed)
    rng = np.random.default_rng(args.seed)
    randomize = getattr(args, "domain_randomization", False)
    manifest = proposal if proposal is not None else ensure_league(preview=True)
    validation_matchups(manifest)
    gen = manifest["generation"] + 1
    train_maps = library("train")
    # Deduplicate validation by ship so repeated variants of one large station do not dominate score and runtime.
    seen_ships = set()
    val_maps = [m for m in library("validation") if not (m.ship in seen_ships or seen_ships.add(m.ship))]
    gate_maps = val_maps
    eval_seed = args.seed + gen * 100000
    replays, validation_replays = replay_partitions()
    if getattr(args, "require_replays", False) and not validation_replays:
        raise ValueError("no independent validation replays")

    champ_def = next(d for d in manifest["defenders"] if d["id"] == manifest["championDef"])
    champ_atk = next(a for a in manifest["attackers"] if a["id"] == manifest["championAtk"])

    def_base = Policy.load_or_expand((LEAGUE / champ_def["g1"]).read_bytes()).float()
    def_cmd_base = CommandHead.restore((LEAGUE / champ_def["cmd"]).read_bytes()).float()
    atk_base = Policy.load_or_expand((LEAGUE / champ_atk["g1"]).read_bytes()).float()
    g2_base = ModuleHeads.restore(source(manifest["championG2"]).read_bytes()).float()
    tac_base = clamp_tactics(json.loads(source(manifest["championTactics"]).read_text()))
    combat_base = CombatHead.restore(source(manifest["championCombat"]).read_bytes()).float()
    for m_ in (def_base, def_cmd_base, atk_base, g2_base, combat_base):
        for p in m_.parameters():
            p.requires_grad_(False)

    def_net = deepcopy(def_base)
    def_cmd = deepcopy(def_cmd_base)
    atk_net = deepcopy(atk_base)
    for m_ in (def_net, def_cmd, atk_net):
        for p in m_.parameters():
            p.requires_grad_(True)

    # Preload historical league anchors & PFSP sampling probabilities
    atk_anchors = select_anchors(manifest["attackers"], champ_atk["id"], champ_def["id"], manifest["matchups"], "def")
    def_anchors = select_anchors(manifest["defenders"], champ_def["id"], champ_atk["id"], manifest["matchups"], "atk")
    hist_atks = [(a["id"], Policy.load_or_expand((LEAGUE / a["g1"]).read_bytes()).float()) for a in atk_anchors]
    hist_defs = [(d["id"], Policy.load_or_expand((LEAGUE / d["g1"]).read_bytes()).float(),
                  CommandHead.restore((LEAGUE / d["cmd"]).read_bytes()).float()) for d in def_anchors]
    pfsp_atk_p = pfsp_probs(atk_anchors, champ_def["id"], manifest["matchups"], "def")
    pfsp_def_p = pfsp_probs(def_anchors, champ_atk["id"], manifest["matchups"], "atk")

    opt_d, act_d, crt_d = make_opt(def_net, args.lr, def_cmd)
    opt_a, act_a, crt_a = make_opt(atk_net, args.lr)

    t0 = perf_counter()
    print(f"=== SELF-PLAY GEN {gen} (champDef={champ_def['id']}, champAtk={champ_atk['id']}, anchor={args.anchor}, replays={len(replays)}) ===", flush=True)
    print(f"PFSP atk anchors: {[(a['id'], round(float(p), 3)) for a, p in zip(atk_anchors, pfsp_atk_p)]}", flush=True)
    print(f"PFSP def anchors: {[(d['id'], round(float(p), 3)) for d, p in zip(def_anchors, pfsp_def_p)]}", flush=True)

    # 1. Left-Foot: Train Defender (full-roster shared-weight + G2 + CombatHead + Tactics co-adaptation)
    def _val_def():
        mirror = _match(val_maps, def_net, def_cmd, atk_net, 24, eval_seed + 61000, "neural",
                        g2_base, g2_base, tac_base, tac_base, combat_def_net=combat_base, combat_atk_net=combat_base)
        scripts = [_match(val_maps, def_net, def_cmd, None, 8, eval_seed + 61500 + i * 10, a,
                          g2_base, None, tac_base, tac_base, combat_def_net=combat_base)
                   for i, a in enumerate(HUMAN_ARCHETYPES)]
        sc_m, *rows = eval_group([mirror, *scripts])
        hum_w = float(np.mean([row["defWinRate"] for row in rows]))
        return 0.5 * sc_m["defWinRate"] + 0.5 * hum_w, sc_m, hum_w

    best_d_score, sc0_d, hum0_d = _val_def()
    best_d_state, best_c_state = deepcopy(def_net.state_dict()), deepcopy(def_cmd.state_dict())
    print(f"[Def r=0/{args.rounds}] vsMirror defW={sc0_d['defWinRate']:.3f} to={sc0_d['timeoutRate']:.3f} | vsScripts8 defW={hum0_d:.3f} (base={best_d_score:.3f})", flush=True)
    eval_every = max(1, args.rounds // 2)
    for r_i in range(1, args.rounds + 1):
        mp = train_maps[int(rng.integers(len(train_maps)))]
        n0, n1 = sample_roster(rng)
        b_ep = max(12, int(args.batch * 3 / max(n0, n1)))
        u = rng.random()
        if u < 0.35:
            arch, opp_a = "neural", atk_net
        elif u < 0.60:
            idx = int(rng.choice(len(hist_atks), p=pfsp_atk_p))
            arch, opp_a = "neural", hist_atks[idx][1]
        elif replays and u < 0.72:
            arch, opp_a = "player_replay", None
        else:
            arch, opp_a = HUMAN_ARCHETYPES[int(rng.integers(len(HUMAN_ARCHETYPES)))], None
        options = dict(atk_archetype=arch, tactics0=tac_base, tactics1=tac_base, n0=n0, n1=n1, replays=replays,
                       sparring=r_i % 4 != 0, domain_randomization=randomize)
        adj, traj = _collect_g1(collect_defender, mp, b_ep, args.seed + 1000 * gen + r_i, options,
                                def_net, def_base, def_cmd, opp_a, g2_base, combat_base)
        ppo_update(def_net, def_base, opt_d, act_d, crt_d, adj, traj, anchor=args.anchor, cmd_head=def_cmd,
                   critic_only=(r_i <= args.warmup), bptt_window=getattr(args, "bptt_window", 128))
        del traj
        if r_i > args.warmup and (r_i % eval_every == 0 or r_i == args.rounds):
            val_sc, sc_m, hum_w = _val_def()
            if val_sc > best_d_score:
                best_d_score, best_d_state, best_c_state = val_sc, deepcopy(def_net.state_dict()), deepcopy(def_cmd.state_dict())
            print(f"[Def r={r_i}/{args.rounds}] vsMirror defW={sc_m['defWinRate']:.3f} to={sc_m['timeoutRate']:.3f} | vsScripts8 defW={hum_w:.3f} (best={best_d_score:.3f})", flush=True)
    def_net.load_state_dict(best_d_state)
    def_cmd.load_state_dict(best_c_state)

    # 2. Right-Foot: Train Attacker (full-roster shared-weight + G2 + CombatHead + Tactics co-adaptation)
    def _val_atk():
        sc_m, sc_r = eval_group([
            _match(val_maps, def_net, def_cmd, atk_net, 24, eval_seed + 62000, "neural",
                        g2_base, g2_base, tac_base, tac_base, combat_def_net=combat_base, combat_atk_net=combat_base),
            _match(val_maps, None, None, atk_net, 24, eval_seed + 62500, "neural",
                        None, g2_base, tac_base, tac_base, combat_def_net=None, combat_atk_net=combat_base),
        ])
        to_rate = 0.55 * sc_m["timeoutRate"] + 0.45 * sc_r["timeoutRate"]
        return 0.55 * sc_m["atkWinRate"] + 0.45 * sc_r["atkWinRate"] - 0.15 * to_rate, sc_m, sc_r

    best_a_score, sc0_a, scr0_a = _val_atk()
    best_a_state = deepcopy(atk_net.state_dict())
    print(f"[Atk r=0/{args.rounds}] vsMirror atkW={sc0_a['atkWinRate']:.3f} to={sc0_a['timeoutRate']:.3f} | vsRuleDef atkW={scr0_a['atkWinRate']:.3f} (base={best_a_score:.3f})", flush=True)
    for r_i in range(1, args.rounds + 1):
        mp = train_maps[int(rng.integers(len(train_maps)))]
        n0, n1 = sample_roster(rng)
        b_ep = max(12, int(args.batch * 3 / max(n0, n1)))
        u = rng.random()
        if u < 0.40:
            opp_d, opp_c = def_net, def_cmd
        elif u < 0.70:
            idx = int(rng.choice(len(hist_defs), p=pfsp_def_p))
            opp_d, opp_c = hist_defs[idx][1], hist_defs[idx][2]
        else:
            opp_d, opp_c = None, None
        options = dict(atk_archetype="neural", tactics0=tac_base, tactics1=tac_base, n0=n0, n1=n1,
                       sparring=r_i % 4 != 0, domain_randomization=randomize)
        adj, traj = _collect_g1(collect_attacker, mp, b_ep, args.seed + 2000 * gen + r_i, options,
                                atk_net, atk_base, opp_d, opp_c, g2_base, combat_base)
        ppo_update(atk_net, atk_base, opt_a, act_a, crt_a, adj, traj, anchor=args.anchor,
                   critic_only=(r_i <= args.warmup), bptt_window=getattr(args, "bptt_window", 128))
        del traj
        if r_i > args.warmup and (r_i % eval_every == 0 or r_i == args.rounds):
            val_sc, sc_m, sc_r = _val_atk()
            if val_sc > best_a_score:
                best_a_score, best_a_state = val_sc, deepcopy(atk_net.state_dict())
            print(f"[Atk r={r_i}/{args.rounds}] vsMirror atkW={sc_m['atkWinRate']:.3f} to={sc_m['timeoutRate']:.3f} | vsRuleDef atkW={sc_r['atkWinRate']:.3f} (best={best_a_score:.3f})", flush=True)
    atk_net.load_state_dict(best_a_state)

    # 3. Export candidates + verify binary64 parity & G2 alignment
    cand_def_g1 = output / f"sp_gen{gen}_def_g1.json"
    cand_def_cmd = output / f"sp_gen{gen}_def_cmd.json"
    cand_atk_g1 = output / f"sp_gen{gen}_atk_g1.json"
    save(def_net, cand_def_g1, Policy)
    save(def_cmd, cand_def_cmd, CommandHead)
    save(atk_net, cand_atk_g1, Policy)

    chk_d = check_model(cand_def_g1, "sector")
    chk_a = check_model(cand_atk_g1, "hunt")
    max_flip = getattr(args, "max_g2_flip", .05)
    g2_path = LEAGUE / manifest["championG2"]
    g2_d = alignment_gate(Policy.restore(cand_def_g1.read_bytes()), def_base, val_maps, eval_seed + 73000,
                          "sector", g2_path, max_flip)
    g2_a = alignment_gate(Policy.restore(cand_atk_g1.read_bytes()), atk_base, val_maps, eval_seed + 73010,
                          "hunt", g2_path, max_flip)

    # 4. Full-League Anti-Forgetting Validation Exam (full-stack G2+CombatHead+Tactics, reduced exam overhead)
    def defender_jobs(dn, dc):
        jobs = [_match(gate_maps, dn, dc, anet, 24, eval_seed + 74000 + 50 * i, "neural",
                       g2_base, g2_base, tac_base, tac_base, combat_def_net=combat_base, combat_atk_net=combat_base)
                for i, (_, anet) in enumerate(hist_atks)]
        jobs.append(_match(gate_maps, dn, dc, atk_net, 24, eval_seed + 74500, "neural",
                           g2_base, g2_base, tac_base, tac_base, combat_def_net=combat_base, combat_atk_net=combat_base))
        jobs.extend(_match(gate_maps, dn, dc, None, 8, eval_seed + 74600 + i * 10, arch,
                           g2_base, None, tac_base, tac_base, combat_def_net=combat_base)
                    for i, arch in enumerate(HUMAN_ARCHETYPES))
        return jobs

    def score_defender(rows):
        raw_atk = {aid: row for (aid, _), row in zip(hist_atks, rows)}
        per_atk = {aid: row["defWinRate"] for aid, row in raw_atk.items()}
        league_mean = float(np.mean(list(per_atk.values())))
        vs_atkn, *scripts = rows[len(hist_atks):]
        script_wr = float(np.mean([h["defWinRate"] for h in scripts]))
        champ_sc = raw_atk.get(champ_atk["id"], next(iter(raw_atk.values())))
        return dict(
            leagueMean=league_mean, perAtk=per_atk, vsNewAtk=vs_atkn["defWinRate"], vsScripts=script_wr,
            avgAlive=champ_sc["defAlive"], haz=champ_sc["haz0"],
            composite=0.40 * league_mean + 0.25 * vs_atkn["defWinRate"] + 0.35 * script_wr,
        ), raw_atk, vs_atkn

    def attacker_jobs(an):
        jobs = [_match(gate_maps, dnet, dcmd, an, 24, eval_seed + 75000 + 50 * i, "neural",
                       g2_base, g2_base, tac_base, tac_base, combat_def_net=combat_base, combat_atk_net=combat_base)
                for i, (_, dnet, dcmd) in enumerate(hist_defs)]
        jobs.append(_match(gate_maps, def_net, def_cmd, an, 24, eval_seed + 75500, "neural",
                           g2_base, g2_base, tac_base, tac_base, combat_def_net=combat_base, combat_atk_net=combat_base))
        jobs.append(_match(gate_maps, None, None, an, 24, eval_seed + 75600, "neural",
                           None, g2_base, tac_base, tac_base, combat_def_net=None, combat_atk_net=combat_base))
        return jobs

    def score_attacker(rows):
        *history, vs_defn, vs_rule = rows
        raw_def = {did: row for (did, _, _), row in zip(hist_defs, history)}
        per_def = {did: row["atkWinRate"] for did, row in raw_def.items()}
        league_mean = float(np.mean(list(per_def.values())))
        league_to = float(np.mean([row["timeoutRate"] for row in raw_def.values()]))
        to_weighted = 0.45 * league_to + 0.25 * vs_defn["timeoutRate"] + 0.30 * vs_rule["timeoutRate"]
        champ_sc = raw_def.get(champ_def["id"], next(iter(raw_def.values())))
        return dict(
            leagueMean=league_mean, perDef=per_def, vsNewDef=vs_defn["atkWinRate"], vsRuleDef=vs_rule["atkWinRate"],
            timeoutRate=to_weighted, avgAlive=champ_sc["atkAlive"], haz=champ_sc["haz1"],
            composite=0.45 * league_mean + 0.25 * vs_defn["atkWinRate"] + 0.30 * vs_rule["atkWinRate"] - 0.15 * to_weighted,
        ), raw_def, vs_defn

    groups = [defender_jobs(def_base, def_cmd_base), defender_jobs(def_net, def_cmd),
              attacker_jobs(atk_base), attacker_jobs(atk_net)]
    old_d, new_d, old_a, new_a = _score_groups(groups)
    old_d_sc, old_d_raw, _ = score_defender(old_d)
    new_d_sc, new_d_raw, new_d_vs_new_a = score_defender(new_d)
    old_a_sc, old_a_raw, _ = score_attacker(old_a)
    new_a_sc, new_a_raw, _ = score_attacker(new_a)

    worst_reg_d = min(new_d_sc["perAtk"][k] - old_d_sc["perAtk"][k] for k in old_d_sc["perAtk"])
    worst_reg_a = min(new_a_sc["perDef"][k] - old_a_sc["perDef"][k] for k in old_a_sc["perDef"])
    new_d_sc["worstRegression"] = worst_reg_d
    new_a_sc["worstRegression"] = worst_reg_a

    # Always record baseline champion matchups into manifest for Elo accuracy
    for aid, sc in old_d_raw.items():
        record_matchup(manifest, champ_def["id"], aid, sc)
    for did, sc in old_a_raw.items():
        record_matchup(manifest, did, champ_atk["id"], sc)

    promoted_def_id = None
    promoted_atk_id = None
    if args.promote:
        wins_d = sum(1 for k in old_d_sc["perAtk"] if new_d_sc["perAtk"][k] >= old_d_sc["perAtk"][k] - 1e-9)
        wins_a = sum(1 for k in old_a_sc["perDef"] if new_a_sc["perDef"][k] >= old_a_sc["perDef"][k] - 1e-9)
        if (new_d_sc["composite"] > old_d_sc["composite"]
                and new_d_sc["leagueMean"] >= old_d_sc["leagueMean"] - 0.005
                and wins_d >= (len(old_d_sc["perAtk"]) + 1) // 2
                and worst_reg_d >= -args.max_regression
                and g2_d["passed"]):
            promoted_def_id = f"def_gen{gen}"
            dg1 = staged / f"{promoted_def_id}_g1.json"
            dcmd = staged / f"{promoted_def_id}_cmd.json"
            dg1.write_bytes(cand_def_g1.read_bytes())
            dcmd.write_bytes(cand_def_cmd.read_bytes())
            manifest["defenders"].append(dict(id=promoted_def_id, gen=gen, elo=1000.0, g1=dg1.name, cmd=dcmd.name, sha256=sha256_file(dg1)))
            manifest["championDef"] = promoted_def_id
            for aid, sc in new_d_raw.items():
                record_matchup(manifest, promoted_def_id, aid, sc)
        if (new_a_sc["composite"] > old_a_sc["composite"]
                and new_a_sc["leagueMean"] >= old_a_sc["leagueMean"] - 0.005
                and wins_a >= (len(old_a_sc["perDef"]) + 1) // 2
                and worst_reg_a >= -args.max_regression
                and g2_a["passed"]):
            promoted_atk_id = f"atk_gen{gen}"
            ag1 = staged / f"{promoted_atk_id}_g1.json"
            ag1.write_bytes(cand_atk_g1.read_bytes())
            manifest["attackers"].append(dict(id=promoted_atk_id, gen=gen, elo=1000.0, g1=ag1.name, sha256=sha256_file(ag1)))
            manifest["championAtk"] = promoted_atk_id
            for did, sc in new_a_raw.items():
                record_matchup(manifest, did, promoted_atk_id, sc)
        if promoted_def_id and promoted_atk_id:
            record_matchup(manifest, promoted_def_id, promoted_atk_id, new_d_vs_new_a)
    recompute_elo(manifest)

    # 5. Standalone CommandHead Revive (if Def G1 stayed put) + G2 + Tactics + CombatHead Co-Optimization
    eff_def_net = def_net if promoted_def_id else def_base
    eff_def_cmd = def_cmd if promoted_def_id else def_cmd_base
    eff_atk_net = atk_net if promoted_atk_id else atk_base

    promoted_cmd_name = None
    cmd_info = None
    if promoted_def_id is None:
        cmd_cand, cmd_old_sc, cmd_new_sc, cmd_dist = fine_tune_cmd(
            def_cmd_base, eff_def_net, eff_atk_net, g2_base, combat_base, train_maps, val_maps, gate_maps,
            rng, args.seed + 2500 * gen, rounds=10, batch=32, tactics=tac_base, replays=replays,
            domain_randomization=randomize,
        )
        cand_cmd_path = output / f"sp_gen{gen}_cmd.json"
        save(cmd_cand, cand_cmd_path, CommandHead)
        CommandHead.restore(cand_cmd_path.read_bytes())
        if args.promote and cmd_new_sc > cmd_old_sc:
            promoted_cmd_name = f"def_cmd_gen{gen}.json"
            (staged / promoted_cmd_name).write_bytes(cand_cmd_path.read_bytes())
            champ_entry = next(d for d in manifest["defenders"] if d["id"] == manifest["championDef"])
            champ_entry["cmd"] = promoted_cmd_name
            eff_def_cmd = cmd_cand
        cmd_info = dict(old=round(cmd_old_sc, 4), cand=round(cmd_new_sc, 4), promoted=promoted_cmd_name, dist=cmd_dist)

    promoted_g2_name = None
    g2_info = None
    if getattr(args, "train_g2", True):
        g2_cand, g2_old_sc, g2_new_sc, g2_stats = fine_tune_g2(
            g2_base, eff_def_net, eff_def_cmd, eff_atk_net, train_maps, val_maps, gate_maps,
            rng, args.seed + 3000 * gen, rounds=14, batch=32, tactics=tac_base, combat_net=combat_base,
            domain_randomization=randomize,
        )
        cand_g2_path = output / f"sp_gen{gen}_g2.json"
        save(g2_cand, cand_g2_path, ModuleHeads)
        # Verify canonical binary64 round-trip & strict schema compatibility with C# GuardNeuralModel
        ModuleHeads.restore(cand_g2_path.read_bytes())
        if args.promote and g2_new_sc > g2_old_sc and all(g2_stats["samplesBySide"]):
            promoted_g2_name = f"g2_gen{gen}.json"
            (staged / promoted_g2_name).write_bytes(cand_g2_path.read_bytes())
            manifest["championG2"] = promoted_g2_name
            manifest["generation"] = max(manifest["generation"], gen)
        g2_info = dict(old=round(g2_old_sc, 4), cand=round(g2_new_sc, 4), promoted=promoted_g2_name,
                       meanClear=g2_stats["meanClear"], meanDoorPx=g2_stats["meanDoorPx"],
                       coopRate=g2_stats["coopRate"], samplesBySide=g2_stats["samplesBySide"], path=str(cand_g2_path))

    promoted_tac_name = None
    tac_info = None
    eff_g2 = ModuleHeads.restore(source(manifest["championG2"]).read_bytes()).float()
    if getattr(args, "evolve_tactics", True):
        tac_cand, tac_old_sc, tac_new_sc = evolve_tactics(
            tac_base, eff_def_net, eff_def_cmd, eff_atk_net, eff_g2, val_maps, gate_maps, rng, combat_net=combat_base, seed=eval_seed,
        )
        cand_tac_path = output / f"sp_gen{gen}_tactics.json"
        cand_tac_path.write_text(json.dumps(tac_cand, indent=2) + "\n")
        if args.promote and tac_new_sc > tac_old_sc:
            promoted_tac_name = f"tactics_gen{gen}.json"
            (staged / promoted_tac_name).write_text(json.dumps(tac_cand, indent=2) + "\n")
            manifest["championTactics"] = promoted_tac_name
            manifest["generation"] = max(manifest["generation"], gen)
        tac_info = dict(old=round(tac_old_sc, 4), cand=round(tac_new_sc, 4), promoted=promoted_tac_name, params=tac_cand)

    eff_tac = clamp_tactics(json.loads(source(manifest["championTactics"]).read_text()))
    promoted_combat_name = None
    combat_info = None
    if getattr(args, "train_combat", True):
        c_cand, c_old_sc, c_new_sc, c_dist, c_samples = fine_tune_combat(
            combat_base, eff_def_net, eff_def_cmd, eff_atk_net, eff_g2, train_maps, val_maps, gate_maps,
            rng, args.seed + 4000 * gen, rounds=16, batch=32, tactics=eff_tac, replays=replays,
            domain_randomization=randomize,
        )
        cand_c_path = output / f"sp_gen{gen}_combat.json"
        save(c_cand, cand_c_path, CombatHead)
        CombatHead.restore(cand_c_path.read_bytes())
        if args.promote and c_new_sc > c_old_sc and all(c_samples):
            promoted_combat_name = f"combat_gen{gen}.json"
            (staged / promoted_combat_name).write_bytes(cand_c_path.read_bytes())
            manifest["championCombat"] = promoted_combat_name
            manifest["generation"] = max(manifest["generation"], gen)
        combat_info = dict(old=round(c_old_sc, 4), cand=round(c_new_sc, 4), promoted=promoted_combat_name,
                           dist=c_dist, samplesBySide=c_samples, path=str(cand_c_path))

    eff_combat = CombatHead.restore(source(manifest["championCombat"]).read_bytes()).float()
    jobs = [_match(gate_maps, eff_def_net, eff_def_cmd, eff_atk_net, 16, eval_seed + 78000, "neural", eff_g2, eff_g2,
                     eff_tac, eff_tac, n0=8, n1=4, combat_def_net=eff_combat, combat_atk_net=eff_combat)]
    for d, cmd, g, tac, combat in ((def_base, def_cmd_base, g2_base, tac_base, combat_base),
                                   (eff_def_net, eff_def_cmd, eff_g2, eff_tac, eff_combat)):
        jobs.extend(_match(gate_maps, d, cmd, None, 1, eval_seed + 80000 + i, "player_replay",
                           g, None, tac, tac, replays=[rec], combat_def_net=combat)
                    for i, rec in enumerate(validation_replays))
    lo_sc, *replay_rows = eval_group(jobs)
    large_outpost = dict(defWinRate=round(lo_sc["defWinRate"], 4), atkWinRate=round(lo_sc["atkWinRate"], 4),
                         defAlive=round(lo_sc["defAlive"], 2), atkAlive=round(lo_sc["atkAlive"], 2))
    if args.promote:
        manifest["generation"] = gen
    replay_eval = None
    if validation_replays:
        def replay_score(rows):
            return dict(defWinRate=float(np.mean([r["defWinRate"] for r in rows])),
                        games=sum(r["games"] for r in rows), shots=sum(r["replayShotsFired"] for r in rows))
        old = replay_score(replay_rows[:len(validation_replays)])
        new = replay_score(replay_rows[len(validation_replays):])
        replay_eval = dict(old=old, candidate=new, passed=new["defWinRate"] >= old["defWinRate"] - args.max_regression)

    def _fmt(d):
        return {k: round(v, 4) if isinstance(v, float) else v for k, v in d.items()}

    report = dict(
        stage="simulation-proposal", selectionSplit="validation", selectionSeed=eval_seed, trainingReplays=len(replays),
        domainRandomization=randomize,
        validationReplays=len(validation_replays), replayEvaluation=replay_eval, liveHumanEvaluation=None,
        gen=gen, wallSeconds=round(perf_counter() - t0, 2),
        promotedDef=promoted_def_id, promotedAtk=promoted_atk_id, promotedCmd=promoted_cmd_name,
        promotedG2=promoted_g2_name, promotedTactics=promoted_tac_name, promotedCombat=promoted_combat_name,
        championDef=manifest["championDef"], championAtk=manifest["championAtk"],
        championG2=manifest["championG2"], championTactics=manifest["championTactics"],
        championCombat=manifest["championCombat"],
        defender=dict(old=old_d_sc, cand=new_d_sc, g2=g2_d, parity=chk_d, g1=str(cand_def_g1), cmd=str(cand_def_cmd)),
        attacker=dict(old=old_a_sc, cand=new_a_sc, g2=g2_a, parity=chk_a, g1=str(cand_atk_g1)),
        commandHead=cmd_info,
        g2Heads=g2_info,
        tacticsEvo=tac_info,
        combatHead=combat_info,
        largeOutpost8v4=large_outpost,
        elo=dict(
            defenders=[(d["id"], d["elo"]) for d in manifest["defenders"]],
            attackers=[(a["id"], a["elo"]) for a in manifest["attackers"]],
        ),
    )
    (output / f"sp_gen{gen}_report.json").write_text(json.dumps(report, indent=2) + "\n")
    print("\n=== FULL-LEAGUE ANTI-FORGETTING VALIDATION GATE ===")
    print("DEFENDER old :", _fmt(old_d_sc))
    print("DEFENDER cand:", _fmt(new_d_sc), f"g2Cos={g2_d['fusedCos']:.4f} promoted={promoted_def_id}")
    print("ATTACKER old :", _fmt(old_a_sc))
    print("ATTACKER cand:", _fmt(new_a_sc), f"g2Cos={g2_a['fusedCos']:.4f} promoted={promoted_atk_id}")
    if cmd_info:
        print("COMMAND HEAD :", cmd_info)
    if g2_info:
        print("G2 4-HEADS   :", g2_info)
    if tac_info:
        print("TACTICS EVO  :", dict(old=tac_info["old"], cand=tac_info["cand"], promoted=tac_info["promoted"]))
    if combat_info:
        print("COMBAT HEAD  :", dict(old=combat_info["old"], cand=combat_info["cand"], promoted=combat_info["promoted"], dist=combat_info["dist"]))
    print("LARGE 8v4    :", large_outpost)
    print("LEAGUE ELO   : Def=", report["elo"]["defenders"], "| Atk=", report["elo"]["attackers"])
    return report


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--rounds", type=int, default=32)
    p.add_argument("--warmup", type=int, default=4)
    p.add_argument("--batch", type=int, default=48)
    p.add_argument("--lr", type=float, default=3.5e-4)
    p.add_argument("--anchor", type=float, default=0.12)
    p.add_argument("--max-regression", type=float, default=0.05)
    p.add_argument("--no-train-g2", dest="train_g2", action="store_false")
    p.add_argument("--no-evolve-tactics", dest="evolve_tactics", action="store_false")
    p.add_argument("--no-train-combat", dest="train_combat", action="store_false")
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--seed", type=int, default=5101)
    p.add_argument("--promote", action="store_true")
    from evolve import gate_options
    gate_options(p)
    args = p.parse_args()
    if args.promote:
        from evolve import run_generation
        result = run_generation(args)
        if not result["accepted"]:
            raise SystemExit(f"Generation rejected. See {result['output']}/decision.json")
    else:
        if args.human_results or args.always_eval_server:
            p.error("native or live playtest gates require --promote")
        train_generation(args)


if __name__ == "__main__":
    main()
