"""One sealed synthetic-graph experiment. The original maps have no promotion pointer here."""
from argparse import ArgumentParser
from itertools import combinations
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from types import MappingProxyType
from zipfile import ZipFile

from harness import duel_generation as gen, patrol_duel as duel
from harness.duel_generation import digest, encode

FAMILIES = ('two_cycles', 'many_cycles')
ARCHIVE = '0bd36cef720102908bfa6676ea19fc86148b2544063f5c1274f68323cefe30a9'
PROTOCOL = '7407fefcd58626b27512ebb3e1a12ad120301eab5b74dee89cf114fd7f98e50f'
GRAPHS = 'c38157441f165f543fd9f2181ae7f255d1c1361a0cbab67c0ae83e408ee1bcc8'


def board(n, edges):
    links = {j: set() for j in range(1, n+1)}
    for a, b in edges:
        if type(a) is not int or type(b) is not int or not 1 <= a < b <= n or b in links[a]:
            raise ValueError('Invalid or repeated edge')
        links[a].add(b)
        links[b].add(a)
    links = {j: tuple(sorted(v)) for j, v in links.items()}
    distances = {}
    for s in links:
        q, d = [s], {s: 0}
        for a in q:
            for b in links[a]:
                if b not in d:
                    d[b] = d[a]+1
                    q.append(b)
        if len(d) != n:
            raise ValueError('Disconnected graph')
        distances[s] = MappingProxyType(d)
    return duel.Board(MappingProxyType(links), MappingProxyType(distances))


def fixtures():
    rows, specs = [], set()
    for family in FAMILIES:
        for n in range(32, 48):
            name = f'{family}/{n}'
            rng = Random('43001/'+name)
            tree = {(rng.randrange(1, j), j) for j in range(2, n+1)}
            pool = sorted(set(combinations(range(1, n+1), 2))-tree)
            extra = 2 if family == 'two_cycles' else n//2
            edges = sorted(tree.union(rng.sample(pool, extra)))
            if n in (31, 53, 92, 124) or (n, len(edges)) in specs or len(edges) != n-1+extra:
                raise ValueError('Topology overlap or wrong cycle count')
            specs.add((n, len(edges)))
            start, = duel.openings(board(n, edges), '43002/'+name, 1)
            rows.append(dict(family=family, name=name, n=n, edges=edges, start=start))
    return rows


def inputs(archive, plan):
    if digest(archive.read_bytes()) != ARCHIVE or digest((plan/'protocol.md').read_bytes()) != PROTOCOL:
        raise ValueError('Changed training archive or protocol')
    with ZipFile(archive) as z:
        for line in z.read('source.sha256').decode().splitlines():
            key, path = line.split()
            if path.startswith(('harness/', '../../../sub/')):
                if digest((Path(__file__).resolve().parents[1]/path).read_bytes()) != key:
                    raise ValueError('Changed training source: '+path)
        raw = z.read('ledger.json')
    if digest(raw) != gen.LEDGER or duel.RULES != 'room-duel/1':
        raise ValueError('Wrong rules or training ledger')
    ledger = json.loads(raw)
    dev = {m: ledger[m]['dev'] for m in duel.MAPS}
    for m in duel.MAPS:
        if list(map(tuple, dev[m])) != duel.openings(duel.Board.load(m), '41001/'+m, 64):
            raise ValueError('Changed training starts')
    data = (plan/'graphs.json').read_bytes()
    if digest(data) != GRAPHS:
        raise ValueError('Unsealed evaluation fixtures')
    return dev, json.loads(data)


def schedule():
    for family in FAMILIES:
        for i in range(16):
            for style in gen.STYLES:
                for rep in range(4):
                    yield f'{family}/{32+i}', style, f'42004/{family}/{i}/{rep}'


def evaluate(root, graphs, actors):
    runners = {r.version:r for r in duel.RUNNERS}
    with (root/'evaluation.jsonl').open('xb') as log:
        for name, style, stream in schedule():
            b, start = graphs[name]
            games = [gen.game(b, start, a, runners[style], stream) for a in actors]
            log.write(encode(dict(graph=name, runner=style, stream=stream, games=games)))


