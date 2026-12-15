"""One paired readout step over four caller-admitted games. No CLI or persistence."""
import math
from pathlib import Path
import sys

__all__ = ['estimate', 'update_pair', 'verify_pair']
_ORDER = (('a', 27255), ('a', 27262), ('b', 27255), ('b', 27262))
_ARMS = ('R', 'C')
_PAIRS = (('parent', 'R'), ('parent', 'C'), ('R', 'C'))
_RATE, _MOMENTUM, _TOL = 0.24, 0.5, 2e-12
_ZERO = [0.0] * 64


def _need(ok, at):
    if not ok:
        raise ValueError(at)


def _library():
    # The upstream flat modules import 'head' and alter sys.path. Keep fit import inert.
    root = Path(__file__).resolve().parents[1]
    paths = {'branch': root/'route_context'/'branch.py', 'head': root/'policy110'/'head.py'}
    for name, file in paths.items():
        if name in sys.modules:
            _need(Path(getattr(sys.modules[name], '__file__', '') or '').resolve() == file,
                  'conflicting module: '+name)
    old_path, old_flag = sys.path[:], sys.dont_write_bytecode
    try:
        sys.dont_write_bytecode = True
        sys.path.insert(0, str(paths['branch'].parent))
        import branch
    finally:
        sys.path[:] = old_path
        sys.dont_write_bytecode = old_flag
    _need(Path(branch.__file__).resolve() == paths['branch'] and
          Path(branch.head.__file__).resolve() == paths['head'], 'dependency source')
    return branch


def _same(actual, expected, label):
    """Strict JSON types, lengths, fields and binary64 values, including signed zero."""
    _need(type(actual) is type(expected), label)
    if type(expected) is dict:
        _need(actual.keys() == expected.keys(), label+' fields')
        for k, v in expected.items():
            _same(actual[k], v, f'{label}.{k}')
    elif type(expected) is list:
        _need(len(actual) == len(expected), label+' length')
        for i, v in enumerate(expected):
            _same(actual[i], v, f'{label}[{i}]')
    elif type(expected) is float:
        _need(math.isfinite(actual) and actual.hex() == expected.hex(), label)
    else:
        _need(actual == expected, label)


def _initial(lib, parent, pin):
    head = lib.head
    _need(type(parent) is dict and head.valid_sha(pin) and head.digest(parent) == pin, 'parent pin')
    _need(type(parent.get('velocity')) is list and type(parent.get('model')) is dict, 'parent fields')
    head.restore(parent, pin)
    initial = lib.attach(parent, pin, width=8)
    frozen = [head.unit('route-reach6/1/hidden', i)-0.5 for i in range(64)]
    _same(initial, dict(schema='frozen-six-plus-context/1', feature='route-reach6/1',
                        base=parent, anchor=pin, width=8, theta=frozen+[0.0]*8,
                        velocity=[0.0]*72, updates=0, previous=None), 'initial')
    return initial


def _column(t, arm):
    return t['reach'] if arm == 'R' else [.25]*len(t['rows'])


def _ticket(head, parent, t, counter, label):
    _need(type(t) is dict and set(t) == {'counter', 'rows', 'mask', 'reach', 'draw', 'chosen'},
          label+' fields')
    _same(t['counter'], counter, label+' counter')
    rows, mask, reach, draw = t['rows'], t['mask'], t['reach'], t['draw']
    head.validate_input(rows, mask)
    _need(all(mask), label+' non-native mask')
    _need(type(reach) is list and len(reach) == len(rows) and
          all(type(z) is float and 0 < z <= 1 for z in reach), label+' reach')
    # head.pick returns early on an empty set. The consumed draw is still mandatory.
    _need(type(draw) is float and 0 <= draw < 1, label+' draw')
    scores, p, best, _ = head.forward(parent['model'], rows, mask)
    chosen, prob = head.pick(p, best, draw)
    _same(t['chosen'], chosen, label+' chosen')
    return scores, p, best, prob


def _terms(lib, initial, t, arm, base, label):
    """Independent zero-output derivative plus a binary64 order witness for exact readback."""
    scores, p, best, _ = base
    rows, reach = t['rows'], _column(t, arm)
    w = initial['theta']
    h = [[math.tanh(lib.head.linear(w[k:k+7], x+[z])+w[k+7]) for k in range(0,64,8)]
         for x, z in zip(rows, reach)]
    s0, p0, b0, h0 = lib.evaluate(initial, rows, t['mask'], reach)
    _same([s0, p0, b0, h0], [scores, p, best, h], label+' zero readout')
    if len(p) < 2:
        return [0.0]*8, [0.0]*8
    chosen = t['chosen']
    # Sum_j p_j (h_chosen - h_j); no log_gradient call. Hidden derivatives vanish.
    contrast = [math.fsum(q*(h[chosen][j]-a[j]) for q, a in zip(p, h)) for j in range(8)]
    ordered = [0.0]*8
    for i, a in enumerate(h):
        coeff = float(i == chosen)-p[i]
        for j in range(8):
            ordered[j] += coeff*a[j]
    _need(max(abs(a-b) for a,b in zip(ordered, contrast)) <= _TOL, label+' zero derivative')
    return contrast, ordered


