"""Independent, read-only control audit. No imports from the live runner, learner or first reader."""
import collections
import json
import math


def require(ok, message):
    if not ok:
        raise ValueError(message)


def index_unique(rows, key):
    out = {}
    for item in rows:
        k = key(item)
        require(k not in out, 'duplicate ticket or frame')
        out[k] = item
    return out


def single(seq):
    (one,) = seq
    return one


ZERO = [0.] * 16


def network(model, inputs, prior):
    """Recompute with high-accuracy sums rather than using cached activations."""
    def layer(matrix, values, fn):
        return [fn(math.fsum([row[-1]] + [a*b for a, b in zip(row, values)])) for row in matrix]

    w = model['weights']
    features = layer(w['encoder'], inputs, math.tanh)
    def gate(name):
        return layer(w[name], features + prior, lambda a: 1 / (1 + math.exp(-a)))
    reset = gate('reset')
    masked = [r*h for r, h in zip(reset, prior)]
    new = layer(w['proposal'], features + masked, math.tanh)
    memory = [a + z*(b-a) for a, b, z in zip(prior, new, gate('update'))]
    return memory, {k: layer(m, memory, float)[0] for k, m in model['heads'].items()}


def before_call(previous, room, frame):
    if not previous:
        return ZERO
    def age(then):
        return min(frame - then, 360) / 360 if then is not None else 0.
    selected = previous['selected']
    same = room == previous['room']
    return [1., float(not same), float(previous['goal'] is not None),
            float(previous['goal'] == room), age(previous['frame']),
            age(previous['since']) if same else 0., age(previous['lastRank']),
            min(previous['cached'], 32) / 32., float(selected is not None), previous['size'] / 64.,
            *(selected or [0.]*6)]


def after_call(previous, room, frame, goal, packet):
    state = dict(previous, frame=frame, goal=goal, room=room,
                 since=previous['since'] if previous and room == previous['room'] else frame)
    if packet is not None:
        options = packet['packet']['rows']
        chosen = single(x['values'] for x in options if x['id'] == goal) if options else None
        state.update(cached=0, size=len(options), selected=chosen, lastRank=frame)
    else:
        state.setdefault('size', 0)
        state.setdefault('lastRank', None)
        state.setdefault('selected', None)
        state['cached'] = state.get('cached', 0) + 1
    return state


def forward_checks(model, calls, runtime, game, mode, opening):
    """Do not ingest a frame's return, candidate set or target until after predicting it."""
    heads = {'reconsider', 'renew', 'move'}
    past, h, seen, opportunities = {}, {}, set(), []
    counts = collections.Counter()
    returned = index_unique(((n, r) for n, r in runtime if r['channel'] == 'return'),
                            lambda t: (t[1]['data']['seat'], t[1]['data']['call']))
    starts = [(n, r) for n, r in runtime if r['channel'] == 'enter']
    require(len(starts) == len(calls) == len(returned), 'incomplete call stream')
    by_line = dict(runtime)
    ranks = 0
    error = 0.
    for i, ((start, event), row) in enumerate(zip(starts, calls), 1):
        enter = event['data']
        seat, frame, no = enter['seat'], event['frame'], enter['call']
        room = enter['origin']
        require(seat in ('h0','h1') and no == counts[seat]+1 and
                row['schema']=='patrol-intent-gate/1' and
                (row['seat'], row['frame'], row['call'], row['origin'], row['game'], row['mode']) ==
                (seat, frame, no, room, game, mode), 'call or identity')
        counts[seat] += 1
        previous = past.get(seat, {})
        inputs = before_call(previous, room, frame)
        memory, output = network(model, inputs, h.get(seat, ZERO))
        require(row['x'] == inputs and len(row['h']) == 16 and
                row['logits'].keys() == output.keys() == heads, 'noncausal feature or wrong head')
        delta = [abs(a-b) for a,b in zip(memory, row['h'])]
        delta.extend(abs(output[k]-row['logits'][k]) for k in heads)
        require(all(x <= 2e-12 for x in delta), 'memory or score')
        error = max(error, *delta)
        h[seat] = memory
        ok = row['reason'] == 'eligible'
        suggested = ok and output['reconsider'] >= 0
        applied = suggested and mode == 'active'
        require(row['eligible'] is ok and row['suggested'] is suggested and
                row['applied'] is applied, 'authority')
        finish, result = returned[seat, no]
        require(start < finish and result['frame'] == frame and result['data']['target'] == row['goal'],
                'wrong actual return')
        block = [(n, by_line[n]) for n in range(start+1, finish)]
        wires = [r['data'] for _, r in block if r['channel']=='route_inputs']
        ranked = [(n,r['data']) for n,r in block if r['channel']=='ranks']
        require(row['branch'] in ('no_room','no_goal','arrived','expired','cache'), 'unknown branch')
        forced = row['branch'] in ('no_goal','arrived','expired')
        require(row['ranked'] is (forced or applied) and
                len(ranked) == len(wires) == int(forced or applied), 'unexpected extra ranking')
        if ok:
            key = (seat,row['activeSeq'])
            require(key not in seen and previous and row['branch']=='cache' and
                    row['rankFrame'] == previous['lastRank'] and frame - row['rankFrame'] >= 60 and
                    row['rankSeq'] == row['activeSeq'] and
                    previous['goal'] == row['oldGoal'] == row['activeGoal'] == row['rankGoal'] != room and
                    0 <= row['issued'] <= frame and (applied or row['goal'] == previous['goal']),
                    'missing, reused or non-cache opportunity')
            seen.add(key)
            reset = network(model, inputs, ZERO)[1]['reconsider']
            opportunities.append(dict(row=i, enter=start, returned=finish, seat=seat, frame=frame,
                                      call=no, old=row['activeSeq'], oldGoal=row['oldGoal'],
                                      suggested=suggested, applied=applied, goal=row['goal'],
                                      resetDiffers=(reset >= 0) != suggested,
                                      score=row['logits']['reconsider']))
        packet = None
        if ranked:
            ranks += 1
            packet = json.loads(single(wires)['wire'])
            context = packet['context']
            line, rank = single(ranked)
            legal = [x['id'] for x in packet['packet']['rows']]
            require(context['opening']=='dda-duty-'+str(opening) and context['game']==game and
                    context['frame']==frame and context['seat']==seat and
                    context['legal']==rank['legal']==legal and rank['id']==row['actor'] and
                    rank['pick']['actual']==row['goal'] and row['options']==len(legal), 'rank evidence')
            if applied:
                require(rank['seq']==row['activeSeq']+1 and row['goal'] in legal and
                        rank['pick']['status']=='external', 'selection not made by the route controller')
                opportunities[-1].update(rank=line, new=rank['seq'], options=len(legal))
        past[seat] = after_call(previous, room, frame, row['goal'], packet)
        require(row['selected']==(past[seat]['selected'] if ranked else None), 'wrong selected features')
    return opportunities, error, ranks


