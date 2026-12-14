"""One offline runner nomination. Only the new synthetic runner registry can change."""
from argparse import ArgumentParser
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from harness import duel_generation as gen, patrol_duel as duel, synthetic_generation as sg
from harness.duel_generation import digest, encode

ARCHIVE = '670be2b6f7a68fa4e075cd1e0902518acaaa8fae40ae34d6ff8616e5e9f502e4'
PROTOCOL = '1af62f99f7ee50e4bf5aa1a031f0a371fc3c999f0535e3e650c68c53e88341ad'
TRIAL = 'd010230f6233bb9b9ce7fe8d1b6d36cf8eec7286583e98fef1b265439e2648f9'
ANCESTOR = '8f356ce11d1446a3cc4f99f493896f97f19b21581871034528d17f52203acfd5'
BASE, CHILD, PAST = 'avoid/1', 'runner-linear/1', 'r43-trial-7'
FOES = ('scan/1', 'intercept/1', PAST)
FIXED = {p.version: p for p in (*duel.SEEKERS, *duel.RUNNERS)}
CENTER, WIDTH = (48, 14, 1, 0, 0, 0, 0), (20, 5, 3, 2, 5, 24, 18)


def policy(weights):
    if len(weights) != len(WIDTH) or any(type(w) is not int for w in weights):
        raise ValueError('Invalid runner weights')

    def choose(b, v, draw):
        other, here = v.visible, v.trail[-1]
        possible = () if other is None else b.links[other]
        nearest = min((b.distance[j][here] for j in possible), default=None)

        def cost(i):
            hits = [j for j in possible if i == j or (i == other and j == here)]
            x = (len(hits), b.distance[i][v.exit], v.trail.count(i), -len(b.links[i]),
                 -b.distance[i].get(other, 0), -int(i == v.exit),
                 sum(b.distance[j][here] == nearest for j in hits))
            return sum(w*t for w, t in zip(weights, x))
        return duel._best(v.legal, draw, cost)
    return duel.Policy(CHILD, choose)


def diverged(a, b, side):
    if a == b:
        return False
    for x, y in zip(a, b):
        if x != y:
            if x[1-side] != y[1-side]:
                raise ValueError('The unchanged seat diverged before seeing a different view')
            return True
    raise ValueError('Truncated paired trace')


def play(board, start, seeker, runner, stream):
    score, trace = gen.game(board, start, seeker, runner, stream)
    return -score, trace


def training_cases(boards, dev):
    for m in duel.MAPS:
        for i, start in enumerate(dev[m]):
            for foe in FOES[:2]:
                yield boards[m], start, foe, f'44003/{m}/{i}/0'


def nominate(trials):
    return max((i for i, t in enumerate(trials) if i and t['changed']),
               key=lambda i: trials[i]['net'], default=None)


def train(root, cases, actors):
    if len(cases) != 256 or set(actors) != {BASE, *FOES[:2]}:
        raise ValueError('Unexpected training batch or opponent')
    rng, center, trials = Random(44002), CENTER, []
    with (root/'training.jsonl').open('xb') as log:
        for k in range(21):
            w = [x+rng.randint(-r, r) for x, r in zip(center, WIDTH)] if k else None
            runner = policy(w) if k else actors[BASE]
            games = [play(b, start, actors[f], runner, seed) for b, start, f, seed in cases]
            if not k:
                baseline = games
            changed = sum(diverged(a[1], b[1], 1) for a, b in zip(baseline, games))
            trials.append(dict(weights=w, changed=changed, net=sum(g[0] for g in games)))
            log.write(encode(dict(**trials[-1], games=games)))
            if k and k % 5 == 0:
                best = nominate(trials)
                if best is not None:
                    center = trials[best]['weights']
    (root/'search.json').write_bytes(encode(dict(trials=trials, selected=best)))
    return best


def record(name, **fields):
    return encode(dict(version=name, rules=duel.RULES, protocol=PROTOCOL,
                       source={**gen.implementation(), 'runner': digest(Path(__file__).read_bytes())},
                       **fields))


def store(root, raw):
    key = digest(raw)
    with (root/key).open('xb') as out:
        out.write(raw)
    return key


def candidate(root):
    raw = (root/'training.jsonl').read_bytes()
    rows = list(map(json.loads, raw.splitlines()))
    k = nominate(rows)
    if len(rows) != 21 or k is None:
        raise ValueError('Missing eligible runner')
    return record(CHILD, weights=rows[k]['weights'], trial=k, parent=digest(record(BASE)),
                  ledger=gen.LEDGER, opponents=FOES[:2], seed=44002, training=digest(raw))


