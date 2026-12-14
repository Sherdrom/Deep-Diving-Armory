"""Independent Python translation of the 110 arithmetic. No engine, optimizer or RNG state."""
from copy import deepcopy
import math
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from vectors import (ARCHIVE,VERSION,STATE,MODEL,SCHEDULE,FAULTS,need,locked,write,
                     encoded,compact,parse,sha,typesafe,TOL)


def dot(x,y):
    total=0.0
    for i in range(len(x)):
        total+=x[i]*y[i]
    return total


def assess(model,rows,mask,counter):
    t=model['theta']
    h=[[math.tanh(dot(x,t[7*j:7*j+6])+t[7*j+6]) for j in range(8)] for x in rows]
    b=[dot(x,model['base']) for x in rows]
    scores=[s+dot(y,t[56:]) for s,y in zip(b,h)]
    ids=[i for i,enabled in enumerate(mask) if enabled]
    best=max(ids,key=scores.__getitem__,default=-1)
    old=max(ids,key=b.__getitem__,default=-1)
    mass=[0.0]*len(mask)
    total=0.0
    for i in ids:
        mass[i]=math.exp(scores[i]-scores[best])
        total+=mass[i]
    p=[x/total for x in mass]
    draw=(int(sha(f'sample/110/{counter}'.encode())[:13],16)+.5)/2**52
    pick=ids[-1] if ids else -1
    c=0.0
    for i in ids:
        c+=p[i]
        if draw<c:
            pick=i
            break
    ev=dict(scores=scores,probabilities=p,greedy=best,index=pick,
            probability=p[pick] if ids else 0.0)
    return ev,draw,old,h


def samples(cases,model):
    cursor=160
    games=[]
    for label,reward,slots in SCHEDULE:
        seq=[1,1]
        calls=[0,0]
        events=[]
        for frame,side,kind,aux in slots:
            seat='h'+str(side)
            if kind in ('delivery','cache'):
                earlier=events[aux]['output']
                ticket=earlier['ticket']
                need(seat==ticket['seat'] and events[aux]['issued'] is True,'receipt source')
                resume=seq[side] if kind=='cache' else None
                events.append(dict(kind=kind,frame=frame,seat=seat,binding=ticket['binding'],
                                   sourceSeq=ticket['seq'],target=earlier['target'],executionSeq=resume))
                if kind=='cache':
                    seq[side]+=1
                continue
            rows,mask=cases[kind]
            ids=list(range(10,10+len(rows)))
            if kind=='swap':
                ids[:2]=[11,10]
            calls[side]+=1
            ticket=dict(game=label,seat=seat,call=calls[side],seq=seq[side],frame=frame)
            context=dict(ticket,opening='fixture',geometry='abstract',origin=1,legal=ids)
            packet=dict(version='route-descriptor/1',rows=[dict(id=i,values=x) for i,x in zip(ids,rows)])
            wire=compact(dict(context=context,packet=packet))
            req=dict(game=label,seat=seat,frame=frame,seq=seq[side],origin=1,legal=ids,
                     mask=mask,counter=cursor,wire=wire)
            ev,u,old,_=assess(model,rows,mask,cursor)
            idx=ev['index']
            out=dict(ticket=dict(ticket,binding=sha(wire.encode())),counter=cursor,draw=u,policy=MODEL,
                     maskHash=sha(compact(mask).encode()),index=idx,legacy=old,
                     target=ids[idx] if idx>=0 else 0,probability=ev['probability'],evaluation=ev)
            events.append(dict(kind='sample',case=kind,request=req,output=out,consumed=True,issued=aux))
            cursor+=1
            seq[side]+=int(bool(ids))
        games.append(dict(episode=label,events=events,
                          terminal=dict(episode=label,frame=(slots[-1][0] if slots else 0)+1,
                                        accepted=True,complete=True,reward=reward)))
    return dict(schema=VERSION,state=STATE,policy=MODEL,start=160,games=games,syntheticOnly=True)


def same(a,b):
    return compact(a)==compact(b)


def validate(x,baseline):
    # Byte-level provenance for this fixed suite plus local semantic failures.
    # Numeric values and selections are independently recomputed in review.py.
    typesafe(x)
    for k,reason in zip(['schema','policy','state','start'],['version','snapshot','checkpoint','cursor']):
        need(same(x[k],baseline[k]),reason)
    need(x['syntheticOnly'] is True and len(x['games'])==len(SCHEDULE),'scope')
    cursor=x['start']
    used=set()
    for g,b in zip(x['games'],baseline['games']):
        need(g['episode']==b['episode'],'episode-order')
        terminal=g['terminal']
        need(terminal['complete'] is True,'truncated')
        need(terminal['accepted'] is True,'unsigned')
        need(terminal['episode']==g['episode'],'terminal-key')
        need(type(terminal['reward']) is int and terminal['reward'] in (-1,1),'reward')
        need(same(terminal,b['terminal']),'terminal-binding')
        need(len(g['events'])==len(b['events']),'event-count')
        for ev,ref in zip(g['events'],b['events']):
            need(ev['kind']==ref['kind'],'event-kind')
            if ev['kind']!='sample':
                need(same(ev,ref),'event-link')
                continue
            q,y=ev['request'],ev['output']
            z=ref['output']
            need(ev['consumed'] is True,'consumption')
            need(y['policy']==MODEL,'snapshot')
            t=y['ticket']
            need(t['binding'] not in used,'duplicate-ticket')
            used.add(t['binding'])
            need(t['seat']==q['seat'],'ticket-seat')
            need(same(q['legal'],ref['request']['legal']),'legal-order')
            need(same(q['mask'],ref['request']['mask']),'legal-mask')
            need(same(q,ref['request']) and same(t,z['ticket']),'request-binding')
            need(type(y['counter']) is int and y['counter']==q['counter']==cursor,'cursor')
            need(same(y['draw'],z['draw']),'draw')
            i=y['index']
            need(type(i) is int,'index')
            if not q['mask']:
                need(i==-1 and y['target']==0 and y['probability']==0,'empty-action')
            else:
                need(0<=i<len(q['mask']) and q['mask'][i],'disabled')
                need(y['target']==q['legal'][i],'target')
                if sum(q['mask'])==1:
                    need(y['probability']==1,'forced-mass')
            need(same(y['probability'],z['probability']),'probability')
            need(same(y['evaluation']['probabilities'],z['evaluation']['probabilities']),'distribution')
            need(same(ev,ref),'event-binding')
            cursor+=1
    need(same(x,baseline),'sealed input')
    return cursor