def follow_actions(calls, ops, runtime, events):
    """Match the last ticket of each call to raw dispatch, trajectory, closure and delivery."""
    def channel(k):
        return ((n,r['data']) for n,r in runtime if r['channel']==k)

    motions = index_unique(((n,e) for n,e in events if e['kind']=='life_motion'),lambda t:t[1]['tick'])
    actions = index_unique(channel('actions'),lambda p:(p[1]['actor'],p[1]['seq']))
    starts = index_unique(channel('execution'),lambda p:(p[1]['seat'],p[1]['seq']))
    replies = index_unique(((n,d['previous']) for n,d in channel('before') if d['previous']),
                           lambda p:(p[1]['actor'],p[1]['seq']))
    callbacks = collections.defaultdict(list)
    for n, d in channel('callback'):
        callbacks[d['seat'],d['seq']].append((n,d['goal']))
    by_old = {(q['seat'], q['old']):q for q in ops if q['applied']}
    for q in ops:
        row = calls[q['row']-1]
        seat, when, old = q['seat'], q['frame'], q['old']
        old_line, prior = actions[seat,old]
        require(prior['target']==q['oldGoal'] and prior['issued']==row['issued'] and
                prior['start']==row['rankFrame'] and prior['end']>=when, 'previous ticket')
        if not q['applied']:
            continue
        key = seat,q['new']
        n, open_ = starts[key]
        end, act = actions[key]
        changed = q['goal'] != q['oldGoal']
        require(q['rank'] < n < old_line < q['returned'] < end and prior['end']==when and
                prior['reason']==('reassigned' if changed else 'retry') and
                prior['outcome']=='interrupted' and open_['goal']==act['target']==q['goal'] and
                act['start']==when and act['end']>=when, 'invalid replacement')
        dispatch = callbacks[key]
        issued = act['issued']
        require(bool(dispatch)==(issued is not None) and
                all(n < num < end and goal == q['goal'] for num,goal in dispatch), 'dispatch')
        delivery = replies.get(key)
        require(not delivery or (delivery[0]>end and delivery[1]==act), 'feedback')
        next_choice = by_old.get(key)
        if next_choice:
            require(next_choice['frame']==act['end'] and act['reason'] in ('reassigned','retry'),
                    'interruption did not belong to the next reconsideration')
        def position(t):
            values = motions[t][1]['data']['positions']
            return next((p for p in values if p['id']==row['actor']),None)
        move = None
        successor = False
        if issued is not None:
            first = position(issued-1)
            last = position(act['end'])
            successor = bool(first and last and act['end']>issued)
            for t in range(issued+1,act['end']+1):
                p = position(t)
                if first and p and math.hypot(first['x']-p['x'], first['y']-p['y'])>1:
                    move = dict(frame=t,line=motions[t][0])
                    break
            if act['outcome']=='completed':
                require(last and last['hull']==q['goal'] and act['reason']=='entered', 'false arrival')
        q.update(oldClose=old_line, execution=n, changed=changed, issued=issued,
                 callback=dispatch[0][0] if dispatch else None, callbacks=len(dispatch),
                 successor=successor, moved=move, close=end, outcome=act['outcome'],
                 reason=act['reason'], end=act['end'], nextGate=bool(next_choice),
                 delivered=delivery[0] if delivery else None)
