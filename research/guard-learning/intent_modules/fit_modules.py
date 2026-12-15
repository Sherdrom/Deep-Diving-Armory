"""Deterministic synthetic module curriculum. G1 supplies task identity and frozen f/g."""
import argparse
from dataclasses import dataclass
import importlib.util
import json
from pathlib import Path
import sys

import numpy as np
import torch
from torch.nn import functional as F

if __package__:
    from .module_model import CONTRACT, D, HERE, Modules, ORDER, ORIGIN, PARENT, canonical, contract, pin
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from module_model import CONTRACT, D, HERE, Modules, ORDER, ORIGIN, PARENT, canonical, contract, pin

G1_SOURCE = "28647bf5823a5680c88382f6b314c47d405a7b0f45f0d2095f80fd1c516c2bfa"
SEED, STEPS, COUNT, LENGTH = 27401, 640, 64, 3
RATE = .004
SPLITS = {'train': (0, 8, 17), 'development': (1, 17, 20), 'check': (2, 24, 27)}


def deterministic():
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(SEED)


def load_parent():
    contract()
    directory = HERE.parent/'intent_graph'
    src = directory/'network.py'
    raw = (directory/'model.json').read_bytes()
    if pin(src.read_bytes()) != G1_SOURCE or pin(raw) != PARENT:
        raise ValueError('frozen G1 source or model')
    spec = importlib.util.spec_from_file_location('frozen_graph_g1', src)
    graph = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(graph)
    return graph.Policy.restore(raw).eval().requires_grad_(False), graph


@dataclass(frozen=True)
class View:
    fused: torch.Tensor
    g: torch.Tensor
    local: torch.Tensor
    label: torch.Tensor
    eligible: torch.Tensor


@dataclass(frozen=True)
class Frame:
    observation: tuple
    before: torch.Tensor
    returned: torch.Tensor
    goal: torch.Tensor
    new: torch.Tensor
    heads: dict


def point_options(rng, width, height, distance, inv):
    """Synthesize non-transit point geometry plus reachable directed path metadata."""
    b = len(width)
    k = int(rng.integers(2, 7))
    u, v = rng.uniform(-.96, .96, (2, b, k))
    u[:, 0] = v[:, 0] = 0.  # representative in synthetic layouts
    x, y = u*width[:, None]/2., v*height[:, None]/2.
    angle = rng.uniform(-np.pi, np.pi, (b, 1))
    ax, ay = distance[:, None]*np.cos(angle), distance[:, None]*np.sin(angle)
    travel = np.minimum(1., np.hypot(ax-x, ay-y)/1500.)
    # Each point has a directed approach chain and at least one outbound link.
    links = rng.integers(1, 6, (b, k))
    hops = np.rint(1/inv[:, None]).astype(int) + rng.integers(0, 13, (b, k))
    return np.stack((u, v, abs(u), abs(v), travel, np.minimum(1., links/4),
                     np.minimum(1., hops/24), 1.-np.maximum(abs(u), abs(v))), -1)


