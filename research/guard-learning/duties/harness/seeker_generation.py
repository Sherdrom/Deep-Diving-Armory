"""Continue from a verified runner promotion in an isolated synthetic seeker registry."""
from argparse import ArgumentParser
from itertools import combinations
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from harness import duel_generation as gen, patrol_duel as duel
from harness import runner_generation as rg, synthetic_generation as sg
from harness.duel_generation import digest, encode

PRIOR = 'd9eb195072f65c539f346d6b6757c677f274cdba8de2aa28bb4559736ed67850'
PROTOCOL = '19ec9052f7274dd486775283f268faf9b3e1247e51d69f59e809857683f9ea77'
GRAPHS = '3322c80d981a159096e1675f87c685a0db907167ba197e57739a3ac9f3fe08be'
ROLES = ('current', 'parent', 'direct/1')


def read(path):
    return json.loads(path.read_bytes())


def lineage(root):
    """Follow content addresses. A bad pointer cannot select a fallback policy."""
    decision = read(root/'decision.json')
    key = (root/'current').read_text().strip()
    if (decision['promote'] is not True or decision['current'] != key
            or (root/'current').read_bytes() != (key+'\n').encode()):
        raise ValueError('Runner promotion and pointer disagree')
    active = rg.load(root, key)
    parent = read(root/key)['parent']
    if not parent or parent == key:
        raise ValueError('Missing distinct runner parent')
    previous = rg.load(root, parent)
    index, proof = read(root/'versions.json'), decision['replay']
    if (index[active.version] != key or index[previous.version] != parent
            or proof['current'] != digest((parent+'\n').encode())
            or any(proof[f] != digest((root/f).read_bytes())
                   for f in ('training.jsonl', 'versions.json', key, parent))):
        raise ValueError('Runner source mismatch')
    return key, parent


def inherit(archive, root):
    if digest(archive.read_bytes()) != PRIOR:
        raise ValueError('Unverified generation archive')
    root.mkdir()
    with ZipFile(archive) as z:
        for line in z.read('source.sha256').decode().splitlines():
            key, path = line.split()
            if digest((Path(__file__).resolve().parents[1]/path).read_bytes()) != key:
                raise ValueError('Changed source: '+path)
        for f in ('current', 'decision.json', 'versions.json', 'training.jsonl'):
            (root/f).write_bytes(z.read('league/'+f))
        key = (root/'current').read_text().strip()
        if rg.store(root, z.read('league/'+key)) != key:
            raise ValueError('Changed runner model')
        parent = read(root/key)['parent']
        if rg.store(root, z.read('league/'+parent)) != parent:
            raise ValueError('Changed runner parent')
        raw = z.read('held/graphs.json')
        retired = json.loads(z.read('league/retired.json'))
    lineage(root)
    old = json.loads(raw)
    if (digest(raw) != retired['manifest'] or digest(raw) != sg.GRAPHS
            or retired['retired'] != [g['name'] for g in old]):
        raise ValueError('Retirement ledger mismatch')
    return old


def invariant(g):
    """A difference proves non-isomorphism. Conservatively discard any collisions."""
    neighbors = {v: [] for v in range(1, g['n']+1)}
    for a, b in g['edges']:
        neighbors[a].append(b)
        neighbors[b].append(a)
    profile = sorted((len(ns), sorted(len(neighbors[j]) for j in ns)) for ns in neighbors.values())
    return digest(encode([g['n'], len(g['edges']), profile]))


