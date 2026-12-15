"""Read-only cross-check of completed two-slot resident archives. No scheduler imports."""
import argparse
from collections import Counter
from contextlib import ExitStack
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import zipfile

FIRST = 'ff3b572cbb37f310a824475188b93d4e6582ea88360fd6a397196d3f9fd4a17f'
PLAN = '1b251fe8e90899047653f63ecc838c0392c292c186f4a37c9168be944a973bc4'
GRANT = '62486829758967a53dbc3b7d177bdacd1bcaaeab70d1b23c8bf53959529ae2ce'
WAVE1 = '4363eae6c00611def766a9a6c1798ce72a06cd6fe49eb52f62d5ba594e2d5255'
FIXTURE = '6eddd193a7bd5182be2c221a6a1098ef6ad7e395a315b4050efa6e3939795188'
OPT = dict(name='momentum-ascent/1', rate=.24, momentum=.5, outputOnly=2)
SEATS = ('h0', 'h1')
EPS = 2e-12
HASH = re.compile('[0-9a-f]{64}')
BASE = 'evidence/run/'


def require(ok, why):
    if not ok:
        raise ValueError(why)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encoded(obj):
    return (json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n').encode()


def key(obj):
    return sha(encoded(obj))


def pairs(items):
    d = dict(items)
    require(len(items) == len(d), 'duplicate JSON key')
    return d


def invalid(_):
    raise ValueError('nonfinite JSON')


def decode(raw):
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)


def same(left, right, where):
    # Reject True == 1 and conflicting canonical digests.
    require(encoded(left) == encoded(right), where)


def subset(obj, where, **fields):
    for k, v in fields.items():
        require(k in obj, where+' missing '+k)
        same(obj[k], v, where+' '+k)


def file_hash(f):
    h = hashlib.sha256()
    for chunk in iter(lambda: f.read(1024*1024), b''):
        h.update(chunk)
    return h.hexdigest()


class Archive:
    """Stream the data directly from the ZIP. Never import, execute or extract members."""

    def __init__(self, z):
        self.z = z
        files = [i.filename for i in z.infolist() if not i.is_dir()]
        self.files = set(files)
        require(len(files) == len(self.files), 'duplicate ZIP member')
        for name in files:
            require(name.startswith('evidence/') and '..' not in name.split('/')
                    and '\\' not in name and '//' not in name, 'member path')
        manifest = 'evidence/SHA256SUMS'
        entries = {}
        for line in z.read(manifest).decode().splitlines():
            h, sep, rel = line.partition('  ')
            require(sep and HASH.fullmatch(h) and rel not in entries, 'manifest row')
            entries[rel] = h
        require(set('evidence/'+n for n in entries) == self.files-{manifest}, 'manifest coverage')
        for n, h in entries.items():
            with z.open('evidence/'+n) as f:
                require(file_hash(f) == h, 'SHA256SUMS '+n)
        self.receipt = decode(z.read('evidence/receipt.json'))
        self.receipt_sha = entries['receipt.json']
        self.digests = entries

    def obj(self, path, pin=None):
        data = self.z.read(BASE+path)
        if pin is not None:
            require(sha(data) == pin, 'digest '+path)
        return decode(data)

    def rows(self, path, stack, digest=None):
        stream = stack.enter_context(self.z.open(BASE+path+'.jsonl'))
        for i, line in enumerate(stream, 1):
            require(line.endswith(b'\n'), path+' incomplete line')
            if digest is not None:
                digest.update(line)
            try:
                yield decode(line)
            except ValueError as e:
                raise ValueError(f'{path}:{i} invalid JSON') from e


def anchor(cp):
    return dict(state=key(cp), model=cp['policy'], step=cp['step'], cursor=cp['cursor'])


def vector(xs, size):
    return (isinstance(xs, list) and len(xs) == size and
            all(type(x) in (int, float) and math.isfinite(x) for x in xs))


def checkpoint(cp):
    m = cp['model']
    require(set(cp) == set('schema seed optimizer step cursor policy model velocity previous'.split())
            and set(m) == set('schema base parent step theta'.split()) and
            HASH.fullmatch(cp['previous']) and HASH.fullmatch(m['parent']), 'checkpoint fields')
    subset(cp, 'state', schema='six-checkpoint/1', seed=110, optimizer=OPT, policy=key(m))
    subset(m, 'model', schema='ordered-six-residual/1', step=cp['step'], base=[1, 0, 0, 4, 1, .5])
    require(type(cp['cursor']) is int and 0 <= cp['cursor'] < 2**63-1 and
            type(cp['step']) is int and cp['step'] >= 23 and vector(cp['velocity'], 64)
            and vector(m['theta'], 64) and max(map(abs, m['theta'])) <= 4, 'checkpoint domain')


def dot(w, x):
    # Same scalar order as 110. The gradient hash binds exact binary64 accumulation.
    total = 0.
    for a, b in zip(w, x):
        total += a*b
    return total