def opportunities(rng, out, x, extra, scene, goal, new, width, height, gaps, radio, at_ladder):
    """Local observations of the selected room. Label generation is synthetic only."""
    b = len(goal)
    idx = (np.arange(b), goal)
    features = x[idx]
    own, _, peer, known, claim, reserved, inv, *_ = features.T
    vitality, vk, oxygen, ok = extra.T[:4]
    blocked, confirmed, covered = scene[:, 7], scene[:, 13], scene[:, 14]
    g = out.g[idx]
    views = {}

    def put(name, local, utility, gate):
        views[name] = View(out.fused, g, torch.from_numpy(local), torch.from_numpy(utility),
                           torch.from_numpy(gate))

    # Clearance / connected exits vs cost of reaching that point. A corroborated
    # investigation puts more synthetic cost on a long approach.
    points = point_options(rng, width[idx], height[idx], gaps[idx], inv)
    travel, exits, hops, clearance = np.moveaxis(points[:, :, 4:], -1, 0)
    point_q = (.88*clearance + .64*exits - .95*hops
               - (1.25+2.2*confirmed[:, None])*travel)
    put('space', points, 4.*point_q, new)

    # At a scheduled broadcast, choose the extra reservation vs room-only report.
    coop = np.column_stack((own, peer, known, claim, reserved, inv, confirmed, covered))
    reserve = (1.05*own + .72*peer + .95*claim - .35*reserved*(1-claim)
               + .30*inv + .55*confirmed - .95*covered - .55*blocked - 1.84)
    put('cooperation', coop, 3.*reserve, radio)

    vitals = (vk == 1) & (ok == 1)
    state = np.column_stack((extra[:, :4], features[:, 13], inv, blocked, confirmed))
    run = (1.45*features[:, 13] + .48*(1-inv) + .78*confirmed - 1.45*blocked
           - 1.30*(1-vitality) - 1.05*(1-oxygen) - .28)
    put('state', state, 3.*run, vitals)

    # A synthetic ladder opportunity on an already issued task with an open path.
    # The position and segment are invented for the lesson, never inferred from G1.
    dx = rng.uniform(0., 60., b)/200.
    dy = np.minimum(1., rng.uniform(80., 460., b)/400.)
    up = rng.integers(0, 2, b)
    progress = np.where(scene[:, 4] == 1, scene[:, 5], 0.)
    ladder = np.column_stack((extra[:, :4], dx, dy, up, progress))
    climb = (1.45*dy - 2.2*dx + .15*up - .60*progress
             - .75*(1-vitality) - .60*(1-oxygen) - .27)
    same_path = ~new & (scene[:, 15] == 1) & (scene[:, 6] == 1) & (blocked == 0)
    put('interaction', ladder, 3.*climb, vitals & same_path & at_ladder)
    return views


