"""Read-only extra gate, called after the original single-life and journal analyses."""
import json
from pathlib import Path

import evalspec as spec
from reach_join import review
from reach_id import API

need, same, key = spec.need, spec.exact, spec.key


def columns(file):
    need(file.is_file() and file.resolve() == file and file.stat().st_nlink == 1, 'sidecar path')
    b = file.read_bytes()
    need(not b or b.endswith(b'\n') and b'\r' not in b, 'torn sidecar')
    rows = [json.loads(s, object_pairs_hook=spec.head.strict) for s in b.splitlines()]
    return rows, spec.sha(b)


def audit(p, j, ev, raw, records, summary):
    i, g = j['ordinal'], j['episode']
    need(j['arm'] == 'L' and j['source'] == spec.SOURCE['L'] and i in (0, 1) and
         not j['trainable'] and not j['authorized'], 'development L only')
    name = 'reach%d.jsonl' % i
    data, sha = columns(p/'capture'/name)
    n = len(data)
    order = [x for x in ev if x['kind'] in ('life_endpoint', 'reach_seal', 'before_clear')]
    same([x['kind'] for x in order], ['life_endpoint', 'reach_seal', 'before_clear'], 'observer order')
    need(all(x['game'] == g and x['tick'] == order[0]['tick'] for x in order), 'observer clock')
    seal = dict(index=i, episode=g, rows=n, name=name, sha=sha, api=API, job=key(j), detached=True)
    same(order[1]['data'], seal, 'observer seal')
    counts, = review([j], ev, raw, data)
    same(counts, dict(requests=summary['new'], noRankReturns=summary['cache'],
                      resumed=summary['resumed']), 'observer totals')
    need(n == len(records) == summary['draws'] == summary['new'], 'draws versus observations')
    packet = spec.snapshot(p, j)
    joined = []
    for k, (a, r) in enumerate(zip(data, records)):
        # Exact original wire, not a reconstructed float rendering.
        envelope = raw[r['input']-1]['data']
        wire = json.loads(envelope['wire'], object_pairs_hook=spec.head.strict)
        same([x['values'] for x in wire['packet']['rows']], r['values'], 'six columns')
        same([x['id'] for x in wire['packet']['rows']], r['legal'], 'candidate order')
        same(r['counter'], k, 'draw counter')
        same(r['ticket'], {f:a[f] for f in ('game','seat','frame','call','seq','binding')}, 'joined ticket')
        same(ev[r['proposal']-1]['data']['sample'], r['sample'], 'sample identity')
        pick, _ = spec.score(packet, k, r['values'], r['mask'], r['sample'])
        same(r['actual'], r['legal'][pick] if pick >= 0 else 0, 'chosen target')
        joined.append(dict(line=k+1, input=r['input'], proposal=r['proposal'], choice=r['choice'],
                           ticket=r['ticket'], sample=key(r['sample']), column=key(a)))
    graph, = [x['data'] for x in ev if x['kind'] == 'graph']
    return dict(schema='reach6-join/1', seal=seal, graph=key(graph), packet=j['packet'],
                counts=counts, candidates=sum(len(x['reach']) for x in data), joined=key(joined),
                trainingDraws=0, updates=0, trainable=False, authorized=False)


def inventory(folder, count):
    need({x.name for x in Path(folder).glob('reach*')} ==
         {'reach%d.jsonl'%i for i in range(count)}, 'sidecar count')