def request_gradient(m, req, counter):
    rows = req['rows']
    require(len(rows) <= 64 and all(vector(x, 6) and all(0 <= v <= 1 for v in x)
            and x[3] in (1, .5, 1/3, .25, .2, 1/6) and x[5] in (.2, .4, .6, .8, 1)
            for x in rows), 'six-column domain')
    draw = (int(sha(f'sample/110/{counter}'.encode())[:13], 16) + .5) / 2**52
    subset(req, 'ticket', counter=counter, draw=draw)
    w = m['theta']
    hidden = [[math.tanh(dot(w[k:k+6], x)+w[k+6]) for k in range(0, 56, 7)] for x in rows]
    logits = [dot(m['base'], x)+dot(w[56:], h) for x, h in zip(rows, hidden)]
    peak = max(logits, default=0.)
    mass = [math.exp(s-peak) for s in logits]
    normalizer = math.fsum(mass)
    p = [v/normalizer for v in mass]
    chosen = next((j for j in range(len(p)) if draw < math.fsum(p[:j+1])), len(p)-1)
    subset(req, 'sample', index=chosen)
    for name, expected in [('scores', logits), ('probabilities', p)]:
        values = req[name]
        require(vector(values, len(expected)) and
                all(abs(a-b) <= EPS for a, b in zip(values, expected)), name)
    require(not rows or (all(0 < q <= 1 for q in req['probabilities']) and
            abs(math.fsum(req['probabilities'])-1) <= EPS), 'probability domain')
    g = [0.]*64
    for i, (x, h) in enumerate(zip(rows, hidden)):
        delta = float(i == chosen)-p[i]
        for j, value in enumerate(h):
            g[56+j] += delta * value
            d = delta * w[56+j] * (1-value*value)
            for k, feature in enumerate(x+[1.]):
                g[7*j+k] += d * feature
    return g


def arithmetic(cp, episodes, child, metrics):
    """Check recorded deltas, without constructing a child model or calling an optimizer."""
    checkpoint(cp)
    checkpoint(child)
    require(len(episodes) == 2 and episodes[0]['game'] != episodes[1]['game'], 'two distinct slots')
    start = cp['cursor']
    used, signed, stats = [], [], []
    for slot, ep in enumerate(episodes):
        subset(ep, 'slot', model=cp['policy'], start=start, slot=slot)
        reward = ep['reward']
        require(type(reward) is int and reward in (-1, 1), 'reward')
        calls, local, sizes = dict.fromkeys(SEATS, 0), [], Counter()
        for k, req in enumerate(ep['requests']):
            counter = start+slot+2*k
            used.append(counter)
            calls[req['seat']] += 1
            subset(req, 'new per-seat call', call=calls[req['seat']])
            try:
                grad = request_gradient(cp['model'], req, counter)
            except ValueError as e:
                raise ValueError(f"slot {slot} #{counter}: {e}") from e
            size = len(req['rows'])
            sizes[size] += 1
            if size > 1:
                local.append(grad)
        row = [reward*math.fsum(g[j] for g in local) for j in range(64)]
        signed.append(row)
        stats.append(dict(slot=slot, game=ep['game'], calls=calls, reward=reward,
                          draws=len(ep['requests']), empty=sizes[0], forced=sizes[1],
                          multi=len(local), signedGradient=key(row)))
    grad = [math.fsum(pair)/2 for pair in zip(*signed)]
    counts = [s['draws'] for s in stats]
    multi = [s['multi'] for s in stats]
    end = start + 2*max(counts)
    retired = sorted(set(range(start, end)).difference(used))
    update = any(multi)
    subset(metrics, 'metrics', status='PASS' if update else 'SKIP', denominator=2,
           updated=update, updates=int(update), start=start, next=end, counts=counts,
           draws=sum(counts), multi=multi, slots=stats, used=sorted(used), skipped=retired,
           gradient=key(grad), parentState=key(cp), parentModel=cp['policy'],
           childState=key(child), childModel=child['policy'], step=child['step'])
    subset(child, 'continuation', cursor=end, step=cp['step']+int(update))
    for field in ('maxGradientError', 'maxVelocityError', 'maxThetaError',
                  'maxScoreError', 'maxProbabilityError'):
        require(type(metrics[field]) in (float, int) and 0 <= metrics[field] <= EPS, field)
    max_g = max_w = 0.
    if update:
        subset(child, 'state lineage', previous=key(cp))
        subset(child['model'], 'model lineage', parent=cp['policy'])
        for j in range(64):
            v = child['velocity'][j]
            inferred = v-.5*cp['velocity'][j]
            displacement = child['model']['theta'][j]-cp['model']['theta'][j]
            ge, we = abs(inferred-grad[j]), abs(displacement-.24*v)
            require(ge <= EPS, f'gradient/velocity[{j}]')
            require(we <= EPS, f'weight[{j}]')
            max_g, max_w = max(max_g, ge), max(max_w, we)
    else:
        same(child, dict(cp, cursor=end), 'skip changed checkpoint')
    return dict(draws=len(used), multi=sum(multi), retired=len(retired), updates=int(update),
                gradient=key(grad), maxGradientError=max_g, maxWeightError=max_w)


def terminal(states, ids, tick):
    entrant = states[2]
    win = (entrant['dead'] or entrant['down']) and entrant['lastattacker'] in ids[:2]
    if win or entrant['dead'] or (states[0]['dead'] and states[1]['dead']) or tick == 5400:
        return win
    return None


def raw_state(raw, pos, actor):
    parts = raw.split()
    require(parts[0] == 'DDARAID', 'sample kind')
    fields = pairs([x.split('=', 1) for x in parts[1:]])
    require(set(fields)-{'demand'} == set('id hull dead down captured lastattacker removed entrantVitalityLoss'.split())
            and math.isfinite(float(fields['entrantVitalityLoss']))
            and float(fields['entrantVitalityLoss']) == float(pos['loss'])
            and fields['removed'] == fields['dead'] == 'False' and
            fields['down'] in ('True', 'False') and fields['captured'] in ('True', 'False'),
            'missing live sample or bad flag')
    state = dict(id=int(fields['id']), dead=False, down=fields['down']=='True',
                 captured=fields['captured']=='True', lastattacker=int(fields['lastattacker']),
                 hull=int(fields['hull']))
    require(state['id'] == actor, 'sample actor')
    subset(pos, 'sample', state=state, removed=False)
    return state


