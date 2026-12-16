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

from eval_sim import RUNS, check_model, decode, g2_alignment, logits, tensors
from graph_torch import CommandHead, Policy
from ppo_train import gae, save
from selfplay_env import Arena5v5, HUMAN_ARCHETYPES
from sim_env import ROOT, library

LEAGUE = ROOT / "league"
WEIGHTS = ROOT.parents[1] / ".AssemblyCSharpSource/DDACsSource/SharedProject/SharedSource/EnemyAI/Weights"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ensure_league():
    LEAGUE.mkdir(exist_ok=True)
    mf = LEAGUE / "manifest.json"
    if mf.is_file():
        return json.loads(mf.read_text())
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
        defenders=[dict(id="def_gen0", gen=0, elo=1000.0, g1=def_g1.name, cmd=def_cmd.name, sha256=sha256_file(def_g1))],
        attackers=[dict(id="atk_gen0", gen=0, elo=1000.0, g1=atk_g1.name, sha256=sha256_file(atk_g1))],
    )
    mf.write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def save_manifest(manifest):
    (LEAGUE / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


@torch.no_grad()
def eval_5v5(layouts, def_net, def_cmd, atk_net, batch, seed, atk_archetype="neural"):
    wins_d = wins_a = timeouts = total = 0
    alive_d = alive_a = steps_sum = ow0 = ow1 = haz0 = haz1 = 0.0
    for idx, m in enumerate(layouts):
        env = Arena5v5(m, batch, seed + 100 * idx, atk_archetype=atk_archetype)
        adj = torch.as_tensor(m.adj, dtype=torch.float32)
        h0 = torch.zeros((batch, 64))
        h1 = torch.zeros((2 * batch, 64))
        while env.live.any():
            if def_net is not None:
                x0, s0, e0, m0 = tensors(env.observe_defender(), "cpu")
                o0 = def_net(x0, adj, s0, e0, h0)
                h0 = o0.hidden
                a0 = decode(logits(o0.scores, x0, m0).argmax(1), x0)
                a0_np = a0.numpy()
                if def_cmd is not None:
                    cf = torch.as_tensor(env.defender_cmd_features(a0_np), dtype=torch.float32)
                    c0 = def_cmd(o0.fused, o0.g[torch.arange(batch), a0], cf).argmax(1).numpy()
                else:
                    c0 = None
            else:
                # Rule defender: stay near core or chase confirmed clue
                a0_np = np.where((env.clue[0] >= 0) & env.confirmed[0], env.clue[0], env.core)
                c0 = None

            if atk_archetype == "neural" and atk_net is not None:
                x1, s1, e1, m1 = tensors(env.observe_attacker(), "cpu")
                o1 = atk_net(x1, adj, s1, e1, h1)
                h1 = o1.hidden
                a1_np = decode(logits(o1.scores, x1, m1).argmax(1), x1).numpy()
            else:
                a1_np = None
            env.step(a0_np, c0, a1_np)
        total += batch
        wins_d += env.metrics["defWins"]
        wins_a += env.metrics["atkWins"]
        timeouts += env.metrics["timeouts"]
        alive_d += env.metrics["defAlive"] * batch
        alive_a += env.metrics["atkAlive"] * batch
        steps_sum += float(env.steps.sum())
        ow0 += env.metrics["owCross0"]
        ow1 += env.metrics["owCross1"]
        haz0 += env.metrics["haz0"]
        haz1 += env.metrics["haz1"]
    return dict(
        games=total, defWinRate=wins_d / total, atkWinRate=wins_a / total, timeoutRate=timeouts / total,
        defAlive=alive_d / total, atkAlive=alive_a / total,
        owCross0=ow0 / max(1.0, steps_sum), owCross1=ow1 / max(1.0, steps_sum),
        haz0=haz0 / max(1.0, steps_sum), haz1=haz1 / max(1.0, steps_sum),
    )


def ppo_update(net, base, opt, actor_params, critic_params, adj, traj, epochs=3, anchor=0.6, clip=0.2,
               ent_coef=0.005, cmd_head=None, cmd_ent=0.015, critic_only=False):
    lengths, data = traj
    rng = np.random.default_rng(1337)
    for _ in range(epochs):
        for ids in np.array_split(rng.permutation(len(lengths)), 2):
            ids = ids[np.argsort(-lengths[ids])]
            sizes = np.bincount(lengths[ids])[::-1].cumsum()[::-1][1:]
            index = torch.as_tensor(ids)
            x, s, e, mask, pick, old, adv, target, rf, rg, act_idx, cfeat, cpick, cold = [z.index_select(1, index) for z in data]
            h = torch.zeros((len(ids), 64))
            pol, ent, act_m, cpol, cent, cmask, err, anc = [], [], [], [], [], [], [], []
            for t, n in enumerate(sizes):
                out = net(x[t, :n], adj, s[t, :n], e[t, :n], h[:n])
                h = out.hidden
                v = net.value(torch.tanh(net.critic(out.fused.detach()))).flatten()
                err.append((v - target[t, :n]).square())
                if critic_only:
                    continue
                if anchor > 0:
                    anc.append((out.fused - rf[t, :n]).square().mean() + (out.g - rg[t, :n]).square().mean())
                lp = logits(out.scores, x[t, :n], mask[t, :n]).log_softmax(1)
                logp = lp.gather(1, pick[t, :n]).flatten()
                old_lp = old[t, :n]
                ent_t = -(lp.exp() * lp.masked_fill(torch.isinf(lp), 0.0)).sum(1) * ent_coef
                acting = (e[t, :n, 0] > 0).float()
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
def collect_defender(env, def_net, def_base, def_cmd, opp_atk_net):
    adj = torch.as_tensor(env.map.adj, dtype=torch.float32)
    B = env.b
    h0 = torch.zeros((B, 64))
    h0_ref = torch.zeros((B, 64))
    h1 = torch.zeros((2 * B, 64))
    hist = []
    while env.live.any():
        alive = torch.as_tensor(env.live.copy())
        x0, s0, e0, m0 = tensors(env.observe_defender(), "cpu")
        o0 = def_net(x0, adj, s0, e0, h0)
        h0 = o0.hidden
        r0 = def_base(x0, adj, s0, e0, h0_ref)
        h0_ref = r0.hidden
        lp = logits(o0.scores, x0, m0).log_softmax(1)
        pick = torch.multinomial(lp.exp(), 1)
        chosen = lp.gather(1, pick).flatten()
        act_idx = decode(pick.flatten(), x0)
        act_np = act_idx.numpy()
        cfeat = torch.as_tensor(env.defender_cmd_features(act_np), dtype=torch.float32)
        clp = def_cmd(o0.fused, o0.g[torch.arange(B), act_idx], cfeat).log_softmax(1)
        cpick = torch.multinomial(clp.exp(), 1)
        cchosen = clp.gather(1, cpick).flatten()
        cmd_np = cpick.flatten().numpy()

        if env.atk_archetype == "neural" and opp_atk_net is not None:
            x1, s1, e1, m1 = tensors(env.observe_attacker(), "cpu")
            o1 = opp_atk_net(x1, adj, s1, e1, h1)
            h1 = o1.hidden
            a1_np = decode(logits(o1.scores, x1, m1).argmax(1), x1).numpy()
        else:
            a1_np = None
        def_r, _ = env.step(act_np, cmd_np, a1_np)
        hist.append((x0, s0, e0, m0, pick, chosen, o0.value, alive, torch.as_tensor(def_r),
                     r0.fused, r0.g, act_idx, cfeat, cpick, cchosen))
    x, s, e, m, p, o, v, al, rw, rf, rg, ai, cf, cp, co = map(torch.stack, zip(*hist))
    adv, ret = gae(rw, v, al, 0.996, 0.97)
    return adj, (env.steps.copy(), (x, s, e, m, p, o, adv, ret, rf, rg, ai, cf, cp, co))


@torch.no_grad()
def collect_attacker(env, atk_net, atk_base, opp_def_net, opp_def_cmd):
    adj = torch.as_tensor(env.map.adj, dtype=torch.float32)
    B = env.b
    h0 = torch.zeros((B, 64))
    h1 = torch.zeros((2 * B, 64))
    h1_ref = torch.zeros((2 * B, 64))
    hist = []
    while env.live.any():
        alive = torch.as_tensor(env.live.repeat(2))
        if opp_def_net is not None:
            x0, s0, e0, m0 = tensors(env.observe_defender(), "cpu")
            o0 = opp_def_net(x0, adj, s0, e0, h0)
            h0 = o0.hidden
            a0 = decode(logits(o0.scores, x0, m0).argmax(1), x0)
            a0_np = a0.numpy()
            cf0 = torch.as_tensor(env.defender_cmd_features(a0_np), dtype=torch.float32)
            c0_np = opp_def_cmd(o0.fused, o0.g[torch.arange(B), a0], cf0).argmax(1).numpy() if opp_def_cmd else None
        else:
            a0_np = np.where((env.clue[0] >= 0) & env.confirmed[0], env.clue[0], env.core)
            c0_np = None

        x1, s1, e1, m1 = tensors(env.observe_attacker(), "cpu")
        o1 = atk_net(x1, adj, s1, e1, h1)
        h1 = o1.hidden
        r1 = atk_base(x1, adj, s1, e1, h1_ref)
        h1_ref = r1.hidden
        lp = logits(o1.scores, x1, m1).log_softmax(1)
        pick = torch.multinomial(lp.exp(), 1)
        chosen = lp.gather(1, pick).flatten()
        act_idx = decode(pick.flatten(), x1)
        act_np = act_idx.numpy()
        _, atk_r = env.step(a0_np, c0_np, act_np)
        zeros_cf = torch.zeros((2 * B, 12))
        zeros_cp = torch.zeros((2 * B, 1), dtype=torch.long)
        zeros_co = torch.zeros(2 * B)
        hist.append((x1, s1, e1, m1, pick, chosen, o1.value, alive, torch.as_tensor(atk_r),
                     r1.fused, r1.g, act_idx, zeros_cf, zeros_cp, zeros_co))
    x, s, e, m, p, o, v, al, rw, rf, rg, ai, cf, cp, co = map(torch.stack, zip(*hist))
    adv, ret = gae(rw, v, al, 0.996, 0.97)
    return adj, (env.steps.repeat(2), (x, s, e, m, p, o, adv, ret, rf, rg, ai, cf, cp, co))


def make_opt(net, lr=4e-4, cmd_head=None):
    actor, critic = [], []
    for name, p in net.named_parameters():
        (critic if name.startswith(("critic.", "value.")) else actor).append(p)
    groups = [dict(params=actor, lr=lr), dict(params=critic, lr=lr * 4.0)]
    if cmd_head is not None:
        groups.append(dict(params=list(cmd_head.parameters()), lr=lr * 3.0))
    return torch.optim.Adam(groups, eps=1e-5), actor, critic


def train_generation(args):
    torch.set_num_threads(args.threads)
    torch.manual_seed(args.seed)
    rng = np.random.default_rng(args.seed)
    manifest = ensure_league()
    gen = manifest["generation"] + 1
    train_maps, val_maps, hold_maps = library("train"), library("validation"), library("holdout")

    champ_def = next(d for d in manifest["defenders"] if d["id"] == manifest["championDef"])
    champ_atk = next(a for a in manifest["attackers"] if a["id"] == manifest["championAtk"])

    def_base = Policy.restore((LEAGUE / champ_def["g1"]).read_bytes()).float()
    def_cmd_base = CommandHead.restore((LEAGUE / champ_def["cmd"]).read_bytes()).float()
    atk_base = Policy.restore((LEAGUE / champ_atk["g1"]).read_bytes()).float()
    for m_ in (def_base, def_cmd_base, atk_base):
        for p in m_.parameters():
            p.requires_grad_(False)

    def_net = deepcopy(def_base)
    def_cmd = deepcopy(def_cmd_base)
    atk_net = deepcopy(atk_base)
    for m_ in (def_net, def_cmd, atk_net):
        for p in m_.parameters():
            p.requires_grad_(True)

    # Preload historical league opponents
    hist_atks = [Policy.restore((LEAGUE / a["g1"]).read_bytes()).float() for a in manifest["attackers"]]
    hist_defs = [(Policy.restore((LEAGUE / d["g1"]).read_bytes()).float(),
                  CommandHead.restore((LEAGUE / d["cmd"]).read_bytes()).float()) for d in manifest["defenders"]]

    opt_d, act_d, crt_d = make_opt(def_net, args.lr, def_cmd)
    opt_a, act_a, crt_a = make_opt(atk_net, args.lr)

    t0 = perf_counter()
    print(f"=== SELF-PLAY GEN {gen} (champDef={champ_def['id']}, champAtk={champ_atk['id']}) ===", flush=True)

    # 1. Left-Foot: Train Defender vs 40% latest Atk + 30% League Atk + 30% 4 Human Archetypes
    def _val_def():
        sc_m = eval_5v5(val_maps, def_net, def_cmd, atk_net, 36, 61000, "neural")
        hum_w = float(np.mean([eval_5v5(val_maps, def_net, def_cmd, None, 16, 61500 + i * 10, a)["defWinRate"] for i, a in enumerate(HUMAN_ARCHETYPES)]))
        return 0.5 * sc_m["defWinRate"] + 0.5 * hum_w, sc_m, hum_w

    best_d_score, sc0_d, hum0_d = _val_def()
    best_d_state, best_c_state = deepcopy(def_net.state_dict()), deepcopy(def_cmd.state_dict())
    print(f"[Def r=0/{args.rounds}] vsMirror defW={sc0_d['defWinRate']:.3f} to={sc0_d['timeoutRate']:.3f} | vsHumans4 defW={hum0_d:.3f} (base={best_d_score:.3f})", flush=True)
    eval_every = max(1, args.rounds // 5)
    for r_i in range(1, args.rounds + 1):
        mp = train_maps[int(rng.integers(len(train_maps)))]
        u = rng.random()
        if u < 0.40:
            arch, opp_a = "neural", atk_net
        elif u < 0.70:
            arch, opp_a = "neural", hist_atks[int(rng.integers(len(hist_atks)))]
        else:
            arch, opp_a = HUMAN_ARCHETYPES[int(rng.integers(len(HUMAN_ARCHETYPES)))], None
        env = Arena5v5(mp, args.batch, args.seed + 1000 * gen + r_i, atk_archetype=arch)
        adj, traj = collect_defender(env, def_net, def_base, def_cmd, opp_a)
        ppo_update(def_net, def_base, opt_d, act_d, crt_d, adj, traj, anchor=args.anchor, cmd_head=def_cmd,
                   critic_only=(r_i <= args.warmup))
        if r_i > args.warmup and (r_i % eval_every == 0 or r_i == args.rounds):
            val_sc, sc_m, hum_w = _val_def()
            if val_sc > best_d_score:
                best_d_score, best_d_state, best_c_state = val_sc, deepcopy(def_net.state_dict()), deepcopy(def_cmd.state_dict())
            print(f"[Def r={r_i}/{args.rounds}] vsMirror defW={sc_m['defWinRate']:.3f} to={sc_m['timeoutRate']:.3f} | vsHumans4 defW={hum_w:.3f} (best={best_d_score:.3f})", flush=True)
    def_net.load_state_dict(best_d_state)
    def_cmd.load_state_dict(best_c_state)

    # 2. Right-Foot: Train Attacker vs 40% updated Def + 30% League Def + 30% Rule Def
    def _val_atk():
        sc_m = eval_5v5(val_maps, def_net, def_cmd, atk_net, 36, 62000, "neural")
        sc_r = eval_5v5(val_maps, None, None, atk_net, 36, 62500, "neural")
        return 0.55 * sc_m["atkWinRate"] + 0.45 * sc_r["atkWinRate"], sc_m, sc_r

    best_a_score, sc0_a, scr0_a = _val_atk()
    best_a_state = deepcopy(atk_net.state_dict())
    print(f"[Atk r=0/{args.rounds}] vsMirror atkW={sc0_a['atkWinRate']:.3f} to={sc0_a['timeoutRate']:.3f} | vsRuleDef atkW={scr0_a['atkWinRate']:.3f} (base={best_a_score:.3f})", flush=True)
    for r_i in range(1, args.rounds + 1):
        mp = train_maps[int(rng.integers(len(train_maps)))]
        u = rng.random()
        if u < 0.40:
            opp_d, opp_c = def_net, def_cmd
        elif u < 0.70:
            opp_d, opp_c = hist_defs[int(rng.integers(len(hist_defs)))]
        else:
            opp_d, opp_c = None, None
        env = Arena5v5(mp, args.batch, args.seed + 2000 * gen + r_i, atk_archetype="neural")
        adj, traj = collect_attacker(env, atk_net, atk_base, opp_d, opp_c)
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
    g2_d = g2_alignment(Policy.restore(cand_def_g1.read_bytes()), def_base, hold_maps[0], 73000)
    g2_a = g2_alignment(Policy.restore(cand_atk_g1.read_bytes()), atk_base, hold_maps[0], 73001)

    # 4. 3-Front Holdout Gate Comparison (Candidate vs Gen-0 Champion)
    def score_defender(dn, dc):
        vs_atk0 = eval_5v5(hold_maps, dn, dc, atk_base, 48, 74000, "neural")
        vs_atkn = eval_5v5(hold_maps, dn, dc, atk_net, 48, 74100, "neural")
        humans = [eval_5v5(hold_maps, dn, dc, None, 20, 74200 + i * 10, arch) for i, arch in enumerate(HUMAN_ARCHETYPES)]
        hum_wr = float(np.mean([h["defWinRate"] for h in humans]))
        return dict(vsChampAtk=vs_atk0["defWinRate"], vsNewAtk=vs_atkn["defWinRate"], vsHumans=hum_wr,
                    avgAlive=vs_atk0["defAlive"], haz=vs_atk0["haz0"],
                    composite=0.35 * vs_atk0["defWinRate"] + 0.30 * vs_atkn["defWinRate"] + 0.35 * hum_wr)

    def score_attacker(an):
        vs_def0 = eval_5v5(hold_maps, def_base, def_cmd_base, an, 48, 75000, "neural")
        vs_defn = eval_5v5(hold_maps, def_net, def_cmd, an, 48, 75100, "neural")
        vs_rule = eval_5v5(hold_maps, None, None, an, 48, 75200, "neural")
        return dict(vsChampDef=vs_def0["atkWinRate"], vsNewDef=vs_defn["atkWinRate"], vsRuleDef=vs_rule["atkWinRate"],
                    avgAlive=vs_def0["atkAlive"], haz=vs_def0["haz1"],
                    composite=0.40 * vs_def0["atkWinRate"] + 0.30 * vs_defn["atkWinRate"] + 0.30 * vs_rule["atkWinRate"])

    old_d_sc = score_defender(def_base, def_cmd_base)
    new_d_sc = score_defender(def_net, def_cmd)
    old_a_sc = score_attacker(atk_base)
    new_a_sc = score_attacker(atk_net)

    report = dict(
        gen=gen, wallSeconds=round(perf_counter() - t0, 2),
        defender=dict(old=old_d_sc, cand=new_d_sc, g2=g2_d, parity=chk_d, g1=str(cand_def_g1), cmd=str(cand_def_cmd)),
        attacker=dict(old=old_a_sc, cand=new_a_sc, g2=g2_a, parity=chk_a, g1=str(cand_atk_g1)),
    )
    (RUNS / f"sp_gen{gen}_report.json").write_text(json.dumps(report, indent=2) + "\n")
    print("\n=== SELF-PLAY HOLDOUT 3-FRONT GATE ===")
    print("DEFENDER old :", {k: round(v, 4) for k, v in old_d_sc.items()})
    print("DEFENDER cand:", {k: round(v, 4) for k, v in new_d_sc.items()}, f"g2Cos={g2_d['fusedCos']:.4f}")
    print("ATTACKER old :", {k: round(v, 4) for k, v in old_a_sc.items()})
    print("ATTACKER cand:", {k: round(v, 4) for k, v in new_a_sc.items()}, f"g2Cos={g2_a['fusedCos']:.4f}")

    if args.promote:
        promoted = False
        if new_d_sc["composite"] > old_d_sc["composite"] and g2_d["fusedCos"] >= 0.98:
            dg1 = LEAGUE / f"def_gen{gen}_g1.json"
            dcmd = LEAGUE / f"def_gen{gen}_cmd.json"
            dg1.write_bytes(cand_def_g1.read_bytes())
            dcmd.write_bytes(cand_def_cmd.read_bytes())
            manifest["defenders"].append(dict(id=f"def_gen{gen}", gen=gen, elo=1000.0, g1=dg1.name, cmd=dcmd.name, sha256=sha256_file(dg1)))
            manifest["championDef"] = f"def_gen{gen}"
            promoted = True
            print(f"Promoted Defender -> def_gen{gen}")
        if new_a_sc["composite"] > old_a_sc["composite"] and g2_a["fusedCos"] >= 0.98:
            ag1 = LEAGUE / f"atk_gen{gen}_g1.json"
            ag1.write_bytes(cand_atk_g1.read_bytes())
            manifest["attackers"].append(dict(id=f"atk_gen{gen}", gen=gen, elo=1000.0, g1=ag1.name, sha256=sha256_file(ag1)))
            manifest["championAtk"] = f"atk_gen{gen}"
            promoted = True
            print(f"Promoted Attacker -> atk_gen{gen}")
        if promoted:
            manifest["generation"] = gen
            save_manifest(manifest)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--rounds", type=int, default=40)
    p.add_argument("--warmup", type=int, default=4)
    p.add_argument("--batch", type=int, default=48)
    p.add_argument("--lr", type=float, default=3.5e-4)
    p.add_argument("--anchor", type=float, default=0.6)
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--seed", type=int, default=5101)
    p.add_argument("--promote", action="store_true")
    train_generation(p.parse_args())


if __name__ == "__main__":
    main()