@torch.no_grad()
def frames(parent, graph, index, split='train', count=COUNT):
    """One G1 call per tick, followed by the selected-task module projections."""
    stream, lo, hi = SPLITS[split]
    rng = np.random.default_rng([SEED, stream, index])
    n = int(rng.integers(lo, hi))
    b = count
    row = np.arange(b)
    edges = np.zeros((b, n, n))
    for i in range(1, n):
        neighbor = rng.integers(0, i, b)
        edges[row, neighbor, i] = edges[row, i, neighbor] = 1
    loops = rng.random(edges.shape) < .025
    edges = np.maximum(edges, loops | loops.transpose(0, 2, 1))
    edges[:, range(n), range(n)] = 0
    degree = edges.sum(2)
    adj = torch.from_numpy(edges / degree[:, :, None])
    here = rng.integers(0, n, b)
    seen = np.arange(n)[None, :] == here[:, None]
    frontier = seen
    inv = np.zeros((b, n))
    for hop in range(1, 7):
        frontier = ((edges @ frontier[:, :, None]).squeeze(2) > 0) & ~seen
        inv[frontier] = 1./hop
        seen = seen | frontier
    legal = (inv > 0) & (degree > 0)
    domain = torch.from_numpy(legal)
    signal = np.where(legal, rng.random((b, n)), -1.).argmax(1)
    width = rng.uniform(260., 1750., (b, n))
    height = rng.uniform(150., 480., (b, n))
    gaps = rng.uniform(230., 550., (b, n))*(.5+np.divide(1., inv, out=np.zeros_like(inv), where=legal))
    obs = np.zeros((b, n, 14))
    obs[:, :, 6] = inv
    obs[:, :, 7] = np.minimum(1., degree/5.)
    obs[row, here, 8] = 1.
    obs[:, :, 11] = width/2000.
    obs[:, :, 12] = height/500.
    for i, probability in ((0, .58), (2, .4), (4, .25)):
        obs[:, :, i+1] = rng.random((b, n)) < probability
        obs[:, :, i] = np.where(obs[:, :, i+1], rng.random((b, n)), 1.)
    obs[row, here, :2] = [0., 1.]
    vitals = rng.uniform(.2, 1.12, (2, b))
    vitals[rng.random((2, b)) < .07] = np.nan
    start_cue = rng.integers(0, 5, b)
    corroborated = rng.random(b) < .67
    shared = rng.random(b) < .34
    broadcast = rng.integers(0, LENGTH, b)
    ladder_tick = rng.integers(1, LENGTH, b)
    gap_delta = rng.uniform(-10., 40., b)
    dt = rng.choice([.12, .20, .25, .4], b)
    previous = here.copy()
    h = torch.zeros(b, graph.H, dtype=D)
    elapsed = np.zeros(b)

    for tick in range(LENGTH):
        ongoing = np.full(b, tick != 0)
        elapsed += dt*ongoing
        for j, seconds in ((0, 24), (2, 24), (4, 5)):
            obs[:, :, j] = np.minimum(1., obs[:, :, j] + dt[:, None]*ongoing[:, None]/seconds)
        # The actual returned goal, not an expert's preference, drives the next gap.
        gaps[row, previous] -= gap_delta*ongoing
        x = obs.copy()
        x[:, :, 13] = np.minimum(1., gaps/1500.)
        x[row, previous, 9] = ongoing
        clue = tick >= start_cue
        x[row, signal, 10] = clue
        known = ongoing & (rng.random(b) < .89)
        blocked = known & (rng.random(b) < .19)
        scene = np.column_stack((ongoing, ongoing*(1.-elapsed/6.), elapsed/6.,
                                 ongoing*x[row, previous, 13], ongoing, ongoing*gap_delta/375.,
                                 known, blocked, np.zeros(b), dt*ongoing, clue, np.zeros(b),
                                 clue*np.where(corroborated, .4, .07), clue & corroborated,
                                 clue & shared, ongoing))
        tx = torch.from_numpy(x)
        extra = graph.extra_inputs(tx, domain, *map(torch.from_numpy, vitals))
        inputs = (tx, adj, torch.from_numpy(scene), extra)
        out = parent(*inputs, h)
        scores = out.scores.masked_fill(~domain, -torch.inf)
        goal = scores.argmax(1).numpy()
        hold = ongoing & (scores[row, previous].numpy() >= scores[row, goal].numpy())
        goal = np.where(hold, previous, goal)
        heads = opportunities(rng, out, x, extra.numpy(), scene, goal, ~hold, width, height,
                              gaps, broadcast == tick, ladder_tick == tick)
        yield Frame(inputs, h, out.hidden, torch.from_numpy(goal), torch.from_numpy(~hold), heads)
        previous = goal
        elapsed[~hold] = 0.
        h = out.hidden


def recipe():
    return dict(origin=ORIGIN, parent=PARENT, graphCode=G1_SOURCE, contract=CONTRACT, seed=SEED,
                count=COUNT, ticks=LENGTH, steps=STEPS, lr=RATE, torch=str(torch.__version__),
                numpy=np.__version__, code={p: pin((HERE/p).read_bytes())
                                            for p in ('module_model.py', 'fit_modules.py')})


def pack(x):
    # Keep aliases of optimizer field names identical across torch.load boundaries.
    if isinstance(x, dict):
        return {sys.intern(k) if isinstance(k, str) else k: pack(v) for k, v in x.items()}
    if isinstance(x, list):
        return [pack(v) for v in x]
    return x


