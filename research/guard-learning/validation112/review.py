"""Separate decimal oracle and fixed-action central differences. No primary imports."""
from decimal import Decimal as D, getcontext
from functools import lru_cache
import hashlib
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from vectors import (ARCHIVE,EPS,MODEL,STATE,SCHEDULE,VERSION,FAULTS,TOL,
                     locked,need,sha,compact,encoded,write,parse)
from inspect112 import first_difference

getcontext().prec=52
ZERO=D(0)
ONE=D(1)
DELTA=D('0.00001')
Z=[ZERO]*64


def dot(a,b):
    return sum((x*y for x,y in zip(a,b)), ZERO)


class DecimalHead:
    def __init__(self,model):
        self.base=list(map(D,model['base']))
        t=list(map(D,model['theta']))
        self.units=[t[i:i+7] for i in range(0,56,7)]
        self.readout=t[56:]

    @lru_cache(maxsize=None)
    def score(self,row,coordinate=-1,delta=ZERO):
        # Perturb one scalar only in the local expression, never create another model.
        features=list(map(D,row))+[ONE]
        hidden=[]
        for unit,w in enumerate(self.units):
            pre=dot(w,features)
            if coordinate//7==unit:
                pre+=delta*features[coordinate%7]
            a=(2*pre).exp()
            hidden.append((a-1)/(a+1))
        value=dot(features[:6],self.base)+dot(hidden,self.readout)
        if coordinate>=56:
            value+=delta*hidden[coordinate-56]
        if coordinate!=-1:
            return value
        jac=[]
        for y,b in zip(hidden,self.readout):
            jac.extend(b*(1-y**2)*f for f in features)
        return value,jac+hidden

    def observation(self,rows,mask,counter):
        pairs=[self.score(tuple(r)) for r in rows]
        active=[i for i in range(len(rows)) if mask[i]]
        scores=[p[0] for p in pairs]
        exp=[s.exp() if mask[j] else ZERO for j,s in enumerate(scores)]
        prob=[a/sum(exp) for a in exp]
        raw=hashlib.sha256(('sample/110/%d'%counter).encode()).digest()
        u=(D(int.from_bytes(raw[:7],'big')>>4)+D('0.5'))/(2**52)
        action=next((i for i in active if sum(prob[:i+1])>u),-1)
        greedy=max(active,key=lambda i:scores[i],default=-1)
        legacy=max(active,key=lambda i:dot(self.base,map(D,rows[i])),default=-1)
        if not active:
            return scores,prob,u,-1,-1,-1,list(Z)
        need(action in active,'probability support')
        # Independent pairwise form: sum_j p_j (J_chosen - J_j).
        selected=pairs[action][1]
        grad=[sum((prob[j]*(selected[k]-pairs[j][1][k]) for j in active),ZERO) for k in range(64)]
        return scores,prob,u,action,greedy,legacy,grad

    def difference(self,terms,denom):
        def objective(k,bump):
            value=ZERO
            for signed,chosen,rows in terms:
                selected=self.score(chosen,k,bump)
                logsum=sum(self.score(r,k,bump).exp() for r in rows).ln()
                value+=signed*(selected-logsum)
            return value/denom
        return [(objective(k,DELTA)-objective(k,-DELTA))/(2*DELTA) for k in range(64)]