def control(rows, digest, pid, job, j, spec, packet, decision, prefix):
    """Re-adjudicate the first sampled terminal, independent of the reported reward."""
    game, idx = job['episode'], j['ordinal']
    tick = eligible = -1
    choices, dead, removed = [], {}, set()
    stage = outcome = request = proposal = None
    started = due = bound = ended = cleared = False
    for line, e in rows:
        k, t, d = e['kind'], e['tick'], e['data']
        where = f'{game} events:{line} {k}'
        require(e['pid'] == pid and e['game'] == game and type(t) is int and 0 <= t <= 5400, where)
        if not bound:
            require(k == 'binding' and t == 0, where)
            subset(d, where, episode=game, index=idx, job=key(j), deployment=key(job),
                   permit=spec['permit'], plan=spec['plan'], packet=key(packet),
                   cursor=0, source='hot/1', authorized=False)
            begin = e['mono']
            bound = True
            continue
        require(k not in ('binding', 'fault', 'sample', 'endpoint', 'death', 'removed',
                          'boot', 'done', 'ready', 'ack'), where)
        if request is not None:
            require(k == ('choice' if proposal else 'proposal') and t == tick+1, where)
        if k == 'stage':
            require(not stage and t == 0, where)
            stage, base, ids = d, e['worlds'], d['ids']
            require(len(ids) == len(set(ids)) == 3 and all(type(a) is int for a in ids), where)
        elif k == 'eligibility':
            require(stage and not ended and t == eligible+1 == tick+1 and e['worlds'] == base+t
                    and d['clients'] == 0 and d['declared'] is True and d['sandbox'] is True
                    and d['mode'] in ('no-manager', 'outside-crew'), where)
            eligible = t
        elif k == 'life_start':
            require(stage and not started and t == 0, where)
            subset(d, where, ids=ids, episode=game, rule='n8-single-life/1')
            started = True
        elif k.startswith('life_') or k in ('proposal', 'choice'):
            require(started and not ended and e['worlds'] == base+t, where)
            if outcome is not None:
                require(k == 'life_endpoint' and t == tick, where)
                subset(d, where, win=outcome, terminal=True, states=live, refs=refs,
                       decisions=len(choices))
                ended = True
                endpoint = line
            elif due:
                require(k == 'life_sample' and t == tick and d['bodies'] > 0 and
                        all(abs(d[f]-stage[f]-t/60) < eps for f, eps in
                            [('round', .015), ('global', 1e-7), ('physics', 1e-5)]), where)
                require(len(active) == len(d['raw']) == len(d['positions']) and d['refs'] == refs, where)
                live = []
                states = {a: row['state'] for a, row in dead.items()}
                for a, raw, pos, motion in zip(active, d['raw'], d['positions'], positions):
                    actor = raw_state(raw, pos, ids[a])
                    require(pos['position'] == motion and actor['hull'] == motion['hull'], where)
                    states[a] = actor
                    live.append(actor)
                if not t:
                    require([x['hull'] for x in live] == job['rooms'] and
                            not any(x['down'] or x['captured'] or x['lastattacker'] for x in live), where)
                outcome = terminal(states, ids, t)
                due = False
            else:
                require(t == tick+1, where)
                if k == 'life_motion':
                    tick, due = t, t % 30 == 0
                    active = [a for a in range(3) if a not in dead]
                    refs = [dead[a]['key'] for a in sorted(dead)]
                    positions = d['positions']
                    require(eligible == t and [p['id'] for p in positions] == [ids[a] for a in active]
                            and d['refs'] == refs, where)
                elif k == 'life_end':
                    a = d['key']['slot']
                    require(t and a in range(3) and a not in dead and d['same'] is True
                            and type(d['state']['lastattacker']) is int, where)
                    same(d['key'], dict(id=ids[a], slot=a, tick=t), where)
                    subset(d['state'], where, id=ids[a], dead=True)
                    dead[a] = d
                elif k == 'life_removed':
                    a = d['key']['slot']
                    require(a in dead and a not in removed and d['key'] == dead[a]['key'], where)
                    removed.add(a)
                elif k == 'life_request':
                    a = d['slot']
                    require(t and a in (0, 1) and a not in dead and ids[a] == d['id'], where)
                    request = d
                elif k == 'proposal':
                    require(request is not None, where)
                    subset(d['ticket'], where, game=game, seat=SEATS[request['slot']],
                           frame=t, seq=request['seq'])
                    proposal = d
                elif k == 'choice':
                    require(proposal is not None, where)
                    subset(d, where, ticket=proposal['ticket'], n=len(choices)+1, source='hot/1')
                    choices.append((proposal, d))
                    request = proposal = None
                else:
                    raise ValueError(where)
        elif k == 'clear':
            require(ended and not cleared and not any(d['old']), where)
            cleared = True
        elif k == 'round_end':
            require(cleared and t == eligible == tick, where)
            subset(d, where, index=idx, episode=game, requests=len(choices), cursor=len(choices),
                   authorized=False, updates=0)
            subset(prefix, where, total=line, events=digest.hexdigest(), beforeAck=True,
                   pid=pid, index=idx, freeze=spec['freeze'], offer=decision['offer'])
            subset(decision, where, firstEndpoint=tick, job=game, index=idx, retained=0)
            return dict(ids=ids, choices=choices, frames=tick, win=outcome, endpointLine=endpoint,
                        begin=begin, finish=e['mono'])
    raise ValueError(game+' missing round_end')


