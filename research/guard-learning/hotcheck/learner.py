"""In-memory 132-V arithmetic for an already admitted pair of L episodes.

No files, permissions or native runtime. The caller binds checkpoint provenance,
game identities, complete new-request streams and the one terminal reward per game.
Only checkpoints past 110's output-only phase are eligible, as in 132-V.
"""
import hashlib
import json
import math
from sys import float_info


_EPS = 2e-12
_CP = set('schema seed optimizer step cursor policy model velocity previous'.split())
_MODEL = set('schema base parent step theta'.split())
_EP = set('game slot model start reward requests'.split())
_REQ = set('rows counter draw scores probabilities index seat call'.split())
_OPT = dict(name='momentum-ascent/1', rate=0.24, momentum=0.5, outputOnly=2)
_OLD = '3bee3c8ac628b59c90706660ab0e7a017861a1b92ea93c4f7e514898d14ea754'


def _need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n'
    return hashlib.sha256(raw.encode()).hexdigest()


def _sha(s):
    return type(s) is str and len(s) == 64 and all(c in '0123456789abcdef' for c in s)


def _vector(v, size):
    # Integral doubles may be serialized as JSON integers by the native writer.
    return (type(v) is list and len(v) == size
            and all(type(x) in (int, float) and abs(x) <= float_info.max for x in v))


def _snapshot(cp):
    _need(type(cp) is dict and cp.keys() == _CP and cp['schema'] == 'six-checkpoint/1'
          and type(cp['step']) is int and 2 <= cp['step'] < 2**31
          and type(cp['cursor']) is int and 0 <= cp['cursor'] < 2**63 - 1
          and type(cp['seed']) is int and cp['seed'] == 110 and _sha(cp['previous']), 'checkpoint')
    opt, m = cp['optimizer'], cp['model']
    _need(type(opt) is dict and opt == _OPT and type(opt['outputOnly']) is int
          and _vector(cp['velocity'], 64), 'optimizer or velocity')
    _need(type(m) is dict and m.keys() == _MODEL and m['schema'] == 'ordered-six-residual/1'
          and type(m['step']) is int and m['step'] == cp['step']
          and _sha(m['parent']) and m['parent'] != _OLD
          and _vector(m['base'], 6) and m['base'] == [1, 0, 0, 4, 1, 0.5]
          and _vector(m['theta'], 64) and all(abs(x) <= 4 for x in m['theta'])
          and _sha(cp['policy']) and cp['policy'] == _digest(m), 'model or policy digest')
    model = dict(m, theta=m['theta'][:], base=m['base'][:])
    return dict(cp, model=model, optimizer=opt.copy(), velocity=cp['velocity'][:])


def _dot(a, b):
    value = 0.
    for x, y in zip(a, b):
        value += x*y
    return value


def _sample(model, rows, counter):
    """110/132 order of float operations, all supplied candidates legal."""
    w = model['theta']
    draw = (int(hashlib.sha256(f'sample/110/{counter}'.encode()).hexdigest()[:13], 16) + .5) / 2**52
    hidden = [[math.tanh(_dot(w[j:j+6], x) + w[j+6]) for j in range(0, 56, 7)] for x in rows]
    scores = [_dot(model['base'], x) + _dot(w[56:], h) for x, h in zip(rows, hidden)]
    peak = max(scores, default=0.)
    mass = [math.exp(s - peak) for s in scores]
    total = math.fsum(mass)
    p = [v / total for v in mass]
    a = next((i for i in range(len(p)) if draw < math.fsum(p[:i+1])), len(p)-1)
    g = [0.] * 64
    if len(rows) > 1:
        for i, (x, h) in enumerate(zip(rows, hidden)):
            d = (i == a) - p[i]
            for j, y in enumerate(h):
                g[56+j] += d*y
                local = d*w[56+j]*(1-y*y)
                for k, v in enumerate(x + [1.]):
                    g[7*j+k] += local*v
    return draw, a, scores, p, g


def _witness(model, rows, counter):
    """Independent raw softmax and score Jacobian J[action] - E_pi[J]."""
    bits = hashlib.sha256(b'sample/110/' + str(counter).encode('ascii')).digest()
    draw = (2 * (int.from_bytes(bits[:7], 'big') >> 4) + 1) / 2**53
    weights = model['theta']
    scores, jac = [], []
    for x in rows:
        affine = x + [1.]
        h = [math.tanh(math.fsum(u*v for u, v in zip(affine, weights[i:i+7])))
             for i in range(0, 56, 7)]
        scores.append(math.fsum(u*v for u, v in zip(x + h, model['base'] + weights[56:])))
        jac.append([weights[56+j]*(1-y**2)*v for j, y in enumerate(h) for v in affine] + h)
    mass = [math.exp(s) for s in scores]
    z = math.fsum(mass)
    p = [m/z for m in mass]
    a, remaining = len(rows)-1, draw
    for i, q in enumerate(p):
        remaining -= q
        if remaining < 0:
            a = i
            break
    g = [jac[a][j] - math.fsum(q*r[j] for q, r in zip(p, jac)) for j in range(64)] if jac else [0.]*64
    return draw, a, scores, p, g


def _compare(errors, field, left, right, where):
    _need(len(left) == len(right), where + ' width')
    diff = max((abs(x-y) for x, y in zip(left, right)), default=0.)
    _need(diff <= _EPS, f'{where} {field}={diff}')
    errors[field] = max(errors.get(field, 0.), diff)


