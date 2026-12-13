"""Branchable, simulated patrol only. Replay remains the authority for recorded actions."""
from __future__ import annotations

from dataclasses import dataclass
from math import inf, log1p
from random import Random
from typing import NamedTuple

from harness import maps
from harness.action_replay import HORIZONS, STATES, Verdict
from harness.action_rollout import Feedback, Observation

SOURCE = 'simulated-patrol'
DEADLINE = 360
SEATS = ('h0', 'h1')


def topology(name):
    """Static reachable hulls and shortest routes, excluding the origin. No dynamic masks."""
    ids, _ = maps.waypoints(name, centered=True)
    edges = maps.rooms(name, centered=True)
    if len(set(ids)) != len(ids) or any(i <= 0 for i in ids):
        raise ValueError('Ambiguous hull IDs')
    links = {i: sorted(ids[j] for j in adjacent) for i, adjacent in zip(ids, edges)}
    paths = {}
    for start in ids:
        todo = [start]
        routes = {}
        for room in todo:
            for other in links[room]:
                if other != start and other not in routes:
                    routes[other] = routes.get(room, ()) + (other,)
                    todo.append(other)
        paths[start] = routes
    return paths


def _ticks(rng, probability):
    """Geometric waiting time, starting at one world tick."""
    if probability in (0, 1):
        return 1 if probability else inf
    return 1 + int(log1p(-rng.random()) / log1p(-probability))


@dataclass(frozen=True)
class Clock:
    """Probability of delayed issue, delay in frames, per-tick progress and preemption."""
    wait: float
    delay: int
    edge: float
    priority: float

    def __post_init__(self):
        if (type(self.delay) is not int or self.delay < 1 or
                not all(0 <= p <= 1 for p in (self.wait, self.edge, self.priority))):
            raise ValueError('Invalid patrol clock')

    def probabilities(self, hops):
        """Exact single-action marginals through the first deadline, without a team cutoff.

        Travel and priority ticks are geometric. Until tick 360 only a path
        with no crossings can expire, so the crossing count is sufficient.
        """
        if type(hops) is not int or hops < 1:
            raise ValueError('Expected a positive path length')
        waiting, done, interrupted, expired = self.wait, 0., 0., 0.
        moving = [1.-waiting] + [0.] * (hops-1)
        predictions = {}
        for t in range(1, DEADLINE+1):
            interrupted += (waiting + sum(moving)) * self.priority
            waiting *= 1-self.priority
            moving = [x*(1-self.priority) for x in moving]
            if t == DEADLINE:
                interrupted += waiting
                expired += moving[0]
                waiting = moving[0] = 0.
            done += moving[-1]*self.edge
            moving = [x*(1-self.edge) + (moving[i-1]*self.edge if i else 0.)
                      for i, x in enumerate(moving)]
            if t == self.delay:
                moving[0] += waiting
                waiting = 0.
            if t in HORIZONS:
                predictions[t] = dict(zip(STATES, (waiting, sum(moving), done, interrupted, expired)))
        return predictions


class Event(NamedTuple):
    frame: int
    actor: str
    seq: int
    kind: str
    room: int
    target: int


@dataclass
class _Move:
    target: int
    start: int
    obs: Observation
    clock: Clock
    interrupt: float
    due: float
    deadline: int
    issued: int | None = None


