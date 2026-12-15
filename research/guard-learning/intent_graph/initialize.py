"""CPU-only G1 synthetic initialization. No game files, policy traces or native rewards."""
import argparse
import json
from pathlib import Path
import sys
from typing import NamedTuple

import numpy as np
import torch

from network import H, ORIGIN, Policy, canonical, extra_inputs, pin

SEED, STEPS, COUNT, LENGTH = 17331, 960, 64, 8
LR = .002
# Disjoint graphs by order, not merely different random draws of a shared graph.
ORDERS = {'train': tuple(range(8, 20)), 'development': (20, 21), 'check': (22, 23)}
STREAM = {'train': 0, 'development': 1, 'check': 2}


class Snapshot(NamedTuple):
    x: torch.Tensor
    adj: torch.Tensor
    scene: torch.Tensor
    extra: torch.Tensor
    allowed: torch.Tensor
    utility: torch.Tensor
    reward: torch.Tensor


def batch(index, count=COUNT, split='train'):
    """Matched paths plus moving prefixes. First half logs an incumbent until reassessment.
    Perception contains measurements at that instant, never the utility or next state.
    """
    rng = np.random.default_rng([SEED, STREAM[split], index])
    if count < 4 or count % 4:
        raise ValueError("need whole trajectory pairs")
    n = int(rng.choice(ORDERS[split]))
    rows = np.arange(count)
    shape = (count, n)
    edges = np.zeros((count, n, n))
    for j in range(1, n):
        other = rng.integers(0, j, count)
        edges[rows, other, j] = edges[rows, j, other] = 1
    loops = rng.random(edges.shape) < .025
    edges = np.maximum(edges, loops | loops.transpose(0, 2, 1))
    edges[:, range(n), range(n)] = 0
    degree = edges.sum(2)
    adj = edges / degree[:, :, None]
    hops = np.where(edges, 1, n)
    hops[:, range(n), range(n)] = 0
    for j in range(n):
        hops = np.minimum(hops, hops[:, :, j, None] + hops[:, None, j, :])

    start = rng.integers(n, size=count)
    dist = hops[rows, start]
    legal = (dist > 0) & (dist <= 6) & (degree > 0)
    signal = np.where(legal, rng.random(shape), -1.).argmax(1)
    static = np.zeros((*shape, 14))
    static[:, :, 6] = legal / np.maximum(1, dist)
    static[:, :, 7] = np.minimum(1., degree / 5)
    static[rows, start, 8] = 1.
    static[:, :, 11] = np.minimum(1., rng.uniform(180, 2300, shape) / 2000)
    static[:, :, 12] = np.minimum(1., rng.uniform(120, 550, shape) / 500)
    gaps = (dist + .5) * rng.uniform(200., 480., shape)
    for age, rate in [(0, .58), (2, .34), (4, .17)]:
        static[:, :, age+1] = rng.random(shape) < rate
        static[:, :, age] = np.where(static[:, :, age+1], rng.random(shape), 1.)
    static[rows, start, :2] = [0., 1.]
    vitals = rng.uniform(.15, 1.12, (2, count))
    vitals[rng.random(vitals.shape) < .14] = np.nan
    onset = rng.integers(0, LENGTH + 3, count)
    sustained = rng.random(count) < .55
    covered = rng.random(count) < .27
    initial_age = rng.uniform(0., .9, count)
    path_issue = rng.random(count) < .38
    dt = rng.choice([1/60, 1/15, .12, .25, .42], count)
    # Paired quarters have the very same graph, task and schedule. The difference is
    # prior path evidence. At the common probe tick both see the same blocked path.
    m = count//4
    matched = rows < 2*m
    stressed = (rows >= m) & matched
    onset[matched] = LENGTH+1
    probe = rng.integers(3, LENGTH, count)
    for arr in (static, adj, legal, gaps, start, dt, probe):
        arr[m:2*m] = arr[:m]
    vitals[:, m:2*m] = vitals[:, :m]
    target = start.copy()
    elapsed = np.zeros(count)
    stall = np.zeros(count)
    clue_time = np.zeros(count)
    # One task per row at a time. Changes reset the reference point and elapsed clock.
    for k in range(LENGTH):
        ongoing = np.full(count, k > 0)
        interval = dt * ongoing
        elapsed += interval
        for i, seconds in [(0, 24), (2, 24), (4, 5)]:
            static[:, :, i] = np.minimum(1., static[:, :, i] + interval[:, None]/seconds)
        known = ongoing & (rng.random(count) < .83)
        blocked = known & (rng.random(count) < np.where(path_issue, .89, .045))
        known[matched] = ongoing[matched]
        blocked[matched] = ((k == probe) | (stressed & (k > probe-3) & (k < probe)))[matched]
        # Gap is a visible world distance. Use the unclipped old and new values for progress.
        gap0 = gaps[rows, target]
        delta = np.where(path_issue, rng.uniform(-45., 4., count),
                         rng.uniform(60., 225., count)) * interval
        delta[matched] = 0.
        gap = np.maximum(10., gap0-delta)
        gaps[rows, target] = gap
        progress = np.clip((gap0-gap)/375, -1., 1.)
        # A smooth accumulated cost of repeated failure, not a hard dispatch rule.
        # An unknown path alone provides no evidence of obstruction.
        stall = np.clip(.88*stall + np.where(blocked, .86+interval,
                                             np.where(progress < -.01, .6, -.35)), 0., 3.5)
        clue = (k == onset) | ((k > onset) & sustained & (k <= onset+3))
        clue_time = np.where((k > onset) & clue, clue_time+interval, 0.)
        confirmed = clue & sustained & (clue_time >= .15)
        x = static.copy()
        x[rows, target, 9] = ongoing
        x[rows, signal, 10] = clue
        x[:, :, 13] = np.minimum(1., gaps/1500)
        scene = np.column_stack((ongoing, ongoing*(1-elapsed/6), elapsed/6,
                                 ongoing*x[rows, target, 13], ongoing, progress, known,
                                 blocked, np.zeros(count), interval, clue, clue*initial_age/4,
                                 clue*np.minimum(initial_age+clue_time, 1.),
                                 confirmed, covered & clue, ongoing))
        tx = torch.from_numpy(x)
        extra = extra_inputs(tx, torch.from_numpy(legal), *map(torch.from_numpy, vitals))
        # The synthetic curriculum values fresh territory, not duplicate reports or leases.
        ages = np.minimum(x[:, :, 0], x[:, :, 2])
        one = (adj @ ages[:, :, None]).squeeze(-1)
        two = (adj @ one[:, :, None]).squeeze(-1)
        q = (.93*ages + .85*x[:, :, 4] + .85*x[:, :, 6] + .75*one +
             1.15*two - .5*x[:, :, 13])
        q[~legal] = -np.inf
        # Keep competes with a useful alternative. Synthetic work remaining loses
        # value gradually as unsuccessful attempts accumulate. Labels never enter x.
        reference = q.max(1)
        q[rows[ongoing], target[ongoing]] = (reference + 2.7 + .45*(1-x[rows, target, 13])
                                              - 1.68*stall)[ongoing]
        q[rows, signal] += clue*(.10 + confirmed*np.where(covered, .50, 4.5))
        # One copy of the incumbent, first on a tie. The remaining mask has original order.
        choice = q.argmax(1)
        # Paired prefixes keep the *observed* ticket even if the preference differs.
        # In the other half, task changes generate new goals and new progress records.
        hold = ongoing & (matched | (q[rows, target] >= q[rows, choice]))
        choice = np.where(hold, target, choice)
        reward = (q[rows, choice] - 4.) / 3.
        yield Snapshot(tx, torch.from_numpy(adj), torch.from_numpy(scene), extra,
                       torch.from_numpy(legal), torch.from_numpy(q), torch.from_numpy(reward))
        target = choice
        elapsed[~hold] = 0.
        stall[~hold] = 0.
        path_issue[~hold & ongoing] = False


