"""Stage six. Instance-local dynamics and the original movement gate score function."""
import hashlib
import numpy as np
import torch

import combat_intent as gate
from endgame_plan import EVAL, SOURCE
from endgame_report import measure
from endgame_rollout import World, begin, games, opening, rollout
from intent_experiment import advantages, frozen, play
from selfplay_train import CombatCredit
from endgame_audit import require

DOMAINS = dict(standard=(1., 1.), slow=(.9, 1.), fast=(1.1, 1.),
               light=(1., .88), heavy=(1., 1.12), fastLight=(1.1, .88), slowHeavy=(.9, 1.12))
TRAIN = ('slow', 'fast', 'light', 'heavy')
TEST = ('standard', 'fastLight', 'slowHeavy')


def apply_domain(e, name):
    speed, impact = DOMAINS[name]
    require(e.t == 0 and e.speed.shape[0] == 2 and 0 < e.hit_chance * impact <= 1, 'invalid treatment')
    base = e.speed.mean(axis=(1, 2)).tolist()
    chance = float(e.hit_chance)
    # Neither quantity participates in initial sensing. Leave maps, RNG, calibration
    # and the already initialized sensory memory alone.
    e.speed = e.speed * speed
    e.hit_chance *= impact
    return dict(baseSpeed=base, speed=e.speed.mean(axis=(1, 2)).tolist(),
                baseHit=chance, hit=float(e.hit_chance), after=opening(e))


class Instrumented(World):
    """Observe the existing single rollout. No new policy inputs or clock ticks."""

    def prepare(self, side, train):
        self.live, self.rewards = [], []
        self.credit = CombatCredit(self.env, side) if train else None
        self.first = np.full(self.env.b, -1)
        self.before = self.env.live.copy()
        self.motion, self.health = hashlib.sha256(), hashlib.sha256()
        if train:
            self.intent.samples = []

    def observe(self):
        super().observe()
        e = self.env
        if self.credit is not None:
            self.live.append(self.before)
            self.rewards.append(self.credit.step(e, self.before)[::5])
        counts = e.alive.sum(2).min(0)
        self.first[self.before & (self.first < 0) & (counts >= 1) & (counts <= 2)] = e.t
        self.before = e.live.copy()
        self.motion.update(e.at.tobytes())
        self.motion.update(e.travel.tobytes())
        self.health.update(e.hp.tobytes())


def score(x, y, p, value):
    return x.T @ ((y-p)*value)


def sample_data(w, side):
    e = w.env
    outcome = np.where(e.alive[side].any(1), e.winner * (1-2*side), -1)
    returns, bounds = advantages(w.rewards, w.live, outcome, e.dt)
    ticks, slots, x, y, p = zip(*w.intent.samples)
    t = np.repeat(ticks, [len(i) for i in slots])
    slot = np.concatenate(slots)
    require(len(slot) == w.intent.stats['choices'] and np.stack(w.live)[t, slot//5].all(), 'non-live gate')
    return dict(tick=t, slot=slot, x=np.concatenate(x), y=np.concatenate(y), p=np.concatenate(p),
                actor=e.actor_id[side].ravel()[slot], value=returns[t, slot//5]), bounds


def verify_samples(d, weights, stats):
    x, y, p = d['x'], d['y'], d['p']
    n = len(y)
    require(n == stats['choices'] and int(y.sum()) == stats['early'] and n > 0 and
            x.shape == (n, len(gate.COLUMNS)) and np.isfinite(x).all() and
            np.isfinite(d['value']).all() and np.all(x[:, 0] == 1) and
            np.all((x[:, 1] > 0) & (x[:, 1] <= 1)) and
            np.all(x[:, 9:12].sum(1) == 1) and np.all(x[:, 12:].sum(1) == 1) and
            np.all((x[:, 9:12]*x[:, 12:]).sum(1) == 0), 'invalid gate choices')
    require(np.allclose(gate.probability(x, weights), p, atol=1e-14, rtol=0) and
            np.array_equal(gate.uniform(d['actor'], d['tick'].astype(np.uint64)) < p, y), 'probability or draw mismatch')
    return score(x, y, p, d['value'])


@torch.no_grad()
def run_job(args):
    spec, weights, path = args
    side, train = spec['side'], path is not None
    policy = gate.config('learned', weights, 8)
    w = Instrumented(**vars(begin(spec['layout'], spec['seed'], dict(movementIntent=policy), EVAL)))
    e = w.env
    start = opening(e)
    applied = apply_domain(e, spec['domain'])
    w.prepare(side, train)
    # No six-way resampling or forks. Both teams use the very same G78 network.
    rollout(w, side, frozen(SOURCE)[0][4])
    records = games(w, side, np.ones(EVAL, bool))
    for g, first in zip(records, w.first, strict=True):
        g['firstRemnant'] = None if first < 0 else float(first*e.dt)
    row = dict(spec, opening=start, applied=applied, games=records, stats=dict(w.intent.stats),
               motion=w.motion.hexdigest(), health=w.health.hexdigest(), weights=weights)
    measure(row)
    if train:
        data, bounds = sample_data(w, side)
        grad = verify_samples(data, weights, row['stats'])
        with path.open('xb') as file:
            np.savez_compressed(file, **data)
        row.update(gradientSum=grad.tolist(), rewardBounds=bounds, samples=len(data['y']), archive=path.name)
    return row


def reference(args):
    spec, weights = args
    return play(SOURCE, spec['layout'], spec['seed'], gate.config('learned', weights, 8), spec['side'], True)


def check_probe(rows, ref):
    unit, speed, impact = rows
    counts = measure(unit)
    require(all(r['opening'] == ref['opening'] for r in rows) and
            unit['opening'] == unit['applied']['after'] == impact['applied']['after'] and
            speed['applied']['after'] != unit['opening'] and
            unit['stats'] == ref['stats'][unit['side']] and
            list(counts[:3]) == [ref['defense'], ref['attack'], ref['timeouts']] and
            counts[3]/EVAL == ref['seconds'] and unit['rewardBounds'] == ref['rewardBounds'] and
            np.allclose(unit['gradientSum'], ref['gradientSum'], rtol=1e-12, atol=1e-10),
            'unit treatment diverged from stage one')
    require(speed['motion'] != unit['motion'] and impact['health'] != unit['health'], 'inert treatment')
