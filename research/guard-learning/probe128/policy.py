"""Independent scalar forward check and exact counter / consumption binding."""
from spec128 import *
import json,math

def reserve(j,k,ticket):
    i=j['ordinal']
    stream=j['stream']
    b=stream['start']
    need(type(k) is int and k>=0 and type(i) is int and i in (0,1) and
         encode(stream)==encode(dict(start=START,stride=2,seed=110,slot=i)) and b+2*(k+1)<2**63,'stripe')
    return dict(batch=j['pair'],slot=i,k=k,counter=b+2*k+i,ticket=ticket,model=MODEL,state=PARENT)

def check_sample(j,model,k,ticket,legal,rows,mask,r):
    import head
    c=reserve(j,k,ticket)['counter']
    u=head.unit('sample',c)
    scores,probs,best,_=head.forward(model,rows,mask)
    index,pr=head.pick(probs,best,u)
    target=legal[index] if index>=0 else 0
    legacy=max(range(len(rows)),key=lambda i:head.linear(model['base'],rows[i]),default=-1)
    meta=dict(ticket=ticket,policy=MODEL,maskHash=sha(encode(mask)[:-1]),counter=c,draw=u,
              legacy=legacy,index=index,target=target)
    need(set(r)==set(meta)|{'evaluation','probability'} and encode({n:r[n] for n in meta})==encode(meta),'action identity')
    ev=r['evaluation']
    need(set(ev)=={'index','greedy','scores','probabilities','probability'} and
         encode([ev['index'],ev['greedy']])==encode([index,best]) and
         len(ev['scores'])==len(ev['probabilities'])==len(legal),'sample shape')
    def error(actual,expected):
        need(all(type(z) in (float,int) and math.isfinite(z) for z in actual),'finite behavior')
        return max((abs(a-b) for a,b in zip(actual,expected)),default=0)
    err=[error(ev['scores'],scores),error(ev['probabilities']+[ev['probability'],r['probability']],probs+[pr,pr])]
    need(max(err)<=2e-12,'behavior drift')
    return index,err

def stripe(j,events,items):
    seen=[n for n,e in enumerate(events,1) if e['kind']=='reservation']
    need(seen==[r['proposal']-1 for r in items],'reservation order')
    for k,(line,r) in enumerate(zip(seen,items)):
        e=events[line-1]
        need(e['tick']==r['frame'] and encode(e['data'])==encode(reserve(j,k,r['ticket']))
             and r['counter']==r['sample']['counter'] and r['choice']==line+2,'reservation binding')
        r.update(reservation=line,k=k,slot=j['ordinal'],consumed=True)
