"""Offline simultaneous room pursuit. Rules and scores are unrelated to the native referee."""
from __future__ import annotations

from argparse import ArgumentParser
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import product
import json
from pathlib import Path
from random import Random
from types import MappingProxyType
from typing import Callable

from harness.patrol_env import topology

RULES = 'room-duel/1'
TURNS = 12
MAPS = ('deep_frozen_armory', 'deep_103_shipyard')


@dataclass(frozen=True)
class Board:
    links: MappingProxyType
    distance: MappingProxyType

    @classmethod
    def load(cls, name):
        paths = topology(name)
        rooms = max((sorted([i, *p]) for i, p in paths.items()), key=len)
        links = {i: tuple(j for j in rooms if len(paths[i].get(j, ())) == 1) for i in rooms}
        distance = {i: MappingProxyType({j: len(paths[i].get(j, ())) for j in rooms}) for i in rooms}
        if any(not adj or any(i not in links[j] for j in adj) for i, adj in links.items()):
            raise ValueError('Expected undirected, connected public rooms')
        return cls(MappingProxyType(links), MappingProxyType(distance))


@dataclass(frozen=True)
class View:
    trail: tuple[int, ...]
    legal: tuple[int, ...]
    exit: int
    visible: int | None


@dataclass(frozen=True)
class Policy:
    """Supply a version and a decision function. One private uniform draw per turn."""
    version: str
    choose: Callable[[Board, View, float], int]


def _best(options, draw, cost):
    scores = [(cost(i), i) for i in options]
    best = min(scores)[0]
    tied = [i for score, i in scores if score == best]
    return tied[int(draw * len(tied))]


def _scan(b, v, draw):
    return _best(v.legal, draw, lambda i: 0 if v.visible is None else b.distance[i][v.visible])


def _intercept(b, v, draw):
    if v.visible is None:
        return _direct(b, v, draw)
    shortest = [j for j in b.links[v.visible]
                if b.distance[j][v.exit] + 1 == b.distance[v.visible][v.exit]]
    return _best(v.legal, draw, lambda i: (
        -sum(i == j or (i == v.visible and j == v.trail[-1]) for j in shortest),
        b.distance[i][v.exit], b.distance[i][v.visible]))


def _wander(b, v, draw):
    return v.legal[int(draw * len(v.legal))]


def _direct(b, v, draw):
    return _best(v.legal, draw, lambda i: b.distance[i][v.exit])


def _avoid(b, v, draw):
    possible = () if v.visible is None else b.links[v.visible]
    return _best(v.legal, draw, lambda i: (
        sum(i == j or (i == v.visible and j == v.trail[-1]) for j in possible),
        b.distance[i][v.exit], v.trail.count(i)))


SEEKERS = (Policy('scan/1', _scan), Policy('intercept/1', _intercept))
RUNNERS = (Policy('wander/1', _wander), Policy('direct/1', _direct), Policy('avoid/1', _avoid))


def observe(board, trail, other, goal):
    here = trail[-1]
    visible = other if board.distance[here][other] <= 2 else None
    return View(trail, board.links[here], goal, visible)


def play(board, start, seeker, runner, seed):
    """Return one simulated result and the joint positions, including the opening."""
    s, r, goal = start
    if (len(set(start)) != 3 or any(type(i) is not int or not board.links.get(i) for i in start)
            or r not in board.distance[s] or goal not in board.distance[s]):
        raise ValueError('Invalid opening')
    left, right = Random(f'{seed}/s'), Random(f'{seed}/r')
    trace = [(s, r)]
    a, b = (s,), (r,)
    for _ in range(TURNS):
        sv, rv = observe(board, a, r, goal), observe(board, b, s, goal)
        x = seeker.choose(board, sv, left.random())
        y = runner.choose(board, rv, right.random())
        if type(x) is not int or type(y) is not int or x not in sv.legal or y not in rv.legal:
            raise ValueError('Illegal move')
        trace.append((x, y))
        if x == y:
            return 'meet', trace
        if (x, y) == (r, s):
            return 'swap', trace
        if y == goal:
            return 'escape', trace
        s, r = x, y
        a, b = a + (x,), b + (y,)
    return 'timeout', trace