def historical(root):
    raw = (root/'trial7.json').read_bytes()
    if digest(raw) != TRIAL:
        raise ValueError('Wrong archived trial')
    return record(PAST, weights=json.loads(raw)['weights'], trial=7, parent=ANCESTOR,
                  archive=ARCHIVE, training=TRIAL, evaluation_only=True)


def load(root, key):
    if len(key) != 64 or any(c not in '0123456789abcdef' for c in key):
        raise ValueError('Invalid version hash')
    raw = (root/key).read_bytes()
    meta = json.loads(raw)
    name = meta['version']
    expected = candidate(root) if name == CHILD else historical(root) if name == PAST else record(name)
    if digest(raw) != key or raw != expected:
        raise ValueError('Version or lineage mismatch')
    if name == CHILD:
        return policy(meta['weights'])
    if name == PAST:
        return duel.Policy(PAST, gen.policy(meta['weights']).choose)
    return FIXED[name]


def install(root, key):
    if load(root, key).version not in (BASE, CHILD):
        raise ValueError('Only runner versions may be installed')
    temp = root/'next'
    with temp.open('x') as out:
        out.write(key+'\n')
    if temp.read_text() != key+'\n':
        raise ValueError('Bad pointer')
    temp.replace(root/'current')


def check_runners(root, cases, actors, selected):
    data = (root/'training.jsonl').read_bytes().splitlines()
    for k, name in ((0, BASE), (selected, CHILD)):
        games = json.loads(data[k])['games']
        if len(games) != len(cases) or len(cases) != 256:
            raise ValueError('Incomplete training data')
        for (b, start, foe, seed), (_, trace) in zip(cases, games):
            left, right = Random(seed+'/s'), Random(seed+'/r')
            a, q = (), ()
            for (s, r), (x, y) in zip(trace, trace[1:]):
                a, q = a+(s,), q+(r,)
                if (actors[foe].choose(b, duel.observe(b, a, r, start[2]), left.random()) != x or
                        actors[name].choose(b, duel.observe(b, q, s, start[2]), right.random()) != y):
                    raise ValueError('Reload changed a training action')


