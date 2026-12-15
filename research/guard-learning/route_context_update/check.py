"""Two synthetic batches, independent fixed-action derivatives and fresh interpreter checks."""
import json
import math
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update as u
from update import branch, head, require

# Anonymous descriptors. These are hand inputs, not measurements from a map.
A = [.6, .2, .8, 1, .5, .4]
B = [.1, .7, .3, .5, .2, .6]
C = [.7, .4, .1, 1/3, .6, .2]


def new(frame, seat, rows, reach, execution='sent', mask=None):
    ids = list(range(11, 11+len(rows)))
    context = (dict(schema=u.LEGACY) if reach is None else
               dict(schema=branch.FEATURE, ids=ids.copy(), values=reach))
    return dict(kind='new', seat=seat, frame=frame, rows=[row[:] for row in rows], ids=ids,
                mask=[True]*len(rows) if mask is None else mask, context=context, execution=execution)


def pair(state, name, left, right, rewards=(-1, 1)):
    games = []
    for i, events in enumerate([left, right]):
        games.append(dict(slot=i, id=f'sim-{name}-{i}', events=events,
                          terminal=dict(frame=30, reward=rewards[i])))
    return dict(schema=u.MODE, batch='sim-'+name, parent=head.digest(state), games=games)


def twin(frame, seat, execution='sent'):
    return new(frame, seat, [A, A], [.25, .75], execution)


def first(state):
    return pair(state, 'one', [
        twin(1, 'h0'), new(1, 'h1', [], [], 'empty'),
        dict(kind='cache', seat='h0', frame=2, source=0),
        dict(kind='receive', seat='h0', frame=3, source=0),
        new(4, 'h1', [A, B], [.1, .8], mask=[False, True]),
        new(6, 'h0', [B, C], None, 'unsent')],
        [new(1, 'h1', [C], [.4]), twin(30, 'h0', 'cutoff')])


def second(state):
    return pair(state, 'two', [
        new(1, 'h1', [B, C, A], [.1, .6, .7], mask=[True, True, False]),
        new(1, 'h0', [B, B], [.8, .2], 'unsent'),
        dict(kind='receive', frame=2, seat='h1', source=0)],
        [new(2, 'h0', [C, B, A], [.9, .7, .3]),
         dict(kind='cache', seat='h0', frame=2, source=0),
         new(3, 'h1', [B, C], [.6, .4]), new(30, 'h0', [A, A], [.3, .7], 'cutoff')],
        (1, -1))


def objective(b, w, plan, lanes):
    """Independent log-softmax of the recorded legal actions. Never resample."""
    n = b['width']
    terms = []
    for game, lane in zip(plan['games'], lanes):
        logp = []
        news = (v for v in game['events'] if v['kind'] == 'new')
        for event, ticket in zip(news, lane['tickets']):
            rows, mask = event['rows'], event['mask']
            if not rows:
                continue
            scores = head.forward(b['base']['model'], rows, mask)[0]
            column = event['context']
            if column['schema'] != u.LEGACY:
                for i, x in enumerate(rows):
                    features = x + [column['values'][i], 1.]
                    scores[i] += math.fsum(
                        w[8*n+j]*math.tanh(math.fsum(w[8*j+k]*v for k, v in enumerate(features)))
                        for j in range(n))
            chosen = ticket['index']
            active = [s for s, valid in zip(scores, mask) if valid]
            peak = max(active)
            logp.append(scores[chosen]-peak-math.log(math.fsum(math.exp(s-peak) for s in active)))
        terms.append(game['terminal']['reward']*math.fsum(logp))
    return math.fsum(terms)/2


def derivatives(b, plan, lanes, g):
    eps = 1e-5
    w = b['theta']
    def difference(d):
        def at(t):
            return objective(b, [v+t*x for v, x in zip(w, d)], plan, lanes)
        return (at(eps)-at(-eps))/(2*eps)
    direct = [math.sin(j+1) for j in range(len(w))]
    norm = math.sqrt(math.fsum(x*x for x in direct))
    direct = [x/norm for x in direct]
    analytic = math.fsum(x*y for x, y in zip(direct, g))
    numeric = difference(direct)
    worst = max(abs(difference([float(i == j) for j in range(len(w))])-g[i]) for i in range(len(w)))
    require(max(worst, abs(numeric-analytic)) < 1e-8, 'derivative check')
    return dict(analytic=analytic, numeric=numeric, maxCoordinateError=worst)


def fixture_output(b):
    ev = twin(1, 'h0')
    return branch.evaluate(b, ev['rows'], ev['mask'], u.column(ev))[:3]


