"""Deterministic C1/C2 training reserves. Reads pinned static inputs, never a live job."""
import argparse
import ast
from collections import Counter
import gzip
from hashlib import sha256
from importlib.util import spec_from_file_location, module_from_spec
import json
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RULES = HERE.parent / 'eval_splits'
SCHEMA = 'native-train-openings/1'
RANGES = {'deep_close_combat_1': 220000, 'deep_close_combat_2': 230000}
SIZE = 4096
SEEN = 'deep_meet_on_the_battleground'
META = Path.home() / 'Library/Application Support/Deep-Diving-Armory/ResearchArchives/opening-isolation-110V-gENobMT4.zip'
REGISTRY = '3108c4cc60ed94db896d9af42c49c53aa8eec10699b17b79f6c66547b78b56ce'
ROLE = dict(tier=8, seats=['h0', 'h1'], hunter='deep_ghost_hunter_elite', team=0, hunterKit=0,
            opponent='ddacrew', opponentTeam=1, station='Hunter', route=6, executor='registered',
            barrier='None', mode='N', hunters=2)


def need(ok, why):
    if not ok:
        raise ValueError(why)


def pinned(path, digest):
    raw = path.read_bytes()
    need(sha256(raw).hexdigest() == digest, 'source '+path.name)
    return raw


def rules(module, digest):
    # Load only the pure, hash-pinned geometry helpers. Never call blob/generate/verify.
    path = RULES / (module+'.py')
    pinned(path, digest)
    spec = spec_from_file_location('static_'+module, path)
    lib = module_from_spec(spec)
    spec.loader.exec_module(lib)
    return lib


geom = rules('openings', '3acdfb6d87a6d5f05baa15c0fd8d100d68df6192634d67c1c1cbbb2fbdfbd361')


def registry():
    meta = json.loads(pinned(RULES/'manifest.json', REGISTRY))
    for path, checksum in meta['sources'].items():
        if Path(path).name in {'maps.py', 'route_native.py', 'Probe.cs', 'HunterPatrol.cs',
                               'PatrolRoute.cs', 'GuardSystem.cs', 'GuardDutyController.cs',
                               'route-v6.json', 'traversal-v7.json', 'filelist.xml'}:
            pinned(ROOT/path, checksum)
    source = HERE.parent/'duties/harness/maps.py'
    splits, = [ast.literal_eval(n.value) for n in ast.parse(source.read_bytes()).body
               if isinstance(n, ast.Assign) and any(getattr(t, 'id', '') == 'SPLITS' for t in n.targets)]
    for name in RANGES:
        item = meta['layouts'][name]
        need([k for k, names in splits.items() if name in names] == ['train']
             and item['use'] == 'old-train' and item['sha'] == geom.MAPS[name], 'train split')
    need(json.loads((HERE.parent/'duties/models/traversal-v7.json').read_bytes()) == [0]*4,
         'route branch')
    return meta


def layout_bytes(meta, name):
    need(name in RANGES or name in geom.OLD, 'layout allowlist')
    return pinned(ROOT/'sub'/(name+'.sub'), meta['layouts'][name]['sha'])


class Layout(geom.Layout):
    """Reuse XML ordering, geometry, drawing and two graph checks without invoking Git."""
    def __init__(self, meta, name):
        doc = ET.fromstring(gzip.decompress(layout_bytes(meta, name)))
        package = ET.parse(ROOT/'filelist.xml').getroot()
        kind = 'Wreck' if name == SEEN else 'BeaconStation'
        need(doc.get('name') == name and doc.get('type') == kind and
             [n.tag for n in package if n.get('file') == '%ModDir%/sub/'+name+'.sub'] == [kind],
             'layout identity')
        hulls = doc.findall('Hull')
        self.rect = {int(h.get('ID')): tuple(map(int, h.get('rect').split(','))) for h in hulls}
        need(len(hulls) == len(self.rect) == len(set(self.rect.values())) == meta['layouts'][name]['rooms'],
             'ambiguous rooms')
        self.fit = {i for i, (_, _, w, h) in self.rect.items() if w >= 300 and h >= 168}
        self.raw, self.center = (self.graph(doc, shifted) for shifted in (False, True))
        self.origins = {i: self.layers(i) for i in self.rect if i in self.fit and len(self.raw[i]) >= 3}
        need(geom.signature(self.center) == meta['layouts'][name]['centeredWL'], 'graph identity')


def exclusions(meta):
    # Read only the static 110-V census. W and C4 are used solely for reservation shapes.
    pinned(META, '32e96af38bc447c863962215af98653d6ce018c5aa555aedbae674c8b0cb029e')
    with ZipFile(META) as archive:
        raw = archive.read('census.json')
    need(geom.sha(raw) == '18361f9df6efaf15587fd5cc5c0237525bccf5b396b8eb04923ba40d7b832daa',
         'metadata source')
    c = json.loads(raw)['data']
    busy = set(c['reservedSeeds'])
    rows = [(x['seed'], x['layout'], x['home'], x['target']) for x in c['history']]
    for p in c['proposals']:
        f = p['fixture']
        need(p['identity'] == ROLE, 'N8 roles')
        busy.add(p['seed'])
        rows.append((p['seed'], f['layout'], f['home'], f['target']))
    need(geom.sha(geom.data(sorted(rows))) == meta['historySha'] and len(busy) == 357 and
         (27255, SEEN, 71, 40) in rows, 'reservation binding')
    old = {n: Layout(meta, n) for n in geom.OLD}
    blocked = {geom.sha(geom.data(old[n].group(i, j))) for _, n, i, j in rows}
    need(len(blocked) == 71, 'historical shapes')
    # Protect the entire development evaluation window, not just its six selected seeds.
    busy.update(range(*meta['interval']))
    blocked.update(r['group'] for r in meta['panel'])
    return busy, blocked