def check_state(heads, optimizers, steps):
    for name in ORDER:
        opt = optimizers[name]
        group, = opt.param_groups
        if (group['lr'], group['betas'], group['eps'], group['weight_decay']) != (RATE, (.9, .999), 1e-8, 0):
            raise ValueError('unexpected optimizer configuration')
        for p in heads[name].parameters():
            st = opt.state[p]
            if set(st) != {'step', 'exp_avg', 'exp_avg_sq'} or st['step'].item() != steps:
                raise ValueError(name+' clock')
            for key in ('exp_avg', 'exp_avg_sq'):
                if st[key].shape != p.shape or not st[key].isfinite().all():
                    raise ValueError(name+' moments')
            if (st['exp_avg_sq'] < 0).any():
                raise ValueError(name+' variance')


def loss_for(name, head, sequence):
    """One independently normalized loss. Masked observations are never labels."""
    evidence = [frame.heads[name] for frame in sequence]
    if not any(x.eligible.any() for x in evidence):
        raise ValueError('empty synthetic batch: '+name)
    losses = []
    for v in evidence:
        use = v.eligible
        if not use.any():
            continue
        s = head(v.fused[use], v.g[use], v.local[use])
        y = v.label[use]
        if name == 'space':
            losses.append(-(y.softmax(-1)*s.log_softmax(-1)).sum(-1))
        else:
            losses.append(F.binary_cross_entropy_with_logits(s, y.sigmoid(), reduction='none'))
    return torch.cat(losses).mean()


def fit(directory, steps, resume=None):
    if not 0 < steps <= STEPS:
        raise ValueError('invalid step budget')
    deterministic()
    parent, graph = load_parent()
    heads = Modules()
    optimizers = {key: torch.optim.Adam(heads[key].parameters(), lr=RATE, foreach=False)
                  for key in ORDER}
    start = 0
    if resume is not None:
        meta = json.loads(resume.with_name('fit.json').read_bytes())
        if meta['checkpoint'] != pin(resume.read_bytes()):
            raise ValueError('checkpoint digest')
        state = torch.load(resume, weights_only=True, map_location='cpu')
        start = state['completed']
        if state['recipe'] != recipe() or not (0 < start < steps) or meta['completed'] != start:
            raise ValueError('checkpoint recipe')
        heads.load_state_dict(state['model'])
        if pin(heads.export()) != meta['model'] or state['modelSHA'] != meta['model']:
            raise ValueError('module pin')
        for name in ORDER:
            optimizers[name].load_state_dict(state['optimizers'][name])
        check_state(heads, optimizers, start)

    directory.mkdir(parents=True, mode=0o700, exist_ok=False)
    for i in range(start, steps):
        sequence = list(frames(parent, graph, i))
        values = {}
        for name, opt in optimizers.items():
            opt.zero_grad(set_to_none=True)
            loss = loss_for(name, heads[name], sequence)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(heads[name].parameters(), 2., error_if_nonfinite=True)
            opt.step()
            values[name] = float(loss.detach())
        if i == start or (i+1) % 160 == 0:
            print(i+1, values, flush=True)
    check_state(heads, optimizers, steps)
    if pin(parent.export()) != PARENT or any(p.grad is not None for p in parent.parameters()):
        raise ValueError('unexpected G1 mutation')
    raw = heads.export()
    Modules.restore(raw)
    (directory/'model.json').write_bytes(raw)
    ck = directory/'checkpoint.pt'
    torch.save(dict(model=heads.state_dict(), modelSHA=pin(raw), completed=steps,
                    recipe=recipe(), optimizers=pack({n: opt.state_dict() for n, opt in optimizers.items()})), ck)
    meta = dict(recipe=recipe(), completed=steps, model=pin(raw), checkpoint=pin(ck.read_bytes()),
                bytes=len(raw), parameters={n: sum(p.numel() for p in head.parameters())
                                           for n, head in heads.items()})
    (directory/'fit.json').write_bytes(canonical(meta))
    print(json.dumps(meta))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('directory', type=Path)
    p.add_argument('--resume', type=Path)
    p.add_argument('--steps', default=STEPS, type=int)
    args = p.parse_args()
    fit(args.directory, args.steps, args.resume)