def from_wire(job, ids, wire_row, rank, evidence, at, seat, seq, call, origin, previous):
    proposal, pick = evidence
    wire = decode(wire_row['wire'])
    binding = sha(wire_row['wire'].encode())
    require(wire_row['binding'] == binding, 'wire digest')
    legal = rank['legal']
    require(len(set(legal)) == len(legal) and all(type(a) is int for a in legal), 'legal IDs')
    game = job['episode']
    same(wire['context'], dict(game=game, seat=seat, frame=at, origin=origin, legal=legal,
                               seq=seq, call=call, geometry=job['geometry'], opening=job['opening']),
         'wire context')
    desc = wire['packet']
    subset(desc, 'descriptor', version='route-descriptor/1')
    same([r['id'] for r in desc['rows']], legal, 'candidate order')
    ticket = dict(game=game, seat=seat, seq=seq, call=call, frame=at, binding=binding)
    subset(proposal, 'sample binding', ticket=ticket, mask=[True]*len(legal))
    sample = proposal['sample']
    require(set(sample) == {'scores', 'probabilities', 'draw', 'counter', 'index'}, 'sample fields')
    i = sample['index']
    require(type(i) is int and (0 <= i < len(legal) if legal else i == -1), 'choice index')
    target = legal[i] if legal else 0
    require(vector(rank['scores'], len(legal)), 'rank scores')
    n = rank['scores'].index(max(rank['scores'])) if legal else -1
    original = legal[n] if legal else 0
    subset(pick, 'policy choice', index=i, target=target, original=original, nIndex=n)
    subset(rank, 'rank', episode=game, id=ids[SEATS.index(seat)], frame=at, seat=seat,
           room=origin, previousSeq=previous, seq=seq, original=original)
    subset(rank['pick'], 'external choice', actual=target, status='external')
    return dict(sample, rows=[r['values'] for r in desc['rows']], seat=seat, call=call), target


def runtime(stream, sides, job, proof):
    """Link native requests and closures. Cached restarts carry no additional draws."""
    game, end = job['episode'], proof['frames']
    seq, fresh, c = dict.fromkeys(SEATS, 0), Counter(), Counter()
    previous, goals, active, closed, delivered = {}, {}, {}, {}, set()
    requests, calls, seek = [], Counter(), None
    last_t, expected, enter, new, callback = 0, 'starts', None, None, None
    for i, item in enumerate(stream, 1):
        t, ch, d = item['frame'], item['channel'], item['data']
        where = f'{game} runtime:{i} {ch}'
        require(item['episode'] == game and item['ordinal'] == i and type(t) is int
                and last_t <= t <= end and (expected is None or ch == expected), where)
        required, last_t, expected = expected, t, None
        if ch in ('route_inputs', 'ranks', 'senses', 'positions', 'callback_return', 'seek_return'):
            require(required == ch, where+' out of order')
        seat = d.get('seat', d.get('actor'))
        if ch in sides:
            same(next(sides[ch], None), d, where+' side table')
        if ch == 'starts':
            require(i == 1 and t == 0 and d['episode'] == game and d['ids'] == proof['ids'][:2], where)
        elif ch == 'enter':
            require(enter is None and seek is None and seat in SEATS, where)
            calls[seat] += 1
            require(d['call'] == calls[seat], where)
            c['choose'] += 1
            enter = (t, seat, d['origin'])
        elif ch == 'before':
            require(enter and enter[:2] == (t, seat), where)
            at = (seat, seq[seat])
            prev = d['previous']
            same(prev, closed.get(at), where+' previous')
            if prev:
                require(at not in delivered, where+' repeated receipt')
                delivered.add(at)
                c['feedback'] += 1
                c['freshFeedback'] += int(prev['legal'] is not None)
            previous[seat] = prev['seq'] if prev else None
            expected = 'route_inputs'
        elif ch == 'route_inputs':
            require(enter and enter[0] == t, where)
            envelope = d
            expected = 'ranks'
        elif ch == 'ranks':
            require(enter and enter[:2] == (t, seat) and len(requests) < len(proof['choices']), where)
            fresh[seat] += 1
            req, target = from_wire(job, proof['ids'], envelope, d, proof['choices'][len(requests)],
                                    t, seat, seq[seat]+1, fresh[seat], enter[2], previous[seat])
            requests.append(req)
            goals[seat] = target
            new = d['legal'] or None
            expected = 'execution' if new else 'return'
        elif ch == 'execution':
            cache = d['legal'] is None
            require(d['legal'] == new and d['goal'] == goals[seat], where)
            if cache:
                require(seek == (t, seat, d['goal']) and (seat, seq[seat]) not in active, where)
            else:
                require(enter == (t, seat, d['origin']), where)
            seq[seat] += 1
            require(d['seq'] == seq[seat], where)
            c['resumed'] += int(cache)
            active[seat, seq[seat]] = dict(start=t, target=d['goal'], legal=new, origin=d['origin'],
                                            issued=None, requests=0,
                                            previousSeq=None if cache else previous[seat])
            new = None
        elif ch == 'return':
            require(enter and enter[:2] == (t, seat) and calls[seat] == d['call'] and
                    (d['target'] is None or d['target'] == goals[seat]), where)
            enter = None
        elif ch == 'seek_enter':
            require(not enter and not seek and goals[seat] == d['goal'], where)
            require(d['active'] == (seq[seat] if (seat, seq[seat]) in active else 0), where)
            seek = (t, seat, d['goal'])
        elif ch == 'callback':
            event = active[seat, d['seq']]
            require(d['seq'] == seq[seat] and seek == (t, seat, event['target'])
                    and d['goal'] == event['target'], where)
            seek = None
            if event['issued'] is None:
                event['issued'] = t
            event['requests'] += 1
            c['callbackRows'] += 1
            callback, expected = (t, d), 'callback_return'
        elif ch in ('callback_return', 'seek_return'):
            require(callback == (t, d), where)
            if ch == 'callback_return':
                expected = 'seek_return'
            else:
                callback = None
        elif ch == 'actions':
            at = (seat, d['seq'])
            event = active.pop(at)
            subset(d, where, episode=game, end=t, **event)
            closed[at] = d
            issued = event['issued'] is not None
            c['dispatched'] += int(issued)
            if event['legal'] is not None:
                c['freshIssued'] += int(issued)
                c['valid'] += int(issued and len(event['legal']) > 1 and d['outcome'] != 'censored')
        elif ch == 'closure':
            require(not active and not enter and not seek and t == end and len(requests) == len(proof['choices'])
                    and len(closed) == sum(seq.values()) and
                    len(closed)-c['resumed'] == sum(bool(r['rows']) for r in requests), where)
            subset(d, where, episode=game, counts=seq, end=end, sampled=end, lost=False, fallbacks=0)
            expected = 'senses'
        elif ch == 'senses':
            require(d['episode'] == game and t == end, where)
            expected = 'positions'
        elif ch == 'positions':
            require(d['episode'] == game and t == end, where)
            c.update(new=len(requests), draws=len(requests), cache=c['choose']-len(requests),
                     closed=len(closed), executions=sum(seq.values()))
            return requests, c, i
        else:
            require(ch == 'switches' and (seat, d['seq']) in active, where)
    raise ValueError(game+' missing closure')


