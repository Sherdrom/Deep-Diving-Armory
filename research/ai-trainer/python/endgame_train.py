"""Anchored, mixed full-game and endgame policy gradient with a training-only combat critic."""
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from pathlib import Path
import sys

import numpy as np
import torch
from torch import nn

from combat_main import read, sha256_file, write
from endgame_data import collect, development
from endgame_plan import ACTOR_LR, BASE, CHECKPOINTS, SEED, STEPS, verify_plan
from endgame_rollout import actor, digest, probabilities


class CombatCritic(nn.Module):
    """Central training value only. No shared weights, no access in the rollout policy."""
    def __init__(self):
        super().__init__()
        self.mlp = nn.Sequential(nn.Linear(32 + 18 + 8, 64), nn.Tanh(),
                                 nn.Linear(64, 32), nn.Tanh(), nn.Linear(32, 1))
        nn.init.zeros_(self.mlp[-1].weight)
        nn.init.zeros_(self.mlp[-1].bias)

    def forward(self, x):
        return self.mlp(x).squeeze(-1)


def flat(net):
    return torch.cat([p.detach().flatten() for p in net.parameters()])


def mixture(ctx, fork, full_only=False):
    w = torch.zeros(len(fork), dtype=torch.double)
    counts = {}
    for s in [0, 1]:
        for b in ([False] if full_only else [False, True]):
            mask = (ctx[:, -1] == s) & ((fork > 0) == b)
            n = int(mask.sum())
            if not n:
                raise ValueError('missing trainable side or branch')
            w[mask] = (0.5 if full_only else 0.25) / n
            counts[('attack' if s else 'defense') + ('Fork' if b else 'Full')] = n
    return w, counts


def divergence(p, q):
    return (p * (p.clamp_min(1.e-25).log() - q.clamp_min(1.e-25).log())).sum(1)


def optimize(head, optimizer, h, legal, acts, old, ref, weight, advantage):
    # Weighted per side and source. Clip the change from the sampling policy and
    # regularize the actual masked distribution relative to stage one.
    idx = torch.arange(len(acts))
    scale = (weight @ advantage.square()).sqrt().clamp_min(.05)
    for epoch in range(3):
        optimizer.zero_grad()
        prob = probabilities(head(h), legal)
        ratio = prob[idx, acts] / old[idx, acts]
        slope = torch.minimum(ratio * advantage, ratio.clamp(.82, 1.18) * advantage)
        loss = weight @ (-slope / scale + .022 * divergence(ref, prob))
        loss.backward()
        if epoch == 0:
            grad = torch.cat([p.grad.detach().flatten() for p in head.parameters()])
        optimizer.step()
    return grad


class Learner:
    def __init__(self):
        torch.manual_seed(SEED)
        torch.set_num_threads(1)
        self.anchor = actor(read(BASE)).logits
        self.head = deepcopy(self.anchor).requires_grad_(True)
        self.opt = torch.optim.Adam(self.head.parameters(), lr=ACTOR_LR)
        self.critic = CombatCritic()
        self.fit = torch.optim.Adam(self.critic.parameters(), lr=.004)

    def bundle(self):
        data = read(BASE)
        data['layers']['logits'] = torch.cat([self.head.weight, self.head.bias[:, None]], 1).detach().tolist()
        return data

    def update(self, data):
        h, local, ctx, legal, a, p, y, fork = [torch.from_numpy(data[k]) for k in
                                              ('h', 'local', 'ctx', 'legal', 'a', 'p', 'y', 'fork')]
        w, counts = mixture(ctx, fork)
        w0, _ = mixture(ctx, fork, True)
        x = torch.cat((h, local, ctx.float()), 1)
        with torch.no_grad():
            ref = probabilities(self.anchor(h), legal)
            sampled = probabilities(self.head(h), legal)
            if (not torch.allclose(p, sampled, atol=1e-6, rtol=1e-5)
                    or not legal[torch.arange(len(a)), a].all() or (legal.sum(1) < 2).any()):
                raise ValueError('probability replay failed')
            # No in-sample target fitting before computing this update's advantages.
            prior = self.critic(x).double()
            advantage = y - prior
        start, v0 = flat(self.head), flat(self.critic)
        by_group = {}
        for side in (0, 1):
            for branch in (0, 1):
                take = (ctx[:, -1] == side) & ((fork > 0) == branch)
                # Unregularized component of the actor gradient on the sampling policy.
                ratio = probabilities(self.head(h[take]), legal[take]).gather(1, a[take, None]).log()
                grads = torch.autograd.grad(-(ratio[:, 0] * advantage[take]).mean(), tuple(self.head.parameters()))
                by_group[f'{side}-{branch}'] = dict(choices=int(take.sum()),
                    gradNorm=float(torch.cat([g.flatten() for g in grads]).norm()),
                    meanReturn=float(y[take].mean()), meanValue=float(prior[take].mean()))
        args = h, legal, a, p, ref
        # Counterfactual single updates at the same parameters, optimizer and samples.
        # These are diagnostics, never eligible for model selection.
        ablations = {}
        for name, weights, adv in [('noCritic', w, y), ('fullOnly', w0, advantage)]:
            model, opt = deepcopy((self.head, self.opt))
            gradient = optimize(model, opt, *args, weights, adv)
            ablations[name] = (gradient, flat(model), probabilities(model(h), legal).detach())
        gradient = optimize(self.head, self.opt, *args, w, advantage)
        actual = probabilities(self.head(h), legal).detach()
        effects = {name: dict(gradientDelta=float((gradient-g).norm()),
                              paramDelta=float((flat(self.head)-v).norm()),
                              meanTV=float(w @ (.5*(actual-prob).abs().sum(1))))
                   for name, (g, v, prob) in ablations.items()}
        # Only now fit V for the following batch, including both normal games and branches.
        for epoch in range(24):
            self.fit.zero_grad()
            loss = w @ (self.critic(x).double() - y).square()
            loss.backward()
            norm = nn.utils.clip_grad_norm_(self.critic.parameters(), 3., error_if_nonfinite=True)
            if epoch == 0:
                before, grad = float(loss.detach()), float(norm)
            self.fit.step()
        post = self.critic(x).detach().double()
        if not all(torch.isfinite(t).all() for t in (post, actual, gradient)):
            raise ValueError('non-finite training result')
        return dict(counts=counts, groups=by_group, ablations=effects,
                    critic=dict(mseBefore=before, mseAfter=float(w @ (post-y).square()),
                                zeroMSE=float(w @ y.square()), gradNorm=grad,
                                change=float((flat(self.critic)-v0).norm()), hash=digest(flat(self.critic).numpy())),
                    actor=dict(gradNorm=float(gradient.norm()), change=float((flat(self.head)-start).norm()),
                               fromAnchor=float((flat(self.head)-flat(self.anchor)).norm()),
                               klFromAnchor=float(w @ divergence(ref, actual)),
                               tvFromAnchor=float(w @ (.5*(actual-ref).abs().sum(1))),
                               hash=digest(flat(self.head).numpy())))


