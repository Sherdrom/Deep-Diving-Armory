"""Read-only independent scoring. No fitting, deployment or game execution."""
from collections import Counter
from itertools import product
from math import exp, fsum, isfinite, log, sqrt, tanh
from operator import mul
from pathlib import Path
from random import Random
import json
import re
import sys

from harness import sequence_study as study
from harness.crew_gru import check,fields,pin
from harness.room_proxy_audit import station

LAYERS = dict(first=(24,64),second=(64,32),update=(64,32),reset=(64,32),candidate=(64,32),
              readout=(32,16),value=(16,1),duty=(16,1),rank=(22,16),utility=(16,1),coord=(16,4))
LEARNED = list(LAYERS)[:7]


def initial():
    rng=Random(86001)
    out={}
    for layer,(n,m) in LAYERS.items():
        bound=sqrt(6/(n+m))
        out[layer]=[[(0. if layer=='duty' else rng.uniform(-bound,bound)) for i in range(n)]+[0.] for j in range(m)]
    return out


def source(rows,wing):
    x,y,layouts,ends,times=[],[],[],[],[]
    zones={}
    carried=0
    for group in rows:
        check(len(group)==4 and len({r['seed'] for r in group})==1 and
              len({r['fixture']['layout'] for r in group})==1,'opening')
        layouts.append(group[0]['fixture']['layout'])
        for idx,r in enumerate(group):
            name=layouts[-1]
            check(r['arm']==format(idx,'02b'),'arm binding')
            if wing:
                bits=wing.verify(r,None)[0]
                if name not in zones:
                    zones[name]=study.zone(name)
                ready=zones[name]
            else:
                ready={1,2,3}
            tr=r['trace']
            check(not any(tr[j][1]==tr[j-1][1] for j in range(1,len(tr)-1)) and
                  all(0<=t<=1800 and t%30==0 for t,_ in tr),'sparse trace')
            end,ok,_,_=station(r,ready)
            check(end>300 and ok==(r['end'] in ('wipe','withdraw')),'judge')
            times.append(end)
            ends.append(r['end'])
            for j,role in enumerate(('resident','hunter')):
                values=dict(re.findall(r'\b(role|id|bit|patrol|bias|weight)=(\w+)\b',r['receipts'][role]))
                actor=str(r['ids'][j])
                bit=int(values['bit'])
                check(values['role']==('outpost','hunter')[j] and values['id']==actor and
                      values['bias']==values['patrol']==r['arm'][j] and values['weight']=='0' and
                      bit in (0,1) and (not wing or bits[j]==bit),'own receipt')
                own=[]
                for t in (0,60,120,180,240,300):
                    u,state=max(((q,s) for q,s in tr if q<=t),key=lambda v:v[0])
                    carried+=int(t>u)
                    check(state[actor]['hull'] and not state[actor]['removed'],'hull')
                    own.append(state[actor]['hull'])
                x.append([[j,bit,int(values['patrol']),int(left!=right)]+[0]*20
                          for left,right in zip([own[0]]+own,own)])
                y.append(int(ok))
    return dict(x=x,y=y,layouts=layouts,earliest=min(times),carry=carried,
                endings=dict(Counter(ends)),changed=sum(t[3] for person in x for t in person))


def reference(w,seq,reset=False):
    def affine(k,v):
        return [fsum(map(mul,r,v))+r[-1] for r in w[k]]
    def logistic(n):
        return 1/(1+exp(-n))
    hidden=[0.]*32
    for x in seq:
        if reset:
            hidden=[0.]*32
        a=list(map(tanh,affine('first',x)))
        encoded=list(map(tanh,affine('second',a)))
        joint=encoded+hidden
        keep=list(map(logistic,affine('update',joint)))
        gates=list(map(logistic,affine('reset',joint)))
        cand=affine('candidate',encoded+list(map(mul,gates,hidden)))
        hidden=[tanh(v)+z*(h-tanh(v)) for h,z,v in zip(hidden,keep,cand)]
    return logistic(affine('value',list(map(tanh,affine('readout',hidden))))[0])