def mutate(stable,path,change):
    def at(obj,k):
        return obj[int(k)] if type(obj) is list else obj[k]
    new=deepcopy(stable)
    dest=new
    *keys,last=path.split('/')
    for key in keys:
        dest=at(dest,key)
    if type(dest) is list:
        last=int(last)
    if type(change) is dict and 'delete' in change:
        del dest[last]
    elif type(change) is dict and 'copy' in change:
        value=stable
        for key in change['copy'].split('/'):
            value=at(value,key)
        dest[last]=deepcopy(value)
    else:
        dest[last]=change
    return new


def negative(stable):
    results=[]
    for code,path,change in FAULTS:
        bad=mutate(stable,path,change)
        try:
            validate(bad,stable)
        except ValueError as err:
            need(str(err)==code,'wrong rejection: '+path+' '+str(err))
            results.append(dict(expected=code,path=path,actual=str(err),sha=sha(encoded(bad))))
        else:
            raise ValueError('not rejected '+path)
    return results


def vector(model,ev):
    req,out=ev['request'],ev['output']
    rows=[p['values'] for p in parse(req['wire'])['packet']['rows']]
    mask=req['mask']
    calc,draw,_,h=assess(model,rows,mask,req['counter'])
    need(same(calc,out['evaluation']) and draw==out['draw'],'behavior')
    if sum(mask)<2:
        return [0.0]*64
    g=[0.0]*64
    for i,x in enumerate(rows):
        coeff=int(i==out['index'])-calc['probabilities'][i]
        for j,v in enumerate(h[i]):
            g[56+j]+=coeff*v
            partial=coeff*model['theta'][56+j]*(1-v*v)
            for col,f in enumerate(x+[1.0]):
                g[7*j+col]+=partial*f
    return g


def evaluate(feed,model):
    cursor=feed['start']
    groups=[]
    details=[]
    for game in feed['games']:
        reward=game['terminal']['reward']
        grad=[]
        events=game['events']
        a=[e for e in events if e['kind']=='sample']
        for event in a:
            v=vector(model,event)
            grad.append(v)
            details.append(dict(counter=cursor,binding=event['output']['ticket']['binding'],logGradient=v))
            cursor+=1
        score=[math.fsum(t[j] for t in grad) for j in range(64)]
        actual=[reward*q for q in score]
        flip=[(-reward)*math.fsum(t[j] for t in grad) for j in range(64)]
        need(all(i==-j for i,j in zip(actual,flip)),'sign')
        groups.append(dict(episode=game['episode'],start=cursor-len(a),next=cursor,
            draws=len(a),empty=sum(not e['request']['mask'] for e in a),
            forced=sum(sum(e['request']['mask'])==1 for e in a),
            multi=sum(sum(e['request']['mask'])>1 for e in a),
            issued=sum(e['issued'] is True for e in a),unissued=sum(e['issued'] is False for e in a),
            delivered=sum(e['kind']=='delivery' for e in events),cache=sum(e['kind']=='cache' for e in events),
            signed=actual,opposite=flip))
    def batch(gs):
        g=[math.fsum(a['signed'][i] for a in gs)/len(gs) for i in range(64)]
        return dict(start=gs[0]['start'],next=gs[-1]['next'],denominator=len(gs),
                    gradient=g,feedback='SIGNAL' if any(g) else 'SKIP_NO_SIGNAL')
    need(groups[0]['multi']>6 and groups[0]['next']==172 and cursor==179,'coverage')
    need(all(any(g['signed']) for g in groups[:2]) and batch(groups[2:])['feedback']=='SKIP_NO_SIGNAL',
         'signal contract')
    return dict(schema=VERSION,policy=MODEL,state=STATE,perEpisode=groups,
                full=batch(groups),noSignal=batch(groups[2:])),details


if __name__=='__main__':
    p=Path(sys.argv[1])
    cases,model=locked(p,Path(sys.argv[2]) if len(sys.argv)>2 else ARCHIVE)
    write(p/'main.lock',{'version':VERSION})
    data=samples(cases,model)
    write(p/'input.json',data)
    saved=parse((p/'input.json').read_bytes())
    need(validate(saved,data)==179,'end cursor')
    write(p/'negatives.json',negative(saved))
    expected,parts=evaluate(saved,model)
    write(p/'components.json',parts)
    write(p/'expected.json',expected)
    print('primary',sha(encoded(expected)))
