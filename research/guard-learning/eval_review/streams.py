"""Projection of signed game rows, independent of ZIP code and of recorded totals."""
from collections import Counter
import math
import struct

from trusted import sc, spec, life, need, equal, unpack, key, sha, one


def stage(ev, job, role, resources):
    s = one(ev, 'stage')
    ids = s['ids']
    need(ids[:2] == sorted(ids[:2]) and not s['inactive'], 'hunter order or dirty stage')
    equal(s['profile'], [dict(x, id=str(i)) for x, i in zip(job['profile'], ids)], 'actual profile')
    load, loaded = one(ev, 'load'), one(ev, 'loaded')
    need(load['seed'] == loaded['level'] == job['opening'] and
         loaded['sub'] == job['fixture']['layout'] and load['sub'] == job['start']['sub_path']
         and loaded['round'] == loaded['difficulty'] == 0 and not any(loaded['old']), 'scene')
    commands = {}
    seen = []
    for e in ev:
        if e['kind'] != 'command':
            continue
        d = e['data']
        cmd = d['cmd']
        if not cmd.startswith('roster ') and cmd != 'stage status':
            need(cmd not in commands, 'repeated command')
        commands[cmd] = ' '.join(d['answer'])
        seen.append(d)
    spec.placement(ev, job)
    spec.roles(ev, ids, commands, role)
    for name, expected in [('deep_ghost_hunter_elite 0', ids[:2]), ('ddacrew 1', ids[2:])]:
        last = [x for x in seen if x['cmd'] == 'roster ' + name][-1]
        actual = [int(x.split()[1].split('=')[1]) for x in last['answer'] if x.startswith('DDACAST id=')]
        equal(sorted(actual), expected, 'roster')
    g = job['episode']
    need('DDASTAGE begun' in commands['stage begin'] and
         commands['stage actions '+g+' N'] == 'DDAACTIONS '+g and
         'DDASTAGE released 3' in commands['stage release 3'] and
         'ship=Team2 offensive=True' in commands[f'spararena {ids[2]} awayactive'] and
         commands['stage actionend'] == 'DDAACTIONS ended', 'release or opposition')
    fixtures = [x['cmd'].split() for x in seen if x['cmd'].startswith('fixture ')]
    mode = one(ev, 'life_start')['mode']
    baseline = next(y['worlds'] for y in ev if y['kind']=='stage')
    checks = [x for x in ev if x['kind'] == 'eligibility']
    need(len(checks) == ev[-1]['tick']+1, 'eligibility length')
    for i, x in enumerate(checks):
        d = x['data']
        need(x['tick'] == i and x['worlds'] == i+baseline
             and d['sandbox'] is d['declared'] is True and type(d['manager']) is bool
             and d['mode'] == mode == ('outside-crew' if d['manager'] else 'no-manager')
             and (not d['manager'] or (d['bots']=='Normal' and d['member'] is False))
             and type(d['clients']) is int and d['clients']==0, 'single-life gate')
    h = dict(tier=job['tier'], role='hunter', executor='registered', barrier='None', breach=True)
    if role == 'F':
        h.update(policy='follow', station=None, route=None)
    else:
        h.update(policy='station', station='Hunter', route=6)
    return dict(hunters=[dict(h, team=int(x['team']), prefab=x['npc']) for x in s['profile'][:2]],
                opponent=dict(prefab='ddacrew', team=int(s['profile'][2]['team']), assignment='awayactive',
                              ship='Team2', offensive=True),
                rooms=[int(x[3]) for x in fixtures], offsets=[int(x[4]) for x in fixtures],
                released=3, clients=checks[0]['data']['clients'], singleLife=True, reset=True,
                resources=resources)


def native_rank(graph, actor, origin, rows, scores, weights):
    rooms, links = graph['ids'], graph['links']
    here = rooms.index(origin)
    dist = {here: 0}
    for hop in range(6):
        for node in [i for i in dist if dist[i]==hop]:
            for neighbor in links[node]:
                dist.setdefault(neighbor, hop+1)
    domain = [i for i in range(len(rooms)) if links[i] and dist.get(i, 0)]
    equal([x['id'] for x in rows], [rooms[i] for i in domain], 'ordered legal graph')
    need(len(scores) == len(rows) and all(map(spec.head.real, scores)), 'native scores')
    def f32(x):
        return struct.unpack('f', struct.pack('f', x))[0]
    w = list(map(f32, weights))
    for i, row, score in zip(domain, rows, scores):
        x, n, degree = row['values'], dist[i], min(5,len(links[i]))
        need(x[3] == 1/n and x[5] == degree/5, 'graph descriptor')
        u = ((i+1)*2654435761 ^ actor*2246822519) & 0xffffffff
        tie = (((u^(u>>16))*3266489917) & 0xffff)*1e-10
        v = sum(w[k]*x[k] for k in range(3)) + f32(w[3]/n) + w[4]*x[4] + f32(w[5]*degree)/5 + tie
        need(abs(v-score) <= 2e-12, 'native logit')
    return scores.index(max(scores)) if scores else -1