def _sum8(terms):
    return [math.fsum(v[k] for v in terms) for k in range(8)]


def _derive(lib, parent, pin, games):
    initial = _initial(lib, parent, pin)
    head = lib.head
    _need(type(games) is list and len(games) == 4, 'four games')
    seen, records, ordered = set(), [], {arm: [] for arm in _ARMS}
    for i, (game, (lane, seed)) in enumerate(zip(games, _ORDER)):
        label = f'games[{i}]'
        _need(type(game) is dict and set(game) == {'game','lane','seed','reward','tickets'},
              label+' fields')
        _same([game['lane'], game['seed']], [lane, seed], label+' order')
        name, reward, tickets = game['game'], game['reward'], game['tickets']
        _need(type(name) is str and name.strip() == name and name and name not in seen, label+' game')
        seen.add(name)
        _need(type(reward) is int and reward in (-1,1), label+' reward')
        _need(type(tickets) is list, label+' tickets')
        trace, exact = [], {arm: [] for arm in _ARMS}
        for n, t in enumerate(tickets):
            where = f'{label}.tickets[{n}]'
            base = _ticket(head, parent, t, n, where)
            terms = {}
            for arm in _ARMS:
                terms[arm], value = _terms(lib, initial, t, arm, base, where+' '+arm)
                exact[arm].append(value)
            trace.append(dict(counter=n, ticket=head.digest([name, t]), k=len(t['rows']),
                              chosen=t['chosen'], probability=base[3] if base[1] else None,
                              distribution=head.digest(base[1]), logGradientTail=terms))
        totals = {}
        for arm in _ARMS:
            totals[arm] = _sum8([r['logGradientTail'][arm] for r in trace])
            ordered[arm].append([reward*x for x in _sum8(exact[arm])])
        records.append(dict(game=name, lane=lane, seed=seed, reward=reward, source=head.digest(game),
                            count=len(trace), empty=sum(r['k'] == 0 for r in trace),
                            forced=sum(r['k'] == 1 for r in trace), multi=sum(r['k'] > 1 for r in trace),
                            unsignedTail=totals, tickets=trace))
    gradients = {}
    multi = sum(r['multi'] for r in records)
    for arm in _ARMS:
        gradients[arm] = _ZERO + [math.fsum(r['reward']*r['unsignedTail'][arm][k]
                                              for r in records)/4 for k in range(8)]
        ordered[arm] = _ZERO + [x/4 for x in _sum8(ordered[arm])]
        _need(max(abs(x-y) for x,y in zip(gradients[arm], ordered[arm])) <= _TOL, arm+' gradient')
    result = dict(schema='route-fit-estimate/1', parent=pin, model=parent['policy'],
                  initial=head.digest(initial), source=head.digest(games), denominator=4, games=records,
                  columns=dict(R='route-reach6/1', C=0.25), rate=_RATE, momentum=_MOMENTUM,
                  multi=multi, status='UPDATE' if multi else 'SKIP', gradients=gradients)
    return result, ordered, initial


def estimate(parent, pin, games):
    """Return the complete JSON precommitment without invoking either gradient or update API."""
    return _derive(_library(), parent, pin, games)[0]


def _engine_gradient(lib, initial, games, arm, truth):
    signed = []
    for game, record in zip(games, truth['games']):
        terms = []
        for t, entry in zip(game['tickets'], record['tickets']):
            if len(t['rows']) > 1:
                g = lib.log_gradient(initial, t['rows'], t['mask'], _column(t, arm), t['chosen'])
                label = f"{arm} {game['game']}:{t['counter']} gradient"
                _need(type(g) is list and len(g) == 72 and all(map(lib.head.real, g)), label)
                _need(g[:64] == _ZERO and all(abs(x-y) <= _TOL for x,y in
                      zip(g[64:], entry['logGradientTail'][arm])), label)
                terms.append(g)
        signed.append([game['reward']*math.fsum(g[k] for g in terms) for k in range(72)])
    return [math.fsum(v)/4 for v in zip(*signed)]


def _guard(head, parent, games, initial, expected):
    _same([head.digest(parent), head.digest(games), head.digest(initial)],
          [expected['parent'], expected['source'], expected['initial']], 'input mutation')


def _prediction(head, t, prediction):
    _, p, top, _ = prediction
    sample, _ = head.pick(p, top, t['draw'])
    return dict(chosenP=p[t['chosen']], peak=p[top], greedy=top, sameDraw=sample)


