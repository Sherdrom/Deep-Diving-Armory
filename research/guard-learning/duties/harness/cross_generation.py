"""Read-only three-generation comparison on independent graphs."""
from argparse import ArgumentParser
from itertools import combinations
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from harness import league as l
from harness.duel_generation import digest, encode
from harness.league_run import sources
from harness.seeker_generation import read

a = l.a
ARCHIVE = '2b6dea2a8258c4027de62edc5badc3fa9007762a44672584bf5a0fb29e08a36f'
HEAD = 'df7f2a116377573aeececf634ca85d99527dcd3c3c261936c8af9d9d92122ed0'
GENERATIONS = ('first', 'previous', 'current')
MAIN = ('active', 'fixed', 'history')
FOES = (*MAIN, 'control')


def load(archive):
    if digest(archive.read_bytes()) != ARCHIVE:
        raise ValueError('Wrong archive')
    with TemporaryDirectory() as tmp, ZipFile(archive) as z:
        sources(z.read('source.sha256'))
        prefix = 'experiment/continuous/'
        z.extractall(tmp, [n for n in z.namelist() if n.startswith(prefix)])
        root = Path(tmp)/prefix
        state, retired, head = l.restore(root)
        if head != HEAD or len(retired) != 288 or len(set(retired.values())) != 288:
            raise ValueError('Wrong league head or ledger')
        models = state['models'][l.RUN]
        current = state['pointers'][l.RUN]
        previous = models[current]['parent']
        first = models[previous]['parent']
        runners = dict(first=first, previous=previous, current=current)
        inputs = read(root/'00000003/input.json')
        last = read(root/'00000004/input.json')
        two, three, four = (read(root/f'{i:08}/decision.json') for i in (2, 3, 4))
        seekers = dict({k: inputs[k] for k in MAIN}, control=four['candidate'])
        if (models[first].get('parent') or previous != state['former'][l.RUN]
                or inputs['incumbent'] != previous or three['candidate'] != current or three['action'] != 'promote'
                or last['active'] != current or seekers['active'] != state['pointers'][l.SEEK]
                or seekers['fixed'] != state['fixed'][l.SEEK] or seekers['history'] != two['candidate']
                or any(d['action'] != 'retain' or d['candidate'] not in state['rejected'][l.SEEK] for d in (two, four))
                or len(set(runners.values())) != 3 or len(set(seekers.values())) != 4):
            raise ValueError('Inconsistent lineage or opponent')
    ids = dict(runners=runners, seekers=seekers)
    actors = {s: {k:l.policy(state, s, key) for k,key in keys.items()} for s,keys in ids.items()}
    return ids, retired, actors


