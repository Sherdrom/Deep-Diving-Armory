"""Opportunity measurements on already authenticated, single-game rows. No outcome statistics."""
from collections import defaultdict
from math import exp, fsum

from trusted import sc, head, spec, equal, need, sha, unpack

SEATS = sc.SEATS
TAIL = 600
VERSIONS = ('parent', 'terminal', 'base')
COMPARISONS = (('parent', 'terminal'), ('base', 'terminal'), ('base', 'parent'))


def mean(values):
    x = list(values)
    return fsum(x)/len(x) if x else None


def span(ticks):
    return dict(count=len(ticks), first=min(ticks, default=None), last=max(ticks, default=None))


def union(intervals):
    out = []
    for a, b in sorted(intervals):
        need(a <= b, 'inverted interval')
        if a == b:
            continue
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a,b])
    return out


def overlap(intervals, lo, hi):
    return sum(max(0, min(b,hi)-max(a,lo)) for a,b in intervals)


def dispatch(rows, mask, draw, models):
    """Three score functions, exactly one recorded draw. Base omits the residual."""
    probabilities, indices = {}, {}
    for name in VERSIONS:
        if name == 'base':
            scores = [head.linear(models['parent']['base'], x) for x in rows]
            best = max((i for i,m in enumerate(mask) if m), key=scores.__getitem__)
            z = [exp(y-scores[best]) if m else 0. for y,m in zip(scores,mask)]
            total = fsum(z)
            p = [x/total for x in z]
        else:
            _, p, best, _ = head.forward(models[name], rows, mask)
        indices[name] = head.pick(p, best, draw)[0]
        probabilities[name] = p
    return indices, probabilities


def shadow(ticket, models, actual):
    i, p = dispatch(ticket['rows'], ticket['mask'], ticket['draw'], models)
    a = ticket['index']
    need(i[actual] == a, 'same-draw behavior mismatch')
    out = {}
    for before,after in COMPARISONS:
        left,right = p[before],p[after]
        out[before+'To'+after.title()] = dict(
            changed=i[before]!=i[after],
            tv=0.5*fsum(abs(x-y) for x,y in zip(left,right)),
            chosenDelta=right[a]-left[a], absChosenDelta=abs(right[a]-left[a]))
    return dict(counter=ticket['counter'], seat=ticket['seat'], frame=ticket['frame'],
                runtimeLine=ticket['runtimeLine'], issued=ticket['issued'] is not None,
                index=i, actual=a, nativeRank=ticket['nativeRank'],
                pActual={k:v[a] for k,v in p.items()}, pairs=out)


def shadow_stats(rows):
    def pair(name):
        changed = [x for x in rows if x['pairs'][name]['changed']]
        first = ({k:changed[0][k] for k in ('frame','seat','counter','runtimeLine')} if changed else None)
        return dict(changed=len(changed),changedIssued=sum(x['issued'] for x in changed),
                    first=first,changeRate=mean(x['pairs'][name]['changed'] for x in rows),
                    **{k:mean(x['pairs'][name][k] for x in rows) for k in ('tv','chosenDelta','absChosenDelta')})
    return dict(multi=len(rows), meanPActual={k:mean(x['pActual'][k] for x in rows) for k in VERSIONS},
                pairs={a+'To'+b.title():pair(a+'To'+b.title()) for a,b in COMPARISONS})


def requests(ev, raw, game, role, packet, offset):
    props = [x for x in ev if x['kind']=='proposal']
    choices = [x for x in ev if x['kind']=='choice']
    wires = [(i,x) for i,x in enumerate(raw,1) if x['channel']=='route_inputs']
    need(len(wires)==len(choices)==len(props), 'missing decision')
    result = []
    for i, ((line,x),p,c) in enumerate(zip(wires,props,choices)):
        w, prop, action = x['data'], p['data'], c['data']
        obj = unpack(w['wire'])
        ctx = obj['context']
        ticket = {k:ctx[k] for k in ('game','frame','seat','call','seq')}
        ticket['binding'] = sha(w['wire'].encode())
        equal(ticket,prop['ticket'],'proposal identity')
        equal(ticket,action['ticket'],'choice identity')
        need(ctx['game']==game and ctx['frame']==x['frame']==c['tick']==p['tick']
             and w['binding']==ticket['binding'] and action['n']==i+1,'ticket order')
        desc = obj['packet']['rows']
        rows = [r['values'] for r in desc]
        equal([r['id'] for r in desc],ctx['legal'],'ordered domain')
        equal(prop['mask'],[True]*len(rows),'legal mask')
        head.validate_input(rows,prop['mask'])
        if role=='L':
            idx,_ = spec.score(packet,i,rows,prop['mask'],prop['sample'])
            draw = prop['sample']['draw']
        else:
            need(role=='N' and prop['sample'] is None and packet is None,'foreign sample')
            idx,draw = action['nIndex'],None
        need(idx==action['index'] and (0<=idx<len(rows) if rows else idx==-1),'choice index')
        result.append(dict(ticket, rows=rows, mask=prop['mask'], index=idx, counter=i if role=='L' else None,
                           draw=draw, nativeRank=action['nIndex'], target=action['target'],runtimeLine=offset+line))
    return result