def loss(w,x,y):
    # Aggregate exact duplicates by (sequence, outcome), with all individual weights retained.
    total=Counter((tuple(map(tuple,seq)),label) for seq,label in zip(x,y))
    terms=[]
    for (seq,label),n in total.items():
        p=reference(w,seq)
        terms.append(-n*log(p if label else 1-p))
    return fsum(terms)/len(y)


def differences(w,x,y,grad):
    checks={}
    for name in LEARNED:
        _,i,j=max((abs(v),i,j) for i,row in enumerate(grad[name]) for j,v in enumerate(row)
                  if j!=len(row)-1 and (name not in ('candidate','reset','update') or j>=32))
        row=w[name][i]
        base=row[j]
        h=1e-5
        row[j]=base+h
        plus=loss(w,x,y)
        row[j]=base-h
        minus=loss(w,x,y)
        row[j]=base
        fd=(plus-minus)/(2*h)
        a=grad[name][i][j]
        check(isfinite(a) and abs(fd-a)<2e-7,'finite difference '+name)
        checks[name]=dict(index=[i,j],analytic=a,central=fd,error=abs(a-fd))
    return checks


def params(model,steps,x,y):
    fields(model,'config','recipe','train','weights','initial')
    check(model['config']==study.net.CONFIG and model['recipe']==study.net.RECIPE and
          model['train']==pin(dict(x=x,y=y)) and len(steps)==16,'fit identity')
    w=initial()
    check(pin(w)==model['initial'],'seed')
    start=loss(w,x,y)
    check(abs(start-steps[0]['bce'])<1e-11,'initial loss')
    fd=differences(w,x,y,steps[0]['gradient'])
    # Reconcile the saved gradient ledger with every committed weight hash. No gradient training.
    moments={}
    for i,entry in enumerate(steps,1):
        fields(entry,'iteration','gradient','bce','after')
        g=entry['gradient']
        check(entry['iteration']==i and set(g)==set(LEARNED) and isfinite(entry['bce']),'update')
        for name in LEARNED:
            cols,n=LAYERS[name]
            check(len(g[name])==n,'rows')
            for r,dr in enumerate(g[name]):
                check(len(dr)==cols+1 and all(map(isfinite,dr)),'gradient')
                if name=='first':
                    check(not any(dr[4:24]),'masked derivative')
                for k,d in enumerate(dr):
                    key=(name,r,k)
                    m,v=moments.get(key,(0.,0.))
                    m=0.9*m+(1-0.9)*d
                    v=0.999*v+(1-0.999)*d*d
                    moments[key]=(m,v)
                    w[name][r][k]-=0.005*(m/(1-0.9**i))/(sqrt(v/(1-0.999**i))+1e-8)
        check(pin(w)==entry['after'],'update hash')
    check(w==model['weights'],'frozen weights')
    init=initial()
    changes={}
    for name in LAYERS:
        lo=32 if name in ('update','reset','candidate') else 0
        changes[name]=sqrt(fsum((v-u)**2 for a,b in zip(w[name],init[name]) for v,u in zip(a[lo:-1],b[lo:-1])))
        check((changes[name]>0)==(name in LEARNED),'parameter movement')
    final=loss(w,x,y)
    check(final<start,'no loss decrease')
    return dict(initial_bce=start,final_bce=final,pre_update=[s['bce'] for s in steps],l2_change=changes,
                recurrent_columns=[32,63],finite_difference=fd,iterations=len(steps),
                parameters=sum((n+1)*m for n,m in LAYERS.values()))