def pick(j, ids, graph, weights, packet, req, ordinal, fresh, origin, wire, rank, prop, choice, prev):
    game, s, t, seq = j['episode'], req['seat'], req['frame'], req['seq']
    actor = ids[sc.SEATS.index(s)]
    binding = sha(wire['wire'].encode())
    equal(wire['binding'], binding, 'wire binding')
    obj = unpack(wire['wire'])
    sc.fields(obj, 'context packet')
    legal = rank['legal']
    ticket = dict(game=game, seat=s, seq=seq, call=fresh, frame=t, binding=binding)
    equal(obj['context'], dict(game=game, seat=s, seq=seq, call=fresh, frame=t, origin=origin,
          opening=j['opening'], geometry=j['geometry'], legal=legal), 'wire context')
    rows = obj['packet']['rows']
    values = [row['values'] for row in rows]
    equal(obj['packet'], dict(version='route-descriptor/1', rows=[
        dict(id=i, values=x) for i,x in zip(legal, values)]), 'six columns')
    mask = [True]*len(legal)
    spec.head.validate_input(values, mask)
    equal(prop, dict(ticket=ticket, mask=mask, sample=prop['sample']), 'proposal ticket')
    n = native_rank(graph, actor, origin, rows, rank['scores'], weights)
    original = legal[n] if legal else 0
    projected = dict(episode=game, seat=s, id=actor, seq=seq, frame=t, room=origin,
                     original=original, previousSeq=prev)
    equal({k:rank[k] for k in projected}, projected, 'native rank identity')
    if j['arm']=='L':
        need(rank['pick']['status']=='external', 'model not applied')
        idx,_ = spec.score(packet, ordinal, values, mask, prop['sample'])
    else:
        need(j['arm']=='N' and prop['sample'] is packet is None and rank['pick']['status'] in
             ('sham','peer','restored','prefix','missing','ambiguous'), 'unexpected route')
        idx = n
    goal = legal[idx] if legal else 0
    equal(choice, dict(ticket=ticket, source=j['source'], n=ordinal+1, nIndex=n,
                       original=original, index=idx, target=goal), 'choice')
    equal(rank['pick']['actual'], goal, 'actual goal')
    return goal


