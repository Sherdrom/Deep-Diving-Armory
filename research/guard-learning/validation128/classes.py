"""Binary64 scorer, exact tuple partition, centered analytical score derivatives."""
from collections import defaultdict
from math import tanh, exp, fsum, sqrt, log
from sources import EPS, NEAR, need, sha, require_rows


def draw(counter):
    return (int(sha(f'sample/110/{counter}'.encode())[:13],16)+0.5)/(1<<52)


def dot(w,x):
    total=0.
    for a,b in zip(w,x):
        total+=a*b
    return total


def forward(model,rows,mask,u):
    require_rows(rows,mask)
    need(rows and 0<=u<1,'empty or draw')
    w=model['theta']
    score=[]
    J=[]
    for x in rows:
        h=[tanh(dot(w[j:j+6],x)+w[j+6]) for j in range(0,56,7)]
        score.append(dot(model['base'],x)+dot(w[56:],h))
        J.append([w[56+j]*(1-y*y)*z for j,y in enumerate(h) for z in x+[1.]]+h)
    active=[i for i,v in enumerate(mask) if v]
    best=max(active,key=score.__getitem__)
    mass=[exp(s-score[best]) if m else 0. for s,m in zip(score,mask)]
    total=0.
    for m in mass:
        total+=m
    p=[m/total for m in mass]
    cum=0.
    ix=active[-1]
    for i in active:
        cum+=p[i]
        if u<cum:
            ix=i
            break
    # Center with pair differences, so a one-class choice has literally zero derivative.
    g=[[fsum(p[j]*(J[i][k]-J[j][k]) for j in active) for k in range(64)]
       for i in active]
    return dict(scores=score,probabilities=p,index=ix,greedy=best,gradients=g)


def classify(rows,mask,pred,observed):
    valid=[i for i,m in enumerate(mask) if m]
    a=pred['index']
    need(a in valid,'inactive choice')
    p=observed['probabilities']
    scores=observed['scores']
    bins=defaultdict(list)
    ties=defaultdict(list)
    for i in valid:
        bins[tuple(rows[i])].append(i)
        ties[scores[i]].append(i)
    groups=list(bins.values())
    ps=[fsum(p[j] for j in group) for group in groups]
    need(abs(fsum(ps)-1)<=EPS,'class mass')
    g=dict(zip(valid,pred['gradients']))
    eq=0.
    for group in groups:
        i=group[0]
        for j in group[1:]:
            need(scores[i]==scores[j] and p[i]==p[j],'equal vector score/probability',i,j)
            eq=max(eq,max(abs(x-y) for x,y in zip(g[i],g[j])))
    need(eq<=EPS,'within-class gradient',eq)
    h=-fsum(p[i]*log(p[i]) for i in valid)
    hc=-fsum(x*log(x) for x in ps)
    hw=fsum(x*log(len(at)) for x,at in zip(ps,groups))
    need(abs(h-hc-hw)<=EPS,'entropy')
    diff=[ix for ix in ties.values() if len({tuple(rows[i]) for i in ix})>1]
    size=len(bins[tuple(rows[a])])
    norm=sqrt(fsum(v*v for v in g[a]))
    return dict(K=len(valid),G=len(groups),groups=groups,prob=ps,selected=a,classSize=size,
                multiSlots=sum(len(ix) for ix in groups if len(ix)>1),
                mass=fsum(x for x,at in zip(ps,groups) if len(at)>1),
                H=h,Hclass=hc,Hwithin=hw,sameScoreOtherInput=diff,gradL2=norm,
                gradFlag='zero' if norm==0 else 'near' if norm<=NEAR else 'nonzero',
                maxWithinGradAbs=eq)
