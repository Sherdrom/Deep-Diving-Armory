"""Weight packets and ticket decoding for the isolated hot-switch validation."""
import json
import hashlib
import head


def need(ok, why):
    if not ok:
        raise ValueError(why)


def raw(v):
    return (json.dumps(v, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n').encode()


def key(v):
    return hashlib.sha256(raw(v)).hexdigest()


def anchor(cp):
    return dict(state=key(cp), model=cp['policy'], step=cp['step'], cursor=cp['cursor'])


def packet(cp, game, index, slot):
    need(key(cp['model']) == cp['policy'] and cp['step'] == cp['model']['step'], 'checkpoint')
    head.validate(cp['model'])
    return dict(game=game, slot=slot, index=index, model=cp['policy'], state=key(cp),
                step=cp['step'], start=cp['cursor'], weights=raw(cp['model']).decode())


def snapshot(p, job):
    i = job['ordinal']
    b = (p/f'packet{i}.json').read_bytes()
    a = json.loads(b)
    m = json.loads(a['weights'])
    need(raw(a) == b and a['game'] == job['episode'] and a['index'] == i and
         a['slot'] == job['stream']['slot'] and key(m) == a['model'] and
         raw(m).decode() == a['weights'] and a['step'] == m['step'], 'wrong packet')
    return a


def check(a, i, rows, mask, sample):
    counter = a['start']+a['slot']+2*i
    draw = head.unit('sample', counter)
    scores, probs, best, _ = head.forward(json.loads(a['weights']), rows, mask)
    idx, _ = head.pick(probs, best, draw)
    need(set(sample) == {'scores', 'probabilities', 'counter', 'index', 'draw'} and
         (counter, draw, idx) == (sample['counter'], sample['draw'], sample['index']), 'wrong draw')
    errors = []
    for f, expected in [('scores', scores), ('probabilities', probs)]:
        need(len(sample[f]) == len(expected), 'width')
        errors.append(max((abs(a-b) for a, b in zip(sample[f], expected)), default=0))
    need(max(errors) <= 2e-12, 'stale or mismatched policy')
    return idx, errors


def episode(p, j, record):
    a = snapshot(p, j)
    reqs = [dict(q['sample'], rows=q['values'], seat=q['seat'], call=q['call']) for q in record['requests']]
    need(record['verdict']['complete'] and record['episode'] == a['game'] and
         record['stats']['draws'] == len(reqs), 'incomplete episode')
    return dict(game=a['game'], slot=a['slot'], model=a['model'], start=a['start'],
                reward=1 if record['verdict']['win'] else -1, requests=reqs)


def validate_pair(cp, order, packets, decisions):
    need(len(order) == len(decisions) == len(packets) == 2 and len(set(order)) == 2, 'slot count')
    for slot, (game, a, d) in enumerate(zip(order, packets, decisions)):
        e = d['episodeData']
        need(a == packet(cp, game, d['index'], slot) and e['game'] == game == d['job'] and
             e['slot'] == slot and not d['guard']['fault'] and d['retained'] == 0 and
             len(e['requests']) == d['stats']['draws'] == d['stats']['new'], 'contamination')
    return [d['episodeData'] for d in decisions]