def segment(state, plan):
    pin = head.digest(plan)
    lanes = u.observe(state, plan, pin)
    before = head.digest(state)
    child, rec = u.commit(state, plan, pin, list(reversed(lanes)))
    require(head.digest(state) == before, 'mutated input')
    g = rec.pop('gradient')
    b, c = state['branch'], child['branch']
    checks = derivatives(b, plan, lanes, g)
    for j, value in enumerate(g):
        velocity = .5*b['velocity'][j]+value
        require(velocity == c['velocity'][j] and c['theta'][j] == b['theta'][j]+.24*velocity,
                'extension arithmetic')
    calls = [t for lane in lanes for t in lane['tickets']]
    require(rec['denominator'] == 2 and head.digest(c['base']) == u.BASE, 'frozen base')
    return child, lanes, dict(rec, gradientSHA=head.digest(g), derivative=checks, plan=pin,
                              rewards=[lane['terminal']['reward'] for lane in lanes],
                              counts=[len(lane['tickets']) for lane in lanes],
                              sampled=[(t['counter'], t['index'], t['execution']) for t in calls],
                              branch=head.digest(c), snapshot=head.digest(child),
                              changedHidden=sum(x != y for x, y in zip(b['theta'][:64], c['theta'][:64])),
                              changedReadout=sum(x != y for x, y in zip(b['theta'][64:], c['theta'][64:])))


def fixed_fallback(b):
    # Optional extension is never fitted to this bank. No invented seventh column.
    sys.path.insert(0, str(u.ROOT / 'validation_series'))
    import effect
    rows, _ = effect.bank()
    require(effect.key(rows) == '38cbab5906fdd04a8b4dac3d3ba1f5c4e7494f87d2dea6a0804746261c3bd117',
            'fixed inputs')
    for _, _, x, draw in rows:
        mask = [True]*len(x)
        old = head.forward(b['base']['model'], x, mask)[:3]
        fallback = branch.evaluate(b, x, mask, None)[:3]
        require(head.encode(old) == head.encode(fallback) and
                head.pick(old[1], old[2], draw) == head.pick(fallback[1], fallback[2], draw),
                'fallback drift')
    return dict(requests=len(rows), candidates=sum(len(x) for _, _, x, _ in rows), mismatches=0)


def in_new_python(state, plan, lanes, advance):
    body = head.encode(dict(state=state, pin=head.digest(state), plan=plan, lanes=lanes, advance=advance))
    answer = subprocess.run([sys.executable, '-I', '-B', '-S', str(Path(__file__).resolve()), '--check'],
                            input=body, stdout=subprocess.PIPE, check=True)
    return json.loads(answer.stdout, object_pairs_hook=head.strict)


def verify_child(payload):
    state = u.reload(head.encode(payload['state']), payload['pin'])
    plan = payload['plan']
    unchanged, rec = u.commit(state, plan, head.digest(plan), payload['lanes'])
    require(unchanged is state and rec == dict(status='REPLAY', consumed=0, updates=0), 'reentry')
    if payload['advance']:
        state, _, _ = segment(state, second(state))
    return dict(snapshot=head.digest(state), twin=fixture_output(state['branch']), replay=rec)


def run():
    original = u.initial()
    b = original['branch']
    old = head.forward(b['base']['model'], [A, A], [True, True])[:3]
    require(head.encode(old) == head.encode(fixture_output(b)) and old[1] == [.5, .5], 'initial tie')
    p1 = first(original)
    middle, l1, r1 = segment(original, p1)
    split = fixture_output(middle['branch'])
    require(split[1][1] > .5 and split[2] == 1 and r1['changedHidden'] == 0, 'split witness')
    p2 = second(middle)
    final, l2, r2 = segment(middle, p2)
    require(r2['changedHidden'] and r2['changedReadout'], 'hidden update')
    continued = in_new_python(middle, p1, l1, True)
    loaded = in_new_python(final, p2, l2, False)
    require(continued == loaded and loaded['snapshot'] == head.digest(final)
            and head.encode(loaded['twin']) == head.encode(fixture_output(final['branch'])), 'restart')
    absent = pair(final, 'legacy', [new(1, 'h1', [A, B], None)], [new(1, 'h0', [B, C], None)])
    pin = head.digest(absent)
    after, skip = u.commit(final, absent, pin, u.observe(final, absent, pin))
    require(skip['status'] == 'SKIP' and head.encode(after['branch']) == head.encode(final['branch']),
            'no-signal branch changed')
    return dict(scope='SYNTHETIC_ONLY', realUpdates=0, publication=u.PIN, anchor=u.BASE,
                frozenCursor=b['base']['cursor'], simulatedCursor=final['cursor'],
                segments=[r1, r2], twinBefore=old[1], twinAfterFirst=split[1],
                reload=loaded, fallback=fixed_fallback(final['branch']), separateMissingFixture=skip)


if __name__ == '__main__':
    if sys.argv[1:] == ['--check']:
        result = verify_child(json.loads(sys.stdin.buffer.read(), object_pairs_hook=head.strict))
    else:
        require(not sys.argv[1:], 'unexpected arguments')
        result = run()
    sys.stdout.buffer.write(head.encode(result))