def referee(board, start, trace):
    """Rejudge from the public graph and recorded transitions, without either policy."""
    if not trace or tuple(trace[0]) != tuple(start[:2]) or len(set(start)) != 3:
        raise ValueError('Opening mismatch')
    if (any(type(i) is not int or not board.links.get(i) for i in (*start, *trace[0]))
            or any(i not in board.distance[start[0]] for i in start[1:])):
        raise ValueError('Unknown room')
    for turn, (before, after) in enumerate(zip(trace, trace[1:]), 1):
        if len(after) != 2 or any(type(j) is not int or j not in board.links[i]
                                  for i, j in zip(before, after)):
            raise ValueError('Invalid trace edge')
        if after[0] == after[1]:
            result = 'meet'
        elif set(before) == set(after):
            result = 'swap'
        elif start[2] == after[1]:
            result = 'escape'
        elif turn == TURNS:
            result = 'timeout'
        else:
            continue
        if turn != len(trace) - 1:
            raise ValueError('Extra moves after terminal')
        return result
    raise ValueError('Truncated trace')


def openings(board, seed, count):
    """One orientation and exit per distinct unordered spawn pair."""
    groups = defaultdict(list)
    for s, d in board.distance.items():
        for r, gap in d.items():
            if 2 <= gap <= 6:
                for goal, length in board.distance[r].items():
                    if 3 <= length <= 6 and abs(d[goal] - length) <= 1:
                        groups[tuple(sorted((s, r)))].append((s, r, goal))
    if not 0 < count <= len(groups):
        raise ValueError('Insufficient distinct starts')
    rng = Random(seed)
    keys = sorted(groups)
    rng.shuffle(keys)
    return [rng.choice(sorted(groups[k])) for k in keys[:count]]


def matches(name, seed=41001, per_split=64, repeats=4, seekers=SEEKERS, runners=RUNNERS):
    """Every matchup uses the same two streams for each paired scenario."""
    for side in (seekers, runners):
        if not side or len({p.version for p in side if p.version}) != len(side):
            raise ValueError('Expected distinct versioned policies')
    if repeats < 1:
        raise ValueError('Missing repetitions')
    board = Board.load(name)
    key = f'{seed}/{name}'
    for index, start in enumerate(openings(board, key, 2 * per_split)):
        for repeat in range(repeats):
            stream = f'{key}/{index}/{repeat}'
            for s, r in product(seekers, runners):
                result, trace = play(board, start, s, r, stream)
                if referee(board, start, trace) != result:
                    raise ValueError('Referee disagreement')
                yield dict(rules=RULES, map=name, start=start, stream=stream, repeat=repeat,
                           split='dev' if index < per_split else 'held', seeker=s.version,
                           runner=r.version, result=result, trace=trace)


def score(records):
    """Report seeker catches, escapes, draws and the signed runner score by map and split."""
    cells = defaultdict(Counter)
    for row in records:
        if row['rules'] != RULES or row['result'] not in ('meet', 'swap', 'escape', 'timeout'):
            raise ValueError('Unrecognised score')
        key = tuple(row[k] for k in ('map', 'split', 'seeker', 'runner'))
        cells[key][row['result']] += 1
    for (name, split, s, r), counts in sorted(cells.items()):
        n = sum(counts.values())
        caught = counts['meet'] + counts['swap']
        yield dict(map=name, split=split, seeker=s, runner=r, n=n, catches=caught,
                   swaps=counts['swap'], escapes=counts['escape'], draws=counts['timeout'],
                   runner_score=(counts['escape'] - caught) / n)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--records', type=Path, help='Write a new JSONL trace file')
    parser.add_argument('--seed', type=int, default=41001)
    args = parser.parse_args()
    rows = (row for name in MAPS for row in matches(name, args.seed))
    if args.records:
        with args.records.open('x', encoding='utf8') as f:
            for row in rows:
                print(json.dumps(row, sort_keys=True), file=f)
        with args.records.open(encoding='utf8') as f:
            matrix = list(score(map(json.loads, f)))
    else:
        matrix = list(score(rows))
    print(json.dumps(matrix, indent=2, sort_keys=True))
