"""Training-only forks of complete N7 arena batches. Deployment continues to use combat-head/1."""
from copy import deepcopy
from dataclasses import dataclass
import hashlib

import numpy as np
import torch

import combat_intent
from combat_main import read
from endgame_plan import BASE, EVAL, FORKS, SIZE, SOURCE
from graph_torch import CombatHead, canonical
from intent_experiment import frozen
import selfplay_train as st


def actor(bundle):
    raw = dict(bundle)
    intent = raw.pop('movementIntent')
    if intent != read(BASE)['movementIntent'] or raw['schema'] != 'combat-head/1':
        raise ValueError('unexpected gate or combat model')
    return CombatHead.restore(canonical(raw)).float().requires_grad_(False).eval()


def digest(*arrays):
    state = hashlib.sha256()
    for a in arrays:
        state.update(np.ascontiguousarray(a).tobytes())
    return state.hexdigest()


def opening(e):
    return digest(e.core, e.entry, e.actor_id, e.roles, e.speed, e.has_thermal, e.locked,
                  e.fire, e.breach, e.water)


def fresh(intent, legal, live):
    # Decide BEFORE sampling. Exclude the entire potentially committed window,
    # including interruptions, even when the proposal would have bypassed it.
    return ((intent.age == 0) | (intent.age >= intent.window)) & (legal.sum(1) >= 2) & live.repeat(5)


def probabilities(raw, legal):
    """N7's masked, floored categorical law. Only called on rows with >=2 choices."""
    scaled = raw.double().masked_fill(~legal, -torch.inf)
    return torch.softmax(((scaled - scaled.amax(1, keepdim=True)) / .35).clamp_min(-20)
                         .masked_fill(~legal, -torch.inf), dim=1)


def eligible(live, seen, counts):
    return live & (seen >= 0) & (counts.min(0) >= 1) & (counts.min(0) <= 2)


def returns(won, remaining, down, seconds):
    # Suffix of a single undiscounted episode. 'down' is unused low-water health
    # at the choice minus final low-water health, normalized by starting team size.
    terminal = np.where(won > 0, 3. + remaining, np.where(won == 0, -1., -2.))
    return terminal + .55 * down[:, 1] - .23 * down[:, 0] - .10 * seconds / 120.


@dataclass
class World:
    env: object
    memory: list
    intent: object
    rng: object
    low: np.ndarray
    seen: np.ndarray

    def snapshot(self):
        # deepcopy detaches NumPy views of the leader from their team arrays.
        copy = deepcopy(self)
        e = copy.env
        e.clue, e.clue_at = e.personal_clue[:, :, 0], e.heard_at[:, :, 0]
        e.clue_since, e.confirmed = e.cue_since[:, :, 0], e.cue_confirmed[:, :, 0]
        return copy

    def observe(self):
        e = self.env
        self.low = np.minimum(self.low, st.CombatCredit._health(e))
        self.seen[(self.seen < 0) & (e.visual >= 0).any(axis=(0, 2))] = e.t

    def audit(self):
        e, i = self.env, self.intent
        return digest(e.alive, e.hp, e.at, e.combat_act, e.mag.loaded, e.mag.spares,
                      e.throw_stun, e.next_combat, e.winner, e.elapsed, self.seen, self.low,
                      self.memory[0].numpy(), self.memory[1].numpy(), i.previous, i.age, i.target)


def begin(layout, seed, bundle, batch):
    (_, _, _, _, _, tactics), maps = frozen(SOURCE)
    e = st.PolicyArena(maps[layout], batch, seed, atk_archetype="neural", tactics0=tactics, tactics1=tactics,
                       n0=5, n1=5, sparring=True, seconds=120, tier=7)
    w = World(e, [torch.zeros((batch*5, 64)) for _ in range(2)],
              combat_intent.Intent(batch*5, bundle['movementIntent']), np.random.default_rng([seed, 741]),
              st.CombatCredit._health(e), np.full(batch, -1))
    w.observe()
    return w