STAT_KEYS = ('cache', 'choose', 'closed', 'executions', 'resumed', 'callbackRows',
             'dispatched', 'freshIssued', 'feedback', 'freshFeedback', 'valid', 'draws', 'new')


def worker(ar, request, name, slot, member):
    path = 'output/'+name+'/'
    cap = request['cap']
    spec = request['table'][name]
    freeze, plan, jobs, _ = [ar.obj(path+k+'.json', spec[k])
                              for k in ('freeze', 'plan', 'jobs', 'permit')]
    subset(freeze, name, name=name, engineStarts=1, keys=spec['keys'], jobs=spec['jobs'],
           permit=spec['permit'], plan=spec['plan'])
    ar.obj(path+'engine.json', freeze['engine'])
    subset(ar.obj(path+'claim.json'), 'claim', label=name, freeze=spec['freeze'], request=key(request))
    result = ar.obj(path+'result.json', member['claims'])
    pid = member['pid']
    require(type(pid) is int and pid > 0, 'worker PID')
    subset(result, name, status='PASS', pid=pid, deleted=True, exit=0, updates=0,
           authorized=False, stages=member['stage'])
    subset(member, name, status='PASS', jobs=cap)
    require(all(len(a) == cap for a in (spec['keys'], jobs, plan['jobs'], member['counts'],
                                        result['decisions'], result['stages'])), 'worker round count')
    if cap == 1:
        require(not any(BASE+path+k+'1.json' in ar.files for k in
                        ('packet', 'decision', 'release', 'prefix')), 'extra second round')
    capture = path+'capture/'
    games, total_rows = [], 0
    with ExitStack() as stack:
        ev, rt = hashlib.sha256(), hashlib.sha256()
        def ordered_events():
            previous = -1
            for pos, e in enumerate(ar.rows(capture+'events', stack, ev), 1):
                require(math.isfinite(e['mono']) and e['mono'] >= previous, name+' event clock')
                previous = e['mono']
                yield pos, e
        events = ordered_events()
        stream = ar.rows(capture+'runtime', stack, rt)
        sides = {k: (ar.rows(capture+k, stack) if BASE+capture+k+'.jsonl' in ar.files else iter(())) for k in
                 ('starts', 'route_inputs', 'ranks', 'actions', 'switches', 'closure')}

        def take(kind, game):
            line, row = next(events)
            require(row['kind'] == kind and row['pid'] == pid and row['game'] == game,
                    f'{name} events:{line} expected {kind}')
            return row['data']

        boot = take('boot', '')
        subset(boot, 'boot', entry=freeze['entry'], exe=freeze['exe'])
        require(not boot.get('fixture'), 'fixture boot')
        take('hook', '')
        take('hook', '')
        take('content', '')
        subset(take('ready', ''), 'ready', clients=0, started=False, steam=False)
        for idx, game in enumerate(spec['keys']):
            job, j = jobs[idx], plan['jobs'][idx]
            subset(job, 'deployment', episode=game, lifeRule='n8-single-life/1', mode='N', seed=27255,
                   rooms=[71, 71, 40], opening='dda-duty-27255', geometry='deep_meet_on_the_battleground:71:40')
            subset(j, 'job', episode=game, ordinal=idx, stream=dict(slot=slot), arm='L',
                   source='hot/1', model='hot/1', opening=job['opening'], geometry=job['geometry'])
            packet, dec, release, prefix = [ar.obj(f'{path}{k}{idx}.json') for k in
                                             ('packet', 'decision', 'release', 'prefix')]
            same(dec, result['decisions'][idx], 'decision record')
            subset(dec['guard'], 'worker guard', liveCount=0, fault='')
            require(not any(c['alive'] for c in dec['cohorts']), 'retained cohort')
            subset(release, 'release', offer=dec['offer'], record=key(dec))
            proof = control(events, ev, pid, job, j, spec, packet, dec, prefix)
            reqs, counts, lines = runtime(stream, sides, job, proof)
            total_rows += lines
            subset(prefix, 'runtime prefix', runtime=rt.hexdigest())
            subset(take('ack', game), 'ack', index=idx, offer=dec['offer'])
            stage = 'final' if idx+1 == cap else 'between'
            take(stage+'_check', game)
            require(not any(take(stage, game)['old']), 'old references')
            episode = dict(game=game, model=packet['model'], start=packet['start'], slot=slot,
                           reward=1 if proof['win'] else -1, requests=reqs)
            same(episode, dec['episodeData'], game+' sampled episode')
            same(dec['stats'], member['counts'][idx], 'member stats')
            stats = {k: counts[k] for k in STAT_KEYS}
            subset(dec['stats'], game, **stats)
            subset(result['stages'][idx], 'stage', key=game, frames=proof['frames'])
            games.append(dict(packet=packet, decision=key(dec), episode=episode, stats=stats,
                              frames=proof['frames'], endpointLine=proof['endpointLine'], worker=name,
                              begin=proof['begin'], finish=proof['finish']))
        done = take('done', game)
        require(next(events, None) is None and next(stream, None) is None
                and all(next(it, None) is None for it in sides.values()), name+' trailing data')
        tail = result['handoff']['tail']
        subset(tail, 'handoff', events=ev.hexdigest(), runtime=rt.hexdigest(), rows=total_rows,
               boot=freeze['entry'], end=games[-1]['frames'], done=prefix['total']+4)
        subset(done, 'done', updates=0, authorized=False, requests=games[-1]['stats']['draws'])
        subset(member, name, frames=sum(g['frames'] for g in games))
        return games