def returns(steps):
    """Finite-prefix discounted synthetic utilities, with zero bootstrap."""
    acc = 0.
    result = []
    for step in reversed(steps):
        acc = step.reward + .85*acc
        result.append(acc / 3.)
    return result[::-1]


def objective(net, index):
    inputs = list(batch(index))
    hidden = inputs[0].x.new_zeros((COUNT, H))
    policy, value = [], []
    for obs, target in zip(inputs, returns(inputs)):
        out = net(*obs[:4], hidden)
        hidden = out.hidden
        logits = out.scores.masked_fill(~obs.allowed, -torch.inf)
        logp = logits.log_softmax(-1).masked_fill(~obs.allowed, 0.)
        labels = 1.6*obs.utility
        ce = -(torch.softmax(labels, -1)*logp).sum(-1)
        # Calibrate the *relative* logit of continuing vs the alternatives. Centering
        # removes every common offset. Prior feedback has to move a ranking, not
        # merely generate another value prediction or a common shift of all scores.
        def relative(a):
            others = obs.allowed & (obs.x[:, :, 9] == 0)
            avg = a.masked_fill(~others, 0.).sum(1) / others.sum(1).clamp_min(1)
            return a.masked_fill(obs.x[:, :, 9] == 0, 0.).sum(1) - avg
        margin = (relative(out.scores)-relative(labels)).square()*obs.scene[:, 0]
        policy.append((ce + .08*margin).mean())
        value.append((target-out.value).square().mean())
    return torch.stack(policy).mean(), torch.stack(value).mean()