def combat(w, side, net, collect, data, branch):
    e, intent, memory = w.env, w.intent, w.memory[side]
    f, legal, _ = e.policy_features(side, net)
    if collect is None:
        proposal = st.combat_decide(net, memory, f, legal, env=e, side=side)[0]
        return intent.decide(e, side, proposal, f, legal)
    free = fresh(intent, legal, e.live)
    idx = np.flatnonzero(free)
    # Independent draws at trainable decisions. The other ticks keep the frozen
    # native sampler. Branches change only the fresh policy draws of selected lanes.
    hidden = torch.tanh(net.hidden(torch.cat([memory, torch.from_numpy(f)], 1)))
    raw = net.logits(hidden)
    proposal = st.native_choice(raw.numpy(), legal, e.actor_id[side], e.t*e.dt, 7, combat=True)
    draw = w.rng.random(len(free))
    if branch is not None:
        draw = np.where(collect.repeat(5), branch.random(len(free)), draw)
    if len(idx):
        p = probabilities(raw[idx], torch.from_numpy(legal[idx])).numpy()
        proposal[idx] = (draw[idx, None] > p.cumsum(1)).sum(1).clip(max=5)
    action = intent.decide(e, side, proposal, f, legal)
    if np.any(action[idx] != proposal[idx]) or not legal[idx, action[idx]].all():
        raise ValueError('free proposal incorrectly held or masked')
    pick = np.flatnonzero(collect[idx // 5])
    if len(pick):
        take = idx[pick]
        game = take // 5
        # Centralized training-only critic. Nothing below is fed back to either policy.
        order = [side, 1-side]
        counts = e.alive.sum(2)[order].T / 5.
        hp = st.CombatCredit._health(e).sum(2)[order].T / 5.
        low = w.low.sum(2)[order].T / 5.
        ctx = np.column_stack((counts, hp, low, np.full(e.b, e.t/e.horizon), np.full(e.b, side)))
        data.append((game, take % 5, np.full(len(game), e.t), hidden[take].numpy(), f[take],
                     legal[take], proposal[take], p[pick], ctx[game]))
    return action


@torch.no_grad()
def rollout(w, side, net, collect=None, forks=None, branch=None, trace=False):
    (defender, cmd, attacker, modules, incumbent, _), _ = frozen(SOURCE)
    e = w.env
    adj = torch.as_tensor(e.map.adj, dtype=torch.float32)
    idx = torch.arange(5*e.b)
    lead = idx[::5]
    data, hashes = [], []
    taken = np.zeros(e.b, bool)
    while e.live.any():
        if forks is not None and e.t * e.dt in FORKS:
            ok = eligible(e.live, w.seen, e.alive.sum(2)) & ~taken
            if ok.any():
                forks.append((w.snapshot(), ok.copy()))
                taken |= ok
        orders, g2, actions = [], [], []
        for s, policy in enumerate((defender, attacker)):
            obs = e.observe_attacker() if s else e.observe_defender()
            x, loc, extra, mask = st.tensors(obs, 'cpu')
            out = policy(x, adj, loc, extra, w.memory[s])
            w.memory[s] = st.next_memory(w.memory[s], out.hidden, loc, mask)
            patrol = st.patrol_decide(e, s, out.scores, x, loc, mask)
            orders.append(patrol.numpy())
            if not s:
                feats = torch.as_tensor(e.defender_cmd_features(patrol[lead].numpy()), dtype=torch.float32)
                c = cmd(out.fused[lead], out.g[lead, patrol[lead]], feats).argmax(1).numpy()
            g2.append(st.g2_decide(modules, out.fused, out.g[idx, patrol], obs, orders[s], env=e, side=s)[0])
            if s == side:
                actions.append(combat(w, s, net, collect, data, branch))
            else:
                f, legal, _ = e.policy_features(s, incumbent)
                actions.append(st.combat_decide(incumbent, w.memory[s], f, legal, env=e, side=s)[0])
        e.step(orders[0], c, orders[1], *g2, *actions)
        w.observe()
        if trace:
            hashes.append(digest(*actions, bytes.fromhex(w.audit())))
    if np.any((e.winner == 0) & (e.elapsed != 120)):
        raise ValueError('early truncation')
    if not data:
        return {}, hashes
    game, slot, tick, hidden, local, legal, acts, prob, ctx = map(np.concatenate, zip(*data))
    low = w.low.sum(2)[[side, 1-side]].T / 5.
    gain = ctx[:, 4:6] - low[game]
    if np.any(gain < -1e-6) or np.any(gain > 1.000001):
        raise ValueError('non-monotone credit')
    y = returns(e.winner[game] * (1-2*side), 1-e.elapsed[game]/120., gain, e.elapsed[game]-tick*e.dt)
    samples = dict(game=game, slot=slot, tick=tick, h=hidden, local=local, legal=legal,
                   a=acts, p=prob, ctx=ctx, y=y, result=e.winner[game]*(1-2*side))
    return samples, hashes


def games(w, side, use):
    e = w.env
    return [dict(game=int(i), sight=None if w.seen[i] < 0 else float(w.seen[i]*e.dt),
                 alive0=int(e.alive[0, i].sum()), alive1=int(e.alive[1, i].sum()),
                 outcome=int(e.winner[i]*(1-2*side)), seconds=float(e.elapsed[i]))
            for i in np.flatnonzero(use)]


def evaluate_job(job):
    layout, seed, side, bundle, mode, batch = job
    world = begin(layout, seed, bundle, EVAL)
    start = opening(world.env)
    rollout(world, side, actor(bundle))
    return dict(layout=layout, seed=seed, side=side, opening=start, mode=mode, batch=batch,
                stats=dict(world.intent.stats), games=games(world, side, np.ones(EVAL, bool)))


def train_job(job):
    layout, seed, side, bundle, verify = job
    net = actor(bundle)
    w = begin(layout, seed, bundle, SIZE)
    start = opening(w.env)
    forks = []
    full = np.ones(SIZE, bool)
    normal, trace = rollout(w, side, net, full, forks, trace=verify)
    log = dict(layout=layout, seed=seed, side=side, opening=start, games=games(w, side, full),
               samples=len(normal.get('a', [])), stats=dict(w.intent.stats), branches=[])
    records = [(0, normal)]
    for state, mask in forks:
        t = state.env.t
        count = state.env.alive.sum(2)
        before = state.audit()
        if verify:
            replay = state.snapshot()
            _, check = rollout(replay, side, net, mask, trace=True)
            if check != trace[t:] or replay.audit() != w.audit() or before != state.audit():
                raise RuntimeError(('snapshot replay mismatch', t, len(check), len(trace[t:]), next((i for i,(a,b) in enumerate(zip(check,trace[t:])) if a!=b), None), replay.audit()==w.audit(), before==state.audit()))
        roster = [dict(game=int(i), own=int(count[side, i]), enemy=int(count[1-side, i]),
                       sight=float(state.seen[i]*state.env.dt)) for i in np.flatnonzero(mask)]
        new, _ = rollout(state, side, net, mask, branch=np.random.default_rng([seed, t, 827]))
        alt = games(state, side, mask)
        log['branches'].append(dict(tick=t, snapshot=before, replayTicks=len(trace[t:]) if verify else 0,
                                    roster=roster, samples=len(new.get('a', [])), games=alt,
                                    changedOutcomes=sum(r['outcome'] != log['games'][r['game']]['outcome']
                                                        for r in alt)))
        records.append((t, new))
    chunks = [dict(d, fork=np.full(len(d['a']), t), seed=np.full(len(d['a']), seed))
              for t, d in records if d]
    return log, {k: np.concatenate([d[k] for d in chunks]) for k in chunks[0]} if chunks else {}
