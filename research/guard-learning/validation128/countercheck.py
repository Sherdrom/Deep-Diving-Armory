"""Alternate grader: lexicographic runs, entropy by conditional surprise, complex step."""
import cmath
import hashlib
import math
from itertools import groupby
from sources import EPS, NEAR, need, require_rows

HSTEP=1e-18


def draw(counter):
    h=hashlib.sha256(b'sample/110/'+str(counter).encode()).digest()
    return ((int.from_bytes(h[:7],byteorder='big')>>4)*2+1)*2.**-53


def forward(model,rows,mask,u):
    require_rows(rows,mask)
    need(rows and 0<=u<1,'empty or draw')
    w=model['theta']
    indices=[i for i,x in enumerate(mask) if x]
    base=[(x[0]+4*x[3])+x[4]+0.5*x[5] for x in rows]
    # Each partial is the imaginary part of log softmax. No updated state is constructed.
    def logits(k):
        output=[]
        for x,b in zip(rows,base):
            residual=0.
            for h in range(8):
                j=h*7
                z=0.
                for m in range(6):
                    z+=w[j+m]*x[m]
                z+=w[j+6]
                if j<=k<=j+6:
                    factor=x[k-j] if k-j<6 else 1.
                    residual+=w[56+h]*cmath.tanh(complex(z,HSTEP*factor))
                else:
                    v=complex(w[k],HSTEP) if k==56+h else w[56+h]
                    residual+=v*math.tanh(z)
            output.append(b+residual)
        return output
    scores=logits(-1)
    shift=max(scores[j] for j in indices)
    best=next(i for i in indices if scores[i]==shift)
    den=math.fsum(math.exp(scores[j]-shift) for j in indices)
    p=[math.exp(v-shift)/den if active else 0. for v,active in zip(scores,mask)]
    a=next((j for j in indices if math.fsum(p[:j+1])>u),indices[-1])
    grad=[[] for _ in indices]
    for k in range(64):
        z=logits(k)
        v=[cmath.exp(z[i]-shift) for i in indices]
        normalizer=complex(math.fsum(x.real for x in v),math.fsum(x.imag for x in v))
        for g,x in zip(grad,v):
            g.append(cmath.log(x/normalizer).imag/HSTEP)
    return dict(scores=scores,probabilities=p,index=a,greedy=best,gradients=grad)


def classify(rows,mask,pred,observed):
    ix=[j for j,v in enumerate(mask) if v]
    ordered=sorted(ix,key=rows.__getitem__)
    groups=sorted(list(z) for _,z in groupby(ordered,key=rows.__getitem__))
    actual=observed['scores']
    p=pred['probabilities']
    a=pred['index']
    need(a in ix,'inactive choice')
    g=dict(zip(ix,pred['gradients']))
    delta=0.
    for at in groups:
        for j in at:
            need(actual[j]==actual[at[-1]] and
                 observed['probabilities'][j]==observed['probabilities'][at[-1]],'class scores')
        for col in zip(*(g[j] for j in at)):
            delta=max(delta,max(col)-min(col))
    need(delta<=EPS,'derivative spread')
    m=[p[at[0]]*len(at) for at in groups]
    lookup={j:mass for mass,at in zip(m,groups) for j in at}
    singles=[at[0] for at in groups if len(at)==1]
    selected=next(at for at in groups if a in at)
    # Direct conditional entropy, without assuming log(group size) for each member.
    H=math.fsum(p[i]*math.log(1/p[i]) for i in ix)
    between=math.fsum(p[i]*math.log(1/lookup[i]) for i in ix)
    within=math.fsum(p[i]*math.log(lookup[i]/p[i]) for i in ix)
    need(abs(H-between-within)<=EPS,'entropy partition')
    ties=[]
    for _,run in groupby(sorted(ix,key=actual.__getitem__),key=actual.__getitem__):
        at=list(run)
        if any(rows[j]!=rows[at[0]] for j in at):
            ties.append(at)
    norm=math.hypot(*g[a])
    if len(groups)==1:
        need(norm<=EPS,'one-class derivative')
        norm=0.
    return dict(K=len(ix),G=len(groups),groups=groups,prob=m,selected=a,classSize=len(selected),
        multiSlots=len(ix)-len(singles),mass=1-math.fsum(p[j] for j in singles),H=H,Hclass=between,
        Hwithin=within,sameScoreOtherInput=sorted(ties),gradL2=norm,
        gradFlag='zero' if norm==0 else 'near' if norm<=NEAR else 'nonzero',maxWithinGradAbs=delta)
