"""Simulated cooperative search. Only Search scores the marker. Actors never get the env."""
from __future__ import annotations

import gzip
import json
import math
from dataclasses import dataclass
from pathlib import Path
from random import Random
from xml.etree import ElementTree

from harness import maps
from harness.action_rollout import Feedback
from harness.patrol_env import PatrolEnv, SEATS, topology


@dataclass(frozen=True)
class Board:
    paths: dict
    x: dict

    @classmethod
    def load(cls, name):
        with gzip.open(maps.ROOT / (name + '.sub')) as f:
            hulls = ElementTree.parse(f).getroot().findall('Hull')
        x = {}
        for hull in hulls:
            left, _, width, _ = map(int, hull.get('rect').split(','))
            x[int(hull.get('ID'))] = left + width / 2
        return cls(topology(name), x)

    def starts(self):
        return tuple(k for k, links in self.paths.items() if sum(len(p) == 1 for p in links.values()) >= 2)

    def nearby(self, start):
        return frozenset(k for k, path in self.paths[start].items() if len(path) <= 4)


@dataclass(frozen=True)
class Personal:
    origin: int
    legal: tuple
    home: int
    side: int
    visited: frozenset
    last_goal: int | None
    receipt: Feedback | None


@dataclass(frozen=True)
class Result:
    success: bool | None
    frame: int
    # Technical interruption is not a failed search. The underlying game ledger stays unknown.
    truncated: bool


class Search(PatrolEnv):
    """Static marker. A crossing can end the search mid-route, before either seat reselects."""
    def __init__(self, board, start, marker, clock, *, seed, budget, stop=None, episode='0'):
        self.board, self.home, self.budget = board, start, budget
        self.region = board.nearby(start)
        if marker not in self.region or type(budget) is not int or budget <= 0:
            raise ValueError('Expected a reachable marker one to four hops away and a positive budget')
        self._marker = marker
        self._limit = budget if stop is None else min(stop, budget)
        super().__init__(board.paths, dict.fromkeys(SEATS, start), lambda *_: clock,
                         seed=seed, cutoff=self._limit, episode=episode)

    def reset(self):
        self.cutoff = self._limit
        self.result = None
        self._found = False
        self.visited = {w: {self.home} for w in SEATS}
        self.last = dict.fromkeys(SEATS)
        return super().reset()

    def _mark(self, who, kind):
        super()._mark(who, kind)
        event = self.events[-1]
        if kind == 'decide':
            self.last[who] = event.target
        elif kind == 'cross':
            self.visited[who].add(event.room)
            if event.room == self._marker:
                # PatrolEnv finishes BOTH seats' events at this frame, then censors open actions.
                self._found = True
                self.cutoff = event.frame

    def step(self, choices):
        views, verdict = super().step(choices)
        if verdict is not None:
            short = not self._found and self.frame < self.budget
            self.result = Result(None if short else self._found, self.frame, short)
        return views, verdict

    def personal(self, who, obs, feedback):
        return Personal(obs.origin, obs.legal, self.home, -1 if who == 'h0' else 1,
                        frozenset(self.visited[who]), self.last[who], obs.previous if feedback else None)

    def joint(self):
        """Critic only. Snapshot before any of the current decisions. No marker or pending clock."""
        a, b = (self.visited[w] for w in SEATS)
        n = len(self.region)
        return (1., self.frame / self.budget, len((a | b) & self.region) / n,
                len(a & b & self.region) / n, float(self._room['h0'] == self._room['h1']),
                len(self._live) / len(SEATS), 1. / n)


FEATURES = ('near', 'unvisited', 'first_new', 'fresh_fraction', 'short', 'sector', 'repeat',
            'unissued_repeat', 'interrupted_repeat', 'expired_repeat', 'duration_short')


def features(board, obs, goal):
    path = board.paths[obs.origin][goal]
    home = board.paths[obs.home]
    short = 1. / len(path)
    dx = board.x[goal] - board.x[obs.home]
    repeat = float(goal == obs.last_goal)
    prev = obs.receipt
    return (float(goal in home and len(home[goal]) <= 4), float(goal not in obs.visited),
            float(path[0] not in obs.visited), sum(k not in obs.visited for k in path) * short,
            short, obs.side * ((dx > 0) - (dx < 0)), repeat,
            repeat if prev and not prev.issued else 0.,
            repeat if prev and prev.outcome == 'interrupted' else 0.,
            repeat if prev and prev.outcome == 'failed' else 0.,
            short * min(1., prev.frames / 360) if prev else 0.)


def dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def distribution(weights, xs):
    if weights is None:
        # Sweep fresh nearby rooms on assigned halves, preferring novel, short paths.
        scores = [(x[0]*x[1], x[5], x[2], x[3], x[4]) for x in xs]
        best = max(scores)
        mass = [float(s == best) for s in scores]
    else:
        scores = [dot(weights, x) for x in xs]
        best = max(scores)
        mass = [math.exp(s-best) for s in scores]
    total = sum(mass)
    return tuple(x/total for x in mass)


def log_gradient(xs, probs, index):
    return tuple(v-dot(col, probs) for v, col in zip(xs[index], zip(*xs)))


@dataclass(frozen=True)
class Actor:
    weights: tuple | None = (0.,)*len(FEATURES)
    feedback: bool = False

    def decide(self, board, obs, rng, train=False):
        if not obs.legal or (not self.feedback and obs.receipt is not None):
            raise ValueError('Empty mask or unmasked feedback')
        xs = [features(board, obs, g) for g in obs.legal]
        probs = distribution(self.weights, xs)
        u = rng.random()
        index = 0
        for j, p in enumerate(probs):
            if p:
                index = j
                u -= p
                if u < 0:
                    break
        return obs.legal[index], probs[index], log_gradient(xs, probs, index) if train else ()

    def save(self, path):
        with Path(path).open('x') as f:
            json.dump(dict(features=FEATURES, weights=self.weights, feedback=self.feedback), f, allow_nan=False)

    @classmethod
    def load(cls, path):
        raw = json.loads(Path(path).read_bytes())
        weights = raw['weights']
        if (tuple(raw['features']) != FEATURES or type(raw['feedback']) is not bool
                or len(weights) != len(FEATURES) or not all(map(math.isfinite, weights))):
            raise ValueError('Invalid actor checkpoint')
        return cls(tuple(weights), raw['feedback'])


@dataclass(frozen=True)
class Decision:
    frame: int
    seat: str
    goal: int
    probability: float
    gradient: tuple
    state: tuple


def rollout(env, actor, draw_seed, *, train=False):
    """Draw on policy. Independent sampling and movement streams. No critic at evaluation."""
    if train and actor.weights is None:
        raise ValueError('Handwritten control is evaluation only')
    rng = {w: Random(f'actor/{draw_seed}/{w}') for w in SEATS}
    turns = []
    views = env.views()
    while views:
        ready = {w: env.personal(w, obs, actor.feedback) for w, obs in views.items()}
        state = env.joint() if train else ()
        actions = {}
        for w, obs in ready.items():
            goal, p, grad = actor.decide(env.board, obs, rng[w], train)
            turns.append(Decision(env.frame, w, goal, p, grad, state))
            actions[w] = goal
        views, _ = env.step(actions)
    return env.result, turns


class _Adam:
    def __init__(self, n):
        self.m = [0.]*n
        self.v = [0.]*n
        self.t = 0

    def ascend(self, weights, gradient, rate):
        self.t += 1
        out = []
        for i, g in enumerate(gradient):
            self.m[i] = .9*self.m[i] + .1*g
            self.v[i] = .999*self.v[i] + .001*g*g
            m = self.m[i] / (1-.9**self.t)
            v = self.v[i] / (1-.999**self.t)
            out.append(weights[i] + rate*m / (math.sqrt(v)+1e-8))
        return tuple(out)


class Trainer:
    """On-policy REINFORCE. One undiscounted terminal return, one joint baseline per instant."""
    def __init__(self, feedback):
        self.actor = Actor(feedback=feedback)
        self.critic = (0.,)*7
        self._policy = _Adam(len(FEATURES))
        self._value = _Adam(len(self.critic))

    def update(self, batch, rate):
        pg, vg = [0.]*len(FEATURES), [0.]*len(self.critic)
        states = 0
        for result, turns in batch:
            if result.truncated or result.success is None or not turns:
                raise ValueError('Missing team return')
            last = None
            for d in turns:
                if len(d.state) != len(vg) or len(d.gradient) != len(pg):
                    raise ValueError('Expected training decisions')
                # Frozen critic for the whole batch. No discount or per-action shaping.
                error = int(result.success) - 1/(1 + math.exp(-dot(d.state, self.critic)))
                for i, g in enumerate(d.gradient):
                    pg[i] += error*g
                if d.frame != last:
                    states += 1
                    for i, x in enumerate(d.state):
                        vg[i] += error*x
                    last = d.frame
        if not states:
            raise ValueError('Empty batch')
        grad = tuple(x/len(batch) for x in pg)
        updated = self._policy.ascend(self.actor.weights, grad, rate)
        self.actor = Actor(updated, self.actor.feedback)
        self.critic = self._value.ascend(self.critic, [x/states for x in vg], rate)
        return grad
