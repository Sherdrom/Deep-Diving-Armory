"""One offline room-duel generation. Run in duties with a pinned opening ledger and a new directory."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
from random import Random

from harness import patrol_duel as duel

LEDGER = '810e9412077c79a6a2ab7aa97a66ef41749498d97c50cb275914300c62520589'
PARENT = 'intercept/1'
STYLES = tuple(p.version for p in duel.RUNNERS)
START = (20, 0, 0, 4, 1, 0, 0)
WIDTH = (12, 8, 16, 4, 4, 3, 3)
NET = {'meet': 1, 'swap': 1, 'escape': -1, 'timeout': 0}


def encode(obj):
    return (json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n').encode()


def digest(data):
    return sha256(data).hexdigest()


def pair(start):
    return tuple(sorted(start[:2]))


def inventory(board, name, history):
    """Use the original sampler, counting both possible orientations before grouping."""
    prior = duel.openings(board, '41001/'+name, 128)
    if list(map(tuple, history['dev'] + history['held'])) != prior or len(history['dev']) != 64:
        raise ValueError('Changed development or historical split')
    groups = {pair((s, r)) for s, dist in board.distance.items() for r, gap in dist.items()
              if 2 <= gap <= 6 and any(3 <= t <= 6 and abs(dist[g]-t) <= 1
                                     for g, t in board.distance[r].items())}
    starts = duel.openings(board, '42001/'+name, len(groups))
    if set(map(pair, starts)) != groups:
        raise ValueError('Opening census mismatch')
    removed = {}
    for source in ('dev', 'held', 'peer', 'view', 'marker', 'forks'):
        used = (set(combinations(history[source], 2)) if source == 'forks'
                else set(map(pair, history[source])))
        removed[source] = sorted(groups & used)
        groups -= used
    return dict(total=len(starts), removed=removed, available=[s for s in starts if pair(s) in groups])


def policy(weights):
    if len(weights) != len(WIDTH) or any(type(w) is not int for w in weights):
        raise ValueError('Invalid weights')

    def choose(b, v, draw):
        other = v.visible
        moves = () if other is None else b.links[other]

        def hit(i, j):
            return i == j or (i == other and j == v.trail[-1])

        danger = {j: (sum(hit(i, j) for i in v.legal), b.distance[j][v.exit]) for j in moves}
        safe = min(danger.values(), default=None)

        def cost(i):
            caught = [j for j in moves if hit(i, j)]
            x = (sum(b.distance[j][v.exit]+1 == b.distance[other][v.exit] for j in caught),
                 len(caught), sum(danger[j] == safe for j in caught), -b.distance[i][v.exit],
                 -b.distance[i].get(other, 0), len(b.links[i]), int(i in v.trail))
            return -sum(w*f for w, f in zip(weights, x))
        return duel._best(v.legal, draw, cost)
    return duel.Policy('linear/1', choose)


def implementation():
    return {p.name: digest(p.read_bytes()) for p in (Path(__file__), Path(duel.__file__))}


def freeze(root, parent=None, weights=None, training=None):
    data = encode(dict(version='linear/1' if parent else PARENT, weights=weights, parent=parent,
                       training=training, rules=duel.RULES, source=implementation(), ledger=LEDGER))
    key = digest(data)
    with (root / key).open('xb') as f:
        f.write(data)
    return key


def load(root, key):
    if len(key) != 64 or any(c not in '0123456789abcdef' for c in key):
        raise ValueError('Invalid version pointer')
    data = (root / key).read_bytes()
    model = json.loads(data)
    if (digest(data) != key or model['source'] != implementation() or
            model['rules'] != duel.RULES or model['ledger'] != LEDGER):
        raise ValueError('Model integrity mismatch')
    if model['version'] == PARENT and model['parent'] is None:
        return next(p for p in duel.SEEKERS if p.version == PARENT)
    if model['version'] != 'linear/1' or not model['parent'] or not model['training']:
        raise ValueError('Missing model provenance')
    return policy(model['weights'])


def install(root, key):
    load(root, key)
    temp = root / 'next'
    with temp.open('x') as f:
        f.write(key+'\n')
    if temp.read_text() != key+'\n':
        raise ValueError('Pointer write failed')
    temp.replace(root / 'current')


def summary(pairs):
    """Map -> 16 groups -> three styles -> four paired terminal scores."""
    def counts(values):
        return dict(wins=values.count(1), losses=values.count(-1), draws=values.count(0),
                    mean=sum(values)/len(values))

    def cell(rows):
        a, b = zip(*rows)
        if any(type(v) is not int or v not in (-1, 0, 1) for v in a+b):
            raise ValueError('Invalid terminal score')
        return dict(incumbent=counts(a), candidate=counts(b), delta=(sum(b)-sum(a))/len(a), n=len(a))

    if set(pairs) != set(duel.MAPS) or any(len(groups) != 16 or any(
            len(g) != len(STYLES) or any(len(s) != 4 or any(len(p) != 2 for p in s)
                                         for s in g) for g in groups)
            for groups in pairs.values()):
        raise ValueError('Incomplete paired sample')
    by_map, by_style, block, cells = {}, {}, {}, {}
    for name in duel.MAPS:
        groups = pairs[name]
        block[name] = [sum(b-a for s in g for a,b in s) for g in groups]
        by_map[name] = cell([p for g in groups for s in g for p in s])
        cells[name] = {s: cell([p for g in groups for p in g[i]]) for i,s in enumerate(STYLES)}
    for i, s in enumerate(STYLES):
        by_style[s] = cell([p for gs in pairs.values() for g in gs for p in g[i]])
    total = cell([p for gs in pairs.values() for g in gs for s in g for p in s])
    rng = Random(42005)
    boot = sorted(sum(block[m][rng.randrange(16)] for m in duel.MAPS for _ in range(16))
                  for _ in range(4000))
    passed = (boot[99] > 0 and all(c['delta'] >= 0 for c in by_map.values())
              and all(c['delta'] >= -.10 for c in by_style.values()))
    return dict(total=total, maps=by_map, styles=by_style, cells=cells,
                interval=[boot[i]/total['n'] for i in (99, 3899)], promote=passed)


def decide(root, incumbent, candidate, pairs):
    report = summary(pairs)
    if (root/'current').read_text() != incumbent+'\n':
        raise ValueError('Incumbent changed')
    load(root, incumbent)
    load(root, candidate)
    if json.loads((root/candidate).read_bytes())['parent'] != incumbent:
        raise ValueError('Wrong parent')
    (root/'decision.json').write_bytes(encode(report))
    if report['promote']:
        install(root, candidate)
    return report


def game(board, start, seeker, runner, stream):
    result, trace = duel.play(board, start, seeker, runner, stream)
    if duel.referee(board, start, trace) != result:
        raise ValueError('Referee disagreement')
    return NET[result], trace


def train(root, boards, dev, incumbent):
    rng = Random(42002)
    trials = []
    with (root/'training.jsonl').open('xb') as log:
        def trial(weights, actor):
            traces, net = [], 0
            for name in duel.MAPS:
                for i, start in enumerate(dev[name]):
                    for runner in duel.RUNNERS:
                        score, trace = game(boards[name], start, actor, runner, f'42003/{name}/{i}/0')
                        net += score
                        traces.append(trace)
            trials.append(dict(weights=weights, net=net))
            log.write(encode(dict(**trials[-1], traces=traces)))
            return net, weights, traces

        best = base = trial(START, incumbent)
        for _ in range(4):
            center = best[1]
            for _ in range(5):
                w = tuple(x + rng.randint(-r, r) for x, r in zip(center, WIDTH))
                attempt = trial(w, policy(w))
                if attempt[0] > best[0]:
                    best = attempt
    changed = sum(a != b for a,b in zip(base[2], best[2]))
    (root/'search.json').write_bytes(encode(dict(trials=trials, changed=changed)))
    return best[1] if changed else None, (base[2], best[2])


def check_actions(boards, dev, actor, traces):
    """Check disk policy on the recorded views, without generating another game."""
    for n, trace in enumerate(traces):
        index = n // len(STYLES)
        name, i = duel.MAPS[index//64], index%64
        board, start = boards[name], dev[name][i]
        rng = Random(f'42003/{name}/{i}/0/s')
        trail = ()
        for (s,r), (x,_) in zip(trace, trace[1:]):
            trail += (s,)
            if actor.choose(board, duel.observe(board, trail, r, start[2]), rng.random()) != x:
                raise ValueError('Reload changed a training action')


def run(ledger, root):
    raw = ledger.read_bytes()
    if digest(raw) != LEDGER or duel.RULES != 'room-duel/1':
        raise ValueError('Changed protocol input')
    history = json.loads(raw)
    boards = {m: duel.Board.load(m) for m in duel.MAPS}
    audit = {m: inventory(b, m, history[m]) for m,b in boards.items()}
    ready = all(len(a['available']) >= 16 for a in audit.values())
    held = {m: a['available'][:16] if ready else [] for m,a in audit.items()}
    root.mkdir()
    (root/'split.json').write_bytes(encode(dict(audit=audit, held=held, ledger=LEDGER)))
    if not ready:
        return 'insufficient_openings'
    dev = {m: history[m]['dev'] for m in boards}
    parent = freeze(root)
    install(root, parent)
    weights, traces = train(root, boards, dev, load(root, parent))
    if weights is None:
        return 'unchanged'
    child = freeze(root, parent, weights, digest((root/'training.jsonl').read_bytes()))
    actors = [load(root, k) for k in (parent, child)]
    for actor, records in zip(actors, traces):
        check_actions(boards, dev, actor, records)
    pairs = {m: [] for m in boards}
    with (root/'evaluation.jsonl').open('xb') as log:
        for m, starts in held.items():
            for i, start in enumerate(starts):
                group = []
                for runner in duel.RUNNERS:
                    style = []
                    for rep in range(4):
                        stream = f'42004/{m}/{i}/{rep}'
                        games = [game(boards[m], start, a, runner, stream) for a in actors]
                        log.write(encode(dict(stream=stream, start=start, runner=runner.version, games=games)))
                        style.append([g[0] for g in games])
                    group.append(style)
                pairs[m].append(group)
    return 'promoted' if decide(root, parent, child, pairs)['promote'] else 'retained'


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('ledger', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    status = run(args.ledger, args.output)
    print(status)
    if status == 'insufficient_openings':
        raise SystemExit(2)