def join(reqs, raw, T, offset):
    """Key fresh actions by seat + execution id, not by draw or goal. An empty set can reuse seq."""
    actions = {}
    callbacks = defaultdict(list)
    for line,x in enumerate(raw,1):
        d = x['data']
        if x['channel'] not in ('actions','callback'):
            continue
        k = d.get('seat',d.get('actor')),d['seq']
        if x['channel']=='callback':
            callbacks[k].append(x['frame'])
            continue
        times = callbacks.pop(k,[])
        need(k not in actions and len(times)==d['requests'] and
             (times[0] if times else None)==d['issued'] and
             0<=d['start']<=x['frame']==d['end']<=T and all(d['start']<=t<=d['end'] for t in times),
             'unbound callback or closure')
        actions[k] = dict(seat=k[0],seq=k[1],restored=d['legal'] is None,closeLine=offset+line,
                          callbacks=times, **{name:d[name] for name in ('start','issued','end','outcome','target')})
    need(not callbacks,'unclosed callback')
    for q in reqs:
        if q['rows']:
            a = actions[q['seat'],q['seq']]
            need(not a['restored'] and a['target']==q['target'] and a['start']==q['frame']
                 and 'requestLine' not in a,'rank to execution')
            a.update(requestLine=q['runtimeLine'],multi=len(q['rows'])>1)
            q['issued'] = a['issued']
    need(all(a['restored'] or 'requestLine' in a for a in actions.values()),'unbound fresh execution')
    return list(actions.values())


def route(T, reqs, actions, dead, seats):
    """Intervals are half open. Decision events are ticks 1..T, including the terminal tick."""
    qs = [q for q in reqs if q['seat'] in seats]
    acts = [a for a in actions if a['seat'] in seats]
    sent = [a for a in acts if a['issued'] is not None]
    times = [q['frame'] for q in qs]
    multi = [q['frame'] for q in qs if len(q['rows'])>1]
    ranked = [q['frame'] for q in qs if q['rows']]
    calls = [t for a in sent for t in a['callbacks']]
    windows = union((a['issued'],a['end']) for a in sent)
    fresh = union((a['issued'],a['end']) for a in sent if not a['restored'])
    active = max(dead.get(s,T) for s in seats)
    need(all(q['frame']<=dead.get(q['seat'],T) for q in qs),'dead seat request')
    tail = max(0,T-TAIL)
    return dict(requests=span(times), ranked=span(ranked), multi=span(multi),
                forced=len(ranked)-len(multi), empty=len(times)-len(ranked),
                executions=len(acts), restored=sum(a['restored'] for a in acts),
                issued=len(sent), freshIssued=sum(not a['restored'] for a in sent),
                multiIssued=sum(a.get('multi',False) for a in sent),
                censored=sum(a['outcome']=='censored' for a in acts),
                callbacks=len(calls),callbackTicks=len(set(calls)),
                intervals=windows, inFlight=overlap(windows,0,T), freshInFlight=overlap(fresh,0,T),
                fraction=overlap(windows,0,T)/T, liveUntil=active,
                tail=dict(frames=T-tail, full=T>=TAIL, liveFrames=max(0,active-tail),
                          noRequest=not any(t>tail for t in times), noMulti=not any(t>tail for t in multi),
                          noFlight=not overlap(windows,tail,T), inFlight=overlap(windows,tail,T)))


def follow(ev,ids,counts):
    got = spec.follow_counts(ev,ids,'F')
    equal(got,counts,'Follow receipt')
    seats = {}
    for s,h in zip(SEATS,ids):
        samples = [(x['tick'],x['data']['count']) for x in ev if x['kind']=='follow_sample'
                   and x['data']['id']==h]
        need(samples and samples[0][0]==0,'missing Follow observation')
        seats[s] = dict(samples=len(samples),lastSample=samples[-1][0],observed=samples[-1][1],
                        firstPositiveSample=next((t for t,n in samples if n),None))
    return dict(seats=seats,observed=sum(got))


