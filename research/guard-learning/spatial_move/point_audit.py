"""Standalone inverse reader. The sealed host includes this text verbatim, without engine imports."""
import hashlib
import json
import math
from collections import Counter, deque


def _check(condition, why):
    if not condition:
        raise ValueError("spatial "+why)


def _num(x):
    return type(x) in (int,float) and math.isfinite(x)


def _points(d, goal, context, weights):
    """Reconstruct the directed path domain, then the scores, without using compiled features."""
    _check(set(d)==set("call origin binding original width height ax ay cx cy graph ids overflow scores selected applied".split()),
           "choice fields")
    w,h,x,y=d['width'],d['height'],d['ax'],d['ay']
    _check(all(_num(i) for i in [w,h,x,y,d['cx'],d['cy']]) and w>0 and h>0 and
           len(context)==16 and all(_num(t) and abs(t)<=1 for t in context),"geometry")
    nodes={}
    for a in d['graph']:
        _check(set(a)==set("id hull x y transit links".split()) and type(a['transit']) is bool and
               type(a['id']) is type(a['hull']) is int and min(a['id'],a['hull'])>0 and
               _num(a['x']) and _num(a['y']) and a['id'] not in nodes and
               a['links']==sorted(set(a['links'])) and a['id'] not in a['links'],"graph")
        nodes[a['id']]=a
    _check(list(nodes)==sorted(nodes) and all(type(k) is int and k in nodes for a in nodes.values()
                                                 for k in a['links']),"graph links")
    starts=[((n['x']-x)**2+(n['y']-y)**2,n['id']) for n in nodes.values() if n['hull']==d['origin']]
    dist={}
    if starts:
        root=min(starts)[1]
        q=deque([root])
        dist[root]=0
        while q:
            k=q.popleft()
            for nxt in nodes[k]['links']:
                if nxt not in dist:
                    dist[nxt]=dist[k]+1
                    q.append(nxt)
    loc={}
    for k,a in nodes.items():
        if (a['hull']==goal and k in dist and not a['transit'] and a['links'] and
                abs(a['x'])*2<=w and abs(a['y'])*2<=h):
            loc.setdefault((a['x'],a['y']),k)
    ids=[loc[p] for p in sorted(loc)]
    _check(d['ids']==ids and type(d['original']) is int and d['overflow'] is (len(ids)>64),"legal domain")
    scores=[]
    for k in (ids if len(ids)<=64 else []):
        a=nodes[k]
        u,v=a['x']/(w/2),a['y']/(h/2)
        inputs=[u,v,abs(u),abs(v),min(1,math.hypot(x-a['x'],y-a['y'])/1500),
                min(1,len(a['links'])/4),min(1,dist[k]/24),1-max(abs(u),abs(v))]+list(context)
        values=[math.tanh(weights[192+j]+math.fsum(weights[24*j+t]*n for t,n in enumerate(inputs)))
                for j in range(8)]
        scores.append(math.fsum(b*c for b,c in zip(weights[200:],values)))
    _check(len(scores)==len(d['scores']) and all(_num(s) for s in d['scores']),"score shape")
    error=max([abs(a-b) for a,b in zip(scores,d['scores'])]+[0.])
    _check(error<=2e-12,"score")
    chosen=ids[scores.index(max(scores))] if scores else None
    _check(d['selected']==chosen and (chosen is None or type(d['selected']) is int),"selection")
    if chosen is None:
        return None,error
    a=nodes[chosen]
    return [d['cx']+a['x'],d['cy']+a['y']],error