def tickets(ev, raw, j, packet, proof, weights, rec):
    """A nonempty request owns one ticket. Restores own execution ids, never new draws."""
    game, ids = j['episode'], rec['opening']['ids']
    graph = one(ev,'graph')
    rooms, links = graph['ids'], graph['links']
    need(rooms == sorted(set(rooms)) and len(links)==len(rooms) and
         all(v==sorted(set(v)) and all(0<=k<len(rooms) and k!=i and i in links[k] for k in v)
             for i,v in enumerate(links)), 'graph')
    reqs, T = proof['requests'], proof['verdict']['ticks']
    equal([r['ordinal'] for r in raw], list(range(1,len(raw)+1)), 'runtime ordinals')
    need(raw[0]['channel']=='starts' and raw[0]['data']['ids']==ids[:2] and
         raw[0]['data']['episode']==game and raw[0]['data']['initial']==rec['opening']['spawn'] and
         [x['channel'] for x in raw[-3:]]==['closure','senses','positions'], 'runtime bounds')
    dead = {'h'+str(x['key']['slot']):x['key']['tick'] for x in proof['deaths']}
    counters, calls, fresh = Counter(), Counter(), Counter()
    opens, closed, active, latest, delivered = {}, {}, {}, {}, set()
    ranks, deadlines = [], []
    enter = seek = None
    i = last = 0

    def data(pos, k):
        need(0<=pos<len(raw) and raw[pos]['channel']==k, 'expected '+k)
        return raw[pos]['data']

    for pos,x in enumerate(raw):
        d,k,t = x['data'],x['channel'],x['frame']
        need(x['episode']==game and last<=t<=T, 'runtime binding')
        last = t
        if pos==0 or pos>=len(raw)-3:
            continue
        s = d.get('seat',d.get('actor'))
        if s is not None:
            need(s in sc.SEATS and t<=dead.get(s,T), 'foreign or late action')
        if k=='enter':
            calls[s]+=1
            need(enter is seek is None and d['call']==calls[s], 'call order')
            enter = (s,t,pos,d['origin'])
        elif k=='before':
            need(enter and enter[:2]==(s,t) and pos-enter[2] in (1,2), 'before')
            prior = (s,counters[s])
            previous = closed.get(prior) if s not in active else None
            equal(d['previous'], previous, 'false delivery')
            if previous:
                need(prior not in delivered, 'duplicate feedback')
                delivered.add(prior)
            if pos-enter[2]==2:
                need(previous and previous['reason']=='native_deadline' and previous['outcome']=='failed'
                     and previous==data(pos-1,'actions'), 'expiry')
                deadlines.append(dict(enter=pos-1, frame=t, call=calls[s], seat=s, previous=prior[1]))
            data(pos+1,'route_inputs')
        elif k=='route_inputs':
            s,at,_,origin = enter
            q = reqs[i]
            need((s,at,counters[s]+1)==(q['seat'],q['frame'],q['seq']) and t==at, 'request ownership')
            prev = data(pos-1,'before')['previous']
            rank = data(pos+1,'ranks')
            fresh[s]+=1
            goal = pick(j,ids,graph,weights,packet,q,i,fresh[s],origin,d,rank,
                        ev[q['neural']-1]['data'],ev[q['choice']-1]['data'],prev and prev['seq'])
            latest[s] = goal
            if rank['legal']:
                data(pos+2,'execution')
                ranks.append((s,q['seq']))
            else:
                data(pos+2,'return')
            i+=1
        elif k=='ranks':
            data(pos-1,'route_inputs')
        elif k=='execution':
            counters[s]+=1
            a = (s,counters[s])
            need(d['seq']==a[1] and d['goal']==latest[s], 'execution binding')
            if d['legal'] is None:
                need(seek==(s,t,d['goal']) and s not in active, 'foreign restore')
            else:
                r = data(pos-1,'ranks')
                need(a==ranks[-1] and (d['origin'],t,d['legal'])==(r['room'],r['frame'],r['legal']),
                     'execution rank')
            opens[a] = dict(t=t, data=d, callbacks=[], previous=None if d['legal'] is None else r['previousSeq'])
            active[s] = a
        elif k=='return':
            need(enter and enter[:2]==(s,t) and d['call']==calls[s] and
                 (d['target'] is None or d['target']==latest[s]), 'return')
            enter = None
        elif k=='seek_enter':
            need(enter is seek is None and d['goal']==latest[s] and
                 d['active']==(active[s][1] if s in active else 0), 'seek')
            seek = s,t,d['goal']
        elif k=='callback':
            a = active[s]
            need(seek==(s,t,opens[a]['data']['goal']) and d==dict(seat=s,seq=a[1],goal=seek[2])
                 and d==data(pos+1,'callback_return')==data(pos+2,'seek_return')
                 and t==raw[pos+2]['frame'], 'callback')
            opens[a]['callbacks'].append(t)
            seek = None
        elif k in ('callback_return','seek_return'):
            need(d==data(pos-(1 if k=='callback_return' else 2),'callback'), 'callback return')
        elif k=='switches':
            need(d['episode']==game and d['frame']==t and active[s][1]==d['seq'], 'switch')
        elif k=='actions':
            a = (s,d['seq'])
            op = opens[a]
            cb = op['callbacks']
            fields = dict(episode=game,start=op['t'],end=t,issued=cb[0] if cb else None,
                          requests=len(cb),origin=op['data']['origin'],target=op['data']['goal'],
                          legal=op['data']['legal'],previousSeq=op['previous'])
            equal({k:d[k] for k in fields},fields,'closure')
            need(a not in closed and (active[s]==a or
                 (opens[active[s]]['t']==t and d['reason'] in ('retry','reassigned'))), 'close order')
            closed[a]=d
            if active[s]==a:
                del active[s]
        else:
            raise ValueError('unknown runtime channel')
    need(i==len(reqs) and not active and enter is seek is None and opens.keys()==closed.keys(), 'incomplete execution')
    equal(raw[-3]['data'], dict(episode=game,end=T,sampled=T,counts={s:counters[s] for s in sc.SEATS},
                                          lost=False,fallbacks=0), 'closure totals')
    rows = [dict(game=game,seat=s,seq=n,**{k:closed[s,n][k] for k in
            ('start','legal','target','issued','end','outcome')}) for s,n in ranks]
    # The audited source records an observed movement successor separately from validity.
    motion = {x['tick']:{p['id']:p for p in x['data']['positions']}
              for x in ev if x['kind']=='life_motion'}
    successors = set()
    for a, op in opens.items():
        if not op['callbacks']:
            continue
        actor = ids[sc.SEATS.index(a[0])]
        start = op['callbacks'][0]
        before = motion[start-1].get(actor)
        for tick in range(start+1,closed[a]['end']+1):
            after = motion[tick].get(actor)
            if before and after and (math.hypot(after['x']-before['x'],after['y']-before['y'])>1
                                     or (after['path'] or 0)>0 and closed[a]['openPath']>0):
                successors.add(a)
                break
    verify_counts(rec, rows, reqs, opens, delivered, calls, fresh, deadlines, successors)
    return None if j['arm']=='F' else rows


