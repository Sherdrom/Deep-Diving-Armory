"""Synthetic, in-memory two-slot updates of an optional context branch only."""
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'route_context'))
import branch
from branch import head, require

PUBLICATION = 'resident-finished-0271-ed40028bdc38607a.json'
PIN = '6d3e2c9479806514de34d6acd0dca01f1b3c1da956c203fabc8b4f5f02ad2665'
BASE = '9b321b0ae548916a6348c5656ccb050ecc32b384afe5f35cdd404889112b4d72'
POLICY = '208270b92987060d775f555b6f10f87a80012a5009b0a2463e7bc3e18f580624'
START = 8127
MODE = 'synthetic-route-pair/1'
LEGACY = 'six-only/1'
LIMIT = 2**63 - 1


def initial():
    sys.path.insert(0, str(ROOT / 'validation_series'))
    import effect
    cp = effect.published(PUBLICATION, PIN)
    require(effect.anchor(cp) == dict(step=143, cursor=START, model=POLICY, state=BASE),
            'wrong publication')
    return dict(schema=MODE, branch=branch.attach(cp, BASE), cursor=START, ledger=[])


def fields(obj, names, why):
    require(type(obj) is dict and set(obj) == set(names.split()), why)


def synthetic(name):
    return type(name) is str and name.startswith('sim-') and len(name) > 4


def boundary(start, counts):
    require(type(start) is int and start >= START and len(counts) == 2 and
            all(type(n) is int and n >= 0 for n in counts), 'counts')
    end = start + 2*max(counts)
    require(end <= LIMIT, 'counter overflow')
    return end


def validate(state):
    fields(state, 'schema branch cursor ledger', 'state')
    b = state['branch']
    require(state['schema'] == MODE and b['anchor'] == BASE and branch.validate(b) == 8,
            'frozen parent')
    require(type(state['ledger']) is list, 'ledger')
    cursor, steps, batches, games = START, 0, set(), set()
    previous = last_parent = None
    for entry in state['ledger']:
        fields(entry, 'batch games before after counts plan evidence gradient status', 'ledger fields')
        names = entry['games']
        require(synthetic(entry['batch']) and entry['batch'] not in batches and
                type(names) is list and len(names) == 2
                and all(map(synthetic, names)) and len(set(names)) == 2 and not games.intersection(names),
                'ledger identities')
        require(all(head.valid_sha(entry[k]) for k in ('plan', 'before', 'after', 'evidence'))
                and entry['status'] in ('SKIP', 'ZERO_GRADIENT', 'UPDATE'), 'ledger record')
        skipped = entry['status'] == 'SKIP'
        require((entry['before'] == entry['after']) == skipped and
                (entry['gradient'] is None if skipped else head.valid_sha(entry['gradient'])),
                'ledger transition')
        if not batches:
            previous = head.digest(branch.attach(b['base'], BASE))
        require(entry['before'] == previous, 'broken chain')
        cursor = boundary(cursor, entry['counts'])
        if not skipped:
            last_parent = entry['before']
            steps += 1
        previous = entry['after']
        batches.add(entry['batch'])
        games.update(names)
    require(type(state['cursor']) is int and state['cursor'] == cursor and steps == b['updates']
            and b['previous'] == last_parent
            and (not batches or previous == head.digest(b)), 'checkpoint continuity')


def reload(data, pin):
    require(head.sha(data) == pin, 'state digest')
    state = json.loads(data, object_pairs_hook=head.strict)
    require(head.encode(state) == data, 'noncanonical state')
    validate(state)
    b = state['branch']
    state['branch'] = branch.restore(head.encode(b), head.digest(b), BASE)
    return state


def column(event):
    """No missing-key, partial, null or invalid-column fallback."""
    ids = event['ids']
    require(type(ids) is list and len(ids) == len(event['rows']) and
            all(type(x) is int and x > 0 for x in ids) and len(set(ids)) == len(ids),
            'candidate order')
    data = event['context']
    if data == {'schema': LEGACY}:
        return None
    fields(data, 'schema ids values', 'column schema')
    require(data['schema'] == branch.FEATURE and head.encode(data['ids']) == head.encode(ids),
            'column binding')
    values = data['values']
    require(type(values) is list and len(values) == len(ids) and
            all(head.real(v) and 0 < v <= 1 for v in values), 'column values')
    return values