def audit_points(game, mode, stream, turns, raw, events, model, pin):
    _check(mode in ('active','shadow') and hashlib.sha256(model).hexdigest()==pin,"release")
    w=json.loads(model)['weights']
    _check(len(w)==208 and all(_num(x) and abs(x)<=32 for x in w),"model")
    tickets=[]
    calls={}
    issued={}
    finished={}
    stop=None
    for r in raw:
        ch,d,t=r['channel'],r['data'],r['frame']
        if ch=='enter':
            calls[d['seat']]=d['call']
        elif ch=='route_inputs':
            a=json.loads(d['wire'])['context']
            if a['legal']:
                tickets.append((a['seat'],a['seq'],calls[a['seat']],t,a['origin'],d['binding']))
        elif ch=='callback_return':
            issued.setdefault((d['seat'],d['seq']),(t,d['goal']))
        elif ch=='actions':
            finished[d['actor'],d['seq']]=d
        elif ch=='closure':
            stop=t
    ranks=[r for r in turns if r['ranked'] and r['goal'] is not None]
    _check(len(tickets)==len(ranks) and type(stop) is int,"ticket count")
    motion={}
    for r in events:
        if r['kind']=='life_motion':
            for p in r['data']['positions']:
                motion[p['id'],r['tick']]=p
    total=Counter()
    choices=[]
    pending={}
    previous=-1
    maximum=0.
    for ln,r in enumerate(stream,1):
        _check(set(r)==set("game seat actor frame seq goal kind data".split()) and r['game']==game and
               r['seat'] in ('h0','h1') and all(type(r[k]) is int for k in ('actor','frame','seq','goal')) and
               previous<=r['frame']<=stop,"identity or time")
        seat,seq,t,goal,kind,d=(r[k] for k in ('seat','seq','frame','goal','kind','data'))
        key=(seat,seq)
        previous=t
        if kind in ('choice','fallback'):
            i=len(choices)
            _check(i<len(tickets) and seat not in pending,"extra or overlapping choice")
            turn=ranks[i]
            _check((seat,seq,d['call'],t,turn['origin'],d['binding'])==tickets[i] and
                   (game,seat,d['call'],r['actor'],goal,t)==tuple(turn[k] for k in
                    ('game','seat','call','actor','goal','frame')) and goal!=turn['origin'],"rank binding")
            entry=dict(line=ln,seat=seat,actor=r['actor'],seq=seq,frame=t,goal=goal)
            choices.append(entry)
            total['rankedTargets']+=1
            if kind=='fallback':
                _check(set(d)=={'call','binding','why'} and d['why'] in ('unavailable','position'),"fallback")
                total['fallback']+=1
                entry['fallback']=d['why']
                continue
            _check(d['origin']==turn['origin'],"wrong origin")
            xy,err=_points(d,goal,turn['h'],w)
            maximum=max(maximum,err)
            _check(d['applied'] is (mode=='active' and xy is not None),"mode")
            if xy is None:
                entry['fallback']='over_capacity' if d['overflow'] else 'no_legal_point'
                total['fallback']+=1
                continue
            old=next((n for n in d['graph'] if n['id']==d['original'] and n['hull']==goal),None)
            gap=math.hypot(xy[0]-d['cx']-old['x'],xy[1]-d['cy']-old['y']) if old else None
            entry.update(point=d['selected'],xy=xy,old=d['original'],k=len(d['ids']),
                         offset=gap,changed=gap is not None and gap>0.25)
            total['multi' if entry['k']>1 else 'single']+=1
            total['different']+=int(entry['changed'])
            if d['applied']:
                total['active']+=1
                pending[seat]=entry
            continue

        p=pending.get(seat)
        _check(p and (r['actor'],seq,goal,d['id'])==(p['actor'],p['seq'],p['goal'],p['point']) and
               kind not in p and kind in ('sent','enter','final','arrive','end'),"lease")
        if kind=='end':
            why=d['reason']
            _check(set(d)=={'reason','id'} and why in ('yield','replaced','invalid','empty','inactive','left',
                    'unissued','reached','timeout') and (why=='reached')==('arrive' in p),"end")
            if why=='timeout':
                _check('enter' in p and t-p['enter']>=120,"early timeout")
            if why=='reached':
                _check(t==p['arrive'],"late completion")
            if why=='left':
                _check('enter' in p,"departed before entry")
            p.update(end=t,reason=why)
            total['end_'+why]+=1
            del pending[seat]
            continue
        _check(set(d)=={'id','room','ax','ay','bx','by','px','py'} and
               all(_num(v) for v in d.values()) and
               math.hypot(d['px']-d['bx']-p['xy'][0],d['py']-d['by']-p['xy'][1])<=0.25,"coordinate")
        distance=math.hypot(d['ax']-d['px'],d['ay']-d['py'])
        if kind=='sent':
            _check('enter' not in p and issued.get(key)==(t,goal) and finished[key]['issued']==t,"dispatch")
            total['differentSent']+=int(p['changed'])
            total['multiDifferentSent']+=int(p['changed'] and p['k']>1)
        else:
            _check(d['room']==goal,"point outside destination")
            if kind=='enter':
                if 'sent' in p:
                    _check(finished[key]['reason']=='entered' and finished[key]['end']==t,"room closure")
                p['entryDistance']=distance
            else:
                _check('sent' in p and 'enter' in p and 0<=t-p['enter']<=120,"unissued leg")
                if kind=='final':
                    _check(distance>70 and t-p['enter']<120,"unneeded leg")
                else:
                    _check(distance<=70.0001,"radius")
                    p['arrivalDistance']=distance
                    total['differentReached']+=int(p['changed'])
                    total['afterFinal']+=int('final' in p)
        total[kind]+=1
        p[kind]=t
    _check(len(choices)==len(tickets),"missing choice")
    for p in pending.values():
        _check('arrive' not in p and ('enter' not in p or stop-p['enter']<=120),"overdue lease")
        p.update(end=stop,reason='censored')
        total['censored']+=1
    for p in choices:
        if 'sent' not in p:
            continue
        # Independent after-step body samples are kept distinct from in-step control observations.
        reached=[]
        for t in range(p['sent'],p['end']+1):
            pos=motion.get((p['actor'],t))
            if pos and pos['hull']==p['goal'] and math.hypot(pos['x']-p['xy'][0],pos['y']-p['xy'][1])<=70:
                reached.append(t)
        if reached:
            p['bodyNear']=reached[0]
            total['bodyNear']+=1
            total['differentBodyNear']+=int(p['changed'])
            total['finalBodyNear']+=int('final' in p and p['final']<=reached[0])
    return dict(mode=mode,counts=dict(total),maxScoreError=maximum,choices=choices)