def deterministic():
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(SEED)


def recipe():
    here = Path(__file__).resolve().parent
    return dict(origin=ORIGIN, seed=SEED, count=COUNT, length=LENGTH, lr=LR,
                torch=str(torch.__version__), numpy=np.__version__,
                source={f: pin((here/f).read_bytes()) for f in ('network.py', 'initialize.py')})


def check_moments(net, opt, step):
    group, = opt.param_groups
    if (group['lr'], group['betas'], group['eps'], group['weight_decay']) != (LR, (.9, .999), 1e-8, 0):
        raise ValueError('optimizer configuration')
    for p in net.parameters():
        m = opt.state[p]
        if set(m) != {'step', 'exp_avg', 'exp_avg_sq'} or m['step'].item() != step:
            raise ValueError('optimizer clock')
        for key in ('exp_avg', 'exp_avg_sq'):
            if m[key].shape != p.shape or not m[key].isfinite().all():
                raise ValueError('optimizer moments')
        if (m['exp_avg_sq'] < 0).any():
            raise ValueError('optimizer variance')


def stable_keys(obj):
    """Remove pickle alias differences for Adam's 'lr' and 'step' after a reload."""
    if isinstance(obj, dict):
        return {sys.intern(k) if isinstance(k, str) else k: stable_keys(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [stable_keys(v) for v in obj]
    return obj


def fit(out, steps=STEPS, resume=None):
    if not 1 <= steps <= STEPS:
        raise ValueError('step budget')
    deterministic()
    start = 0
    net = Policy()
    opt = torch.optim.Adam(net.parameters(), lr=LR, foreach=False)
    if resume:
        meta = json.loads(resume.with_name('fit.json').read_bytes())
        if pin(resume.read_bytes()) != meta['checkpoint']:
            raise ValueError('checkpoint digest')
        state = torch.load(resume, map_location='cpu', weights_only=True)
        start = state['step']
        if state['recipe'] != recipe() or not 0 < start < steps or start != meta['steps']:
            raise ValueError('checkpoint provenance')
        net.load_state_dict(state['model'])
        opt.load_state_dict(state['optimizer'])
        check_moments(net, opt, start)
        if pin(net.export()) != state['pin'] or state['pin'] != meta['sha256']:
            raise ValueError('checkpoint weights')
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    for i in range(start, steps):
        opt.zero_grad(set_to_none=True)
        actor, critic = objective(net, i)
        (actor + .30*critic).backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 2., error_if_nonfinite=True)
        opt.step()
        if i == start or (i+1) % 120 == 0:
            print(f"step {i+1} synthetic CE {actor.item():.5f} MSE {critic.item():.5f}", flush=True)
    raw = net.export()
    Policy.restore(raw)
    check_moments(net, opt, steps)
    (out/'model.json').write_bytes(raw)
    ck = out/'checkpoint.pt'
    torch.save(dict(model=net.state_dict(), optimizer=stable_keys(opt.state_dict()), recipe=recipe(),
                    step=steps, pin=pin(raw)), ck)
    info = dict(**recipe(), steps=steps, params=sum(p.numel() for p in net.parameters()),
                sha256=pin(raw), checkpoint=pin(ck.read_bytes()))
    (out/'fit.json').write_bytes(canonical(info))
    print(json.dumps(info))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    parser.add_argument('--steps', type=int, default=STEPS)
    parser.add_argument('--resume', type=Path)
    args = parser.parse_args()
    fit(args.out, args.steps, args.resume)