def check_claim(auth, release, window, inputs_sha, reservation, consumption):
    """Archive witnesses only. Never read any live grant, claim or scheduler directory."""
    number = auth['firstBatch']+window['n']
    expected = dict(schema='resident-pair/1', authorization=auth,
                    batch=f'p{number}-27255-pair-01', release=release,
                    games=window['games'], state=window['state'], step=window['step'],
                    cursor=window['start'], model=window['model'])
    same(reservation, expected, 'batch reservation')
    same(consumption, dict(reservation=key(expected), inputs=inputs_sha), 'batch consumption')
    return number


def batch(ar, root, n, history, cp, slots, auth, release):
    path = root+f'batch-{n+1:05d}/'
    window, inputs, metrics = [ar.obj(path+file+'.json', history[label]) for file, label
                               in [('window', 'window'), ('input', 'inputs'), ('metrics', 'metrics')]]
    child = ar.obj(path+'child.json', history['child']['state'])
    episodes = [s['episode'] for s in slots]
    games = [e['game'] for e in episodes]
    subset(window, 'window', games=games, names=[s['worker'] for s in slots], batch=f'pair-{n}',
           n=n, start=cp['cursor'], step=cp['step'], model=cp['policy'], state=key(cp))
    number = None
    if auth:
        number = check_claim(auth, release, window, history['inputs'],
                             ar.obj(path+'reservation.json'), ar.obj(path+'consumption.json'))
    for i, s in enumerate(slots):
        same(s['packet'], dict(game=games[i], index=n % 2, slot=i, model=cp['policy'], state=key(cp),
                              step=cp['step'], start=cp['cursor'], weights=encoded(cp['model']).decode()),
             f'batch {n+1} slot {i} weights')
    valid = sum(s['stats']['valid'] for s in slots)
    same(inputs, dict(episodes=episodes, valid=valid, decisions=[s['decision'] for s in slots],
                      packets=[key(s['packet']) for s in slots]), 'batch inputs do not match both slots')
    calc = arithmetic(cp, episodes, child, metrics)
    require(calc['updates'] == 1 and child['policy'] != cp['policy'], 'uncommitted update')
    subset(history, 'history', batch=window['batch'], previous=key(cp), start=cp['cursor'], child=anchor(child),
           status=metrics['status'], valid=valid, draws=calc['draws'], multi=calc['multi'],
           retired=calc['retired'])
    detail = [dict(slot=i, game=games[i], reward=episodes[i]['reward'], frames=s['frames'],
                   worker=s['worker'], endpointLine=s['endpointLine'], **s['stats'])
              for i, s in enumerate(slots)]
    return child, dict(number=number, batch=history['batch'], parent=anchor(cp), child=anchor(child),
                       slots=detail, skipped=metrics['skipped'], **calc)


def totals(batches):
    games = [s for b in batches for s in b['slots']]
    stats = {k: sum(s[k] for s in games) for k in STAT_KEYS}
    stats.update({k: sum(b[k] for b in batches) for k in ('multi', 'retired', 'updates')})
    wins = sum(s['reward'] == 1 for s in games)
    require(stats['draws']+stats['retired'] == batches[-1]['child']['cursor']-batches[0]['parent']['cursor'],
            'cursor conservation')
    return dict(games=len(games), wins=wins, losses=len(games)-wins, batches=len(batches),
                frames=sum(s['frames'] for s in games), early=sum(s['frames'] < 5400 for s in games),
                maxGradientError=max(b['maxGradientError'] for b in batches),
                maxWeightError=max(b['maxWeightError'] for b in batches), **stats)


@dataclass(frozen=True)
class Segment:
    """An explicitly trusted new starting state. Batch IDs need not equal step + 120."""
    state: str
    first_batch: int
    wave: int = 1
    last_batch: int = 192
    step: int = None
    cursor: int = None
    plan: str = None
    grant: str = None

    def __post_init__(self):
        require(HASH.fullmatch(self.state) and self.state != FIRST, 'new checkpoint SHA-256 required')
        require(type(self.first_batch) is int and 150 <= self.first_batch <= self.last_batch
                and self.wave > 0, 'invalid segment range')
        for pin in (self.plan, self.grant):
            require(pin is None or HASH.fullmatch(pin), 'invalid segment pin')

    def scope(self, v, prior):
        wave = self.wave if prior is None else prior['wave']+1
        first = self.first_batch+2*(wave-self.wave)
        require(first <= self.last_batch, 'segment ended')
        cap = min(2, self.last_batch-first+1)
        pins = v['authorization'] if prior is None else prior
        plan, grant = self.plan or pins['plan'], self.grant or pins['grant']
        require(HASH.fullmatch(plan) and HASH.fullmatch(grant) and plan != PLAN and grant != GRANT,
                'independent plan and grant required')
        auth = dict(plan=plan, grant=grant, wave=wave, firstBatch=first)
        if 'cap' in v['authorization']:
            auth['cap'] = cap
        return auth, cap


