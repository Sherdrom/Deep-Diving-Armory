"""Independent DOM / Floyd reader for the two static train pairs, with no Git calls."""
import json
from pathlib import Path
from random import Random
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from reserve import HERE, ROOT, geom, layout_bytes, need, pinned, registry, rules

dom = rules('verify', '1b63f6e01ce417cbe8b7d9ddb7152deb1d6b843fa8e31f9cc3a716c557d498ee')
C1, C2 = 'deep_close_combat_1', 'deep_close_combat_2'


def draw(seed, options):
    rng = Random(34712+seed)
    def take(seq):
        while True:
            j = rng.getrandbits(len(seq).bit_length())
            if j < len(seq):
                return seq[j]
    i = take(list(options))
    d = [0, 1, 2, 1][(seed >> 2) & 3]
    j = take(options[i][d])
    return i, j, d, (take(range(2)), take(range(5)), take((-1, 1)))


def history(meta):
    # Independently rebuild the public reservation schedule from eval_splits.inventory.
    raw = pinned(ROOT/geom.META, meta['sources'][geom.META])
    busy = set(range(17024, 17056)) | {6000, 6001, 6006}
    old = ('deep_close_combat_4', 'deep_meet_on_the_battleground')
    layouts = [dom.parse(layout_bytes(meta, name)) for name in old]
    origins = [dom.options(*item) for item in layouts]
    rows = []
    for line in raw.splitlines():
        r = json.loads(line)
        f = r['fixture']
        need(set(r) == {'seed','tier','fixture'}, 'metadata fields')
        busy.add(r['seed'])
        if 'home' in f:
            rows.append((r['seed'], f['layout'], f['home'], f['target']))
    need(len(rows) == 39, 'opening metadata')
    seeds = list(range(3600,3696)) + [5278,5286,5302,5318] + list(range(17152,17168))
    for start, count in [(4608, 16), (11520, 32)]:
        seeds.extend(start+4*j+a for j in range(count) for a in [2, 3])
    seeds += [27911,27255,27262,27258,28526,27914,27251,27255,27262,111463,111783]
    for seed in seeds:
        i, j, _, _ = draw(seed, origins[seed%2])
        rows.append((seed, old[seed%2], i, j))
    busy.update(seeds)
    need(dom.key(sorted(rows)) == meta['historySha'] and len(busy) == 357, 'reservation census')
    veto = {dom.geometry(layouts[old.index(n)][0], i, j) for _, n, i, j in rows}
    need(len(veto) == 71, 'reservation shapes')
    busy.update(range(210000, 214096))
    veto.update(item['group'] for item in meta['panel'])
    return busy, veto


def graph(matrix):
    degree = {i: list(row.values()).count(1) for i, row in matrix.items()}
    views, components, counts = [], set(), {}
    for i in sorted(matrix):
        row = matrix[i]
        components.add(frozenset(j for j in row if row[j] < 999))
        legal = [[j, 1/row[j], min(5, degree[j])/5] for j in sorted(row)
                 if 1 <= row[j] <= 6 and degree[j] > 0]
        views.append([i, legal])
        counts[i] = len(legal)
    return dict(edges=sum(degree.values())//2, components=sorted(map(len, components), reverse=True),
                kMax=max(counts.values()), orderedCols46=dom.key(views)), counts


def rebuild(meta, name, start, busy, veto):
    r, m = dom.parse(layout_bytes(meta, name))
    opts = dom.options(r, m)
    stats, k = graph(m[0])
    other, kk = graph(m[1])
    need(stats == other and 0 < stats['kMax'] <= len(r)-1 <= 64, 'static graph')
    pool = {1: {}, 2: {}}
    counts = dict(n8Duo=0, sameProfile=0, allowed=0)
    for s in range(start, start+4096):
        if s in busy or s % 16 not in (3, 7, 10, 14):
            continue
        counts['n8Duo'] += 1
        i, j, d, profile = draw(s, opts)
        if profile != (0, 1, -1):
            continue
        counts['sameProfile'] += 1
        shape = dom.geometry(r, i, j)
        if not dom.available(m, i, j, d) or shape in veto:
            continue
        counts['allowed'] += 1
        pool[d].setdefault((i, j), (s, i, j, d, shape))
    # Minimize (long seed, short seed) over all disjoint pairs.
    valid = [(a, b) for a in pool[2].values() for b in pool[1].values()
             if len(set(a[1:3]+b[1:3])) == 4 and a[4] != b[4]]
    rows, pair = [], []
    sub = meta['layouts'][name]['sha']
    for s, i, j, d, sig in min(valid, default=()):
        fixture = dict(layout=name, home=i, target=j, hops=d, hunters=2, hunterKit=0, entrantKit=1, side=-1)
        via = [sorted(v for v in r if mat[i][v] == mat[v][j] == 1) if d == 2 else [] for mat in m]
        rows.append(dict(seed=s, sub=sub, fixture=fixture))
        pair.append(dict(seed=s, rooms=[i, i, j], homeK=[k[i], kk[i]], shape=sig, via=via))
        veto.add(sig)
        busy.add(s)
    info = dict(layout=name, sub=sub, interval=[start, start+4096], raw=stats, centered=other,
                roomBound=len(r)-1, counts=counts, directed=sum(map(len, pool.values())),
                pair=pair, missing=2-len(rows))
    if not rows:
        return None, info
    item = dict(schema='native-train-openings/1', set='n8trainc'+name[-1], openings=rows)
    info['sha256'] = dom.key(item)
    return item, info


def compare(actual, expected):
    need(actual.get('schema') == 'native-train-openings/1', 'training schema')
    need(actual.get('set') == expected['set'], 'set')
    need(len(actual.get('openings', [])) == 2, 'pair length')
    for row, locked in zip(actual['openings'], expected['openings']):
        need(row['fixture']['layout'] == locked['fixture']['layout'], 'layout')
        need(row['sub'] == locked['sub'], 'sub digest')
        need(row['seed'] == locked['seed'], 'seed or order')
        need(dom.key(row['fixture']) == dom.key(locked['fixture']), 'fixture')
    need(dom.key(actual) == dom.key(expected), 'extra fields')


def verify():
    meta = registry()
    busy, veto = history(meta)
    wanted = {}
    roles = dict(tier=8, seats=['h0','h1'], hunter='deep_ghost_hunter_elite', team=0, hunterKit=0,
                 opponent='ddacrew', opponentTeam=1, station='Hunter', route=6, executor='registered',
                 barrier='None', mode='N', hunters=2)
    full = dict(schema='static-train-reserve/1', source=dom.PIN, seenOnly=[27255], historyComplete=False,
                historySeeds=357, excludedShapes=len(veto), protectedWindow=[210000,214096], n8Template=roles,
                roleOffsets=[70,30,-100], seconds=90, lives=1, columns=6,
                launchAuthorized=False, trainable=False, runtimeVerified=False, maps=wanted)
    for key, layout, start in [('c1', C1, 220000), ('c2', C2, 230000)]:
        expected, wanted[key] = rebuild(meta, layout, start, busy, veto)
        path = HERE/(key+'.json')
        if expected is None:
            need(not path.exists(), 'unfilled')
        else:
            compare(json.loads(path.read_bytes()), expected)
            pinned(path, dom.key(expected))
    pinned(HERE/'manifest.json', dom.key(full))
    return dict(status='STATIC_MATCH', manifest=dom.key(full), launchAuthorized=False,
                pairs={k:[x['seed'] for x in d['pair']] for k, d in wanted.items()})


if __name__ == '__main__':
    print(json.dumps(verify(), sort_keys=True))
