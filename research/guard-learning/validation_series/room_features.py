"""Probe which identical route inputs can be distinguished, without fitting or using outcomes."""
from collections import Counter, deque
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from effect import REFERENCE, archive, bank
from summary import decode, encoded, key, require, same, subset


def distances(links, source):
    """Same six-hop cutoff as PatrolRoute.Distances. Exclude self and unreachable rooms."""
    d = {source: 0}
    todo = deque([source])
    while todo:
        i = todo.popleft()
        if d[i] == 6:
            continue
        for j in links[i]:
            if j not in d:
                d[j] = d[i]+1
                todo.append(j)
    del d[source]
    return d


class Layout:
    def __init__(self, graph):
        self.ids = graph['ids']
        links = graph['links']
        n = len(self.ids)
        require(n > 1 and len(links) == n and all(type(i) is int for i in self.ids)
                and self.ids == sorted(set(self.ids)), 'room identities')
        for i, targets in enumerate(links):
            require(all(type(t) is int and 0 <= t < n and t != i for t in targets)
                    and targets == sorted(set(targets)), 'bad link')
        require(all(i in links[j] for i, nodes in enumerate(links) for j in nodes), 'direction')
        self.index = {room: i for i, room in enumerate(self.ids)}
        self.hops = [distances(links, i) for i in range(n)]
        self.degree = [min(len(r), 5)/5 for r in links]
        # 60 is divisible by every supported hop count. No accumulation order effect.
        self.reach = [sum(60//d for d in row.values())/(60*(n-1)) for row in self.hops]

    def column(self, origin, ids, rows):
        require(origin in self.index, 'missing origin')
        d = self.hops[self.index[origin]]
        same(ids, [self.ids[j] for j in sorted(d)], 'candidate order')
        require(len(ids) == len(rows), 'candidate coverage')
        for j, x in zip(sorted(d), rows):
            require(len(x) == 6 and x[3] == 1/d[j] and x[5] == self.degree[j], 'room facts')
        return [self.reach[j] for j in sorted(d)]


def local_trace(context, prev):
    ids = context['legal']
    if prev is None:
        require(context['seq'] == 1, 'missing previous receipt')
        return [0]*len(ids)
    subset(prev, 'previous', actor=context['seat'], episode=context['game'], seq=context['seq']-1)
    require(0 <= prev['start'] <= prev['end'] <= context['frame'], 'previous time')
    return [int(x == prev['origin']) + 2*int(x == prev['target']) for x in ids]


def collisions(rows, chosen):
    require(type(chosen) is int and 0 <= chosen < len(rows), 'chosen')
    c = Counter(map(tuple, rows))
    return dict(withDuplicates=int(len(c) < len(rows)), distinct=len(c),
                tiedPairs=sum(k*(k-1)//2 for k in c.values()),
                chosenTied=int(c[tuple(rows[chosen])] > 1))


def load_layouts(z, path):
    result = {}
    with z.open(path+'capture/events.jsonl') as stream:
        for line in stream:
            if b'"kind":"graph"' not in line:
                continue
            ev = decode(line)
            game = ev['game']
            require(ev['kind'] == 'graph' and ev['tick'] == 0 and game not in result, 'initial graph')
            result[game] = Layout(ev['data'])
    return result


def projected():
    # Only the two input channels are decoded. Never feed the terminal event or a target ID.
    with archive(*REFERENCE) as z:
        archives = decode(z.read('clearance.json'))['archives']
    for a in archives:
        with archive(a['name'], a['sha256']) as z:
            for slot in 'ab':
                path = 'evidence/run/output/'+slot+'/'
                maps = load_layouts(z, path)
                decisions = {}
                for i in range(2):
                    ep = decode(z.read(path+f'decision{i}.json'))['episodeData']
                    decisions[ep['game']] = deque(ep['requests'])
                require(len(maps) == 2 and maps.keys() == decisions.keys(), 'layout set')
                pending = None
                with z.open(path+'capture/runtime.jsonl') as stream:
                    for line in stream:
                        if b'"channel":"before"' in line:
                            require(pending is None, 'overlapping before')
                            pending = decode(line)
                            continue
                        if b'"channel":"route_inputs"' not in line:
                            continue
                        event = decode(line)
                        wire = decode(event['data']['wire'])
                        ctx, packet = wire['context'], wire['packet']
                        game = event['episode']
                        require(pending is not None and decisions.get(game), 'unmatched input')
                        q = decisions[game].popleft()
                        subset(ctx, 'input', game=game, frame=event['frame'], seat=q['seat'], call=q['call'])
                        subset(pending, 'before', channel='before', episode=game, frame=ctx['frame'])
                        subset(pending['data'], 'same seat', seat=ctx['seat'])
                        require(pending['ordinal'] < event['ordinal'], 'before order')
                        subset(packet, 'descriptor', version='route-descriptor/1')
                        same([r['id'] for r in packet['rows']], ctx['legal'], 'wire order')
                        same([r['values'] for r in packet['rows']], q['rows'], 'wire values')
                        reach = maps[game].column(ctx['origin'], ctx['legal'], q['rows'])
                        trace = local_trace(ctx, pending['data']['previous'])
                        pending = None
                        yield (game, q['counter'], q['rows'], q['draw']), q['index'], reach, trace
                require(pending is None and not any(decisions.values()), 'unmatched request')


def report():
    reference, _ = bank()
    # The wire is grouped by process, while the bank is grouped by optimizer batch.
    index = {r[1]: i for i, r in enumerate(reference)}
    requests, values = [None]*len(reference), [None]*len(reference)
    totals = {name:Counter() for name in ('six', 'previous', 'reach6', 'both')}
    for original, choice, reach, trace in projected():
        at = index.get(original[1])
        require(at is not None and requests[at] is None, 'unknown or duplicate draw')
        requests[at] = original
        values[at] = (reach, trace)
        rows = original[2]
        for name, fields in [('six', ()), ('previous', (trace,)), ('reach6', (reach,)), ('both', (reach, trace))]:
            extended = [r+[field[i] for field in fields] for i, r in enumerate(rows)]
            totals[name].update(collisions(extended, choice))
    same(requests, reference, 'fixed bank')
    return dict(scope='DESCRIPTIVE_ONLY', inputs=key(requests), extra=key(values),
                games=len({r[0] for r in requests}), requests=len(requests),
                candidates=sum(len(r[2]) for r in requests), groups=totals)


if __name__ == '__main__':
    sys.stdout.buffer.write(encoded(report()))
