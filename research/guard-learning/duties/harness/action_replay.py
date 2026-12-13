"""Event-time patrol replay and a held-geometry-out, single-action benchmark."""
from __future__ import annotations

from argparse import ArgumentParser
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
from pathlib import Path
from statistics import fmean
from typing import NamedTuple

from harness.action_rollout import Episode, Feedback, Observation, assemble, read_rows


@dataclass(frozen=True)
class View:
    """Only this seat's decision input. Prior choice survives feedback masking."""
    obs: Observation
    last_target: int | None


class Event(NamedTuple):
    kind: str
    seq: int
    target: int
    view: View | None = None
    result: Feedback | None = None


class Verdict(NamedTuple):
    won: bool | None
    truncated: bool


class NoCounterfactual(Exception):
    """The proposed choice diverged. No remaining events or verdict are available."""


class Replay:
    """One atomic world frame per step. Only the observer receives the event log.

    step(choose={'h0': fn}) calls fn(view) before releasing any events of this
    frame. Without a callback the recorded choice is used. The observer must not
    feed closure events to actors: only view.obs.previous proves delivery.
    """

    def __init__(self, episode: Episode):
        self._tape = defaultdict(lambda: defaultdict(list))
        last = {}
        for s in episode.steps:
            who, goal = s.actor, s.result.target
            view = View(s.obs, last.get(who))
            last[who] = goal
            self._tape[s.start][who].append(Event('decide', s.seq, goal, view))
            if s.issued is not None:
                self._tape[s.issued][who].append(Event('issue', s.seq, goal))
            self._tape[s.end][who].append(Event('close', s.seq, goal, result=s.result))
        self._frames = sorted(set(self._tape) | {episode.end})
        self._verdict = Verdict(episode.won, episode.truncated)
        self.reset()

    def reset(self):
        self.frame = self._index = 0
        self.done = False

    def step(self, until=None, choose=None):
        """Jump to the next event, capped by an optional absolute frame. Gaps are empty."""
        if self.done:
            raise StopIteration
        if until is not None and (type(until) is not int or until < self.frame):
            raise ValueError("Expected a non-decreasing world frame")
        frame = self._frames[self._index]
        if until is not None and until < frame:
            self.frame = until
            return {}, None
        self.frame = frame
        local = {who: tuple(events) for who, events in self._tape.get(frame, {}).items()}
        for who, events in local.items():
            if choose and who in choose:
                for event in events:
                    if event.kind == 'decide' and choose[who](event.view) != event.target:
                        self.done = True
                        raise NoCounterfactual(frame, who, event.seq)
        self._index += 1
        self.done = self._index == len(self._frames)
        return local, self._verdict if self.done else None


HORIZONS = (60, 120, 360)
STATES = ('waiting', 'executing', 'completed', 'interrupted', 'native_deadline')


@dataclass(frozen=True)
class Attempt:
    actor: str
    seq: int
    view: View
    target: int
    start: int
    issued: int | None
    end: int
    result: Feedback

    def state(self, horizon):
        t = self.start + horizon
        if t < self.end:
            return 'waiting' if self.issued is None or self.issued > t else 'executing'
        if self.result.outcome == 'censored':
            return None
        if self.result.outcome == 'failed':
            if self.result.reason != 'native_deadline':
                raise ValueError("Unmodelled failure")
            return 'native_deadline'
        return self.result.outcome


def playback(episode):
    """Reconstruct attempts only from emitted events, including the no-patrol case."""
    env = Replay(episode)
    opened, issued, rows = {}, {}, []
    while not env.done:
        seats, verdict = env.step()
        for who, events in seats.items():
            for e in events:
                key = who, e.seq
                if e.kind == 'decide':
                    opened[key] = (env.frame, e.view)
                elif e.kind == 'issue':
                    assert key in opened and key not in issued
                    issued[key] = env.frame
                else:
                    start, view = opened.pop(key)
                    rows.append(Attempt(who, e.seq, view, e.target, start, issued.pop(key, None),
                                        env.frame, e.result))
        assert (verdict is not None) == env.done
    assert env.frame == episode.end and verdict == Verdict(episode.won, episode.truncated)
    assert not opened and not issued and len(rows) == len(episode.steps)
    return sorted(rows, key=lambda a: (a.start, a.actor, a.seq))


def _keys(view, target):
    old = view.last_target
    relation = 'first' if old is None else 'same' if target == old else 'different'
    previous = view.obs.previous
    return (), (relation,), (relation, previous.outcome if previous else 'none')


class ExecutionModel:
    """Empirical marginal distributions at fixed horizons, not a trajectory sampler."""

    def __init__(self, training):
        self._counts = defaultdict(Counter)
        for a in training:
            for h in HORIZONS:
                label = a.state(h)
                if label is not None:
                    for key in _keys(a.view, a.target):
                        self._counts[h, key][label] += 1

    def predict(self, view, target, horizon, *, feedback=True):
        if horizon not in HORIZONS or view.obs.legal is None or target not in view.obs.legal:
            raise ValueError("Expected a supported horizon and a recorded legal candidate")
        keys = _keys(view, target)
        if not feedback:
            keys = keys[:-1]
        for key in reversed(keys):
            counts = self._counts.get((horizon, key), Counter())
            if counts:
                break
        total = sum(counts.values())
        level = ('all', 'relation', 'feedback')[len(key)] if total else 'uniform'
        probs = {s: (counts[s] + .5) / (total + .5 * len(STATES)) for s in STATES}
        return dict(probabilities=probs, level=level, support=total,
                    exact=total if key == keys[-1] else 0)