def check_request(v, receipt, fixture, parent, prior, segment=None):
    subset(v, 'request', parent=parent, model='hot/1', mode='series')
    groups = v['groups']
    names = [name for group in groups for name in group]
    require(all(len(g) == 2 for g in groups) and all(re.fullmatch(r'[\w.-]+', n) for n in names)
            and len(names) == len(set(names)) == len(v['table']) and set(names) == set(v['table']),
            'slot roster')
    if fixture:
        subset(receipt, 'fixture receipt', status='PASS_VALIDATION_ONLY', officialUpdates=0)
        subset(v, 'fixture request', schema='local-hotcheck/1', officialUpdates=0, privateUpdates=6, cap=2)
        require(len(groups) == 3, 'fixture waves')
        return None
    if segment is None:
        wave = 1 if prior is None else prior['wave']+1
        require(wave <= 25, 'series budget')
        auth, cap = dict(plan=PLAN, grant=GRANT, wave=wave, firstBatch=143+2*(wave-1)), 2
    else:
        require(prior is not None or parent == segment.state, 'wrong segment anchor')
        auth, cap = segment.scope(v, prior)
    subset(v, 'formal request', schema='resident-training/1', fork=parent, authorization=auth,
           groups=[['a', 'b']], privateUpdates=0, officialUpdates=cap, cap=cap)
    subset(receipt, 'training receipt', status='PASS_RESIDENT_TRAINING',
           officialUpdates=cap, authorization=auth)
    if cap == 1:
        subset(receipt, 'single pair', slotsSwitched=0, switches=[])
        require(len(receipt['batches']) == 1 and receipt['batches'][0]['switches'] == [],
                'unexpected second batch or switch')
    return auth


def reconcile(receipt, batches, summary, log, request, counts):
    subset(receipt, 'receipt', request=key(request), parent=request['parent'],
           distinctGames=counts['games'], privateHead=log['parent']['state'],
           sealedDraws=counts['draws']+counts['retired'], engine=summary, training=log)
    subset(receipt['counts'], 'receipt counts', **{k: counts[k] for k in
           ('cache', 'callbackRows', 'closed', 'freshFeedback', 'freshIssued')})
    require(len(receipt['batches']) == len(batches), 'receipt batches')
    for got, b in zip(receipt['batches'], batches):
        subset(got, 'receipt batch', parent=b['parent']['step'], child=b['child']['step'],
               counts=[s['draws'] for s in b['slots']], rewards=[s['reward'] for s in b['slots']])


def audit_archive(ar, fixture, parent, prior, seen, segment=None):
    v = ar.obj('pending/request.json')
    auth = check_request(v, ar.receipt, fixture, parent, prior, segment)
    for name, digest in v['files'].items():
        require(ar.digests['run/pending/'+name] == digest, 'release digest '+name)
    cp = ar.obj('pending/fork.json', v['fork'])
    checkpoint(cp)
    if fixture:
        require(cp['cursor'] >= 2**44 and key(dict(cp, cursor=793)) == FIRST, 'validation fork')
    else:
        require(key(cp) == parent and 793 <= cp['cursor'] < 2**44, 'formal parent')
        if segment is None:
            require(cp['step'] == auth['firstBatch']-120, 'formal step')
        elif prior is None:
            for k in ('step', 'cursor'):
                require(getattr(segment, k) in (None, cp[k]), 'wrong segment '+k)
    subset(ar.obj('spent.json'), 'spent', request=key(v), keys=v['table'])
    summary, log = ar.obj('summary.json'), ar.obj('hot/result.json')
    subset(ar.obj('window.json'), 'capture window', request=key(v), summary=key(summary))
    groups, cap = v['groups'], v['cap']
    num_batches = cap*len(groups)
    subset(summary, 'engine', status='PASS', request=key(v), jobs=2*num_batches)
    require(len(summary['hashes']) == len(groups) and HASH.fullmatch(log['id']), 'wave manifest')
    root = 'hot/'+log['id']+'/'
    plan = ar.obj(root+'plan.json', log['id'])
    subset(plan, 'hot plan', batches=num_batches, release=key(v), parent=anchor(cp),
           scope='disposable-validation' if fixture else 'resident-training')
    state = ar.obj(root+'state.json')
    hist = state['history']
    subset(state, 'hot state', phase='COMPLETE', pending=None, id=log['id'])
    require(len(hist) == num_batches and len({h['batch'] for h in hist}) == len(hist), 'history size')
    require(BASE+'hot/in-flight.json' not in ar.files, 'in-flight batch')
    same(state['completed'], dict(run=log['id'], index=len(hist), window=hist[-1]['window']),
         'last committed batch')
    for i, h in enumerate(hist):
        require(h['began'] <= h['prepared'] <= h['sealed'] <= h['ended']
                and (not i or hist[i-1]['ended'] <= h['began']), 'batch chronology')
    actual = {p.rsplit('/', 1)[0] for p in ar.files if p.startswith(BASE+'hot/') and '/batch-' in p}
    require(actual == {BASE+root+f'batch-{n+1:05d}' for n in range(len(hist))}, 'batch directories')
    waves, workers, batches = [], [], []
    for i, names in enumerate(groups):
        scope = 'wave-'+'-'.join(names)
        signed = ar.obj(scope+'/signed.json', summary['hashes'][i])
        ar.obj(scope+'/ledger.json', signed['ledger'])
        subset(signed, 'wave', scope=scope)
        members = signed['members']
        require(len(members) == 2 and members[0]['pid'] != members[1]['pid'], 'two workers')
        slots = []
        for slot, name in enumerate(names):
            workers.append(members[slot]['pid'])
            for game in v['table'][name]['keys']:
                require(isinstance(game, str) and game and game not in seen, 'reused episode')
                seen.add(game)
            slots.append(worker(ar, v, name, slot, members[slot]))
        if cap == 2:
            require(max(s[0]['finish'] for s in slots) < min(s[1]['begin'] for s in slots),
                    'second batch started before both first endpoints')
        pair = []
        for j in range(cap):
            n = cap*i+j
            cp, report = batch(ar, root, n, hist[n], cp, [s[j] for s in slots], auth, key(v))
            pair.append(report)
        batches.extend(pair)
        waves.append(dict(authorization=auth, scope=scope, workers=workers[-2:], totals=totals(pair),
                          seconds=signed['end']-signed['begin'], request=key(v),
                          batches=pair))
    counts = totals(batches)
    same(summary['workers'], workers, 'worker list')
    require(len(set(workers)) == len(workers), 'worker reuse within ZIP')
    subset(summary['trial'], 'engine totals', frames=counts['frames'], early=counts['early'],
           jobs=counts['games'])
    subset(state, 'final head', parent=anchor(cp))
    subset(log, 'training log', phase='COMPLETE', error=None, current=None, parent=anchor(cp),
           accepted=counts['games'], **{k: counts[k] for k in
           ('valid', 'draws', 'retired', 'multi', 'updates', 'batches')})
    reconcile(ar.receipt, batches, summary, log, v, counts)
    return waves, auth, key(cp)