def import_trial(root, archive, boards, dev):
    with ZipFile(archive) as z:
        if store(root, z.read('league/'+ANCESTOR)) != ANCESTOR or gen.load(root, ANCESTOR).version != FOES[1]:
            raise ValueError('Wrong historical parent')
        raw = z.read('league/training.jsonl').splitlines(keepends=True)[7]
    (root/'trial7.json').write_bytes(raw)
    key = store(root, historical(root))
    old = json.loads(raw)
    if len(old['traces']) != 384:
        raise ValueError('Missing historical actions')
    gen.check_actions(boards, dev, load(root, key), old['traces'])
    net = 0
    for j, trace in enumerate(old['traces']):
        m = duel.MAPS[j//192]
        net += gen.NET[duel.referee(boards[m], dev[m][j//3 % 64], trace)]
    if net != old['net']:
        raise ValueError('Wrong historical score')
    return key


def evaluate(root, graphs, actors):
    retired = dict(manifest=sg.GRAPHS, line='runner/1', retired=[g['name'] for g in graphs])
    (root/'retired.json').write_bytes(encode(retired))
    with (root/'evaluation.jsonl').open('xb') as log:
        for j, g in enumerate(graphs):
            b, start = sg.board(g['n'], g['edges']), g['start']
            games = {f: [] for f in FOES}
            for rep in range(4):
                seed = f"44004/{g['family']}/{j%16}/{rep}"
                for f in FOES:
                    games[f].append([play(b, start, actors[f], actors[r], seed) for r in (BASE, CHILD)])
            log.write(encode(dict(graph=g['name'], games=games)))


def batch(root, dev, archive, graphs):
    boards = {m: duel.Board.load(m) for m in duel.MAPS}
    keys = {v: store(root, record(v)) for v in (BASE, *FOES[:2])}
    install(root, keys[BASE])
    cases = list(training_cases(boards, dev))
    selected = train(root, cases, {v: load(root, key) for v, key in keys.items()})
    if selected is None:
        return None
    keys[CHILD] = store(root, candidate(root))
    if json.loads((root/keys[CHILD]).read_bytes())['trial'] != selected:
        raise ValueError('Nomination changed on disk')
    keys[PAST] = import_trial(root, archive, boards, dev)
    (root/'versions.json').write_bytes(encode(keys))
    actors = {v: load(root, key) for v, key in keys.items()}
    check_runners(root, cases, actors, selected)
    evaluate(root, graphs, actors)
    return keys


def totals(pairs):
    def outcome(values):
        return dict(escapes=values.count(1), caught=values.count(-1), draws=values.count(0),
                    net=sum(values), mean=sum(values)/len(values))
    a, b = zip(*pairs)
    return dict(incumbent=outcome(a), challenger=outcome(b), delta=(sum(b)-sum(a))/len(a))


def assess(rows):
    if len(rows) != 32:
        raise ValueError('Incomplete holdout')
    blocks = {family: [] for family in sg.FAMILIES}
    cells = {family: {f: [] for f in FOES} for family in sg.FAMILIES}
    contrasts = {r: {f: dict(changed=0, score_changed=0) for f in FOES[:2]} for r in (BASE, CHILD)}
    for j, row in enumerate(rows):
        family, games = sg.FAMILIES[j//16], row['games']
        if (row['graph'] != f'{family}/{32+j%16}' or set(games) != set(FOES)
                or any(len(v) != 4 for v in games.values())):
            raise ValueError('Unpaired graph or opponent')
        diff = 0
        for f in FOES:
            for i, pair in enumerate(games[f]):
                a, b = (g[0] for g in pair)
                if any(type(v) is not int or v not in (-1, 0, 1) for v in (a, b)):
                    raise ValueError('Invalid net score')
                cells[family][f].append((a, b))
                diff += b-a
                if f != PAST:
                    for r, (score, trace), (old, history) in zip((BASE, CHILD), pair, games[PAST][i]):
                        contrasts[r][f]['changed'] += diverged(trace, history, 0)
                        contrasts[r][f]['score_changed'] += score != old
        blocks[family].append(diff)
    families = {k: totals(sum(group.values(), [])) for k, group in cells.items()}
    opponents = {f: totals([p for group in cells.values() for p in group[f]]) for f in FOES}
    rng = Random(44005)
    boot = sorted(sum(b[rng.randrange(16)] for b in blocks.values() for _ in range(16)) for _ in range(4000))
    passed = (boot[99] > 0 and all(v['delta'] >= 0 for v in families.values())
              and all(v['delta'] >= -.1 for v in opponents.values()))
    return dict(total=totals([p for group in cells.values() for ps in group.values() for p in ps]),
                families=families, opponents=opponents, history_vs_fixed=contrasts,
                cells={k: {f: totals(ps) for f, ps in group.items()} for k, group in cells.items()},
                graph_differences=blocks, interval=[boot[i]/384 for i in (99, 3899)], promote=passed)


def inputs(r42, r43, plan):
    if digest(r43.read_bytes()) != ARCHIVE or digest((plan/'protocol.md').read_bytes()) != PROTOCOL:
        raise ValueError('Archive or protocol mismatch')
    with ZipFile(r43) as z:
        if z.read('status.txt') != b'unchanged\n' or 'league/evaluation.jsonl' in z.namelist():
            raise ValueError('Previously used holdout')
        for line in z.read('source.sha256').decode().splitlines():
            key, path = line.split()
            if path.startswith('harness/') and digest((Path(__file__).resolve().parents[1]/path).read_bytes()) != key:
                raise ValueError('Changed source: '+path)
    return sg.inputs(r42, plan/'held')


def run(r42, r43, plan, root):
    dev, graphs = inputs(r42, r43, plan)
    root.mkdir()
    keys = batch(root, dev, r43, graphs)
    if keys is None:
        return 'unchanged'
    first = sg.fingerprints(root)
    with TemporaryDirectory() as tmp:
        other = Path(tmp)
        if batch(other, dev, r43, graphs) != keys or sg.fingerprints(other) != first:
            raise ValueError('Reproduction mismatch')
    if (sg.fingerprints(root) != first or (root/'current').read_text() != keys[BASE]+'\n'
            or inputs(r42, r43, plan) != (dev, graphs)):
        raise ValueError('Inputs or registry changed')
    for name, key in keys.items():
        if load(root, key).version != name:
            raise ValueError('Identity mismatch')
    report = assess(list(map(json.loads, (root/'evaluation.jsonl').read_bytes().splitlines())))
    report.update(replay=first, current=keys[CHILD if report['promote'] else BASE])
    (root/'decision.json').write_bytes(encode(report))
    if report['promote']:
        install(root, keys[CHILD])
    return 'promoted' if report['promote'] else 'retained'


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    for arg in ('r42', 'r43', 'plan', 'output'):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    print(run(args.r42, args.r43, args.plan, args.output))
