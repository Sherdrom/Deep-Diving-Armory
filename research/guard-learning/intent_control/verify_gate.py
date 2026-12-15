"""Read-only high-level reconstruction. Run alongside the unchanged lower-level episode judges."""
import base64
from collections import Counter
import math
import evalspec as spec
from gate_model import ZERO, forward, load
from gate_history import History, Observation, Outcome
from intent_spec import DDA, LIVE, IMAGE, POLICY, FIT, PROTOCOL, RELEASE, INTEGRATION, ROOTS, check_roots

need, same, key = spec.need, spec.exact, spec.key


def binding(root, manifest, e):
    check_roots(spec.load(root/'build.json'),spec.load(root/'source/coverage.json',ROOTS))
    image = spec.load(root/'image.json', IMAGE)
    fit = spec.load(root/'fit.json', FIT)
    model = (root/'intent.json').read_bytes()
    load(model, POLICY)
    active = e['study']['active']
    trust = (root/'projected/Trust.cs').read_text()
    pins = manifest['api']['trial']['sources']['control']
    need(pins['intent_control/RELEASE.md']==RELEASE==e['study']['release']
         and pins['intent_control/INTEGRATION.md']==INTEGRATION==e['study']['integration']
         and e['study']['roots']==ROOTS
         and image['original'] == manifest['api']['dda'] and image['path'] == DDA
         and image['dda'] == LIVE == spec.load(root/'engine.json')[DDA]
         and fit['model'] == POLICY == e['study']['controller'] and fit['plan'] == PROTOCOL
         and trust.count('ActiveLane="'+active+'", IntentDigest="'+POLICY+'"') == 1
         and trust.count('IntentWeights="'+base64.b64encode(model).decode()+'"') == 1
         and manifest['managed']['GateHost.cs'] == pins['intent_control/GateHost.cs']
         and manifest['readers']['gate_model.py'] == pins['intent/model.py']
         and manifest['readers']['verify_gate.py'] == pins['intent_control/verify_gate.py'],
         'unbound intent weights, role, host or reader')


def near(values, expected, why, tolerance=2e-12):
    need(isinstance(values, list) and len(values)==len(expected)
         and all(type(x) in (int,float) and math.isfinite(x) for x in values), why)
    delta=max((abs(x-y) for x,y in zip(values,expected)), default=0.)
    need(delta<=tolerance,why)
    return delta


def eligibility(row, obs, current, prior, seen, domain):
    """Recompute cache eligibility from the execution *before* processing this call's return."""
    branch = row['branch']
    reason = row['reason']
    former = row['oldGoal']
    if branch != 'cache':
        need(reason == branch and branch in ('no_room','expired','arrived','no_goal')
             and (former is None if branch in ('no_room','no_goal') else
                  prior is not None and former == prior['actual']), 'original branch')
        if branch == 'arrived':
            need(former == obs.origin, 'arrival outside goal')
        return False
    need(prior and type(former) is int and former == prior['actual'] > 0, 'cache goal')
    # Conditions only visible inside the engine may veto a call, never grant it authority.
    if reason in ('inactive','invalid_room'):
        return False
    if former == obs.origin:
        expected='same_room'
    elif not current:
        expected='interrupted'
    elif current['resume']:
        expected='unranked_resume'
    elif current['seq'] != prior['seq'] or current['goal'] != former:
        expected='ticket_mismatch'
    elif current['issued'] is None:
        expected='not_issued'
    elif prior['ticket']['binding'] in seen:
        expected='used'
    elif obs.frame-prior['frame'] < 60:
        expected='too_soon'
    else:
        size = len(domain(obs.origin))
        expected = 'unreachable' if not size else 'over_capacity' if size>64 else 'eligible'
    need(reason==expected, 'wrong gate reason '+str(reason)+' vs '+expected)
    if reason=='eligible':
        need(0 < obs.origin != former and current['issued']<=obs.frame, 'invalid issued ticket')
        seen.add(prior['ticket']['binding'])
        return True
    return False