def batch(root, dev, graphs):
    parent = gen.freeze(root)
    gen.install(root, parent)
    training = {m: duel.Board.load(m) for m in duel.MAPS}
    weights, traces = gen.train(root, training, dev, gen.load(root, parent))
    if any(len(rows) != 384 for rows in traces):
        raise ValueError('Incomplete training evidence')
    if weights is None:
        return parent, None
    child = gen.freeze(root, parent, weights, digest((root/'training.jsonl').read_bytes()))
    actors = [gen.load(root, key) for key in (parent, child)]
    for actor, records in zip(actors, traces):
        gen.check_actions(training, dev, actor, records)
    evaluate(root, graphs, actors)
    return parent, child


def scores(records):
    """Keep the four common streams and all three styles together within each graph."""
    blocks = {f: [] for f in FAMILIES}
    styles = {s: [] for s in gen.STYLES}
    cells = {f: {s: [] for s in gen.STYLES} for f in FAMILIES}
    if len(records) != 384:
        raise ValueError('Incomplete evaluation')
    for i, (row, expected) in enumerate(zip(records, schedule())):
        name, style, stream = expected
        if (row['graph'], row['runner'], row['stream']) != expected:
            raise ValueError('Unpaired stream or graph')
        family = name.split('/')[0]
        a, b = (g[0] for g in row['games'])
        if any(type(v) is not int or v not in (-1, 0, 1) for v in (a, b)):
            raise ValueError('Invalid score')
        if i % 12 == 0:
            blocks[family].append(0)
        blocks[family][-1] += b-a
        styles[style].append((a, b))
        cells[family][style].append((a, b))

    def totals(values):
        return dict(wins=values.count(1), losses=values.count(-1), draws=values.count(0),
                    mean=sum(values)/len(values))

    def cell(rows):
        a, b = zip(*rows)
        return dict(incumbent=totals(a), candidate=totals(b), delta=(sum(b)-sum(a))/len(a))

    families = {f: cell(sum(row.values(), [])) for f, row in cells.items()}
    by_style = {s: cell(v) for s, v in styles.items()}
    rng = Random(42005)
    boot = sorted(sum(blocks[f][rng.randrange(16)] for f in FAMILIES for _ in range(16))
                  for _ in range(4000))
    passed = (boot[99] > 0 and all(v['delta'] >= 0 for v in families.values())
              and all(v['delta'] >= -.1 for v in by_style.values()))
    return dict(total=cell(sum(styles.values(), [])), families=families, styles=by_style,
                cells={f: {s: cell(v) for s, v in row.items()} for f, row in cells.items()},
                graph_net_differences=blocks, interval=[boot[i]/384 for i in (99, 3899)], promote=passed)


def fingerprints(root):
    return {p.name: digest(p.read_bytes()) for p in root.iterdir()}


def run(archive, plan, root):
    dev, held = inputs(archive, plan)
    dev_key = digest(encode(dev))
    graphs = {g['name']: (board(g['n'], g['edges']), tuple(g['start'])) for g in held}
    if set(graphs) != {name for name, _, _ in schedule()} or set(dev) & set(graphs):
        raise ValueError('Missing or overlapping graphs')
    root.mkdir()
    parent, child = batch(root, dev, graphs)
    if child is None:
        return 'unchanged'
    proof = fingerprints(root)
    with TemporaryDirectory() as tmp:
        repeat = Path(tmp)
        if batch(repeat, dev, graphs) != (parent, child) or fingerprints(repeat) != proof:
            raise ValueError('Non-reproducible batch')
    if (fingerprints(root) != proof or (root/'current').read_text() != parent+'\n'
            or digest(encode(dev)) != dev_key or digest((plan/'graphs.json').read_bytes()) != GRAPHS):
        raise ValueError('Experiment changed during replay')
    gen.load(root, parent)
    gen.load(root, child)
    model = json.loads((root/child).read_bytes())
    if model['parent'] != parent or model['training'] != proof['training.jsonl']:
        raise ValueError('Broken candidate lineage')
    report = scores(list(map(json.loads, (root/'evaluation.jsonl').read_bytes().splitlines())))
    report.update(line='synthetic/1', protocol=PROTOCOL, graphs=GRAPHS, dev=dev_key,
                  implementation=digest(Path(__file__).read_bytes()), replay=proof,
                  incumbent=parent, candidate=child, current=child if report['promote'] else parent)
    (root/'decision.json').write_bytes(encode(report))
    if report['promote']:
        gen.install(root, child)
    return 'promoted' if report['promote'] else 'retained'


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path, help='Pinned round 42 ZIP')
    parser.add_argument('plan', type=Path, help='Directory with protocol.md and graphs.json')
    parser.add_argument('output', type=Path, help='New synthetic registry only')
    args = parser.parse_args()
    print(run(args.archive, args.plan, args.output))