def observe(state, plan, pin):
    """Consume a pinned synthetic script in local order. Nothing here advances the state."""
    validate(state)
    fields(plan, 'schema batch parent games', 'plan fields')
    require(head.digest(plan) == pin and synthetic(plan['batch']) and plan['schema'] == MODE,
            'script pin')
    require(plan['parent'] == head.digest(state), 'behavior parent')
    games = plan['games']
    require(type(games) is list and len(games) == 2, 'incomplete pair')
    lanes = []
    for i, game in enumerate(games):
        fields(game, 'slot id events terminal', 'game')
        require(type(game['slot']) is int and game['slot'] == i and synthetic(game['id'])
                and (not i or game['id'] != games[0]['id']), 'game binding')
        frame, tickets, last, delivered = 0, [], {}, set()
        require(type(game['events']) is list, 'events')
        for ev in game['events']:
            require(type(ev) is dict, 'event fields')
            fields(ev, 'kind seat frame ids rows mask context execution' if ev.get('kind') == 'new'
                   else 'kind seat frame source', 'event fields')
            seat = ev['seat']
            require(seat in ('h0', 'h1') and type(ev['frame']) is int
                    and frame <= ev['frame'], 'local order')
            frame = ev['frame']
            if ev['kind'] != 'new':
                source = ev['source']
                require(ev['kind'] in ('cache', 'receive') and type(source) is int
                        and source == last.get(seat) and tickets[source]['execution'] == 'sent',
                        'old ticket')
                if ev['kind'] == 'receive':
                    require(source not in delivered, 'repeat receipt')
                    delivered.add(source)
                continue
            k = len(tickets)
            boundary(state['cursor'], [k+1, 0])
            counter = state['cursor'] + 2*k + i
            rows, mask, reach = ev['rows'], ev['mask'], column(ev)
            _, probs, best, _ = branch.evaluate(state['branch'], rows, mask, reach)
            draw = head.unit('sample', counter)
            chosen, prob = head.pick(probs, best, draw)
            execution = ev['execution']
            require(execution in (('empty',) if chosen < 0 else ('sent', 'unsent', 'cutoff')),
                    'execution mismatch')
            inputs = head.digest(dict(rows=rows, mask=mask, reach=reach))
            tickets.append(dict(seat=seat, frame=frame, input=inputs, counter=counter,
                                draw=draw, index=chosen, p=prob, distribution=probs, execution=execution))
            last[seat] = k
        end = game['terminal']
        fields(end, 'frame reward', 'terminal fields')
        require(type(end['frame']) is int and end['frame'] >= max(frame, 0)
                and type(end['reward']) is int and end['reward'] in (-1, 1), 'terminal')
        lanes.append(dict(batch=plan['batch'], game=game['id'], slot=i, tickets=tickets,
                          received=sorted(delivered), terminal=dict(end)))
    return lanes


def gradient(b, plan, lanes):
    """After verification only. Sum within a game, then sign once and divide by two games."""
    signed, eligible = [], []
    for game, lane in zip(plan['games'], lanes):
        terms = []
        news = [e for e in game['events'] if e['kind'] == 'new']
        for ev, t in zip(news, lane['tickets']):
            if t['index'] < 0:
                continue
            g = branch.log_gradient(b, ev['rows'], ev['mask'], column(ev), t['index'])
            if g is not None:
                terms.append(g)
                eligible.append(t['counter'])
        reward = lane['terminal']['reward']
        signed.append([reward*math.fsum(g[j] for g in terms) for j in range(len(b['theta']))])
    return ([(a+b)/2 for a, b in zip(*signed)] if eligible else None), eligible


def commit(state, plan, pin, completed):
    """Pure transition. Supply the latest state. Exact reentry returns before scoring."""
    validate(state)
    require(head.digest(plan) == pin and plan['schema'] == MODE, 'script pin')
    require(type(completed) is list and len(completed) == 2 and
            all(type(x) is dict and type(x.get('slot')) is int for x in completed), 'incomplete results')
    lanes = sorted(completed, key=lambda x: x['slot'])
    games = [x['id'] for x in plan['games']]
    evidence = head.digest(lanes)
    for old in state['ledger']:
        if old['batch'] == plan['batch']:
            require(old['plan'] == pin and old['evidence'] == evidence, 'conflicting replay')
            return state, dict(status='REPLAY', consumed=0, updates=0)
        require(not set(games).intersection(old['games']), 'game reuse')
    require(head.encode(lanes) == head.encode(observe(state, plan, pin)), 'behavior mismatch')
    b = state['branch']
    g, eligible = gradient(b, plan, lanes)
    counts = [len(x['tickets']) for x in lanes]
    start = state['cursor']
    end = boundary(start, counts)
    # None preserves every branch byte. Explicit zeros follow branch.apply_gradient.
    status = 'SKIP' if g is None else ('UPDATE' if any(g) else 'ZERO_GRADIENT')
    opt = b['base']['optimizer']
    child = branch.apply_gradient(b, g, rate=opt['rate'], momentum=opt['momentum'])
    require(head.encode(child['base']) == head.encode(b['base']), 'old state changed')
    entry = dict(batch=plan['batch'], games=games, plan=pin, evidence=evidence, counts=counts,
                 before=head.digest(b), after=head.digest(child), status=status,
                 gradient=None if g is None else head.digest(g))
    nxt = dict(state, branch=child, cursor=end, ledger=state['ledger']+[entry])
    validate(nxt)
    used = [t['counter'] for lane in lanes for t in lane['tickets']]
    return nxt, dict(status=status, updates=int(g is not None), consumed=len(used), denominator=2,
                     start=start, end=end, counters=sorted(used), eligible=eligible,
                     retired=sorted(set(range(start, end))-set(used)), gradient=g)