def check_turn(row, obs, active, previous, history, hidden, mode, actor, model, seen, domain):
    ticket = previous['ticket'] if previous else {}
    expected = dict(schema='patrol-intent-gate/1', **obs._asdict(), actor=actor, mode=mode,
                    activeSeq=active.get('seq',0), activeGoal=active.get('goal'), issued=active.get('issued'),
                    rankFrame=ticket.get('frame'), rankCall=ticket.get('call'), rankSeq=ticket.get('seq'),
                    rankGoal=(previous['actual'] or None) if previous else None, rankBinding=ticket.get('binding'))
    keys = 'branch reason oldGoal eligible suggested applied ranked goal options selected x h logits'.split()
    need(set(row) == set(expected) | set(keys), 'intent schema')
    same({k:row[k] for k in expected}, expected, 'turn or pre-existing execution mismatch')
    vector = history.enter(obs)
    step = forward(model,vector,hidden)
    near(row['x'],vector,'non-causal feature',0.)
    err_h = near(row['h'],step.hidden,'hidden state')
    need(row['logits'].keys()==step.logits.keys(),'unknown head')
    err_y = near([row['logits'][k] for k in step.logits], list(step.logits.values()),'high scores')
    ok = eligibility(row, obs, active, previous, seen, domain)
    score = step.logits['reconsider']
    need((score >= 0) == (row['logits']['reconsider'] >= 0), 'threshold disagreement')
    suggest = ok and score >= 0
    apply = suggest and mode=='active'
    rank = apply or row['branch'] in ('expired','arrived','no_goal')
    need(row['eligible'] is ok and row['suggested'] is suggest and row['applied'] is apply
         and row['ranked'] is rank, 'unauthorized ranking or missed decision')
    return step.hidden, err_h, err_y


def evidence(row, i, line, record, closed, events, identity):
    previous = row['activeSeq']
    item = dict(seat=row['seat'], frame=row['frame'], call=row['call'], row=i, enter=line,
                old=previous, oldGoal=row['oldGoal'], suggested=row['suggested'], applied=row['applied'],
                goal=row['goal'], score=row['logits']['reconsider'])
    if not row['applied']:
        need(record is None and row['goal']==row['oldGoal'], 'passive change')
        return item
    need(record is not None and record['legal'] and record['actual']==row['goal'] and
         record['seq']==previous+1 and record['previous'] is None, 'replacement request')
    old_line, old = closed[row['seat'],previous]
    changed = row['goal']!=row['oldGoal']
    need(old['outcome']=='interrupted' and old['reason']==('reassigned' if changed else 'retry')
         and old['end']==row['frame'] and old['target']==row['oldGoal']
         and record['execution']['open'] < old_line < record['returned'], 'replacement closure')
    ex = record['execution']
    callbacks = ex['callbacks']
    successor = ex['successor']
    # Stronger diagnostic than a nonempty path alone. Find actual movement on the new ticket.
    first = None
    if callbacks:
        issued = closed[row['seat'],record['seq']][1]['issued']
        before = None
        for n, event in enumerate(events,1):
            if event['kind'] != 'life_motion' or not issued-1 <= event['tick'] <= ex['end']:
                continue
            person = next((x for x in event['data']['positions'] if x['id']==identity), None)
            if event['tick']==issued-1:
                before=person
            if before and person and event['tick'] > issued and math.hypot(
                    before['x']-person['x'],before['y']-person['y']) > 1.:
                first = dict(line=n,frame=event['tick'])
                break
    item.update(changed=changed, oldClose=old_line, new=record['seq'], rank=record['rank'],
                options=len(record['legal']), originalChoice=record['native'], counter=record['counter'],
                execution=ex['open'], callback=callbacks[0] if callbacks else None, successor=successor,
                moved=first, close=ex['close'], outcome=ex['outcome'], reason=ex['reason'],
                delivered=ex['received'])
    return item