def _average(rows):
    # Empty games/strata remain visible, with zero weight, never a synthetic zero score.
    known = [r for r in rows if r['masked'] is not None]
    return {name: fmean(r[name] for r in known) if known else None
            for name in ('masked', 'feedback')}


def _score(model, attempts, horizon):
    scores, predictions = [], []
    for a in attempts:
        truth = a.state(horizon)
        row = dict(actor=a.actor, seq=a.seq, truth=truth, features=_keys(a.view, a.target)[-1])
        errors = {}
        for name in ('masked', 'feedback'):
            q = model.predict(a.view, a.target, horizon, feedback=name == 'feedback')
            row[name] = q
            if truth is not None:
                errors[name] = sum((p - (s == truth))**2 for s, p in q['probabilities'].items())
        if errors:
            scores.append(errors)
        predictions.append(row)
    return dict(n=len(scores), predictions=predictions, **_average(scores))


def evaluate(games):
    """Each sample is (geometry, episode name, attempts). No fitted state crosses folds."""
    groups = defaultdict(dict)
    for layout, name, attempts in games:
        groups[layout][name] = attempts
    folds = {}
    for layout, held in groups.items():
        model = ExecutionModel(a for g, episodes in groups.items() if g != layout
                               for attempts in episodes.values() for a in attempts)
        gamescores = {name: {h: _score(model, rows, h) for h in HORIZONS}
                      for name, rows in held.items()}
        times = {h: _average([v[h] for v in gamescores.values()]) for h in HORIZONS}
        folds[layout] = dict(games=gamescores, times=times, **_average(times.values()))
    times = {}
    for h in HORIZONS:
        predictions = [r for fold in folds.values() for game in fold['games'].values()
                       for r in game[h]['predictions']]
        known = [r for r in predictions if r['truth'] is not None]
        times[h] = dict(n=len(known), unknown=len(predictions)-len(known),
                        states=Counter(r['truth'] for r in known),
                        fallback={k: sum(r[k]['exact'] == 0 for r in known)
                                  for k in ('masked', 'feedback')},
                        **_average([v['times'][h] for v in folds.values()]))
    valid = [v for v in folds.values() if v['masked'] is not None]
    return dict(folds=folds, times=times, comparable=len(valid),
                better=sum(v['feedback'] < v['masked'] for v in valid), **_average(times.values()))


def benchmark(games, omit):
    layout, = [g for g, name, _ in games if name == omit]
    results = dict(full=evaluate(games),
                   drop_run=evaluate([v for v in games if v[1] != omit]),
                   drop_layout=evaluate([v for v in games if v[0] != layout]))
    main = results['full']
    passed = 2 * main['better'] > main['comparable'] and all(
        r['masked'] is not None and r['feedback'] < r['masked'] for r in results.values())
    return dict(passed=passed, **results)


def audit(directory):
    """Round 24 evidence only. Referee fields are checked here, never passed to predict."""
    from patrol import failure_timeline
    report = failure_timeline.review(directory)
    assert json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + '\n' == (
        directory / 'timeline.json').read_text()
    episodes = assemble(read_rows(directory / 'episodes.jsonl'), read_rows(directory / 'actions.jsonl'))
    ranks = list(read_rows(directory / 'ranks.jsonl'))
    indexed = {(r['episode'], r['seat'], r['seq']): r for r in ranks}
    assert len(indexed) == len(ranks)
    games, checks = [], []
    for ep, game in zip(episodes, report['games']):
        assert ep.complete and game['comparable'] and ep.episode == game['episode']
        attempts = playback(ep)
        past, counts = {}, Counter()
        for a in attempts:
            rank = indexed.pop((ep.episode, a.actor, a.seq))
            raw = game['seats'][ep.actors.index(a.actor)]['actions'][a.seq-1]
            prev = past.get(a.actor)
            assert (a.view.last_target == (prev.target if prev else None)
                    and a.view.obs.previous == (prev.result if raw['previousSeq'] is not None else None))
            assert rank['previousSeq'] == raw['previousSeq'] == (a.seq-1 if a.view.obs.previous else None)
            assert list(a.view.obs.legal) == rank['legal'] and a.view.obs.origin == rank['room']
            assert a.target == raw['target'] == rank['original'] and a.start == rank['frame']
            assert (a.start, a.issued, a.end) == (raw['start'], raw['issued'], raw['end'])
            assert a.result == Feedback(a.target, a.issued is not None, raw['outcome'], raw['reason'],
                                        a.end-a.start)
            counts.update(decide=1, issue=int(a.issued is not None), close=1,
                          delayed=int(a.issued is not None and a.issued > a.start),
                          visible=int(a.view.obs.previous is not None),
                          same_frame=int(prev is not None and prev.end == a.start))
            counts[a.result.outcome] += 1
            past[a.actor] = a
        checks.append(dict(episode=ep.episode, layout=ep.layout, counts=counts, end=ep.end, won=ep.won))
        games.append((ep.layout, ep.episode, attempts))
    totals = sum((c['counts'] for c in checks), Counter())
    assert not indexed and len(games) == 12 and len({g[0] for g in games}) == 6
    assert [totals[k] for k in ('decide','issue','close','censored','visible')] == [83,82,83,7,63]
    omit, = [name for _, name, _ in games if name.endswith('-run-2-27914')]
    return dict(checks=checks, totals=totals, **benchmark(games, omit))


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, help='Extracted N8 timeline archive')
    args = parser.parse_args()
    if not __debug__:
        parser.error("Verification requires assertions")
    print(json.dumps(audit(args.directory), sort_keys=True, ensure_ascii=False))
