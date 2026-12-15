"""Pure JSON evidence joins and exact input equivalence classes. No external imports."""
from collections import Counter
import hashlib
import json
import math


def need(ok, why):
    if not ok:
        raise ValueError(why)


def unique(pairs):
    obj = dict(pairs)
    need(len(obj) == len(pairs), 'duplicate JSON field')
    return obj


def invalid(value):
    raise ValueError('nonfinite JSON')


def decode(raw):
    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def encode(x):
    return (json.dumps(x, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n').encode()


def same(x, y, why):
    need(encode(x) == encode(y), why)


def fields(row, why, **expected):
    same({k: row[k] for k in expected}, expected, why)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def key(x):
    return sha(encode(x))


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


class Graph:
    """Relax all pairs; rows and columns use the declared room order, not the IDs as offsets."""
    def __init__(self, graph):
        ids, links = graph['ids'], graph['links']
        n = len(ids)
        need(n > 1 and all(type(i) is int and i > 0 for i in ids) and
             ids == sorted(set(ids)) and len(links) == n, 'graph rooms')
        for i, row in enumerate(links):
            need(row == sorted(set(row)) and all(type(j) is int and
                 0 <= j < n and i != j and i in links[j] for j in row), 'graph adjacency')
        self.stamp = sha(encode(dict(ids=ids, links=links))[:-1])
        dist = [[0 if i == j else 1 if j in row else n+1 for j in range(n)] for i, row in enumerate(links)]
        for via in range(n):
            for row in dist:
                if row[via] <= 6:
                    for j, d in enumerate(dist[via]):
                        row[j] = min(row[j], row[via]+d)
        self.rooms = {}
        self.reach = {}
        self.degree = {}
        for rid, row, neighbors in zip(ids, dist, links):
            self.rooms[rid] = {room: d for room, d in zip(ids, row) if 0 < d <= 6 and d < n+1}
            self.reach[rid] = sum(60//d for d in self.rooms[rid].values())/(60*(n-1))
            self.degree[rid] = min(len(neighbors), 5)/5

    def column(self, origin, legal, rows):
        need(type(origin) is int and origin in self.rooms, 'origin')
        distances = self.rooms[origin]
        same(legal, list(distances), 'candidate order')
        need(len(rows) == len(legal) <= 64, 'candidate count')
        for i, row in zip(legal, rows):
            need(type(row) is list and len(row) == 6 and
                 all(number(x) and 0 <= x <= 1 for x in row), 'descriptor')
            need(row[3] == 1/distances[i] and row[5] == self.degree[i], 'distance or degree')
        return [self.reach[i] for i in legal]


def counters():
    return Counter(requests=0, empty=0, forced=0, multi=0, noRankReturns=0, resumed=0,
                   candidates=0, multiCandidates=0, possiblePairs=0,
                   **{k+suffix: 0 for k in ('six', 'seven')
                      for suffix in ('Distinct', 'TiedItems', 'TiedPairs', 'WithDuplicates', 'ChosenTied')})


def count_request(c, rows, reach, index):
    n = len(rows)
    c['requests'] += 1
    c['candidates'] += n
    if n < 2:
        c['forced' if n else 'empty'] += 1
        return
    c['multi'] += 1
    c['multiCandidates'] += n
    c['possiblePairs'] += n*(n-1)//2
    for name, features in [('six', list(map(tuple, rows))),
                           ('seven', [tuple(r)+(z,) for r, z in zip(rows, reach)])]:
        groups = Counter(features)
        c[name+'Distinct'] += len(groups)
        c[name+'TiedItems'] += sum(k for k in groups.values() if k > 1)
        c[name+'WithDuplicates'] += len(groups) < n
        c[name+'TiedPairs'] += sum(k*(k-1)//2 for k in groups.values())
        c[name+'ChosenTied'] += groups[features[index]] > 1


def summarize(c):
    need(c['requests'] == c['empty']+c['forced']+c['multi'], 'denominators')
    out = dict(c)
    for suffix in ('WithDuplicates', 'ChosenTied', 'TiedPairs', 'TiedItems'):
        old, new = c['six'+suffix], c['seven'+suffix]
        total = c[{'TiedPairs': 'possiblePairs', 'TiedItems': 'multiCandidates'}.get(suffix, 'multi')]
        need(0 <= new <= old <= total, 'partition')
        out['resolved'+suffix] = old-new
        for prefix in ('six', 'seven'):
            out[prefix+suffix+'Rate'] = c[prefix+suffix]/total if total else None
    return out


SEATS = ('h0', 'h1')


def runtime(game, ids, lines, end, counts):
    """Track three different clocks: outer call, new request per seat, execution per seat."""
    enters, calls, seq = [dict.fromkeys(SEATS, 0) for _ in range(3)]
    current, closed, prior = None, False, 0
    requests = []
    for n, ev in enumerate(lines, 1):
        kind, t, d = ev['channel'], ev['frame'], ev['data']
        fields(ev, 'runtime ownership/order', episode=game, ordinal=n)
        need(type(t) is int and prior <= t <= end, 'runtime clock')
        prior = t
        if n == 1 or kind == 'starts':
            need(n == 1 and kind == 'starts', 'start order')
            fields(d, 'start roster', episode=game, ids=ids[:2])
        if kind == 'closure':
            need(not closed and current is None, 'closure order')
            fields(d, 'closure counts', episode=game, lost=False, end=end, counts=seq)
            closed = True
        if kind not in ('enter','before','route_inputs','ranks','execution','return'):
            continue
        need(not closed, 'post closure')
        if kind == 'execution':
            s = d['seat']
            need(s in seq, 'execution seat')
            seq[s] += 1
            same(d['seq'], seq[s], 'execution number')
            if d['legal'] is None:
                need(current is None, 'resume during turn')
                counts[s]['resumed'] += 1
                continue
        if kind == 'enter':
            s = d['seat']
            need(current is None and s in seq, 'overlapping call')
            enters[s] += 1
            same(d['call'], enters[s], 'outer call')
            current = (s, t, d['origin'])
            phase = 'enter'
            continue
        need(current and current[1] == t, 'turn clock')
        s, _, origin = current
        if kind != 'route_inputs':
            same(d['seat'], s, 'turn seat')
        if kind == 'before':
            need(phase == 'enter', 'before order')
            phase = 'before'
        elif kind == 'route_inputs':
            need(phase == 'before', 'input order')
            calls[s] += 1
            binding = sha(d['wire'].encode())
            same(d['binding'], binding, 'wire hash')
            wire = decode(d['wire'])
            packet = wire['packet']
            legal = [r['id'] for r in packet['rows']]
            rows = [r['values'] for r in packet['rows']]
            ticket = dict(game=game, seat=s, frame=t, seq=seq[s]+1, call=calls[s])
            same(wire, dict(context=wire['context'], packet=dict(version='route-descriptor/1', rows=[
                dict(id=i, values=x) for i, x in zip(legal, rows)])), 'wire packet')
            pending = dict(ticket=dict(ticket, binding=binding), origin=origin, legal=legal, rows=rows,
                           context=wire['context'], line=n)
            phase = 'input'
        elif kind == 'ranks':
            need(phase == 'input', 'rank order')
            fields(d, 'rank binding', frame=t, id=ids[SEATS.index(s)], room=origin,
                   seq=seq[s]+1, legal=legal)
            target = d['pick']['actual']
            pending['target'] = target
            phase = 'rank' if legal else 'selected'
        elif kind == 'execution':
            need(phase == 'rank', 'execution order')
            fields(d, 'executed target', origin=origin, legal=legal, goal=target)
            phase = 'selected'
        else:
            same(d['call'], enters[s], 'return call')
            if phase == 'enter':
                counts[s]['noRankReturns'] += 1
            else:
                need(phase == 'selected', 'unfinished selection')
                same(0 if d['target'] is None else d['target'], target, 'returned target')
                requests.append(pending)
            current = None
    need(closed and current is None, 'missing closure')
    return requests


def host(game, events):
    """Keep actual per-game line indices for the independent join digest."""
    ids = stage = graph = active = end = seal = None
    dead, requests = set(), []
    previous = 0
    for n, ev in enumerate(events, 1):
        t, d, kind = ev['tick'], ev['data'], ev['kind']
        if kind not in ('graph','stage','life_start','life_end','life_request','proposal',
                        'choice','life_endpoint','reach_seal','before_clear'):
            continue
        need(ev['game'] == game and type(t) is int and previous <= t <= 5400, 'host clock/game')
        previous = t
        if kind == 'graph':
            need(t == 0 and graph is None, 'graph order')
            graph = d
        elif kind == 'stage':
            need(t == 0 and stage is None, 'stage order')
            stage = d['ids']
        elif kind == 'life_start':
            need(t == 0 and ids is None and graph is not None, 'life order')
            fields(d, 'life identity', episode=game, rule='n8-single-life/1')
            ids = d['ids']
            need(len(ids) == len(set(ids)) == 3 and all(type(x) is int and x > 0 for x in ids), 'roster')
        elif kind == 'life_end':
            k = d['key']['slot']
            need(ids and active is None and type(k) is int and 0 <= k <= 2 and k not in dead
                 and d['same'] is True and d['state']['dead'] is True and end is None, 'life end')
            same(d['key'], dict(slot=k, id=ids[k], tick=t), 'life key')
            same(d['state']['id'], ids[k], 'dead actor')
            dead.add(k)
        elif kind == 'life_request':
            k = d['slot']
            need(ids and t > 0 and active is None and end is None and type(k) is int
                 and k in (0, 1) and k not in dead, 'inactive request')
            same(d['id'], ids[k], 'request actor')
            active = dict(seat=SEATS[k], frame=t, seq=d['seq'])
        elif kind == 'proposal':
            need(active and active['frame'] == t and 'sample' not in active, 'proposal order')
            active.update(sample=d['sample'], mask=d['mask'], ticket=d['ticket'], proposal=n)
        elif kind == 'choice':
            need(active and active['frame'] == t and 'sample' in active, 'choice order')
            fields(d, 'choice ticket', source='frozen-six/1', n=len(requests)+1,
                   ticket=active['ticket'], index=active['sample']['index'])
            active.update(choice=n, target=d['target'])
            requests.append(active)
            active = None
        elif kind == 'life_endpoint':
            need(ids and active is None and end is None and t % 30 == 0, 'endpoint order')
            same(stage, ids, 'stage identity')
            fields(d, 'final request count', terminal=True, decisions=len(requests))
            end = t
        elif kind == 'reach_seal':
            need(end == t and seal is None, 'side seal order')
            seal = d
        elif kind == 'before_clear':
            need(seal is not None and t == end, 'clear before seal')
    same([e['kind'] for e in events if e['kind'] in ('life_endpoint', 'reach_seal', 'before_clear', 'round_end')],
         ['life_endpoint', 'reach_seal', 'before_clear', 'round_end'], 'incomplete observer boundary')
    return ids, graph, requests, end, seal


def dot(weights, x):
    value = 0.
    for w, v in zip(weights, x):
        value += w*v
    return value


def distribution(model, rows):
    # Only the original six values enter this forward pass.
    w = model['theta']
    scores = []
    for row in rows:
        h = [math.tanh(dot(w[j:j+6], row)+w[j+6]) for j in range(0, 56, 7)]
        scores.append(dot(model['base'], row)+dot(w[56:], h))
    peak = max(scores, default=0.)
    mass = [math.exp(v-peak) for v in scores]
    z = math.fsum(mass)
    return scores, [v/z for v in mass]


def join(job, events, lines, side, side_sha, api, model):
    game = job['episode']
    ids, graph, calls, end, seal = host(game, events)
    layout = Graph(graph)
    counts = {s: counters() for s in SEATS}
    ranks = runtime(game, ids, lines, end, counts)
    need(len(side) == len(ranks) == len(calls), 'side/runtime/request count')
    i = job['ordinal']
    same(seal, dict(index=i, episode=game, rows=len(side), name=f'reach{i}.jsonl',
                    sha=side_sha, api=api, job=key(job), detached=True), 'side seal')
    joined = []
    for n, (rank, call, item) in enumerate(zip(ranks, calls, side)):
        ticket = rank['ticket']
        tag = f'{game} row {n+1} runtime {rank["line"]}'
        legal, rows = rank['legal'], rank['rows']
        same(rank['context'], dict(game=game, opening=job['opening'], geometry=job['geometry'],
             seat=ticket['seat'], call=ticket['call'], seq=ticket['seq'], frame=ticket['frame'],
             origin=rank['origin'], legal=legal), tag+' context')
        fields(call, tag+' host ticket', ticket=ticket, seat=ticket['seat'], frame=ticket['frame'],
               seq=ticket['seq'], mask=[True]*len(rows))
        reach = layout.column(rank['origin'], legal, rows)
        need(type(item['reach']) is list and all(number(x) and 0 < x <= 1 for x in item['reach']),
             tag+' invalid reach')
        same(dict(item, reach=list(map(float, item['reach']))),
             dict(ticket, schema='route-reach6-side/1', ordinal=n+1, graph=layout.stamp, reach=reach),
             tag+' seventh column or identity')
        sample = call['sample']
        pick = replay(model, game, n, rows, sample, tag)
        target = legal[pick] if legal else 0
        same([call['target'], rank['target']], [target, target], tag+' actual')
        count_request(counts[ticket['seat']], rows, reach, pick)
        joined.append(dict(line=n+1, input=rank['line'], proposal=call['proposal'], choice=call['choice'],
                           ticket=ticket, sample=key(sample), column=key(item)))
    overall = counters()
    for seat in counts.values():
        overall.update(seat)
    proof = dict(schema='reach6-join/1', seal=seal, graph=key(graph), packet=job['packet'],
                 counts=dict(requests=len(calls), noRankReturns=overall['noRankReturns'],
                             resumed=overall['resumed']), candidates=overall['candidates'],
                 joined=key(joined), trainingDraws=0, updates=0, trainable=False, authorized=False)
    return proof, overall, {seat: summarize(c) for seat, c in counts.items()}


def draw_at(game, n):
    """Take the upper 52 bits of the evaluation digest and the midpoint of that bin."""
    need(type(game) is str and game and type(n) is int and n >= 0, 'draw identity')
    digest = hashlib.sha256(f'native-eval/1/{game}/110/{n}'.encode('utf-8')).digest()
    return math.ldexp((int.from_bytes(digest[:7], 'big') >> 4) + .5, -52)


def replay(model, game, n, rows, sample, tag):
    """Verify the recorded sample, including its CDF interval and raw-to-target mapping."""
    fields(sample, tag+' counter', counter=n)
    draw = sample['draw']
    need(number(draw) and 0 < draw < 1, tag+' draw')
    need(draw == draw_at(game, n), tag+' evaluation draw mismatch')
    scores, probs = distribution(model, rows)
    need(all(map(number, scores)) and all(map(number, probs)), tag+' nonfinite policy')
    for name, expected in [('scores', scores), ('probabilities', probs), ('probs', probs)]:
        if name in sample:
            xs = sample[name]
            need(type(xs) is list and len(xs) == len(expected)
                 and all(number(x) and abs(x-y) <= 2e-12 for x, y in zip(xs, expected)), tag+' '+name)
    pick = len(rows)-1
    for i in range(len(rows)):
        if draw < math.fsum(probs[:i+1]):
            pick = i
            break
    same(sample['index'], pick, tag+' sample index')
    return pick
