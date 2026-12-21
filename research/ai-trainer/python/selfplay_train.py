"""5v5 Co-Evolutionary Self-Play PPO + Historical Champion League Pool.

Alternates training Defender (Sector GNN v2 + 4-action CommandHead) and Attacker (Hunter GNN v2)
against mixed opponents: current mirror policy + historical League snapshots + 4 human-like archetypes.
"""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import torch
from torch.nn.utils import clip_grad_norm_

from eval_sim import RUNS, check_model, decode, g2_alignment, logits, next_memory, tensors
from graph_torch import COMBAT_ACTIONS, CombatHead, CommandHead, ModuleHeads, Policy
from ppo_train import gae, save
from selfplay_env import Arena5v5, DEFAULT_TACTICS, HUMAN_ARCHETYPES, TACTICS_BOUNDS, clamp_tactics, g2_local_features, load_player_replays
from sim_env import ROOT, library
from guard_runtime import exploration_bonus, native_choice

LEAGUE = ROOT / "league"
LEARNER_TEMPERATURE = .35  # N7. Rollout and PPO replay must use the same distribution.
WEIGHTS = ROOT.parents[1] / ".AssemblyCSharpSource/DDACsSource/SharedProject/SharedSource/EnemyAI/Weights"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ensure_league():
    LEAGUE.mkdir(exist_ok=True)
    mf = LEAGUE / "manifest.json"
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
            save(CombatHead(), cmb_0, CombatHead)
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