def extract(g,ev,raw,record,packet,*,endpoints=None):
    """Use only after the pinned review lane and all raw/receipt joins succeeded."""
    dead = sc.adjudicate(g)
    T = g['at90']['ticks']
    need(0<T<=5400 and all(e['game']==g['game'] for e in ev)
         and all(x['episode']==g['game'] for x in raw),'episode boundary')
    role = record['arm']
    out = dict(game=g['game'], arm=g['arm'], seed=g['seed'], repeat=g['repeat'], role=role, ticks=T,
               deaths={s:dead.get(s) for s in SEATS},raw=g['raw'],offset=record['offset'])
    if role=='F':
        need(g['tickets'] is None and packet is None,'Follow with routes')
        out['follow'] = follow(ev,g['actors'],record['follow'])
        return out
    offset = record['offset']['runtime']
    reqs = requests(ev,raw,g['game'],role,packet,offset)
    acts = join(reqs,raw,T,offset)
    spans = {s:route(T,reqs,acts,dead,[s]) for s in SEATS}
    for s,v in spans.items():
        c = record['seats'][s]
        equal([v['requests']['count'],v['multi']['count'],v['issued'],v['callbacks'],v['restored']],
              [c['new'],c['multi'],c['issued'],c['callbacks'],c['resumed']],'seat totals')
        v.update(calls=c['calls'],cache=c['cache'])
    team = route(T,reqs,acts,dead,SEATS)
    team.update(calls=sum(v['calls'] for v in spans.values()),cache=sum(v['cache'] for v in spans.values()))
    out.update(seats=spans,team=team,windows=acts,
               requests=[dict(k=len(q['rows']),**{k:q[k] for k in
                         ('seat','seq','frame','call','index','counter','runtimeLine','binding')}) for q in reqs])
    if role=='L':
        need(endpoints and len(endpoints)==2 and endpoints[0]<endpoints[1]
             and packet['step'] in endpoints and packet['game']==g['game']
             and packet['domain']=='native-eval/1/'+g['game'],'wrong L stream')
        out.update(behavior='parent' if packet['step']==endpoints[0] else 'terminal',_multi=[q for q in reqs if len(q['rows'])>1])
    return out


def finish_l(row,models):
    traces = [shadow(q,models,row['behavior']) for q in row.pop('_multi')]
    need(len(traces)==row['team']['multi']['count'] and
         sum(x['issued'] for x in traces)==row['team']['multiIssued'],'shadow denominator')
    row['shadow'] = dict(team=shadow_stats(traces),tickets=traces,
                         seats={s:shadow_stats([x for x in traces if x['seat']==s]) for s in SEATS})


def observation(g):
    """One scalar per game per metric, including nulls where the metric is conditional."""
    d = dict(ticks=g['ticks'], deadHunters=sum(v is not None for v in g['deaths'].values()))
    if g['role']=='F':
        d.update(observedFollow=g['follow']['observed'], anyObservedFollow=g['follow']['observed']>0)
        return d
    r = g['team']
    d.update({k:r[k] for k in ('issued','freshIssued','multiIssued','callbacks','callbackTicks',
                               'inFlight','fraction','restored','forced','empty')})
    d.update(multi=r['multi']['count'], anyMulti=bool(r['multi']['count']),
             firstMulti=r['multi']['first'], lastMulti=r['multi']['last'],
             requests=r['requests']['count'], anyMultiIssued=bool(r['multiIssued']),
             anyCallback=bool(r['callbacks']), anyFlight=bool(r['inFlight']))
    d['tail.anyLive'] = bool(r['tail']['liveFrames']) if r['tail']['full'] else None
    for name in ('noRequest','noMulti','noFlight'):
        d['tail.'+name] = r['tail'][name] if r['tail']['full'] else None
    d['tail.neither'] = (r['tail']['noRequest'] and r['tail']['noFlight']) if r['tail']['full'] else None
    if g['role']=='L':
        for pair,stats in g['shadow']['team']['pairs'].items():
            d[pair+'.anyChanged'] = bool(stats['changed'])
            d[pair+'.anyChangedIssued'] = bool(stats['changedIssued'])
            for stat in ('changed','changedIssued','changeRate','tv','chosenDelta','absChosenDelta'):
                d[pair+'.'+stat] = stats[stat]
    return d


def summarize(games):
    """Keep the two repeat observations nested in a geometry, then weight available groups equally."""
    groups = defaultdict(list)
    for g in games:
        groups[g['seed']].append(observation(g))
    need(groups and len({(g['role'],g.get('behavior')) for g in games})==1, 'mixed populations')
    detail = []
    for seed,obs in sorted(groups.items()):
        metrics = {}
        for k in obs[0]:
            vals = [x[k] for x in obs if x[k] is not None]
            metrics[k] = dict(n=len(vals),mean=mean(vals))
        detail.append(dict(seed=seed,games=len(obs),metrics=metrics))
    overall = {}
    for k in detail[0]['metrics']:
        rows = [g['metrics'][k] for g in detail if g['metrics'][k]['n']]
        overall[k] = dict(games=sum(x['n'] for x in rows),geometries=len(rows),
                          mean=mean(x['mean'] for x in rows))
        values = [obs[k] for observations in groups.values() for obs in observations if obs[k] is not None]
        if values and all(type(v) in (int,bool) for v in values) and k not in ('firstMulti','lastMulti'):
            overall[k]['total'] = sum(values)
    return dict(games=len(games),geometries=len(detail),role=games[0]['role'],
                behavior=games[0].get('behavior'),byGeometry=detail,equalGeometry=overall)