def graph_stats(g):
    # Canonical static projection in HunterPatrol room-ID order. The four memory
    # columns require live history and must not be filled from a layout.
    left, sizes, k, projected = set(g), [], {}, []
    for i in sorted(g):
        seen, frontier = {i}, {i}
        depth = 0
        dist = {}
        while frontier:
            frontier = set().union(*(g[j] for j in frontier)) - seen
            depth += 1
            if depth <= 6:
                dist.update((j, depth) for j in frontier)
            seen.update(frontier)
        columns = [[j, 1/dist[j], min(len(g[j]), 5)/5] for j in sorted(dist)]
        projected.append([i, columns])
        k[i] = len(columns)
        if i in left:
            sizes.append(len(seen))
            left -= seen
    return dict(components=sorted(sizes, reverse=True), edges=sum(map(len, g.values()))//2,
                kMax=max(k.values()), orderedCols46=geom.sha(geom.data(projected))), k


def choose(pool):
    for long in pool:
        if long[1]['hops'] != 2:
            continue
        for short in pool:
            if short[1]['hops'] == 1 and long[2] != short[2] and len(
                    {row[1][k] for row in (long, short) for k in ('home', 'target')}) == 4:
                return [long, short]
    return []


def generate():
    meta = registry()
    busy, blocked = exclusions(meta)
    docs = {}
    manifest = dict(schema='static-train-reserve/1', source=REGISTRY, seenOnly=[27255],
                    historyComplete=False, historySeeds=meta['reservationCount'],
                    excludedShapes=len(blocked), protectedWindow=meta['interval'], n8Template=ROLE,
                    roleOffsets=[70, 30, -100], seconds=90, lives=1, columns=6,
                    launchAuthorized=False, trainable=False, runtimeVerified=False, maps={})
    for name, start in RANGES.items():
        layout = Layout(meta, name)
        raw, rk = graph_stats(layout.raw)
        centered, ck = graph_stats(layout.center)
        bound = len(layout.rect)-1
        need(0 < max(raw['kMax'], centered['kMax']) <= bound <= 64, 'K limit')
        need(raw == centered, 'ambiguous static candidate domain')
        counts = Counter()
        pool = {}
        for s in range(start, start+SIZE):
            if s in busy or (s ^ (s >> 1) ^ (s >> 3)) & 1 or (s//2) % 2 != 1:
                continue
            counts['n8Duo'] += 1
            f = layout.draw(s)
            if (f['hunterKit'], f['entrantKit'], f['side']) != (0, 1, -1):
                continue
            counts['sameProfile'] += 1
            i, j, d = f['home'], f['target'], f['hops']
            sig = geom.sha(geom.data(layout.group(i, j)))
            if not layout.compatible(i, j, d) or sig in blocked:
                continue
            counts['allowed'] += 1
            pool.setdefault((i, j), (s, f, sig))
        picks, rows, detail = choose(pool.values()), [], []
        for seed, f, sig in picks:
            i, j = f['home'], f['target']
            rows.append(dict(seed=seed, fixture=dict(layout=name, **f), sub=geom.MAPS[name]))
            detail.append(dict(seed=seed, shape=sig, via=[sorted(g[i] & g[j]) if f['hops']==2 else []
                                                     for g in (layout.raw, layout.center)],
                               homeK=[rk[i], ck[i]], rooms=[i, i, j]))
            busy.add(seed)
            blocked.add(sig)
        key = 'c'+name[-1]
        info = dict(layout=name, sub=geom.MAPS[name], interval=[start, start+SIZE], raw=raw,
                    centered=centered, roomBound=bound, counts=dict(counts), directed=len(pool),
                    pair=detail, missing=2-len(rows))
        if rows:
            doc = dict(schema=SCHEMA, set='n8train'+key, openings=rows)
            docs[key+'.json'] = doc
            info['sha256'] = geom.sha(geom.data(doc))
        manifest['maps'][key] = info
    docs['manifest.json'] = manifest
    return docs


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--export', action='store_true', help='first creation only, never overwrite')
    args = cli.parse_args()
    docs = generate()
    if args.export:
        need(all(not (HERE/name).exists() for name in docs), 'refuse overwrite')
        for name, doc in docs.items():
            with (HERE/name).open('xb') as out:
                out.write(geom.data(doc))
    for name, doc in docs.items():
        need((HERE/name).read_bytes() == geom.data(doc), 'mismatch '+name)
        print(name, geom.sha(geom.data(doc)))