def save_manifest(manifest):
    (LEAGUE / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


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


def g2_decide(g2_net, fused, g_node, obs, act_idx_np, sample=False, env=None, side: int = 0):
    sp, sp_mask, coop, st, inter, breach = g2_local_features(obs, act_idx_np, env=env, side=side)
    sp_t = torch.as_tensor(sp, dtype=torch.float32)
    sp_m = torch.as_tensor(sp_mask, dtype=torch.bool)
    co_t = torch.as_tensor(coop, dtype=torch.float32)
    st_t = torch.as_tensor(st, dtype=torch.float32)
    in_t = torch.as_tensor(inter, dtype=torch.float32)
    br_t = torch.as_tensor(breach, dtype=torch.float32)
    K = sp_t.size(1)
    sp_l = g2_net.score_head("space", fused[:, None, :].expand(-1, K, -1),
                             g_node[:, None, :].expand(-1, K, -1), sp_t).masked_fill(~sp_m, -1e9)
    co_l = g2_net.score_head("cooperation", fused, g_node, co_t)
    st_l = g2_net.score_head("state", fused, g_node, st_t)
    in_l = g2_net.score_head("interaction", fused, g_node, in_t) + 0.25  # matches C# threshold > -0.25
    br_l = g2_net.score_head("interaction", fused, g_node, br_t) + 0.15  # matches C# ShouldBreachDoor > -0.15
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


def _patrol_bonus(env, side, scene):
    own, peer = (env.own0, env.peer0) if side == 0 else (env.own1, env.peer1)
    return torch.from_numpy(exploration_bonus(own, peer, env.t * env.dt, scene[:, 10].numpy().astype(bool)))


def patrol_decide(env, side, scores, x, scene, mask):
    keep = x[:, :, 9].bool().numpy()
    k = env.n0 if side == 0 else env.n1
    picked = native_choice((scores + _patrol_bonus(env, side, scene)).numpy(), mask.numpy() | keep,
                           env.actor_id[side, :, :k], env.t * env.dt, env.tier, keep=keep)
    return torch.from_numpy(np.where(picked >= 0, picked, x[:, :, 8].argmax(1).numpy()))


def combat_decide(combat_net, gru_h, feats_np, legal_np, sample=False, *, env=None, side=0):
    ft = torch.as_tensor(feats_np, dtype=torch.float32)
    lg = torch.as_tensor(legal_np, dtype=torch.bool)
    raw = combat_net(gru_h, ft)
    masked = raw.masked_fill(~lg, -1e9)
    if not sample:
        if env is None:
            return np.where(legal_np.any(1), masked.argmax(-1).numpy(), -1), None, ft, lg
        k = env.n0 if side == 0 else env.n1
        picked = native_choice(raw.numpy(), legal_np, env.actor_id[side, :, :k],
                               env.t * env.dt, env.tier, combat=True)
        return picked, None, ft, lg
    dist = torch.distributions.Categorical(logits=masked / LEARNER_TEMPERATURE)
    pick = dist.sample()
    return np.where(legal_np.any(1), pick.numpy(), -1), (dist.log_prob(pick), pick), ft, lg


def sample_roster(rng) -> tuple[int, int]:
    """Randomize squad sizes: 50% 5v5, 30% large-outpost (6-8 vs 4-5), 20% small skirmish (3-4 vs 3-5)."""
    u = rng.random()
    if u < 0.50:
        return 5, 5
    if u < 0.80:
        return int(rng.integers(6, 9)), int(rng.integers(4, 6))
    return int(rng.integers(3, 5)), int(rng.integers(3, 6))


@torch.no_grad()
def eval_5v5(layouts, def_net, def_cmd, atk_net, batch, seed, atk_archetype="neural",
             g2_def_net=None, g2_atk_net=None, tactics0=None, tactics1=None, n0=5, n1=5, replays=None,
             combat_def_net=None, combat_atk_net=None, sparring=True, openings=None, seconds=120, factions=None,
             tier=7, opening_units=None):
    if openings is not None and len(layouts) != 1:
        raise ValueError("paired openings require one layout")
    wins_d = wins_a = timeouts = total = 0
    patrol = combat = 0
    elapsed = hp_lost = contact_seconds = 0.
    alive_d = alive_a = steps_sum = ow0 = ow1 = haz0 = haz1 = 0.0
    for idx, m in enumerate(layouts):
        env = Arena5v5(m, batch, seed + 100 * idx, atk_archetype=atk_archetype,
                       tactics0=tactics0, tactics1=tactics1, n0=n0, n1=n1, replays=replays,
                       sparring=sparring, openings=openings, seconds=seconds, factions=factions,
                       tier=tier, opening_units=opening_units)
        adj = torch.as_tensor(m.adj, dtype=torch.float32)
        h0 = torch.zeros((n0 * batch, 64))
        h1 = torch.zeros((n1 * batch, 64))
        r0_idx = torch.arange(n0 * batch)
        r1_idx = torch.arange(n1 * batch)
        lead_rows = torch.arange(0, n0 * batch, n0)
        while env.live.any():
            g2_d = g2_a = cmb_d = cmb_a = None
            if def_net is not None:
                obs0 = env.observe_defender()
                x0, s0, e0, m0 = tensors(obs0, "cpu")
                o0 = def_net(x0, adj, s0, e0, h0)
                h0 = next_memory(h0, o0.hidden, s0, m0)
                a0 = patrol_decide(env, 0, o0.scores, x0, s0, m0)
                a0_np = a0.numpy()
                if def_cmd is not None:
                    lead_act = a0[lead_rows]
                    cf = torch.as_tensor(env.defender_cmd_features(lead_act.numpy()), dtype=torch.float32)
                    c0 = def_cmd(o0.fused[lead_rows], o0.g[lead_rows, lead_act], cf).argmax(1).numpy()
                else:
                    c0 = None
                if g2_def_net is not None:
                    g2_d, _, _ = g2_decide(g2_def_net, o0.fused, o0.g[r0_idx, a0], obs0, a0_np, sample=False, env=env, side=0)
                if combat_def_net is not None:
                    cf0, cl0, _ = env.combat_features(0)
                    cmb_d, _, _, _ = combat_decide(combat_def_net, h0, cf0, cl0, sample=False, env=env, side=0)
            else:
                a0_np = np.where((env.clue[0] >= 0) & env.confirmed[0], env.clue[0], env.core)
                c0 = None

            if atk_archetype == "neural" and atk_net is not None:
                obs1 = env.observe_attacker()
                x1, s1, e1, m1 = tensors(obs1, "cpu")
                o1 = atk_net(x1, adj, s1, e1, h1)
                h1 = next_memory(h1, o1.hidden, s1, m1)
                a1 = patrol_decide(env, 1, o1.scores, x1, s1, m1)
                a1_np = a1.numpy()
                if g2_atk_net is not None:
                    g2_a, _, _ = g2_decide(g2_atk_net, o1.fused, o1.g[r1_idx, a1], obs1, a1_np, sample=False, env=env, side=1)
                if combat_atk_net is not None:
                    cf1, cl1, _ = env.combat_features(1)
                    cmb_a, _, _, _ = combat_decide(combat_atk_net, h1, cf1, cl1, sample=False, env=env, side=1)
            else:
                a1_np = None
            env.step(a0_np, c0, a1_np, g2_def=g2_d, g2_atk=g2_a, combat_def=cmb_d, combat_atk=cmb_a)
        total += batch
        patrol += env.metrics["patrolDecisions"]
        combat += env.metrics["combatDecisions"]
        wins_d += env.metrics["defWins"]
        wins_a += env.metrics["atkWins"]
        timeouts += env.metrics["timeouts"]
        alive_d += env.metrics["defAlive"] * batch
        alive_a += env.metrics["atkAlive"] * batch
        steps_sum += float(env.steps.sum())
        elapsed += float(env.elapsed.sum())
        hp_lost += env.metrics["hpLost"]
        contact_seconds += env.metrics["contactSeconds"]
        ow0 += env.metrics["owCross0"]
        ow1 += env.metrics["owCross1"]
        haz0 += env.metrics["haz0"]
        haz1 += env.metrics["haz1"]
    return dict(
        games=total, meanSeconds=elapsed / total, hpLost=hp_lost, contactSeconds=contact_seconds,
        patrolDecisions=patrol, combatDecisions=combat,
        defWinRate=wins_d / total, atkWinRate=wins_a / total, timeoutRate=timeouts / total,
        defAlive=alive_d / total, atkAlive=alive_a / total,
        owCross0=ow0 / max(1.0, steps_sum), owCross1=ow1 / max(1.0, steps_sum),
        haz0=haz0 / max(1.0, steps_sum), haz1=haz1 / max(1.0, steps_sum),
    )


def ppo_update(net, base, opt, actor_params, critic_params, adj, traj, epochs=3, anchor=0.6, clip=0.2,
               ent_coef=0.005, cmd_head=None, cmd_ent=0.04, critic_only=False):
    lengths, data = traj
    rng = np.random.default_rng(1337)
    for _ in range(epochs):
        for ids in np.array_split(rng.permutation(len(lengths)), 2):
            ids = ids[np.argsort(-lengths[ids])]
            sizes = np.bincount(lengths[ids])[::-1].cumsum()[::-1][1:]
            index = torch.as_tensor(ids)
            x, s, e, mask, pick, old, adv, target, rf, rg, act_idx, cfeat, cpick, cold, bonus = [z.index_select(1, index) for z in data]
            h = torch.zeros((len(ids), 64))
            pol, ent, act_m, cpol, cent, cmask, err, anc = [], [], [], [], [], [], [], []
            for t, n in enumerate(sizes):
                out = net(x[t, :n], adj, s[t, :n], e[t, :n], h[:n])
                h = next_memory(h[:n], out.hidden, s[t, :n], mask[t, :n])
                v = net.value(torch.tanh(net.critic(out.fused.detach()))).flatten()
                err.append((v - target[t, :n]).square())
                if critic_only:
                    continue
                if anchor > 0:
                    anc.append((out.fused - rf[t, :n]).square().mean() + (out.g - rg[t, :n]).square().mean())
                lp = (logits(out.scores + bonus[t, :n], x[t, :n], mask[t, :n]) / LEARNER_TEMPERATURE).log_softmax(1)
                logp = lp.gather(1, pick[t, :n]).flatten()
                old_lp = old[t, :n]
                ent_t = -(lp.exp() * lp.masked_fill(torch.isinf(lp), 0.0)).sum(1) * ent_coef
                acting = ((e[t, :n, 0] > 0) & (mask[t, :n].any(1) | s[t, :n, 0].bool())).float()
                ratio = (logp - old_lp).exp()
                a = adv[t, :n]
                pol.append(torch.minimum(ratio * a, ratio.clamp(1 - clip, 1 + clip) * a) * acting)
                ent.append(ent_t * acting)
                act_m.append(acting)
                if cmd_head is not None:
                    ridx = torch.arange(n)
                    has_idle = ((cfeat[t, :n, 0] > 0.5) & (e[t, :n, 0] > 0)).float()
                    clp = cmd_head(out.fused.detach(), out.g.detach()[ridx, act_idx[t, :n]], cfeat[t, :n]).log_softmax(1)
                    cratio = (clp.gather(1, cpick[t, :n]).flatten() - cold[t, :n]).exp()
                    cpol.append(torch.minimum(cratio * a, cratio.clamp(1 - clip, 1 + clip) * a) * has_idle)
                    cent.append(-(clp.exp() * clp).sum(1) * (cmd_ent * has_idle))
                    cmask.append(has_idle)
            if critic_only:
                loss = 0.5 * torch.cat(err).mean()
            else:
                denom = torch.cat(act_m).sum().clamp_min(1.0)
                loss = -(torch.cat(pol).sum() / denom) - (torch.cat(ent).sum() / denom) + 0.5 * torch.cat(err).mean()
                if cmd_head is not None and cmask:
                    cden = torch.cat(cmask).sum().clamp_min(1.0)
                    loss = loss - (torch.cat(cpol).sum() / cden) - (torch.cat(cent).sum() / cden)
                if anc:
                    loss = loss + anchor * torch.stack(anc).mean()
            opt.zero_grad(set_to_none=True)
            loss.backward()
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


@torch.no_grad()
def collect_defender(env, def_net, def_base, def_cmd, opp_atk_net, g2_net=None, combat_net=None):
    adj = torch.as_tensor(env.map.adj, dtype=torch.float32)
    B, n0, n1 = env.b, env.n0, env.n1
    h0 = torch.zeros((n0 * B, 64))
    h0_ref = torch.zeros((n0 * B, 64))
    h1 = torch.zeros((n1 * B, 64))
    r0_idx = torch.arange(n0 * B)
    r1_idx = torch.arange(n1 * B)
    lead_rows = torch.arange(0, n0 * B, n0)
    hist = []
    while env.live.any():
        alive = torch.as_tensor(env.live.repeat(n0))
        obs0 = env.observe_defender()
        x0, s0, e0, m0 = tensors(obs0, "cpu")
        o0 = def_net(x0, adj, s0, e0, h0)
        h0 = next_memory(h0, o0.hidden, s0, m0)
        r0 = def_base(x0, adj, s0, e0, h0_ref)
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
            cf0, cl0, _ = env.combat_features(0)
            cmb_d = combat_decide(combat_net, h0, cf0, cl0, sample=False, env=env, side=0)[0]

        if env.atk_archetype == "neural" and opp_atk_net is not None:
            obs1 = env.observe_attacker()
            x1, s1, e1, m1 = tensors(obs1, "cpu")
            o1 = opp_atk_net(x1, adj, s1, e1, h1)
            h1 = next_memory(h1, o1.hidden, s1, m1)
            a1 = patrol_decide(env, 1, o1.scores, x1, s1, m1)
            a1_np = a1.numpy()
            g2_a = g2_decide(g2_net, o1.fused, o1.g[r1_idx, a1], obs1, a1_np, sample=False, env=env, side=1)[0] if g2_net is not None else None
            cmb_a = None
            if combat_net is not None:
                cf1, cl1, _ = env.combat_features(1)
                cmb_a = combat_decide(combat_net, h1, cf1, cl1, sample=False, env=env, side=1)[0]
        else:
            a1_np, g2_a, cmb_a = None, None, None
        def_r, _ = env.step(act_np, cmd_np, a1_np, g2_def=g2_d, g2_atk=g2_a, combat_def=cmb_d, combat_atk=cmb_a)
        hist.append((x0, s0, e0, m0, pick, chosen, o0.value, alive, torch.as_tensor(def_r),
                     r0.fused, r0.g, act_idx, cfeat, cpick, cchosen, bonus))
    x, s, e, m, p, o, v, al, rw, rf, rg, ai, cf, cp, co, bonus = map(torch.stack, zip(*hist))
    adv, ret = gae(rw, v, al, 0.996 ** (env.dt / 1.5), 0.97 ** (env.dt / 1.5))
    return adj, (env.steps.repeat(n0), (x, s, e, m, p, o, adv, ret, rf, rg, ai, cf, cp, co, bonus))


@torch.no_grad()
def collect_attacker(env, atk_net, atk_base, opp_def_net, opp_def_cmd, g2_net=None, combat_net=None):
    adj = torch.as_tensor(env.map.adj, dtype=torch.float32)
    B, n0, n1 = env.b, env.n0, env.n1
    h0 = torch.zeros((n0 * B, 64))
    h1 = torch.zeros((n1 * B, 64))
    h1_ref = torch.zeros((n1 * B, 64))
    r0_idx = torch.arange(n0 * B)
    r1_idx = torch.arange(n1 * B)
    lead_rows = torch.arange(0, n0 * B, n0)
    hist = []
    while env.live.any():
        alive = torch.as_tensor(env.live.repeat(n1))
        if opp_def_net is not None:
            obs0 = env.observe_defender()
            x0, s0, e0, m0 = tensors(obs0, "cpu")
            o0 = opp_def_net(x0, adj, s0, e0, h0)
            h0 = next_memory(h0, o0.hidden, s0, m0)
            a0 = patrol_decide(env, 0, o0.scores, x0, s0, m0)
            a0_np = a0.numpy()
            lead_act = a0[lead_rows]
            cf0 = torch.as_tensor(env.defender_cmd_features(lead_act.numpy()), dtype=torch.float32)
            c0_np = opp_def_cmd(o0.fused[lead_rows], o0.g[lead_rows, lead_act], cf0).argmax(1).numpy() if opp_def_cmd else None
            g2_d = g2_decide(g2_net, o0.fused, o0.g[r0_idx, a0], obs0, a0_np, sample=False, env=env, side=0)[0] if g2_net is not None else None
            cmb_d = None
            if combat_net is not None:
                ccf0, ccl0, _ = env.combat_features(0)
                cmb_d = combat_decide(combat_net, h0, ccf0, ccl0, sample=False, env=env, side=0)[0]
        else:
            a0_np = np.where((env.clue[0] >= 0) & env.confirmed[0], env.clue[0], env.core)
            c0_np, g2_d, cmb_d = None, None, None

        obs1 = env.observe_attacker()
        x1, s1, e1, m1 = tensors(obs1, "cpu")
        o1 = atk_net(x1, adj, s1, e1, h1)
        h1 = next_memory(h1, o1.hidden, s1, m1)
        r1 = atk_base(x1, adj, s1, e1, h1_ref)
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
            ccf1, ccl1, _ = env.combat_features(1)
            cmb_a = combat_decide(combat_net, h1, ccf1, ccl1, sample=False, env=env, side=1)[0]
        _, atk_r = env.step(a0_np, c0_np, act_np, g2_def=g2_d, g2_atk=g2_a, combat_def=cmb_d, combat_atk=cmb_a)
        zeros_cf = torch.zeros((n1 * B, 12))
        zeros_cp = torch.zeros((n1 * B, 1), dtype=torch.long)
        zeros_co = torch.zeros(n1 * B)
        hist.append((x1, s1, e1, m1, pick, chosen, o1.value, alive, torch.as_tensor(atk_r),
                     r1.fused, r1.g, act_idx, zeros_cf, zeros_cp, zeros_co, bonus))
    x, s, e, m, p, o, v, al, rw, rf, rg, ai, cf, cp, co, bonus = map(torch.stack, zip(*hist))
    adv, ret = gae(rw, v, al, 0.996 ** (env.dt / 1.5), 0.97 ** (env.dt / 1.5))
    return adj, (env.steps.repeat(n1), (x, s, e, m, p, o, adv, ret, rf, rg, ai, cf, cp, co, bonus))


def make_opt(net, lr=4e-4, cmd_head=None):
    actor, critic = [], []
    for name, p in net.named_parameters():
        (critic if name.startswith(("critic.", "value.")) else actor).append(p)
    groups = [dict(params=actor, lr=lr), dict(params=critic, lr=lr * 4.0)]
    if cmd_head is not None:
        groups.append(dict(params=list(cmd_head.parameters()), lr=lr * 3.0))
    return torch.optim.Adam(groups, eps=1e-5), actor, critic


def fine_tune_g2(g2_base, def_net, def_cmd, atk_net, train_maps, val_maps, hold_maps, rng, seed, rounds=12, batch=32, tactics=None, *, combat_net):
    """Unfreeze and PPO fine-tune G2 4 specialist heads (space/cooperation/state/interaction) on detached G1 latents."""
    g2_net = deepcopy(g2_base).float()
    for p in g2_net.parameters():
        p.requires_grad_(True)
    opt = torch.optim.Adam(g2_net.parameters(), lr=8e-4, eps=1e-5)

    def _score_g2(gn, maps, b_sz, sd):
        sc_m = eval_5v5(maps, def_net, def_cmd, atk_net, b_sz, sd, "neural", gn, gn, tactics, tactics,
                        combat_def_net=combat_net, combat_atk_net=combat_net)
        sc_h = eval_5v5(maps, def_net, def_cmd, None, max(12, b_sz // 2), sd + 50, "rush_breach", gn, None, tactics, tactics,
                        combat_def_net=combat_net)
        sc_g = eval_5v5(maps, def_net, def_cmd, None, max(12, b_sz // 2), sd + 60, "grenade_siege", gn, None, tactics, tactics,
                        combat_def_net=combat_net)
        return 0.40 * (sc_m["defWinRate"] + sc_m["atkWinRate"]) + 0.30 * sc_h["defWinRate"] + 0.30 * sc_g["defWinRate"]

    best_sc = _score_g2(g2_net, val_maps, 16, 68000)
    best_state = deepcopy(g2_net.state_dict())
    clr_sum, dd_sum, sp_tot = 0.0, 0.0, 0
    coop_sum, coop_tot = 0, 0
    for r_i in range(1, rounds + 1):
        mp = train_maps[int(rng.integers(len(train_maps)))]
        arch = "neural" if r_i % 3 != 0 else HUMAN_ARCHETYPES[int(rng.integers(len(HUMAN_ARCHETYPES)))]
        n0, n1 = sample_roster(rng)
        b_ep = max(12, int(batch * 5 / max(n0, n1)))
        env = Arena5v5(mp, b_ep, seed + r_i, atk_archetype=arch, tactics0=tactics, tactics1=tactics,
                       n0=n0, n1=n1, sparring=r_i % 4 != 0)
        adj = torch.as_tensor(mp.adj, dtype=torch.float32)
        h0 = torch.zeros((n0 * b_ep, 64))
        h1 = torch.zeros((n1 * b_ep, 64))
        r0_idx = torch.arange(n0 * b_ep)
        r1_idx = torch.arange(n1 * b_ep)
        lead_rows = torch.arange(0, n0 * b_ep, n0)
        hist = []
        with torch.no_grad():
            while env.live.any():
                alive = torch.as_tensor(env.live.repeat(n0))
                obs0 = env.observe_defender()
                x0, s0, e0, m0 = tensors(obs0, "cpu")
                o0 = def_net(x0, adj, s0, e0, h0)
                h0 = next_memory(h0, o0.hidden, s0, m0)
                a0 = patrol_decide(env, 0, o0.scores, x0, s0, m0)
                a0_np = a0.numpy()
                g0_node = o0.g[r0_idx, a0]
                lead_act = a0[lead_rows]
                cf = torch.as_tensor(env.defender_cmd_features(lead_act.numpy()), dtype=torch.float32)
                c0 = def_cmd(o0.fused[lead_rows], o0.g[lead_rows, lead_act], cf).argmax(1).numpy()
                g2_d, (old_lp, a_sp, a_co, a_st, a_in, a_br), feats = g2_decide(
                    g2_net, o0.fused, g0_node, obs0, a0_np, sample=True, env=env, side=0)
                al_np = (m0.any(1) | s0[:, 0].bool()).numpy()
                if al_np.any():
                    picked_sl = g2_d["slot"][al_np]
                    picked_rm = a0_np[al_np]
                    clr_sum += float(mp.pt_clear[picked_rm, picked_sl].sum())
                    dd_sum += float(mp.pt_door_dist[picked_rm, picked_sl].sum())
                    sp_tot += int(al_np.sum())
                    coop_sum += int((g2_d["claim"][al_np] > 0.5).sum())
                    coop_tot += int(al_np.sum())
                if arch == "neural":
                    obs1 = env.observe_attacker()
                    x1, s1, e1, m1 = tensors(obs1, "cpu")
                    o1 = atk_net(x1, adj, s1, e1, h1)
                    h1 = next_memory(h1, o1.hidden, s1, m1)
                    a1 = patrol_decide(env, 1, o1.scores, x1, s1, m1)
                    a1_np = a1.numpy()
                    g2_a, _, _ = g2_decide(g2_net, o1.fused, o1.g[r1_idx, a1], obs1, a1_np, sample=False, env=env, side=1)
                else:
                    a1_np, g2_a = None, None
                cf0, cl0, _ = env.combat_features(0)
                cmb_d = combat_decide(combat_net, h0, cf0, cl0, env=env, side=0)[0]
                cmb_a = None
                if arch == "neural":
                    cf1, cl1, _ = env.combat_features(1)
                    cmb_a = combat_decide(combat_net, h1, cf1, cl1, env=env, side=1)[0]
                dr, _ = env.step(a0_np, c0, a1_np, g2_def=g2_d, g2_atk=g2_a, combat_def=cmb_d, combat_atk=cmb_a)
                hist.append((o0.fused, g0_node, feats[0], feats[1], feats[2], feats[3], feats[4], feats[5],
                             old_lp, a_sp, a_co, a_st, a_in, a_br, o0.value, alive, torch.as_tensor(dr), torch.from_numpy(al_np)))
        fu, gn_t, fsp, fspm, fco, fst, fin, fbr, olp, asp, aco, ast, ain, abr, val, al, rw, acting = map(torch.stack, zip(*hist))
        adv, _ = gae(rw, val, al, 0.996 ** (env.dt / 1.5), 0.97 ** (env.dt / 1.5))
        mask = (al & acting).reshape(-1)
        if not mask.any():
            continue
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
            sc = _score_g2(g2_net, val_maps, 16, 68000)
            if sc > best_sc:
                best_sc, best_state = sc, deepcopy(g2_net.state_dict())
    g2_net.load_state_dict(best_state)
    old_hold = _score_g2(g2_base, hold_maps, 24, 76000)
    new_hold = _score_g2(g2_net, hold_maps, 24, 76000)
    g2_stats = dict(
        meanClear=round(clr_sum / max(1, sp_tot), 3),
        meanDoorPx=round(dd_sum / max(1, sp_tot), 1),
        coopRate=round(float(coop_sum) / max(1, coop_tot), 3),
    )
    return g2_net, old_hold, new_hold, g2_stats


def fine_tune_cmd(cmd_base, def_net, atk_net, g2_net, combat_net, train_maps, val_maps, hold_maps,
                  rng, seed, rounds=10, batch=32, tactics=None, replays=None):
    """Standalone PPO fine-tuning for 4-action CommandHead with entropy bonus to prevent Hold/Push collapse."""
    cmd_net = deepcopy(cmd_base).float()
    for p in cmd_net.parameters():
        p.requires_grad_(True)
    opt = torch.optim.Adam(cmd_net.parameters(), lr=1.5e-3, eps=1e-5)

    def _score_cmd(cn, maps, b_sz, sd):
        sc_m = eval_5v5(maps, def_net, cn, atk_net, b_sz, sd, "neural", g2_net, g2_net, tactics, tactics,
                        combat_def_net=combat_net, combat_atk_net=combat_net)
        sc_r = eval_5v5(maps, def_net, cn, None, max(10, b_sz // 2), sd + 40, "rush_breach", g2_net, None,
                        tactics, tactics, combat_def_net=combat_net)
        sc_g = eval_5v5(maps, def_net, cn, None, max(10, b_sz // 2), sd + 50, "grenade_siege", g2_net, None,
                        tactics, tactics, combat_def_net=combat_net)
        return 0.40 * sc_m["defWinRate"] + 0.30 * sc_r["defWinRate"] + 0.30 * sc_g["defWinRate"]

    best_sc = _score_cmd(cmd_net, val_maps, 16, 68200)
    best_state = deepcopy(cmd_net.state_dict())
    act_counts = np.zeros(4, dtype=np.int64)
    for r_i in range(1, rounds + 1):
        mp = train_maps[int(rng.integers(len(train_maps)))]
        arch = "neural" if r_i % 2 == 0 else HUMAN_ARCHETYPES[int(rng.integers(len(HUMAN_ARCHETYPES)))]
        n0, n1 = sample_roster(rng)
        b_ep = max(12, int(batch * 5 / max(n0, n1)))
        env = Arena5v5(mp, b_ep, seed + r_i, atk_archetype=arch, tactics0=tactics, tactics1=tactics,
                       n0=n0, n1=n1, replays=replays, sparring=r_i % 4 != 0)
        adj = torch.as_tensor(mp.adj, dtype=torch.float32)
        h0 = torch.zeros((n0 * b_ep, 64))
        h1 = torch.zeros((n1 * b_ep, 64))
        r0_idx = torch.arange(n0 * b_ep)
        r1_idx = torch.arange(n1 * b_ep)
        lead_rows = torch.arange(0, n0 * b_ep, n0)
        hist = []
        with torch.no_grad():
            while env.live.any():
                alive_l = torch.as_tensor(env.live)
                obs0 = env.observe_defender()
                x0, s0, e0, m0 = tensors(obs0, "cpu")
                o0 = def_net(x0, adj, s0, e0, h0)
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
                cf0, cl0, _ = env.combat_features(0)
                cmb_d = combat_decide(combat_net, h0, cf0, cl0, sample=False, env=env, side=0)[0]
                if arch == "neural":
                    obs1 = env.observe_attacker()
                    x1, s1, e1, m1 = tensors(obs1, "cpu")
                    o1 = atk_net(x1, adj, s1, e1, h1)
                    h1 = next_memory(h1, o1.hidden, s1, m1)
                    a1 = patrol_decide(env, 1, o1.scores, x1, s1, m1)
                    a1_np = a1.numpy()
                    g2_a = g2_decide(g2_net, o1.fused, o1.g[r1_idx, a1], obs1, a1_np, sample=False, env=env, side=1)[0]
                    cf1, cl1, _ = env.combat_features(1)
                    cmb_a = combat_decide(combat_net, h1, cf1, cl1, sample=False, env=env, side=1)[0]
                else:
                    a1_np, g2_a, cmb_a = None, None, None
                dr, _ = env.step(a0_np, c0, a1_np, g2_def=g2_d, g2_atk=g2_a, combat_def=cmb_d, combat_atk=cmb_a)
                dr_l = torch.as_tensor(dr.reshape(b_ep, n0).mean(axis=1), dtype=torch.float32)
                hist.append((lf, lg, cf, cpick, c_old, o0.value[lead_rows], alive_l, dr_l))
        lf_s, lg_s, cf_s, cp_s, co_s, val_s, al_s, rw_s = map(torch.stack, zip(*hist))
        adv, _ = gae(rw_s, val_s, al_s, 0.996 ** (env.dt / 1.5), 0.97 ** (env.dt / 1.5))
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
            sc = _score_cmd(cmd_net, val_maps, 16, 68200)
            if sc > best_sc:
                best_sc, best_state = sc, deepcopy(cmd_net.state_dict())
    cmd_net.load_state_dict(best_state)
    old_hold = _score_cmd(cmd_base, hold_maps, 24, 76200)
    new_hold = _score_cmd(cmd_net, hold_maps, 24, 76200)
    tot_c = max(1, int(act_counts.sum()))
    dist = [round(float(act_counts[i]) / tot_c, 3) for i in range(4)]
    return cmd_net, old_hold, new_hold, dist


def fine_tune_combat(combat_base, def_net, def_cmd, atk_net, g2_net, train_maps, val_maps, hold_maps,
                     rng, seed, rounds=16, batch=32, tactics=None, replays=None):
    """PPO-train the 6-action CombatHead (ShootHold/Push/Cover/Frag/Smoke/Suppress) under 1.0s throw-stun physics."""
    c_net = deepcopy(combat_base).float()
    for p in c_net.parameters():
        p.requires_grad_(True)
    opt = torch.optim.Adam(c_net.parameters(), lr=1.2e-3, eps=1e-5)

    def _score_c(cn, maps, b_sz, sd):
        sc_m = eval_5v5(maps, def_net, def_cmd, atk_net, b_sz, sd, "neural", g2_net, g2_net, tactics, tactics,
                        combat_def_net=cn, combat_atk_net=combat_base)
        sc_a = eval_5v5(maps, def_net, def_cmd, None, max(12, b_sz // 2), sd + 40, "airlock_bait", g2_net, None,
                        tactics, tactics, combat_def_net=cn)
        sc_s = eval_5v5(maps, def_net, def_cmd, None, max(12, b_sz // 2), sd + 50, "smoke_kite", g2_net, None,
                        tactics, tactics, combat_def_net=cn)
        sc_g = eval_5v5(maps, def_net, def_cmd, None, max(12, b_sz // 2), sd + 60, "grenade_siege", g2_net, None,
                        tactics, tactics, combat_def_net=cn)
        return 0.35 * sc_m["defWinRate"] + 0.25 * sc_a["defWinRate"] + 0.20 * sc_s["defWinRate"] + 0.20 * sc_g["defWinRate"]

    best_sc = _score_c(c_net, val_maps, 16, 68500)
    best_state = deepcopy(c_net.state_dict())
    act_counts = np.zeros(6, dtype=np.int64)
    for r_i in range(1, rounds + 1):
        mp = train_maps[int(rng.integers(len(train_maps)))]
        u = rng.random()
        if u < 0.35:
            arch = "neural"
        elif replays and u < 0.50:
            arch = "player_replay"
        else:
            arch = HUMAN_ARCHETYPES[int(rng.integers(len(HUMAN_ARCHETYPES)))]
        n0, n1 = sample_roster(rng)
        b_ep = max(12, int(batch * 5 / max(n0, n1)))
        env = Arena5v5(mp, b_ep, seed + r_i, atk_archetype=arch, tactics0=tactics, tactics1=tactics,
                       n0=n0, n1=n1, replays=replays, sparring=r_i % 4 != 0)
        adj = torch.as_tensor(mp.adj, dtype=torch.float32)
        h0 = torch.zeros((n0 * b_ep, 64))
        h1 = torch.zeros((n1 * b_ep, 64))
        r0_idx = torch.arange(n0 * b_ep)
        r1_idx = torch.arange(n1 * b_ep)
        lead_rows = torch.arange(0, n0 * b_ep, n0)
        hist = []
        with torch.no_grad():
            while env.live.any():
                alive = torch.as_tensor(env.live.repeat(n0))
                obs0 = env.observe_defender()
                x0, s0, e0, m0 = tensors(obs0, "cpu")
                o0 = def_net(x0, adj, s0, e0, h0)
                h0 = next_memory(h0, o0.hidden, s0, m0)
                a0 = patrol_decide(env, 0, o0.scores, x0, s0, m0)
                a0_np = a0.numpy()
                lead_act = a0[lead_rows]
                cf = torch.as_tensor(env.defender_cmd_features(lead_act.numpy()), dtype=torch.float32)
                c0 = def_cmd(o0.fused[lead_rows], o0.g[lead_rows, lead_act], cf).argmax(1).numpy()
                g2_d, _, _ = g2_decide(g2_net, o0.fused, o0.g[r0_idx, a0], obs0, a0_np, sample=False, env=env, side=0)
                cf0, cl0, ca0 = env.combat_features(0)
                cmb_d, (old_lp, pick), ft0, lg0 = combat_decide(c_net, h0, cf0, cl0, sample=True)
                if ca0.any():
                    for a_id in cmb_d[ca0]:
                        act_counts[int(a_id)] += 1
                if arch == "neural":
                    obs1 = env.observe_attacker()
                    x1, s1, e1, m1 = tensors(obs1, "cpu")
                    o1 = atk_net(x1, adj, s1, e1, h1)
                    h1 = next_memory(h1, o1.hidden, s1, m1)
                    a1 = patrol_decide(env, 1, o1.scores, x1, s1, m1)
                    a1_np = a1.numpy()
                    g2_a, _, _ = g2_decide(g2_net, o1.fused, o1.g[r1_idx, a1], obs1, a1_np, sample=False, env=env, side=1)
                    cf1, cl1, _ = env.combat_features(1)
                    cmb_a, _, _, _ = combat_decide(combat_base, h1, cf1, cl1, sample=False, env=env, side=1)
                else:
                    a1_np, g2_a, cmb_a = None, None, None
                dr, _ = env.step(a0_np, c0, a1_np, g2_def=g2_d, g2_atk=g2_a, combat_def=cmb_d, combat_atk=cmb_a)
                hist.append((h0, ft0, lg0, old_lp, pick, torch.as_tensor(ca0, dtype=torch.bool),
                             o0.value, alive, torch.as_tensor(dr)))
        hh, ft, lg, olp, pk, act_m, val, al, rw = map(torch.stack, zip(*hist))
        adv, _ = gae(rw, val, al, 0.996 ** (env.dt / 1.5), 0.97 ** (env.dt / 1.5))
        mask = (al & act_m).reshape(-1)
        if int(mask.sum()) >= 16:
            hh_m, ft_m, lg_m = hh.reshape(-1, 64)[mask], ft.reshape(-1, 18)[mask], lg.reshape(-1, 6)[mask]
            olp_m, pk_m, adv_m = olp.reshape(-1)[mask], pk.reshape(-1)[mask], adv.reshape(-1)[mask]
            adv_m = (adv_m - adv_m.mean()) / (adv_m.std() + 1e-6)
            for _ in range(3):
                raw = c_net(hh_m, ft_m).masked_fill(~lg_m, -1e9)
                dist = torch.distributions.Categorical(logits=raw / LEARNER_TEMPERATURE)
                lp = dist.log_prob(pk_m)
                ratio = (lp - olp_m).exp()
                loss = -torch.minimum(ratio * adv_m, ratio.clamp(0.8, 1.2) * adv_m).mean() - 0.022 * dist.entropy().mean()
                opt.zero_grad(set_to_none=True)
                loss.backward()
                clip_grad_norm_(c_net.parameters(), 0.5)
                opt.step()
                with torch.no_grad():
                    for p in c_net.parameters():
                        p.clamp_(-32, 32)
        if r_i % 8 == 0 or r_i == rounds:
            sc = _score_c(c_net, val_maps, 16, 68500)
            if sc > best_sc:
                best_sc, best_state = sc, deepcopy(c_net.state_dict())
    c_net.load_state_dict(best_state)
    old_hold = _score_c(combat_base, hold_maps, 24, 76500)
    new_hold = _score_c(c_net, hold_maps, 24, 76500)
    tot_a = max(1, int(act_counts.sum()))
    dist_info = {COMBAT_ACTIONS[i]: round(float(act_counts[i]) / tot_a, 3) for i in range(6)}
    return c_net, old_hold, new_hold, dist_info


def evolve_tactics(base_tac: dict, def_net, def_cmd, atk_net, g2_net, val_maps, hold_maps, rng, *, combat_net):
    """Evolutionary Gaussian hill-climbing over the 10 fairness-clamped tactics.json CQB parameters."""
    def _eval_tac(t_cand, maps, b_sz, sd):
        sc_m = eval_5v5(maps, def_net, def_cmd, atk_net, b_sz, sd, "neural", g2_net, g2_net, t_cand, base_tac,
                        combat_def_net=combat_net, combat_atk_net=combat_net)
        sc_h = eval_5v5(maps, def_net, def_cmd, None, max(12, b_sz // 2), sd + 30, "rush_breach", g2_net, None, t_cand, base_tac,
                        combat_def_net=combat_net)
        sc_g = eval_5v5(maps, def_net, def_cmd, None, max(12, b_sz // 2), sd + 40, "grenade_siege", g2_net, None, t_cand, base_tac,
                        combat_def_net=combat_net)
        return 0.45 * sc_m["defWinRate"] + 0.30 * sc_h["defWinRate"] + 0.25 * sc_g["defWinRate"]

    best_val = _eval_tac(base_tac, val_maps, 16, 69000)
    best_cand = dict(base_tac)
    for _ in range(4):
        mut = dict(base_tac)
        for k, (lo, hi) in TACTICS_BOUNDS.items():
            if rng.random() < 0.45:
                mut[k] = float(base_tac[k]) + float(rng.normal(0.0, 0.12 * (hi - lo)))
        mut = clamp_tactics(mut)
        sc = _eval_tac(mut, val_maps, 16, 69000)
        if sc > best_val:
            best_val, best_cand = sc, mut
    old_hold = _eval_tac(base_tac, hold_maps, 24, 77000)
    new_hold = _eval_tac(best_cand, hold_maps, 24, 77000)
    return best_cand, old_hold, new_hold


def train_generation(args):
    torch.set_num_threads(args.threads)
    torch.manual_seed(args.seed)
    rng = np.random.default_rng(args.seed)
    manifest = ensure_league()
    gen = manifest["generation"] + 1
    train_maps, val_maps, hold_maps = library("train"), library("validation"), library("holdout")

    champ_def = next(d for d in manifest["defenders"] if d["id"] == manifest["championDef"])
    champ_atk = next(a for a in manifest["attackers"] if a["id"] == manifest["championAtk"])

    def_base = Policy.load_or_expand((LEAGUE / champ_def["g1"]).read_bytes()).float()
    def_cmd_base = CommandHead.restore((LEAGUE / champ_def["cmd"]).read_bytes()).float()
    atk_base = Policy.load_or_expand((LEAGUE / champ_atk["g1"]).read_bytes()).float()
    g2_base = ModuleHeads.restore((LEAGUE / manifest["championG2"]).read_bytes()).float()
    tac_base = clamp_tactics(json.loads((LEAGUE / manifest["championTactics"]).read_text()))
    combat_base = CombatHead.restore((LEAGUE / manifest["championCombat"]).read_bytes()).float()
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
    replays = load_player_replays()
    print(f"=== SELF-PLAY GEN {gen} (champDef={champ_def['id']}, champAtk={champ_atk['id']}, anchor={args.anchor}, replays={len(replays)}) ===", flush=True)
    print(f"PFSP atk anchors: {[(a['id'], round(float(p), 3)) for a, p in zip(atk_anchors, pfsp_atk_p)]}", flush=True)
    print(f"PFSP def anchors: {[(d['id'], round(float(p), 3)) for d, p in zip(def_anchors, pfsp_def_p)]}", flush=True)

    # 1. Left-Foot: Train Defender (full-roster shared-weight + G2 + CombatHead + Tactics co-adaptation)
    def _val_def():
        sc_m = eval_5v5(val_maps, def_net, def_cmd, atk_net, 16, 61000, "neural",
                        g2_base, g2_base, tac_base, tac_base, combat_def_net=combat_base, combat_atk_net=combat_base)
        hum_w = float(np.mean([eval_5v5(val_maps, def_net, def_cmd, None, 6, 61500 + i * 10, a,
                                        g2_base, None, tac_base, tac_base, combat_def_net=combat_base)["defWinRate"]
                               for i, a in enumerate(HUMAN_ARCHETYPES)]))
        return 0.5 * sc_m["defWinRate"] + 0.5 * hum_w, sc_m, hum_w

    best_d_score, sc0_d, hum0_d = _val_def()
    best_d_state, best_c_state = deepcopy(def_net.state_dict()), deepcopy(def_cmd.state_dict())
    print(f"[Def r=0/{args.rounds}] vsMirror defW={sc0_d['defWinRate']:.3f} to={sc0_d['timeoutRate']:.3f} | vsHumans8 defW={hum0_d:.3f} (base={best_d_score:.3f})", flush=True)
    eval_every = max(1, args.rounds // 3)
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
        env = Arena5v5(mp, b_ep, args.seed + 1000 * gen + r_i, atk_archetype=arch,
                       tactics0=tac_base, tactics1=tac_base, n0=n0, n1=n1, replays=replays, sparring=r_i % 4 != 0)
        adj, traj = collect_defender(env, def_net, def_base, def_cmd, opp_a, g2_net=g2_base, combat_net=combat_base)
        ppo_update(def_net, def_base, opt_d, act_d, crt_d, adj, traj, anchor=args.anchor, cmd_head=def_cmd,
                   critic_only=(r_i <= args.warmup))
        if r_i > args.warmup and (r_i % eval_every == 0 or r_i == args.rounds):
            val_sc, sc_m, hum_w = _val_def()
            if val_sc > best_d_score:
                best_d_score, best_d_state, best_c_state = val_sc, deepcopy(def_net.state_dict()), deepcopy(def_cmd.state_dict())
            print(f"[Def r={r_i}/{args.rounds}] vsMirror defW={sc_m['defWinRate']:.3f} to={sc_m['timeoutRate']:.3f} | vsHumans8 defW={hum_w:.3f} (best={best_d_score:.3f})", flush=True)
    def_net.load_state_dict(best_d_state)
    def_cmd.load_state_dict(best_c_state)

    # 2. Right-Foot: Train Attacker (full-roster shared-weight + G2 + CombatHead + Tactics co-adaptation)
    def _val_atk():
        sc_m = eval_5v5(val_maps, def_net, def_cmd, atk_net, 16, 62000, "neural",
                        g2_base, g2_base, tac_base, tac_base, combat_def_net=combat_base, combat_atk_net=combat_base)
        sc_r = eval_5v5(val_maps, None, None, atk_net, 16, 62500, "neural",
                        None, g2_base, tac_base, tac_base, combat_def_net=None, combat_atk_net=combat_base)
        return 0.55 * sc_m["atkWinRate"] + 0.45 * sc_r["atkWinRate"], sc_m, sc_r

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
        env = Arena5v5(mp, b_ep, args.seed + 2000 * gen + r_i, atk_archetype="neural",
                       tactics0=tac_base, tactics1=tac_base, n0=n0, n1=n1, sparring=r_i % 4 != 0)
        adj, traj = collect_attacker(env, atk_net, atk_base, opp_d, opp_c, g2_net=g2_base, combat_net=combat_base)
        ppo_update(atk_net, atk_base, opt_a, act_a, crt_a, adj, traj, anchor=args.anchor,
                   critic_only=(r_i <= args.warmup))
        if r_i > args.warmup and (r_i % eval_every == 0 or r_i == args.rounds):
            val_sc, sc_m, sc_r = _val_atk()
            if val_sc > best_a_score:
                best_a_score, best_a_state = val_sc, deepcopy(atk_net.state_dict())
            print(f"[Atk r={r_i}/{args.rounds}] vsMirror atkW={sc_m['atkWinRate']:.3f} to={sc_m['timeoutRate']:.3f} | vsRuleDef atkW={sc_r['atkWinRate']:.3f} (best={best_a_score:.3f})", flush=True)
    atk_net.load_state_dict(best_a_state)

    # 3. Export candidates + verify binary64 parity & G2 alignment
    RUNS.mkdir(exist_ok=True)
    cand_def_g1 = RUNS / f"sp_gen{gen}_def_g1.json"
    cand_def_cmd = RUNS / f"sp_gen{gen}_def_cmd.json"
    cand_atk_g1 = RUNS / f"sp_gen{gen}_atk_g1.json"
    save(def_net, cand_def_g1, Policy)
    save(def_cmd, cand_def_cmd, CommandHead)
    save(atk_net, cand_atk_g1, Policy)

    chk_d = check_model(cand_def_g1, "sector")
    chk_a = check_model(cand_atk_g1, "hunt")
    g2_d = g2_alignment(Policy.restore(cand_def_g1.read_bytes()), def_base, val_maps[0], 73000, mode="sector", g2_path=LEAGUE / manifest["championG2"])
    g2_a = g2_alignment(Policy.restore(cand_atk_g1.read_bytes()), atk_base, val_maps[0], 73001, g2_path=LEAGUE / manifest["championG2"])

    # 4. Full-League Anti-Forgetting Holdout Exam (full-stack G2+CombatHead+Tactics, reduced exam overhead)
    def score_defender(dn, dc):
        per_atk = {}
        raw_atk = {}
        for i, (aid, anet) in enumerate(hist_atks):
            sc = eval_5v5(hold_maps, dn, dc, anet, 24, 74000 + 50 * i, "neural",
                          g2_base, g2_base, tac_base, tac_base, combat_def_net=combat_base, combat_atk_net=combat_base)
            per_atk[aid] = sc["defWinRate"]
            raw_atk[aid] = sc
        league_mean = float(np.mean(list(per_atk.values())))
        vs_atkn = eval_5v5(hold_maps, dn, dc, atk_net, 24, 74500, "neural",
                           g2_base, g2_base, tac_base, tac_base, combat_def_net=combat_base, combat_atk_net=combat_base)
        humans = [eval_5v5(hold_maps, dn, dc, None, 8, 74600 + i * 10, arch,
                           g2_base, None, tac_base, tac_base, combat_def_net=combat_base)
                  for i, arch in enumerate(HUMAN_ARCHETYPES)]
        if replays:
            humans.append(eval_5v5(hold_maps, dn, dc, None, 12, 74800, "player_replay",
                                   g2_base, None, tac_base, tac_base, replays=replays, combat_def_net=combat_base))
        hum_wr = float(np.mean([h["defWinRate"] for h in humans]))
        champ_sc = raw_atk.get(champ_atk["id"], next(iter(raw_atk.values())))
        return dict(
            leagueMean=league_mean, perAtk=per_atk, vsNewAtk=vs_atkn["defWinRate"], vsHumans=hum_wr,
            avgAlive=champ_sc["defAlive"], haz=champ_sc["haz0"],
            composite=0.40 * league_mean + 0.25 * vs_atkn["defWinRate"] + 0.35 * hum_wr,
        ), raw_atk, vs_atkn

    def score_attacker(an):
        per_def = {}
        raw_def = {}
        for i, (did, dnet, dcmd) in enumerate(hist_defs):
            sc = eval_5v5(hold_maps, dnet, dcmd, an, 24, 75000 + 50 * i, "neural",
                          g2_base, g2_base, tac_base, tac_base, combat_def_net=combat_base, combat_atk_net=combat_base)
            per_def[did] = sc["atkWinRate"]
            raw_def[did] = sc
        league_mean = float(np.mean(list(per_def.values())))
        vs_defn = eval_5v5(hold_maps, def_net, def_cmd, an, 24, 75500, "neural",
                           g2_base, g2_base, tac_base, tac_base, combat_def_net=combat_base, combat_atk_net=combat_base)
        vs_rule = eval_5v5(hold_maps, None, None, an, 24, 75600, "neural",
                           None, g2_base, tac_base, tac_base, combat_def_net=None, combat_atk_net=combat_base)
        champ_sc = raw_def.get(champ_def["id"], next(iter(raw_def.values())))
        return dict(
            leagueMean=league_mean, perDef=per_def, vsNewDef=vs_defn["atkWinRate"], vsRuleDef=vs_rule["atkWinRate"],
            avgAlive=champ_sc["atkAlive"], haz=champ_sc["haz1"],
            composite=0.45 * league_mean + 0.25 * vs_defn["atkWinRate"] + 0.30 * vs_rule["atkWinRate"],
        ), raw_def, vs_defn

    old_d_sc, old_d_raw, _ = score_defender(def_base, def_cmd_base)
    new_d_sc, new_d_raw, new_d_vs_new_a = score_defender(def_net, def_cmd)
    old_a_sc, old_a_raw, _ = score_attacker(atk_base)
    new_a_sc, new_a_raw, _ = score_attacker(atk_net)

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
                and g2_d["fusedCos"] >= 0.90):
            promoted_def_id = f"def_gen{gen}"
            dg1 = LEAGUE / f"{promoted_def_id}_g1.json"
            dcmd = LEAGUE / f"{promoted_def_id}_cmd.json"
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
                and g2_a["fusedCos"] >= 0.90):
            promoted_atk_id = f"atk_gen{gen}"
            ag1 = LEAGUE / f"{promoted_atk_id}_g1.json"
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
            def_cmd_base, eff_def_net, eff_atk_net, g2_base, combat_base, train_maps, val_maps, hold_maps,
            rng, args.seed + 2500 * gen, rounds=10, batch=32, tactics=tac_base, replays=replays,
        )
        cand_cmd_path = RUNS / f"sp_gen{gen}_cmd.json"
        save(cmd_cand, cand_cmd_path, CommandHead)
        CommandHead.restore(cand_cmd_path.read_bytes())
        if args.promote and cmd_new_sc > cmd_old_sc:
            promoted_cmd_name = f"def_cmd_gen{gen}.json"
            (LEAGUE / promoted_cmd_name).write_bytes(cand_cmd_path.read_bytes())
            champ_entry = next(d for d in manifest["defenders"] if d["id"] == manifest["championDef"])
            champ_entry["cmd"] = promoted_cmd_name
            eff_def_cmd = cmd_cand
        cmd_info = dict(old=round(cmd_old_sc, 4), cand=round(cmd_new_sc, 4), promoted=promoted_cmd_name, dist=cmd_dist)

    promoted_g2_name = None
    g2_info = None
    if getattr(args, "train_g2", True):
        g2_cand, g2_old_sc, g2_new_sc, g2_stats = fine_tune_g2(
            g2_base, eff_def_net, eff_def_cmd, eff_atk_net, train_maps, val_maps, hold_maps,
            rng, args.seed + 3000 * gen, rounds=14, batch=32, tactics=tac_base, combat_net=combat_base,
        )
        cand_g2_path = RUNS / f"sp_gen{gen}_g2.json"
        save(g2_cand, cand_g2_path, ModuleHeads)
        # Verify canonical binary64 round-trip & strict schema compatibility with C# GuardNeuralModel
        ModuleHeads.restore(cand_g2_path.read_bytes())
        if args.promote and g2_new_sc > g2_old_sc:
            promoted_g2_name = f"g2_gen{gen}.json"
            (LEAGUE / promoted_g2_name).write_bytes(cand_g2_path.read_bytes())
            manifest["championG2"] = promoted_g2_name
            manifest["generation"] = max(manifest["generation"], gen)
        g2_info = dict(old=round(g2_old_sc, 4), cand=round(g2_new_sc, 4), promoted=promoted_g2_name,
                       meanClear=g2_stats["meanClear"], meanDoorPx=g2_stats["meanDoorPx"],
                       coopRate=g2_stats["coopRate"], path=str(cand_g2_path))

    promoted_tac_name = None
    tac_info = None
    eff_g2 = ModuleHeads.restore((LEAGUE / manifest["championG2"]).read_bytes()).float()
    if getattr(args, "evolve_tactics", True):
        tac_cand, tac_old_sc, tac_new_sc = evolve_tactics(
            tac_base, eff_def_net, eff_def_cmd, eff_atk_net, eff_g2, val_maps, hold_maps, rng, combat_net=combat_base,
        )
        cand_tac_path = RUNS / f"sp_gen{gen}_tactics.json"
        cand_tac_path.write_text(json.dumps(tac_cand, indent=2) + "\n")
        if args.promote and tac_new_sc > tac_old_sc:
            promoted_tac_name = f"tactics_gen{gen}.json"
            (LEAGUE / promoted_tac_name).write_text(json.dumps(tac_cand, indent=2) + "\n")
            manifest["championTactics"] = promoted_tac_name
            manifest["generation"] = max(manifest["generation"], gen)
        tac_info = dict(old=round(tac_old_sc, 4), cand=round(tac_new_sc, 4), promoted=promoted_tac_name, params=tac_cand)

    eff_tac = clamp_tactics(json.loads((LEAGUE / manifest["championTactics"]).read_text()))
    promoted_combat_name = None
    combat_info = None
    if getattr(args, "train_combat", True):
        c_cand, c_old_sc, c_new_sc, c_dist = fine_tune_combat(
            combat_base, eff_def_net, eff_def_cmd, eff_atk_net, eff_g2, train_maps, val_maps, hold_maps,
            rng, args.seed + 4000 * gen, rounds=16, batch=32, tactics=eff_tac, replays=replays,
        )
        cand_c_path = RUNS / f"sp_gen{gen}_combat.json"
        save(c_cand, cand_c_path, CombatHead)
        CombatHead.restore(cand_c_path.read_bytes())
        if args.promote and (c_new_sc > c_old_sc or manifest["championCombat"] == "combat_gen0.json"):
            promoted_combat_name = f"combat_gen{gen}.json"
            (LEAGUE / promoted_combat_name).write_bytes(cand_c_path.read_bytes())
            manifest["championCombat"] = promoted_combat_name
            manifest["generation"] = max(manifest["generation"], gen)
        combat_info = dict(old=round(c_old_sc, 4), cand=round(c_new_sc, 4), promoted=promoted_combat_name,
                           dist=c_dist, path=str(cand_c_path))

    eff_combat = CombatHead.restore((LEAGUE / manifest["championCombat"]).read_bytes()).float()
    lo_sc = eval_5v5(hold_maps, eff_def_net, eff_def_cmd, eff_atk_net, 16, 78000, "neural", eff_g2, eff_g2,
                     eff_tac, eff_tac, n0=8, n1=4, combat_def_net=eff_combat, combat_atk_net=eff_combat)
    large_outpost = dict(defWinRate=round(lo_sc["defWinRate"], 4), atkWinRate=round(lo_sc["atkWinRate"], 4),
                         defAlive=round(lo_sc["defAlive"], 2), atkAlive=round(lo_sc["atkAlive"], 2))
    if args.promote:
        manifest["generation"] = gen
    save_manifest(manifest)

    def _fmt(d):
        return {k: (round(v, 4) if isinstance(v, float) else {kk: round(vv, 4) for kk, vv in v.items()}) for k, v in d.items()}

    report = dict(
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
    (RUNS / f"sp_gen{gen}_report.json").write_text(json.dumps(report, indent=2) + "\n")
    print("\n=== FULL-LEAGUE ANTI-FORGETTING HOLDOUT GATE ===")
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
    train_generation(p.parse_args())


if __name__ == "__main__":
    main()