def fixtures(old):
    seen, rows = set(map(invariant, old)), []
    for family in sg.FAMILIES:
        for n in range(32, 48):
            name = f'r45/{family}/{n}'
            for attempt in range(4):
                rng = Random(f'45001/{name}/{attempt}')
                tree = {(rng.randrange(1, j), j) for j in range(2, n+1)}
                pool = sorted(set(combinations(range(1, n+1), 2))-tree)
                edges = sorted(tree.union(rng.sample(pool, 2 if family == 'two_cycles' else n//2)))
                g = dict(name=name, family=family, n=n, attempt=attempt, edges=edges)
                signature = invariant(g)
                if signature not in seen:
                    seen.add(signature)
                    break
            else:
                raise ValueError('Insufficient distinct topologies')
            start, = duel.openings(sg.board(n, edges), '45002/'+name, 1)
            rows.append(dict(**g, signature=signature, start=start))
    return rows


def inputs(r42, plan, old):
    raw = (plan/'graphs.json').read_bytes()
    if digest(r42.read_bytes()) != sg.ARCHIVE or digest(raw) != GRAPHS or digest(
            (plan/'protocol.md').read_bytes()) != PROTOCOL:
        raise ValueError('Protocol input changed')
    with ZipFile(r42) as z:
        ledger = z.read('ledger.json')
    if digest(ledger) != gen.LEDGER or duel.RULES != 'room-duel/1':
        raise ValueError('Wrong training ledger or rules')
    history = json.loads(ledger)
    dev = {m: history[m]['dev'] for m in duel.MAPS}
    for m in duel.MAPS:
        if list(map(tuple, dev[m])) != duel.openings(duel.Board.load(m), '41001/'+m, 64):
            raise ValueError('Changed training opening')
    held = json.loads(raw)
    if len(held) != 32 or len(set(map(invariant, old+held))) != 64:
        raise ValueError('Repeated or missing topology')
    return dev, held


def train(root, cases, incumbent):
    rng, center, trials = Random(45003), gen.START, []
    with (root/'training.jsonl').open('xb') as log:
        for k in range(21):
            w = [x+rng.randint(-r, r) for x, r in zip(center, gen.WIDTH)] if k else None
            seeker = gen.policy(w) if k else incumbent
            games = [gen.game(b, start, seeker, runner, seed) for b, start, runner, seed in cases]
            if not k:
                baseline = games
            changed = sum(rg.diverged(a[1], b[1], 0) for a, b in zip(baseline, games))
            trials.append(dict(weights=w, net=sum(x[0] for x in games), changed=changed))
            log.write(encode(dict(**trials[-1], games=games)))
            if k and k % 5 == 0:
                best = rg.nominate(trials)
                if best is not None:
                    center = trials[best]['weights']
    (root/'search.json').write_bytes(encode(dict(trials=trials, selected=best)))
    return best


def reload_seekers(root, keys, cases):
    models = [gen.load(root, k) for k in keys]
    training = (root/'training.jsonl').read_bytes()
    log = list(map(json.loads, training.splitlines()))
    meta = read(root/keys[1])
    provenance = (root/'nomination.json').read_bytes()
    info = json.loads(provenance)
    best = rg.nominate(log)
    if (len(log) != 21 or info['trial'] != best or info['training'] != digest(training)
            or meta['training'] != digest(provenance) or meta['parent'] != keys[0]
            or meta['weights'] != log[best]['weights']):
        raise ValueError('Seeker lineage mismatch')
    for k, seeker in zip((0, best), models):
        if len(log[k]['games']) != len(cases) or len(cases) != 256:
            raise ValueError('Missing training evidence')
        for (b, start, runner, stream), (_, trace) in zip(cases, log[k]['games']):
            left, right = Random(stream+'/s'), Random(stream+'/r')
            a, q = (), ()
            for (s, r), (x, y) in zip(trace, trace[1:]):
                a, q = a+(s,), q+(r,)
                if (seeker.choose(b, duel.observe(b, a, r, start[2]), left.random()) != x or
                        runner.choose(b, duel.observe(b, q, s, start[2]), right.random()) != y):
                    raise ValueError('Reload changed an action')
    return models


def batch(root, dev, held, runners):
    current, parent = lineage(runners)
    fixed = next(r for r in duel.RUNNERS if r.version == ROLES[2])
    active = rg.load(runners, current)
    boards = {m: duel.Board.load(m) for m in duel.MAPS}
    cases = [(boards[m], start, opponent, f'45004/{m}/{i}/0') for m in duel.MAPS
             for i, start in enumerate(dev[m]) for opponent in (active, fixed)]
    key = gen.freeze(root)
    gen.install(root, key)
    best = train(root, cases, gen.load(root, key))
    if best is None:
        return None
    nomination = encode(dict(trial=best, training=digest((root/'training.jsonl').read_bytes()),
                             archive=PRIOR, opponents=[current, fixed.version], dev=digest(encode(dev)),
                             protocol=PROTOCOL, source=digest(Path(__file__).read_bytes())))
    (root/'nomination.json').write_bytes(nomination)
    child = gen.freeze(root, key, read(root/'search.json')['trials'][best]['weights'], digest(nomination))
    seekers = reload_seekers(root, (key, child), cases)
    if lineage(runners) != (current, parent):
        raise ValueError('Runner lineage changed')
    opponents = (rg.load(runners, current), rg.load(runners, parent), fixed)
    (root/'versions.json').write_bytes(encode(dict(incumbent=key, challenger=child,
        runners=dict(zip(ROLES, (current, parent, fixed.version))))))
    (root/'retired.json').write_bytes(encode(dict(manifest=GRAPHS, previous=sg.GRAPHS,
        retired={g['name']: g['signature'] for g in held})))
    with (root/'evaluation.jsonl').open('xb') as log:
        for j, g in enumerate(held):
            b = sg.board(g['n'], g['edges'])
            games = {r: [] for r in ROLES}
            for rep in range(4):
                stream = f"45005/{g['family']}/{j%16}/{rep}"
                for role, runner in zip(ROLES, opponents):
                    games[role].append([gen.game(b, g['start'], s, runner, stream) for s in seekers])
            log.write(encode(dict(graph=g['name'], games=games)))
    return key, child


def compare(pairs):
    """Rows = before, columns = after, both ordered catch, draw, escape."""
    matrix = [[0]*3 for _ in range(3)]
    for a, b in pairs:
        if any(type(v) is not int or v not in (-1, 0, 1) for v in (a, b)):
            raise ValueError('Invalid result')
        matrix[1-a][1-b] += 1
    def stats(values):
        return dict(catches=values.count(1), escapes=values.count(-1), draws=values.count(0),
                    net=sum(values), mean=sum(values)/len(values), catch_rate=values.count(1)/len(values))
    a, b = zip(*pairs)
    return dict(before=stats(a), after=stats(b), matrix=matrix, delta=(sum(b)-sum(a))/len(a),
                catch_delta=(b.count(1)-a.count(1))/len(a), changed_result=sum(x != y for x, y in pairs))


def assess(rows):
    if len(rows) != 32:
        raise ValueError('Incomplete holdout')
    blocks = {f: [] for f in sg.FAMILIES}
    cells = {f: {r: [] for r in ROLES} for f in sg.FAMILIES}
    contrasts, changes = [[], []], [0, 0]
    for j, row in enumerate(rows):
        f, games = sg.FAMILIES[j//16], row['games']
        if (row['graph'] != f'r45/{f}/{32+j%16}' or set(games) != set(ROLES)
                or any(len(v) != 4 for v in games.values())):
            raise ValueError('Incomplete or mispaired graph')
        diff = 0
        for role in ROLES:
            for pair in games[role]:
                a, b = (game[0] for game in pair)
                cells[f][role].append((a, b))
                diff += b-a
        blocks[f].append(diff)
        for old, new in zip(games['parent'], games['current']):
            for i, ((a,t), (b,u)) in enumerate(zip(old, new)):
                changes[i] += rg.diverged(t, u, 1)
                contrasts[i].append((a, b))
    families = {f: compare(sum(row.values(), [])) for f, row in cells.items()}
    opponents = {r: compare([v for row in cells.values() for v in row[r]]) for r in ROLES}
    rng = Random(45006)
    boot = sorted(sum(blocks[f][rng.randrange(16)] for f in sg.FAMILIES for _ in range(16))
                  for _ in range(4000))
    passed = (boot[99] > 0 and all(v['delta'] >= 0 for v in families.values())
              and all(v['delta'] >= -.10 for v in opponents.values()))
    return dict(total=compare([v for row in cells.values() for group in row.values() for v in group]),
                families=families, opponents=opponents, graph_net_differences=blocks,
                cells={f: {r: compare(v) for r, v in row.items()} for f, row in cells.items()},
                parent_to_current={s: dict(**compare(contrasts[i]), changed=changes[i])
                                   for i, s in enumerate(('incumbent', 'challenger'))},
                interval=[boot[i]/384 for i in (99, 3899)], promote=passed)


def execute(r42, r44, plan, root):
    runners, seekers = root/'runners', root/'seekers'
    old = inherit(r44, runners)
    dev, held = inputs(r42, plan, old)
    seekers.mkdir()
    return batch(seekers, dev, held, runners)


def fingerprint(root):
    return {side: sg.fingerprints(root/side) for side in ('seekers', 'runners')}


def run(r42, r44, plan, root):
    root.mkdir()
    keys = execute(r42, r44, plan, root)
    if not keys:
        return 'unchanged'
    first = fingerprint(root)
    with TemporaryDirectory() as tmp:
        other = Path(tmp)
        if execute(r42, r44, plan, other) != keys or fingerprint(other) != first:
            raise ValueError('Reproduction mismatch')
    seekers = root/'seekers'
    lineage(root/'runners')
    if fingerprint(root) != first or (seekers/'current').read_text() != keys[0]+'\n':
        raise ValueError('Registry changed')
    for key in keys:
        gen.load(seekers, key)
    report = assess(list(map(json.loads, (seekers/'evaluation.jsonl').read_bytes().splitlines())))
    report.update(replay=first, current=keys[1] if report['promote'] else keys[0])
    (seekers/'decision.json').write_bytes(encode(report))
    if report['promote']:
        gen.install(seekers, keys[1])
    return 'promoted' if report['promote'] else 'retained'


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    for arg in ('r42', 'r44', 'plan', 'output'):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    print(run(args.r42, args.r44, args.plan, args.output))