def audit(paths, fixture=False, expect_waves=None, segment=None):
    require(not (fixture and segment), 'segment and fixture are mutually exclusive')
    require(paths and (not fixture or len(paths) == 1), 'one archived ZIP only with --fixture')
    if not fixture:
        limit = (segment.last_batch-segment.first_batch)//2+1 if segment else 25
        require(len(paths) <= limit, 'series budget')
        require(expect_waves is None or len(paths) == expect_waves, 'unexpected wave count')
    parent, prior, seen = segment.state if segment else FIRST, None, set()
    archives, waves = [], []
    for path in paths:
        try:
            with Path(path).open('rb') as f:
                digest = file_hash(f)
                require((digest == FIXTURE) == fixture, 'fixture ZIP / mode mismatch')
                if not fixture and not segment and prior is None:
                    require(digest == WAVE1, 'wrong first wave ZIP or wrong order')
                f.seek(0)
                with zipfile.ZipFile(f) as z:
                    ar = Archive(z)
                    parts, prior, parent = audit_archive(ar, fixture, parent, prior, seen, segment)
                    archives.append(dict(name=Path(path).name, sha256=digest, receipt=ar.receipt_sha))
                    waves.extend(parts)
        except (OSError, KeyError, ValueError, IndexError, TypeError, ArithmeticError, StopIteration,
                AttributeError, zipfile.BadZipFile, EOFError, RuntimeError) as exc:
            raise ValueError(f'{Path(path).name}: {type(exc).__name__}: {exc}') from exc
    require(expect_waves is None or len(waves) == expect_waves, 'unexpected wave count')
    batches = [b for wave in waves for b in wave['batches']]
    result = dict(status='FIXTURE_ONLY' if fixture else 'MATCH', archives=archives, waveCount=len(waves),
                  initial=batches[0]['parent'], final=batches[-1]['child'], totals=totals(batches), waves=waves)
    if segment:
        result['segment'] = dict(firstBatch=segment.first_batch, through=batches[-1]['number'],
                                 lastBatch=segment.last_batch, firstWave=segment.wave,
                                 planPinned=segment.plan is not None, grantPinned=segment.grant is not None)
    return result


def table(report):
    fields = ('games', 'wins', 'losses', 'early', 'frames', 'draws', 'retired', 'multi',
              'freshIssued', 'freshFeedback', 'valid', 'updates')
    print('status', 'wave', 'batches', 'steps', 'cursor', *fields, sep='\t')
    for label, row in list(enumerate(report['waves'], 1))+[('ALL', report)]:
        if row.get('authorization'):
            label = row['authorization']['wave']
        batches = row.get('batches') or [b for w in report['waves'] for b in w['batches']]
        first, last = batches[0], batches[-1]
        nums = f"{first['number']}-{last['number']}" if first['number'] else len(batches)
        span = [f"{first['parent'][k]}->{last['child'][k]}" for k in ('step', 'cursor')]
        print(report['status'], label, nums, *span, *(row['totals'][k] for k in fields), sep='\t')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', action='store_true', help='only the pinned legacy hotcheck archive')
    parser.add_argument('--expect-waves', type=int, help='require exactly this many complete waves')
    parser.add_argument('--table', action='store_true', help='per-wave and total TSV instead of detailed JSON')
    parser.add_argument('--segment', metavar='SHA256', help='new external checkpoint anchor (resumed series)')
    parser.add_argument('--first-batch', type=int, help='first global pair number of the supplied segment')
    parser.add_argument('--last-batch', type=int, help='planned final pair number (default 192)')
    parser.add_argument('--wave', type=int, help='first wave number in this segment (default 1)')
    parser.add_argument('--step', type=int, help='pin segment checkpoint step')
    parser.add_argument('--cursor', type=int, help='pin segment checkpoint cursor')
    parser.add_argument('--plan', help='pin segment plan SHA-256')
    parser.add_argument('--grant', help='pin segment grant SHA-256')
    parser.add_argument('zips', nargs='+', type=Path, help='closed archives in scheduler order')
    args = parser.parse_args()
    try:
        options = {k: getattr(args, k) for k in
                   ('first_batch', 'last_batch', 'wave', 'step', 'cursor', 'plan', 'grant')
                   if getattr(args, k) is not None}
        require(args.segment is not None or not options, 'segment flags require --segment')
        require(args.segment is None or 'first_batch' in options, '--segment requires --first-batch')
        segment = Segment(args.segment, **options) if args.segment is not None else None
        report = audit(args.zips, args.fixture, args.expect_waves, segment)
    except ValueError as exc:
        sys.exit('REJECT: '+str(exc))
    if args.table:
        table(report)
    else:
        print(json.dumps(report, sort_keys=True, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