def _compare(lib, parent, games, restored):
    """All comparisons are on the exact same multi-choice requests, without rewards."""
    rows = []
    for g in games:
        for t in g['tickets']:
            x, m = t['rows'], t['mask']
            if len(x) < 2:
                continue
            forward = {'parent': lib.head.forward(parent['model'], x, m)}
            for arm in _ARMS:
                forward[arm] = lib.evaluate(restored[arm], x, m, _column(t, arm))
            stats = {s: _prediction(lib.head, t, pred) for s, pred in forward.items()}
            changes = {}
            for a, b in _PAIRS:
                dp = [abs(y-x) for x,y in zip(forward[a][1], forward[b][1])]
                changes[a+'_to_'+b] = dict(
                    tv=math.fsum(dp)/2, maxAbsP=max(dp),
                    chosenDelta=stats[b]['chosenP']-stats[a]['chosenP'],
                    greedyChanged=stats[b]['greedy'] != stats[a]['greedy'],
                    sameDrawChanged=stats[b]['sameDraw'] != stats[a]['sameDraw'])
            rows.append(dict(game=g['game'], counter=t['counter'], chosen=t['chosen'],
                             predictions=stats, changes=changes))
    summary = {}
    for a, b in _PAIRS:
        name = a+'_to_'+b
        metrics = [r['changes'][name] for r in rows]
        n = len(metrics)
        summary[name] = dict(
            multi=n, meanTV=math.fsum(x['tv'] for x in metrics)/n if n else None,
            maxTV=max((x['tv'] for x in metrics), default=None),
            maxAbsP=max((x['maxAbsP'] for x in metrics), default=None),
            meanChosenDelta=math.fsum(x['chosenDelta'] for x in metrics)/n if n else None,
            greedyChanged=sum(x['greedyChanged'] for x in metrics),
            sameDrawChanged=sum(x['sameDrawChanged'] for x in metrics))
    return dict(summary=summary, tickets=rows)


def _check(lib, parent, games, prep, branches):
    expected, ordered, initial = prep
    head = lib.head
    _guard(head, parent, games, initial, expected)
    _need(type(branches) is dict and set(branches) == set(_ARMS), 'branch keys')
    restored, arms = {}, {}
    for arm in _ARMS:
        # Compare to an independently computed snapshot, never just to the submitted digest.
        predicted = dict(initial)
        if expected['multi']:
            velocity = [_MOMENTUM*v+g for v,g in zip(initial['velocity'], ordered[arm])]
            predicted.update(velocity=velocity, updates=1, previous=expected['initial'],
                             theta=[w+_RATE*v for w,v in zip(initial['theta'], velocity)])
        child = branches[arm]
        _same(child, predicted, arm)
        digest = head.digest(predicted)
        restored[arm] = lib.restore(head.encode(child), digest, expected['parent'])
        _same(restored[arm], predicted, arm+' restore')
        arms[arm] = dict(status=expected['status'], snapshot=digest, updates=child['updates'],
                         previous=child['previous'], gradient=head.digest(ordered[arm]),
                         maxGradientError=max(abs(x-y) for x,y in
                                              zip(ordered[arm], expected['gradients'][arm])),
                         changedReadouts=sum(v != 0 for v in child['theta'][64:]))
    compare = _compare(lib, parent, games, restored)
    _need(len(compare['tickets']) == expected['multi'], 'comparison count')
    _guard(head, parent, games, initial, expected)
    return dict(schema='route-fit-check/1', estimate=head.digest(expected),
                parent=expected['parent'], initial=expected['initial'], source=expected['source'],
                denominator=4, multi=expected['multi'], status=expected['status'],
                arms=arms, comparison=compare)


def update_pair(parent, pin, games, expected):
    """Validate both arms before applying either. One pure apply_gradient call per arm."""
    lib = _library()
    prep = _derive(lib, parent, pin, games)
    truth, ordered, initial = prep
    _same(expected, truth, 'expected')
    gradients = {a: _engine_gradient(lib, initial, games, a, truth) for a in _ARMS}
    for arm, g in gradients.items():
        _same(g, ordered[arm], arm+' ordered gradient')
        _need(all(abs(_RATE*v) <= 4 for v in g[64:]), arm+' readout limit')
    _guard(lib.head, parent, games, initial, truth)
    branches = {a: lib.apply_gradient(initial, gradients[a] if truth['multi'] else None,
                                      rate=_RATE, momentum=_MOMENTUM) for a in _ARMS}
    return branches, _check(lib, parent, games, prep, branches)


def verify_pair(parent, pin, games, expected, branches):
    """Reconstruct and check both snapshots. No log_gradient or apply_gradient call."""
    lib = _library()
    prep = _derive(lib, parent, pin, games)
    _same(expected, prep[0], 'expected')
    return _check(lib, parent, games, prep, branches)
