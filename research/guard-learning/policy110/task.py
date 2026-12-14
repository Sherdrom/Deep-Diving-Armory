"""Synthetic fixtures and strict behavior receipts. Labels never enter the scorer."""
import json
import sys
from head import (BASE, TOL, need, sha, digest, encode, read, real, unit, forward, pick)
sys.path.insert(0,str(BASE))
from decisions import select as legacy_select, validate_policy as validate_legacy

BATCH = 8
UPDATES = 8
SPLIT = 4

# K by six, with an observation-time permitted-row mask. No future information.
A = [0.60,0.,0.,0.5,0.5,0.4]
B = [0.50,1.,1.,0.5,0.5,0.4]
C = [0.35,0.1,0.1,0.5,0.6,0.6]
D = [0.30,0.9,1.,0.5,0.6,0.6]
E = [1.,0.,0.,1.,1.,1.]
F = [0.2,0.7,0.7,0.5,0.5,0.4]
CASES = {
    'anchor': ([A,B], [True,True]),
    'reverse': ([B,A], [True,True]),
    'tri': ([C,D,F], [True]*3),
    'mask': ([E,D,C], [False,True,True]),
    'twin': ([A,A,B], [True]*3),
    'swap': ([A,A,B], [True]*3),
    'empty': ([], []),
    'one': ([B], [True]),
    'only': ([E,C,A], [False,True,False]),
    'wide': ([A,B,C,D,E,F,A,B]*8, [i%3!=0 for i in range(64)])
}
TASKS = (('anchor','mask'), ('reverse','tri','anchor'))


def request(name, game, seq, counter):
    rows,mask=CASES[name]
    legal=list(range(10,10+len(rows)))
    if name=='swap':
        legal[0],legal[1]=legal[1],legal[0]
    c=dict(game=game,opening='fixture',geometry='abstract',seat='h0',frame=seq,origin=1,call=seq,seq=seq,legal=legal)
    packet=dict(version='route-descriptor/1',rows=[dict(id=i,values=x) for i,x in zip(legal,rows)])
    wire=encode(dict(context=c,packet=packet)).decode().strip()
    return dict(game=game,wire=wire,seat='h0',seq=seq,frame=seq,origin=1,legal=legal,mask=mask,counter=counter)


def probes():
    # Disjoint counter namespace. The training cursor starts at zero.
    return [(name,request(name,'check-'+name+'-'+str(i),1,None if i==0 else 10000+j))
            for j,name in enumerate(CASES) for i in range(2)]


def bound(name,req,out,model,errors=None):
    rows,mask=CASES[name]
    need(req==request(name,req['game'],req['seq'],req['counter']), 'input binding')
    ticket=dict(game=req['game'],seat=req['seat'],seq=req['seq'],call=req['seq'],frame=req['frame'],
                binding=sha(req['wire'].encode()))
    need(set(out)==set('ticket policy maskHash counter draw legacy index target probability evaluation'.split())
         and encode(out['ticket'])==encode(ticket) and out['policy']==digest(model)
         and out['maskHash']==sha(encode(mask).rstrip()) and encode(out['counter'])==encode(req['counter']), 'ticket')
    draw=None if req['counter'] is None else unit('sample',req['counter'])
    need(out['draw']==draw, 'draw identity')
    scores,probs,best,_=forward(model,rows,mask)
    idx,prop=pick(probs,best,draw)
    active=[i for i,b in enumerate(mask) if b]
    weights=validate_legacy(read(BASE/'policy.json'))
    ref=legacy_select(weights,[rows[i] for i in active])
    original=active[ref] if active else -1
    ev=out['evaluation']
    need(set(ev)=={'scores','probabilities','greedy','index','probability'} and
         all(type(v) is int for v in (out['index'],out['target'],ev['index'],ev['greedy'],out['legacy'])) and
         out['index']==ev['index']==idx and out['target']==(req['legal'][idx] if idx>=0 else 0) and
         ev['greedy']==best and out['legacy']==original, 'action binding')
    if model['step']==0:
        need(best==original and scores==[sum_legacy(weights,x) for x in rows], 'legacy equivalence')
    for key,expected in [('scores',scores),('probabilities',probs)]:
        actual=ev[key]
        need(len(actual)==len(expected) and all(map(real,actual)), 'numeric width')
        delta=max([abs(a-b) for a,b in zip(actual,expected)]+[0.])
        need(delta<=TOL,key+' tolerance')
        if errors is not None:
            errors[key]=max(errors.get(key,0.),delta)
    need(all(x==0 if not b else 0<x<=1 for x,b in zip(ev['probabilities'],mask)), 'mask mass')
    need(real(out['probability']) and out['probability']==ev['probability'] and
         abs(out['probability']-prop)<=TOL and (draw is None or idx<0 or
         out['probability']==ev['probabilities'][idx]), 'old probability')
    return rows,mask,idx


def sum_legacy(weights,row):
    s=0.
    for v,w in zip(row,weights):
        s+=v*w
    return s


def plan(step,cursor):
    result=[]
    for j in range(BATCH):
        episode=f'unit-{step}-{j}'
        for seq,name in enumerate(TASKS[j%2],1):
            result.append((name,request(name,episode,seq,cursor)))
            cursor+=1
    return result


def terminal(steps):
    # One threshold on the whole path. No per-action reward, teacher or target index.
    total=sum(rows[i][1]+rows[i][2] for rows,mask,i in steps)
    return total>=1.25*len(steps)


def collect(cp,answers,errors):
    specification=plan(cp['step'],cp['cursor'])
    need(len(specification)==len(answers),'batch width')
    games=[]
    pos=0
    for j in range(BATCH):
        n=len(TASKS[j%2])
        actions=answers[pos:pos+n]
        steps=[bound(name,req,out,cp['model'],errors) for (name,req),out in zip(specification[pos:pos+n],actions)]
        games.append(dict(episode=f"unit-{cp['step']}-{j}",actions=actions,success=terminal(steps)))
        pos+=n
    return games


def verify_episode(game,model,cursor):
    step=model['step']
    need(set(game)=={'episode','actions','success'} and type(game['success']) is bool,'one terminal')
    offsets=[0]
    for k in range(BATCH):
        offsets.append(offsets[-1]+len(TASKS[k%2]))
    local=cursor-step*offsets[-1]
    need(local in offsets[:-1], 'draw boundary')
    j=offsets.index(local)
    need(game['episode']==f'unit-{step}-{j}', 'episode order')
    names=TASKS[j%2]
    need(len(game['actions'])==len(names),'incomplete game')
    steps=[]
    for i,(name,out) in enumerate(zip(names,game['actions'])):
        req=request(name,game['episode'],i+1,cursor+i)
        steps.append(bound(name,req,out,model))
    need(game['success'] is terminal(steps),'terminal binding')
    return steps, 1 if game['success'] else -1