def allocate(retired):
    seen = set(retired.values())
    graphs = []
    for family in a.sg.FAMILIES:
        for n in range(32, 48):
            name = f'r49/{family}/{n}'
            for attempt in range(4):
                rng = Random(f'49001/{name}/{attempt}')
                tree = {(rng.randrange(1, j), j) for j in range(2, n+1)}
                pool = sorted(set(combinations(range(1, n+1), 2))-tree)
                edges = sorted(tree.union(rng.sample(pool, 2 if family == 'two_cycles' else n//2)))
                g = dict(name=name, family=family, n=n, edges=edges, attempt=attempt)
                sig = a.prev.invariant(g)
                if sig not in seen:
                    seen.add(sig)
                    break
            else:
                raise ValueError('No new topology')
            start, = a.duel.openings(a.sg.board(n, edges), '49002/'+name, 1)
            graphs.append(dict(**g, signature=sig, start=start))
    return graphs


PLAN = '78bdc924a1e3e3086b304ba74e8020df74a85b44edbdd463bdb5d77b9d1027ad'
PROTOCOL = '03edbfe3505366d6a63421b2a04a760078f50f56d7727152c8b61b4e698edd9d'


def exclusions(folder, prior):
    """Seed subsequent reservations with this verified union, not just the training head."""
    raw = (folder/'plan.json').read_bytes()
    if digest(raw) != PLAN or digest((folder/'protocol.md').read_bytes()) != PROTOCOL:
        raise ValueError('Unsealed protocol')
    plan = json.loads(raw)
    full = l.extend(prior, plan['graphs'])
    delta = {k:v for k,v in full.items() if k not in prior}
    if (digest(encode(prior)) != plan['prior'] or (plan['archive'], plan['head']) != (ARCHIVE, HEAD)
            or any((folder/(name+'.json')).read_bytes() != encode(data) or digest(encode(data)) != plan[name]
                   for name, data in [('delta', delta), ('retired', full)])):
        raise ValueError('Broken retirement ledger')
    return full


def fixtures(archive, folder):
    ids, prior, actors = load(archive)
    exclusions(folder, prior)
    plan = read(folder/'plan.json')
    if plan['identities'] != ids:
        raise ValueError('Roster changed')
    for j, g in enumerate(plan['graphs']):
        board = a.sg.board(g['n'], g['edges'])
        start, = a.duel.openings(board, '49002/'+g['name'], 1)
        if list(start) != g['start']:
            raise ValueError('Opening changed')
        seeds = [f"49003/{g['family']}/{j%16}/{rep}" for rep in range(2)]
        yield g['name'], board, start, seeds, actors


def batch(archive, folder, path):
    with path.open('xb') as f:
        for name, b, start, seeds, actors in fixtures(archive, folder):
            streams = []
            for seed in seeds:
                games = {k: {r: a.rg.play(b, start, actors[l.SEEK][k], actors[l.RUN][r], seed)
                             for r in GENERATIONS} for k in FOES}
                streams.append(dict(seed=seed, games=games))
            f.write(encode(dict(graph=name, streams=streams)))


def validate(archive, folder, rows):
    """Reload all seven versions and check the recorded private draws without new games."""
    if len(rows) != 32:
        raise ValueError('Missing graph')
    count = 0
    for row, (name, b, start, seeds, actors) in zip(rows, fixtures(archive, folder)):
        if row['graph'] != name or [s['seed'] for s in row['streams']] != seeds:
            raise ValueError('Mismatched stream')
        for stream in row['streams']:
            if set(stream['games']) != set(FOES):
                raise ValueError('Incomplete opponent set')
            for k, games in stream['games'].items():
                if set(games) != set(GENERATIONS):
                    raise ValueError('Incomplete generation set')
                for r, (score, trace) in games.items():
                    result = a.duel.referee(b, start, trace)
                    if type(score) is not int or score != -a.gen.NET[result]:
                        raise ValueError('Disputed result')
                    left, right = Random(stream['seed']+'/s'), Random(stream['seed']+'/r')
                    u, v = (), ()
                    for (s, m), (x, y) in zip(trace, trace[1:]):
                        u, v = u+(s,), v+(m,)
                        sv, rv = a.duel.observe(b, u, m, start[2]), a.duel.observe(b, v, s, start[2])
                        if (actors[l.SEEK][k].choose(b, sv, left.random()) != x
                                or actors[l.RUN][r].choose(b, rv, right.random()) != y):
                            raise ValueError('Action identity mismatch')
                        count += 2
    return count


def compare(blocks, samples):
    pairs = [p for block in blocks for p in block]
    diffs = [(sum(y-x for x,y in ps), sum((y == 1)-(x == 1) for x,y in ps)) for ps in blocks]
    ci = {}
    for axis, metric in enumerate(('net', 'escape')):
        values = [d[axis] for d in diffs]
        boot = sorted(sum(values[i] for i in draw)/len(pairs) for draw in samples)
        ci[metric] = [boot[99], boot[3899]]
    families = {k:a.compare(pairs[j*len(pairs)//2:(j+1)*len(pairs)//2]) for j,k in enumerate(a.sg.FAMILIES)}
    order = (1, -1, 0)
    matrix = [[pairs.count((x,y)) for y in order] for x in order]
    return dict(**a.compare(pairs), intervals=ci, families=families, matrix=matrix, graph_diffs=diffs,
                improved=sum(w>0 for _,w in diffs), declined=sum(w<0 for _,w in diffs))


def assess(rows):
    rng = Random(49004)
    draws = [[16*f+rng.randrange(16) for f in range(2) for _ in range(16)] for _ in range(4000)]
    scopes = {}
    for group in ('main', *FOES):
        roles = MAIN if group == 'main' else [group]
        cells = [[s['games'][k] for s in row['streams'] for k in roles] for row in rows]
        results = {}
        for old, new in combinations(GENERATIONS, 2):
            blocks = [[(g[old][0], g[new][0]) for g in graph] for graph in cells]
            results[new+'-'+old] = compare(blocks, draws)
        scopes[group] = results
    primary = scopes['main']['current-previous']
    gates = dict(escape=primary['intervals']['escape'][0] > 0, net=primary['delta'] >= 0,
                 families=all(v['success_delta'] >= 0 for v in primary['families'].values()))
    return dict(scopes=scopes, gates=gates, replicated=all(gates.values()))


def run(archive, folder, output):
    sources((folder/'source.sha256').read_bytes())
    output.mkdir()
    first, other = output/'evaluation.jsonl', output/'replay.jsonl'
    batch(archive, folder, first)
    batch(archive, folder, other)
    raw = first.read_bytes()
    if digest(raw) != digest(other.read_bytes()) or raw != other.read_bytes():
        raise ValueError('Reproduction mismatch')
    rows = list(map(json.loads, raw.splitlines()))
    actions = validate(archive, folder, rows)
    report = dict(**assess(rows), actions=actions, traces=digest(raw), plan=PLAN, protocol=PROTOCOL, head=HEAD)
    l.write(output, 'report.json', report)
    return report['replicated']


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    for name in ('archive', 'folder', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(encode(dict(replicated=run(args.archive, args.folder, args.output))).decode(), end='')