def data_at(out, step):
    path = out / f'samples-{step:02d}.npz'
    if sha256_file(path) != read(out / f'jobs-{step:02d}.json')['samples']:
        raise ValueError('sample mismatch')
    with np.load(path, allow_pickle=False) as f:
        return {k: f[k] for k in f.files}


def counts(rows):
    scores = [g['outcome'] for row in rows for g in row['games']]
    return dict(wins=scores.count(1), losses=scores.count(-1), timeouts=scores.count(0))


def choose(scores):
    def score(k):
        delta = scores[k]['wins'] - scores[0]['wins']
        return delta >= 0, 2 * delta - (scores[k]['timeouts']-scores[0]['timeouts']), -k
    return max(CHECKPOINTS, key=score)


def code_hashes():
    return {name: sha256_file(Path(__file__).with_name(name)) for name in
            ['endgame_plan.py', 'endgame_rollout.py', 'endgame_data.py', 'endgame_train.py',
             'intent_experiment.py', 'combat_intent.py', 'combat_main.py', 'combat_block.py']}


def train(out, pool):
    cfg = verify_plan(out)
    if (out / 'training.json').exists() or (out / 'locked.json').exists():
        raise FileExistsError('cannot overwrite training')
    frozen = code_hashes()
    learner = Learner()
    scores = {0: counts(read(out / 'dev-00.json'))}
    records = []
    for step in range(1, STEPS+1):
        data = data_at(out, 1) if step == 1 else collect(out, pool, cfg, step, learner.bundle())
        r = learner.update(data)
        records.append(r)
        write(out / 'training.json', records)
        print('Step', step, r['actor'], r['critic'], r['ablations'], flush=True)
        if step in CHECKPOINTS:
            write(out / f'actor-{step:02d}.json', learner.bundle())
            scores[step] = counts(development(out, pool, cfg, step, learner.bundle()))
            print('Development', scores, flush=True)
    step = choose(scores)
    verify_plan(out)
    if frozen != code_hashes():
        raise ValueError('changed training code')
    write(out / 'selection.json', dict(scores=scores, selected=step))
    write(out / 'candidate.json', read(out / f'actor-{step:02d}.json'))
    paths = ['plan.json', 'registered.json', 'selection.json', 'training.json', 'candidate.json',
             'dev-00.json'] + [f'jobs-{k:02d}.json' for k in range(1, STEPS+1)] + [
             f'{label}-{k:02d}.json' for k in CHECKPOINTS for label in ('dev', 'actor')]
    write(out / 'locked.json', dict(code=frozen, hashes={p: sha256_file(out / p) for p in paths}))
    print('Locked step', step, sha256_file(out / 'candidate.json'), flush=True)


if __name__ == '__main__':
    with ProcessPoolExecutor(6) as pool:
        train(Path(sys.argv[1]), pool)
