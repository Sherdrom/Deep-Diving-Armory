"""Opt-in CPU residual on a frozen six-column policy. No launcher or checkpoint publication."""
import copy
import json
import math
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'policy110'))
import head

FEATURE = 'route-reach6/1'
SCHEMA = 'frozen-six-plus-context/1'
LIMIT = 32
require = head.need


def _size(n):
    require(type(n) is int and 1 <= n <= LIMIT, 'hidden width')
    return n


def _row(i):
    # Each new neuron has its own deterministic row. A larger layer shares
    # the original prefix. The last coefficient is the bias.
    return [head.unit('route-reach6/1/hidden',8*i+j)-.5 for j in range(8)]


def _blank(n):
    return [v for i in range(_size(n)) for v in _row(i)]+[0.]*n


def attach(parent, pin, width=8):
    """Copy the original snapshot verbatim, including its optimizer, lineage and cursor."""
    head.restore(parent,pin)
    return dict(schema=SCHEMA,feature=FEATURE,base=copy.deepcopy(parent),anchor=pin,
                width=width,theta=_blank(width),velocity=[0.]*(9*width),
                updates=0,previous=None)


def validate(branch):
    require(type(branch) is dict and set(branch)==set(
        'schema feature base anchor width theta velocity updates previous'.split())
        and branch['schema']==SCHEMA and branch['feature']==FEATURE,'branch schema')
    n=_size(branch['width'])
    head.restore(branch['base'],branch['anchor'])
    count=branch['updates']
    require(type(count) is int and 0<=count<2**31 and
            (branch['previous'] is None or head.valid_sha(branch['previous'])),'branch history')
    for k in ('theta','velocity'):
        values=branch[k]
        require(type(values) is list and len(values)==9*n and
                all(head.real(x) and abs(x)<=(4 if k=='theta' else 1e6) for x in values),'branch tensor')
    if count==0:
        require(branch['theta']==_blank(n) and not any(branch['velocity']),'initial extension')
    else:
        require(branch['previous'] is not None,'missing branch parent')
    return n


def restore(data,pin,anchor):
    require(head.valid_sha(pin) and head.sha(data)==pin,'extension digest')
    b=json.loads(data,object_pairs_hook=head.strict)
    validate(b)
    require(head.encode(b)==data and b['anchor']==anchor,'extension parent')
    return b


def widen(b,width):
    """Append hidden units without changing old units, outputs or optimizer slots."""
    n=validate(b)
    gap=_size(width)-n
    require(gap>0,'can only widen')
    child=copy.deepcopy(b)
    child.update(width=width,previous=head.digest(b))
    for name in ('theta','velocity'):
        terms=b[name]
        extra=([v for i in range(n,width) for v in _row(i)] if name=='theta'
               else [0.]*(8*gap))
        child[name]=terms[:8*n]+extra+terms[8*n:]+[0.]*gap
    validate(child)
    return child


def evaluate(b,rows,mask,reach):
    """One optional scalar per candidate. No graph, room ID, label or new draw is accepted."""
    n=validate(b)
    scores,p,best,_=head.forward(b['base']['model'],rows,mask)
    if reach is None:
        return scores,p,best,None
    require(type(reach) is list and len(reach)==len(rows) and
            all(head.real(v) and 0<v<=1 for v in reach),'reach column')
    w=b['theta']
    hidden=[]
    for x,v in zip(rows,reach):
        features=x+[v]
        hidden.append([math.tanh(head.linear(w[i:i+7],features)+w[i+7]) for i in range(0,8*n,8)])
    if any(w[8*n:]):
        output=w[8*n:]
        scores=[s+head.linear(output,h) for s,h in zip(scores,hidden)]
        best=max((i for i,ok in enumerate(mask) if ok),key=scores.__getitem__,default=-1)
        mass=[math.exp(s-scores[best]) if ok else 0. for s,ok in zip(scores,mask)]
        total=math.fsum(mass)
        p=[q/total for q in mass]
    return scores,p,best,hidden


def log_gradient(b,rows,mask,reach,chosen):
    """Gradient of log p(chosen), restricted to extension parameters."""
    _,p,_,h=evaluate(b,rows,mask,reach)
    require(type(chosen) is int and 0<=chosen<len(rows) and mask[chosen],'illegal choice')
    if h is None or sum(mask)==1:
        return None
    n=b['width']
    out=b['theta'][8*n:]
    g=[0.]*(9*n)
    for i,(r,z) in enumerate(zip(rows,h)):
        c=(i==chosen)-p[i]
        for j,y in enumerate(z):
            g[8*n+j]+=c*y
            a=c*out[j]*(1.-y*y)
            for k,v in enumerate(r+[reach[i],1.]):
                g[8*j+k]+=a*v
    return g


def apply_gradient(b,gradient,*,rate,momentum):
    """Pure branch arithmetic only. A missing signal must not advance momentum."""
    n=validate(b)
    require(head.real(rate) and 0<rate<=1 and head.real(momentum) and 0<=momentum<1,'step size')
    child=copy.deepcopy(b)
    if gradient is None:
        return child
    require(type(gradient) is list and len(gradient)==9*n and all(map(head.real,gradient)),'gradient')
    velocity=[momentum*v+g for v,g in zip(b['velocity'],gradient)]
    child.update(previous=head.digest(b),updates=b['updates']+1,velocity=velocity,
                 theta=[x+rate*v for x,v in zip(b['theta'],velocity)])
    validate(child)
    return child