def brier(y,probs,rate,layouts):
    check(len(probs['value'])==len(probs['reset'])==len(y)==len(layouts)*8,'denominators')
    metrics=dict(constant=[rate]*len(y),network=probs['value'],reset=probs['reset'])
    def report(indices):
        def error(p,i):
            return ((y[i]-p[i])**2+(y[i+1]-p[i+1])**2)/2
        res={k:fsum(fsum(error(p,8*g+2*j) for j in range(4))/4 for g in indices)/len(indices)
             for k,p in metrics.items()}
        for k,p in metrics.items():
            check(abs(res[k]-fsum((y[i]-p[i])**2 for g in indices for i in range(8*g,8*g+8))/(len(indices)*8))<1e-14,
                  'individual weighting')
        return dict(res,delta=res['constant']-res['network'],openings=len(indices),
                    wins=sum(y[8*g+2*j] for g in indices for j in range(4)))
    overall=report(range(len(layouts)))
    per_map={tag:report([i for i,a in enumerate(layouts) if a==tag]) for tag in sorted(set(layouts))}
    check(len(per_map)==2 and all(v['openings']*2==len(layouts) for v in per_map.values()),'map split')
    gap=[abs(a-b) for a,b in zip(probs['value'],probs['reset'])]
    return dict(rate=rate,all=overall,by_map=per_map,by_opening=[report([i]) for i in range(len(layouts))],
                different=sum(v>1e-12 for v in gap),mean_abs_change=fsum(gap)/len(y),
                passed=overall['delta']>0 and all(v['delta']>=0 for v in per_map.values()))


def audit(*,root,fixture,lock):
    root=Path(root)
    check((root/'primary.json').read_bytes()==(root/'replica.json').read_bytes(),'repeat')
    frozen=study.read(root/'frozen.json')
    check(pin(frozen)==lock,'forecast lock')
    trained=study.read(root/'primary.json')
    model=study.read(root/'model.json')
    forecast=study.read(root/'predictions.json')
    fields(forecast,'predictions','identity','probe')
    fields(forecast['predictions'],'value','reset')
    check(model==trained['model'] and pin(model)==trained['identity']==forecast['identity']
          and forecast['probe']==trained['probe'],'model reload')
    origin=study.parent() if fixture is None else fixture['compat']
    before,after=[study.read(root/(name+'.json')) for name in ('before','after')]
    expected=[[a,b,i]+[int(origin['tables'][i][v])]*3 for a,b in product((0,1),repeat=2) for i,v in enumerate((a,b))]
    check(before==after==dict(origin=origin,exhaustive=expected),'duty mismatch')
    groups,wing,cut=study.corpus(fixture)
    train=source(groups[:cut],wing)
    held=source(groups[cut:],wing)
    check(frozen==dict(training=pin(trained),model=pin(model),features=pin(held['x']),predictions=pin(forecast),
          before=pin(before),after=pin(after),train_data=pin(dict(x=train['x'],y=train['y']))),'data binding')
    evidence=params(model,trained['steps'],train['x'],train['y'])
    probs=forecast['predictions']
    for key in ('value','reset'):
        for seq,p in zip(held['x'],probs[key]):
            check(0<p<1 and abs(reference(model['weights'],seq,key=='reset')-p)<1e-11,'independent forward')
    scoring=brier(held['y'],probs,sum(train['y'])/len(train['y']),held['layouts'])
    summary={}
    for name,data in [('training',train),('held',held)]:
        summary[name]=dict(sequences=len(data['x']),openings=len(data['layouts']),wins=sum(data['y'])//2,
            carried=data['carry'],changes=data['changed'],earliest=data['earliest'],endings=data['endings'],
            features=pin(data['x']),targets=pin(data['y']))
    return dict(compatibility=pin(before),data=summary,parameters=evidence,temporal=scoring,
                engineering=True,screen=scoring['passed'],commitment=lock)


if __name__=='__main__':
    study.guard(True)
    req=json.load(sys.stdin)
    fields(req,'root','fixture','lock')
    sys.stdout.buffer.write(study.dump(audit(**req)))