def recompute(cases,model,source):
    need(set(source)=={'schema','state','policy','start','games','syntheticOnly'}
         and source['schema']==VERSION and source['syntheticOnly'] is True
         and source['state']==STATE and source['policy']==MODEL and source['start']==160,'source')
    need(len(source['games'])==4,'denominator')
    head=DecimalHead(model)
    cursor=160
    seen=set()
    basis=[]
    groups=[]
    terms=[]
    errors=[]
    signed=[]
    components=[]
    for episode,(name,r,plan) in zip(source['games'],SCHEDULE):
        events=episode['events']
        need(len(events)==len(plan) and episode['episode']==name,'episode')
        need(compact(episode['terminal'])==compact(dict(episode=name,reward=r,
            frame=max([e[0] for e in plan]+[0])+1,complete=True,accepted=True)),'terminal')
        start=cursor
        counts=dict(empty=0,forced=0,multi=0,issued=0,unissued=0,cache=0,delivered=0)
        act=[]
        seat_calls={'h0':0,'h1':0}
        next_seq={'h0':1,'h1':1}
        last=0
        for n,(ev,(frame,s,key,flag)) in enumerate(zip(events,plan)):
            seat=('h0','h1')[s]
            need(frame>=last,'frame order')
            last=frame
            if key not in cases:
                need(0<=flag<n and events[flag]['issued'] is True,'side event causality')
                prior=events[flag]['output']
                old=prior['ticket']
                need(old['seat']==seat and old['frame']<=frame and old['game']==name,'cross-seat')
                seq=next_seq[seat] if key=='cache' else None
                need(compact(ev)==compact(dict(kind=key,frame=frame,seat=seat,sourceSeq=old['seq'],
                    binding=old['binding'],executionSeq=seq,target=prior['target'])),'side event')
                if seq is not None:
                    next_seq[seat]+=1
                    counts['cache']+=1
                else:
                    counts['delivered']+=1
                continue
            need(ev['kind']=='sample' and ev['case']==key and ev['consumed'] is True and ev['issued'] is flag,
                 'consumption')
            rows,mask=cases[key]
            need(len(rows)==len(mask)<=64 and (not rows or any(mask)) and
                 all(type(b) is bool for b in mask) and all(len(x)==6 and all(0<=v<=1 for v in x)
                 and x[3] in [1/i for i in range(1,7)] and x[5] in [i/5 for i in range(1,6)] for x in rows),
                 'case contract')
            legal=[10+i for i in range(len(rows))]
            if key=='swap':
                legal=[11,10,12]
            q=ev['request']
            a=ev['output']
            seat_calls[seat]+=1
            ticket=dict(game=name,seat=seat,seq=next_seq[seat],call=seat_calls[seat],frame=frame)
            wire=q['wire']
            obj=parse(wire)
            need(obj==dict(context=dict(ticket,origin=1,opening='fixture',geometry='abstract',legal=legal),
                packet={'version':'route-descriptor/1','rows':[dict(id=i,values=v) for i,v in zip(legal,rows)]})
                and compact(obj)==wire,'packet')
            need(compact(q)==compact(dict(wire=wire,legal=legal,mask=mask,seat=seat,frame=frame,
                game=name,origin=1,seq=next_seq[seat],counter=cursor)),'request')
            ticket['binding']=sha(wire.encode())
            need(compact(ticket)==compact(a['ticket']) and ticket['binding'] not in seen,'unique binding')
            seen.add(ticket['binding'])
            need(a['policy']==MODEL and a['counter']==cursor and a['maskHash']==sha(compact(mask).encode()),'output')
            scores,p,u,i,best,legacy,g=head.observation(rows,mask,cursor)
            evn=a['evaluation']
            need(a['draw']==float(u) and a['index']==evn['index']==i and evn['greedy']==best
                 and a['target']==(legal[i] if i>=0 else 0) and a['legacy']==legacy,'behavior')
            need(len(evn['scores'])==len(evn['probabilities'])==len(rows),'shape')
            errors.extend(abs(float(v)-x) for values,arr in [(scores,'scores'),(p,'probabilities')]
                          for v,x in zip(values,evn[arr]))
            errors.append(abs(a['probability']-(float(p[i]) if i>=0 else 0.0)))
            need(a['probability']==evn['probability']==(evn['probabilities'][i] if i>=0 else 0) and
                 all(b==(mass>0) for b,mass in zip(mask,evn['probabilities'])),'mass')
            if rows:
                next_seq[seat]+=1
                counts['issued' if flag else 'unissued']+=1
                terms.append((r,tuple(rows[i]),[tuple(x) for x,b in zip(rows,mask) if b]))
            count=sum(mask)
            counts[['empty','forced','multi'][min(count,2)]]+=1
            need(count>=2 or not any(g),'null term')
            components.append(dict(counter=cursor,binding=ticket['binding'],logGradient=list(map(float,g))))
            act.append(g)
            cursor+=1
        # The opposite run is algebraic, on these same saved actions.
        s=[sum((r*row[k] for row in act),ZERO) for k in range(64)]
        flip=[(-r)*sum((row[k] for row in act),ZERO) for k in range(64)]
        need(all(a==-b for a,b in zip(s,flip)),'reward sign')
        signed.append(s)
        groups.append(dict(episode=name,start=start,next=cursor,draws=cursor-start,**counts,
                           signed=list(map(float,s)),opposite=list(map(float,flip))))
    def average(values):
        return [sum(col,ZERO)/len(values) for col in zip(*values)]
    mean=average(signed)
    diff=head.difference(terms,len(groups))
    deviation=[abs(a-b) for a,b in zip(mean,diff)]
    def aggregate(from_idx):
        grad=average(signed[from_idx:])
        return dict(start=groups[from_idx]['start'],next=cursor,gradient=list(map(float,grad)),
                    denominator=len(groups)-from_idx,feedback='SIGNAL' if any(grad) else 'SKIP_NO_SIGNAL')
    result=dict(schema=VERSION,state=STATE,policy=MODEL,perEpisode=groups,full=aggregate(0),noSignal=aggregate(2))
    numeric=dict(forwardMax=max(errors),difference=list(map(float,diff)),epsilon=EPS,parameters=64,
                 centralMax=float(max(deviation)),centralErrors=list(map(float,deviation)),signsChecked=len(signed),
                 maxIndex=deviation.index(max(deviation)),components=components)
    return result,numeric