class PatrolEnv:
    """Coordinator API. Pass only a seat's immutable Observation to its actor.

    rule(first, hops) -> Clock is injected by the simulation, never by an actor.
    reset returns simultaneous views. step accepts exactly those decisions and
    advances to the next decision boundary or public cutoff. Events, receipts
    and the ledger belong to the observer. No messages or team reward model.
    """
    source = SOURCE

    def __init__(self, paths, origins, rule, *, seed, cutoff, episode='0'):
        if (set(origins) != set(SEATS) or any(not paths.get(i) for i in origins.values())
                or type(cutoff) is not int or cutoff <= 0 or type(seed) is not int):
            raise ValueError('Expected two connected starts, integer seed and positive cutoff')
        self.paths, self._origins, self.rule = paths, dict(origins), rule
        self.episode = f'{SOURCE}/{episode}'
        self.seed, self.cutoff = seed, cutoff
        self.reset()

    def reset(self):
        self.frame = 0
        self.ledger = None
        self.events, self.rows = [], []
        self._rng = {who: Random(f'{self.seed}/{who}') for who in SEATS}
        self._room = self._origins.copy()
        self._seq = dict.fromkeys(SEATS, 0)
        self._previous = dict.fromkeys(SEATS)
        self._live = {}
        return self.views()

    def views(self):
        if self.ledger is not None:
            return {}
        return {who: Observation(room, tuple(self.paths[room]), self._previous[who])
                for who, room in self._room.items() if who not in self._live}

    def _mark(self, who, kind):
        self.events.append(Event(self.frame, who, self._seq[who], kind,
                                 self._room[who], self._live[who].target))

    def _close(self, who, outcome, reason):
        self._mark(who, 'close')
        move = self._live.pop(who)
        n, obs = self._seq[who], move.obs
        self.rows.append(dict(source=SOURCE, episode=self.episode, actor=who, seq=n,
                              previousSeq=n-1 if obs.previous is not None else None,
                              origin=obs.origin, legal=list(obs.legal), target=move.target,
                              start=move.start, issued=move.issued, end=self.frame,
                              outcome=outcome, reason=reason))
        self._previous[who] = None if outcome == 'censored' else Feedback(
            move.target, move.issued is not None, outcome, reason, self.frame-move.start)

    def _advance(self, who):
        move = self._live[who]
        if self.frame == move.interrupt:
            self._close(who, 'interrupted', 'priority')
        elif self.frame == move.deadline:
            if move.issued is None:
                self._close(who, 'interrupted', 'expired_unissued')
            else:
                self._close(who, 'failed', 'native_deadline')
        elif self.frame == move.due:
            if move.issued is None:
                move.issued = self.frame
                self._mark(who, 'issue')
            else:
                self._room[who] = self.paths[self._room[who]][move.target][0]
                self._mark(who, 'cross')
                if self._room[who] == move.target:
                    self._close(who, 'completed', 'entered')
                    return
                move.deadline = self.frame + DEADLINE
            move.due = self.frame + _ticks(self._rng[who], move.clock.edge)

    def step(self, choices):
        if self.ledger is not None:
            raise StopIteration
        views = self.views()
        if set(choices) != set(views) or any(type(choices[w]) is not int or choices[w] not in v.legal
                                            for w, v in views.items()):
            raise ValueError('Submit one reachable hull for each ready seat only')
        # Fixed seat order, never caller insertion order. No choices after seeing a peer issue.
        for who, obs in views.items():
            goal = choices[who]
            clock = self.rule(self._seq[who] == 0, len(self.paths[obs.origin][goal]))
            self._seq[who] += 1
            rng = self._rng[who]
            delay = clock.delay if rng.random() < clock.wait else 0
            self._live[who] = _Move(goal, self.frame, obs, clock,
                                    self.frame + _ticks(rng, clock.priority),
                                    self.frame + delay, self.frame + DEADLINE)
            self._mark(who, 'decide')
            if delay:
                self._mark(who, 'wait')

        while len(self._live) == len(SEATS):
            self.frame = min(self.cutoff, *(min(m.interrupt, m.deadline, m.due)
                                           for m in self._live.values()))
            for who in SEATS:
                self._advance(who)
            if self.frame == self.cutoff:
                for who in SEATS:
                    if who in self._live:
                        self._close(who, 'censored', 'episode_end')
                self.ledger = dict(source=SOURCE, episode=self.episode, layout=SOURCE, actors=list(SEATS),
                                   counts=self._seq.copy(), end=self.frame, won=None, truncated=True)
                return {}, Verdict(None, True)
        return self.views(), None