def replay(game, mode, model, rows, raw, records, ev, domain):
    states = {k:History() for k in ('h0','h1')}
    h = {k:ZERO for k in states}
    ids = dict(zip(states,raw[0]['data']['ids'][:2]))
    active, prior, closed, seen = {}, {}, {}, set()
    row, pos, count, maximum = None, 0, 0, [0.,0.]
    pending = []
    branches = Counter()
    for ln, entry in enumerate(raw,1):
        kind, t, d = entry['channel'], entry['frame'], entry['data']
        who = d.get('seat', d.get('actor'))
        if kind=='enter':
            need(row is None and pos<len(rows),'unexpected enter')
            row = rows[pos]
            pos += 1
            obs = Observation(game, who, t, d['call'], d['origin'])
            h[who], dh, dy = check_turn(row, obs, active.get(who,{}), prior.get(who), states[who],
                                        h[who], mode, ids[who], model, seen, domain)
            maximum = [max(maximum[0],dh), max(maximum[1],dy)]
            branches[row['reason']]+=1
            start, record = ln, None
        elif kind=='route_inputs':
            need(row is not None and record is None and count<len(records),'unbound rank')
            record = records[count]
            count += 1
            need(record['input']==ln and record['ticket']['binding']==d['binding']
                 and record['seat']==obs.seat and record['frame']==obs.frame, 'ticket identity')
        elif kind=='execution':
            active[who] = dict(seq=d['seq'],goal=d['goal'],issued=None,resume=d['legal'] is None)
        elif kind=='seek_return':
            current = active[who]
            need(d['seq']==current['seq'] and d['goal']==current['goal'], 'wrong seek')
            if current['issued'] is None:
                current['issued'] = t
        elif kind=='actions':
            closed[who,d['seq']] = (ln,d)
            if active.get(who,{}).get('seq')==d['seq']:
                del active[who]
        elif kind=='return':
            need(row is not None and who==obs.seat and d['call']==obs.call and t==obs.frame and
                 row['ranked'] is (record is not None) and row['goal']==d['target'], 'gate vs actual return')
            selected, k = None, 0
            if record:
                prior[who]=record
                k=len(record['legal'])
                if k:
                    index=record['legal'].index(d['target'])
                    selected=record['values'][index]
                    near(row['selected'], selected, 'selected vector',0.)
            else:
                need(d['target']==row['oldGoal'], 'cache substitution')
            need(type(row['options']) is int and k==row['options'] and (k or row['selected'] is None),
                 'returned candidate count')
            states[who]=states[who].complete(obs,Outcome(record is not None,d['target'],k,selected))
            if row['eligible']:
                pending.append((row, pos, start, record, ids[who]))
            row=None
    need(row is None and not active and pos==len(rows) and count==len(records), 'unclaimed stream')
    # The new request can close long after the return. Evaluate its consequences only
    # after the causal pass has completed for both seats and all closures are known.
    opportunities = [evidence(row, pos, start, rec, closed, ev, actor)
                     for row, pos, start, rec, actor in pending]
    return dict(game=game, mode=mode, calls=pos, ranks=count, forced=sum(branches[k] for k in
                ('no_goal','expired','arrived')), reasons=dict(branches), errors=maximum, choices=opportunities)


def reconstruct(p, j, ev, raw, records, summary):
    import journal
    from reconcile import columns
    root = p.parent.parent/'pending'
    e = spec.load(root/'eval.json',spec.load(root/'request.json')['evaluation'])
    mode='active' if p.name==e['study']['active'] else 'shadow'
    model = load((root/'intent.json').read_bytes(), POLICY)
    i = j['ordinal']
    name = 'intent%d.jsonl'%i
    rows, digest = columns(p/'capture'/name)
    expected=dict(index=i,episode=j['episode'],name=name,mode=mode,rows=len(rows),sha=digest,
                  policy=POLICY,job=key(j))
    seals = [x for x in ev if x['kind'] in ('life_endpoint','reach_seal','intent_seal','before_clear')]
    need([x['kind'] for x in seals]==['life_endpoint','reach_seal','intent_seal','before_clear']
         and len({x['tick'] for x in seals})==1 and all(x['game']==j['episode'] for x in seals),
         'high-level seal order')
    same(seals[2]['data'],expected,'high-level seal')
    result = replay(j['episode'],mode,model,rows,raw,records,ev,journal.domain)
    need(result['calls']==summary['choose'] and result['ranks']==summary['new']==summary['draws'],
         'draw or observation count')
    return dict(result, seal=expected)