def run(p,archive):
    cases,model=locked(p,archive)
    write(p/'review.lock',dict(version=VERSION))
    data=parse((p/'input.json').read_bytes())
    independent,numbers=recompute(cases,model,data)
    write(p/'independent.json',independent)
    write(p/'numeric.json',numbers)
    # Both sides are persisted BEFORE comparing them.
    primary=parse((p/'expected.json').read_bytes())
    rows=parse((p/'components.json').read_bytes())
    neg=parse((p/'negatives.json').read_bytes())
    mismatch=first_difference(primary,independent) or first_difference(rows,numbers['components'])
    if mismatch is None and not (len(neg)==len(FAULTS)==24 and all(
            x['path']==path and x['expected']==x['actual']==code for x,(code,path,_) in zip(neg,FAULTS))):
        mismatch='negative cases'
    g=independent['full']['gradient']
    if mismatch is None:
        for field,ok in [('forward',numbers['forwardMax']<=TOL),('central',numbers['centralMax']<1e-8),
            ('cursor',independent['full']['next']==179 and len(rows)==19),
            ('signal',any(g[:56]) and any(g[56:]) and not any(independent['noSignal']['gradient'])),
            ('opposite',numbers['signsChecked']==4)]:
            if not ok:
                mismatch=field
                break
    result=dict(version=VERSION,decision='FAIL' if mismatch else 'PASS_SYNTHETIC_ONLY',firstDifference=mismatch,
                counts=dict(sequences=4,requests=19,negatives=len(neg),main=1,independent=1),
                nextCursor=independent['full']['next'],forwardMax=numbers['forwardMax'],
                centralMax=numbers['centralMax'],gradientMax=max(abs(x-y) for x,y in zip(g,primary['full']['gradient'])),
                engine=False,optimizerApplied=False,trainingAuthorized=False,
                files={f.name:sha(f.read_bytes()) for f in sorted(p.iterdir()) if f.is_file()})
    write(p/'receipt.json',result)
    print(compact({k:v for k,v in result.items() if k!='files'}))
    need(mismatch is None,'comparison failed')


if __name__=='__main__':
    run(Path(sys.argv[1]),Path(sys.argv[2]) if len(sys.argv)>2 else ARCHIVE)