def _request(model, req, counter, calls, errors):
    label = 'request ' + str(counter)
    _need(type(req) is dict and req.keys() == _REQ
          and type(req['counter']) is int and req['counter'] == counter
          and type(req['seat']) is str and req['seat'] in calls
          and type(req['call']) is int and req['call'] == calls[req['seat']] + 1, label + ' identity')
    calls[req['seat']] += 1
    rows = req['rows']
    _need(type(rows) is list and len(rows) <= 64
          and all(_vector(x, 6) and all(0 <= v <= 1 for v in x)
                  and x[3] in (1., .5, 1/3, .25, .2, 1/6) and x[5] in (.2, .4, .6, .8, 1.)
                  for x in rows), label + ' rows')
    probs = req['probabilities']
    _need(_vector(req['scores'], len(rows)) and _vector(probs, len(rows))
          and all(0 < p <= 1 for p in probs) and (not rows or abs(math.fsum(probs)-1) <= _EPS)
          and type(req['index']) is int and type(req['draw']) is float, label + ' behavior')
    u, a, s, p, g = _sample(model, rows, counter)
    v, b, t, q, ref = _witness(model, rows, counter)
    _need(req['draw'] == u == v and req['index'] == a == b, label + ' draw or index')
    for field, actual, primary, other in (('maxScoreError', req['scores'], s, t),
                                          ('maxProbabilityError', probs, p, q)):
        _compare(errors, field, actual, primary, label)
        _compare(errors, field, primary, other, label)
        _compare(errors, field, actual, other, label)
    _compare(errors, 'maxGradientError', g, ref, label)
    return g, ref


def advance(cp, episodes):
    """Return (detached child, metrics). Raise ValueError on any evidence mismatch.

    Input order may vary across slots, never within a slot. A request represents
    one consumed choice, even if never issued. No cache or delivery records.
    """
    parent = _snapshot(cp)
    anchor = _digest(parent)
    start = parent['cursor']
    _need(type(episodes) is list and len(episodes) == 2, 'two episodes')
    slots = {}
    for e in episodes:
        _need(type(e) is dict and e.keys() == _EP and type(e['game']) is str and e['game'].strip()
              and type(e['slot']) is int and e['slot'] in (0, 1) and e['slot'] not in slots
              and e['model'] == parent['policy'] and type(e['start']) is int and e['start'] == start
              and type(e['reward']) is int and e['reward'] in (-1, 1)
              and type(e['requests']) is list and len(e['requests']) <= 1_000_000, 'episode binding')
        slots[e['slot']] = e
    _need(slots[0]['game'] != slots[1]['game'], 'duplicate game')
    counts = [len(slots[i]['requests']) for i in range(2)]
    end = start + 2*max(counts)
    _need(end < 2**63-1, 'cursor overflow')
    errors = dict(maxScoreError=0., maxProbabilityError=0., maxGradientError=0.)
    signed, alternate, stats = [], [], []
    for i in range(2):
        e = slots[i]
        calls, local = dict(h0=0, h1=0), []
        offset = len(alternate)
        empty = forced = 0
        for k, req in enumerate(e['requests']):
            g, ref = _request(parent['model'], req, start + 2*k + i, calls, errors)
            n = len(req['rows'])
            empty += n == 0
            forced += n == 1
            if n > 1:
                local.append(g)
                alternate.append([v*e['reward']/2 for v in ref])
        total = [e['reward']*math.fsum(row[j] for row in local) for j in range(64)]
        check = [2*math.fsum(alternate[k][j] for k in range(offset, len(alternate))) for j in range(64)]
        _compare(errors, 'maxGradientError', total, check, 'slot ' + str(i))
        signed.append(total)
        stats.append(dict(slot=i, game=e['game'], reward=e['reward'], draws=counts[i], calls=calls,
                          empty=empty, forced=forced, multi=len(local), signedGradient=_digest(total)))
    grad = [math.fsum(values)/2 for values in zip(*signed)]
    ref = [math.fsum(row[j] for row in alternate) for j in range(64)]
    _compare(errors, 'maxGradientError', grad, ref, 'pair')
    signal = bool(alternate)
    child = dict(parent, cursor=end)
    old = parent['model']
    if signal:
        opt = parent['optimizer']
        velocity = [opt['momentum']*v + g for v, g in zip(parent['velocity'], grad)]
        theta = [w + opt['rate']*v for w, v in zip(old['theta'], velocity)]
        model = dict(old, theta=theta, step=parent['step']+1, parent=parent['policy'])
        child.update(model=model, step=model['step'], velocity=velocity, policy=_digest(model), previous=anchor)
        check_v = [math.fsum((v/2, d)) for v, d in zip(parent['velocity'], ref)]
        check_w = [math.fsum((w, .24*v)) for w, v in zip(old['theta'], check_v)]
    else:
        check_v, check_w = parent['velocity'], old['theta']
    _compare(errors, 'maxVelocityError', child['velocity'], check_v, 'child')
    _compare(errors, 'maxThetaError', child['model']['theta'], check_w, 'child')
    child = _snapshot(child)
    used = [n for n in range(start, end) if (n-start)//2 < counts[(n-start)%2]]
    shorter = counts.index(min(counts))
    skipped = list(range(start + 2*min(counts) + shorter, end, 2))
    metrics = dict(status='PASS' if signal else 'SKIP', updated=signal, updates=int(signal),
                   denominator=2, slots=stats, counts=counts, multi=[s['multi'] for s in stats],
                   draws=sum(counts), start=start, next=end, used=used, skipped=skipped,
                   parentState=anchor, parentModel=parent['policy'], childState=_digest(child),
                   childModel=child['policy'], step=child['step'], gradient=_digest(grad), **errors)
    return child, metrics