def verify_counts(r, rows, reqs, opens, delivered, calls, fresh, deadlines, successors):
    def issued(a):
        return int(bool(opens[a]['callbacks']))
    ranked = {(x['seat'],x['seq']) for x in rows}
    valid = lambda x: len(x['legal'])>1 and x['issued'] is not None and x['outcome']!='censored'
    total = dict(deadlines=deadlines, choose=sum(calls.values()), new=len(reqs),
                 cache=sum(calls.values())-len(reqs), executions=len(opens), resumed=len(opens)-len(rows),
                 dispatched=sum(map(issued,opens)), freshIssued=sum(map(issued,ranked)),
                 callbackRows=sum(len(x['callbacks']) for x in opens.values()), closed=len(opens),
                 feedback=len(delivered), freshFeedback=len(delivered & ranked), valid=sum(map(valid,rows)),
                 draws=len(reqs) if r['arm']=='L' else 0)
    equal(total,r['stats'],'signed totals')
    equal(sorted(r['seats']),list(sc.SEATS),'both seats')
    for s in sc.SEATS:
        a = {k for k in opens if k[0]==s}
        b = [v for v in rows if v['seat']==s]
        cb = sum(len(opens[k]['callbacks']) for k in a)
        expected = dict(calls=calls[s],new=fresh[s],cache=calls[s]-fresh[s],resumed=len(a)-len(b),
                        executions=len(a),issued=sum(map(issued,a)),freshIssued=sum(map(issued,a & ranked)),
                        callbacks=cb,returns=cb,seeksReturned=cb,closed=len(a),received=len(a & delivered),
                        freshReceived=len(a & delivered & ranked),valid=sum(map(valid,b)),empty=fresh[s]-len(b),
                        forced=sum(len(x['legal'])==1 for x in b),multi=sum(len(x['legal'])>1 for x in b))
        expected.update(successors=len(a & successors),
                        chains=sum(valid(x) and (s,x['seq']) in successors & delivered for x in b))
        equal(r['seats'][s],expected,'seat counts '+s)
    need(r['arm']!='F' or not (opens or reqs or calls), 'routed follow')


def project(ev, raw, j, job, packet, weights, resources, rec, pid):
    """Use the checked-out single-life reader, adapting only its proposal channel name."""
    g, role = j['episode'], j['arm']
    need(not any(x['kind']=='neural' for x in ev), 'mixed proposal protocol')
    ids = one(ev,'stage')['ids']
    setup = stage(ev,job,role,resources)
    proof = life.inspect([dict(x,kind='neural') if x['kind']=='proposal' else x for x in ev],
                         g,pid,ids,sc.RULE)
    v = proof['verdict']
    equal(rec['verdict'],v,'first endpoint')
    equal(rec['deaths'],proof['deaths'],'death proof')
    equal(rec['follow'],spec.follow_counts(ev,ids,role),'follow counts')
    need(rec['checks']==v['ticks']+1 and rec['samples']==len(v['samples']), 'clock coverage')
    graph = one(ev,'graph')
    need(graph['weights']==resources['DDA.HunterPatrolWeights'], 'observed resource')
    initial = raw[0]['data']['initial']
    opening = dict(ids=ids,spawn=initial,map=key(graph),profile=one(ev,'stage')['profile'],
                   motion=next(x['data']['positions'] for x in ev if x['kind']=='life_motion'),
                   sample=next(x['data']['positions'] for x in ev if x['kind']=='life_sample'))
    equal(opening,rec['opening'],'observed opening')
    need(len(initial)==3 and [x[3] for x in initial]==job['rooms'] and
         all(x[0]==0 and x[4]==1 for x in initial), 'initial rooms')
    ranked = tickets(ev,raw,j,packet,proof,weights,rec)
    kinds = {'life_start','life_sample','life_end','life_removed','life_endpoint'}
    events = [{k:x[k] for k in ('kind','tick','game','pid','data')} for x in ev if x['kind'] in kinds]
    return dict(actors=ids,life=events,tickets=ranked,stage=setup,at90=dict(ticks=v['ticks'],win=v['win']))
