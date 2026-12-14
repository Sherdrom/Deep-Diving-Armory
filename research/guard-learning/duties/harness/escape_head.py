"""An offline variable-length residual action head for room-duel/1 only."""
from math import exp,fsum,isfinite,tanh
from random import Random

from harness import patrol_duel as duel
from harness.duel_generation import encode,digest

API='room-duel/1:runner-residual-tanh/1'
PARENT='640f6554250666617bb66779e4aef93baab9e5b26658109b76e020ce654b94c5'
FIELDS=['collision_fraction','goal_progress','prior_visits_over_12','degree_ratio',
        'exit','visible','visible_gap_over_3','remaining_over_12']
WIDTH=8
RATE=0.6
STEP=len(FIELDS)+1
OFFSET=WIDTH*STEP
SIZE=OFFSET+WIDTH
SPEC=dict(task=duel.RULES,version=API,side='runners',parent=PARENT,columns=FIELDS,
          network=[8,WIDTH,1],hidden='tanh',skip='avoid/1:dense-rank*-0.5',
          order='View.legal',greedy='exact max then private draw')


def require(ok,why):
    if not ok:
        raise ValueError(why)


def sha(x):
    return digest(encode(x))


def initial(seed):
    rng=Random(f'{seed}/room-duel/init')
    w=[]
    for _ in range(WIDTH):
        w.extend([rng.uniform(-0.8,0.8) for _ in FIELDS]+[rng.uniform(-0.1,0.1)])
    return w+[0.0]*WIDTH


def features(board,v):
    require(type(board) is duel.Board and type(v) is duel.View and 1<=len(v.trail)<=12
            and board.links[v.trail[-1]]==v.legal,'wrong task or observation')
    here=v.trail[-1]
    moves=() if v.visible is None else board.links[v.visible]
    keys,rows=[],[]
    for dest in v.legal:
        hits=sum(dest==other or (dest==v.visible and other==here) for other in moves)
        dist=board.distance[dest][v.exit]
        visits=v.trail.count(dest)
        degree=len(board.links[dest])
        keys.append((hits,dist,visits))
        rows.append([hits/max(1,len(moves)),board.distance[here][v.exit]-dist,visits/12,
                     degree/(degree+1),int(dest==v.exit),int(v.visible is not None),
                     board.distance[dest].get(v.visible,0)/3,(13-len(v.trail))/12,1.0])
    order=sorted(set(keys))
    return rows,[-0.5*order.index(k) for k in keys]


def forward(w,board,v):
    x,bias=features(board,v)
    h=[[tanh(fsum(w[j+k]*a for k,a in enumerate(row))) for j in range(0,OFFSET,STEP)] for row in x]
    logits=[s+fsum(a*b for a,b in zip(row,w[OFFSET:])) for s,row in zip(bias,h)]
    top=max(logits)
    z=[exp(v-top) for v in logits]
    den=fsum(z)
    return logits,[p/den for p in z],x,h


def backward(w,cache,k):
    """d log pi(k) / dw. A single legal move has zero gradient."""
    _,probs,x,h=cache
    grad=[0.0]*SIZE
    for i,p in enumerate(probs):
        delta=int(i==k)-p
        for u,a in enumerate(h[i]):
            grad[OFFSET+u]+=delta*a
            d=delta*w[OFFSET+u]*(1-a*a)
            for j,v in enumerate(x[i]):
                grad[u*STEP+j]+=d*v
    return grad


def action(v,draw,cache,sample):
    scores,p,_,_=cache
    if not sample:
        return duel._best(v.legal,draw,dict(zip(v.legal,(-x for x in scores))).__getitem__)
    total=0.
    for move,prob in zip(v.legal,p):
        total+=prob
        if draw<total:
            return move
    return v.legal[-1]


def actor(w,*,sample=False,steps=None,gradients=None):
    require(len(w)==SIZE and all(type(x) is float and isfinite(x) for x in w),'bad parameters')
    def choose(board,v,draw):
        cache=forward(w,board,v)
        dest=action(v,draw,cache,sample)
        if steps is not None:
            steps.append(cache[0])
        if gradients is not None:
            require(sample,'greedy update')
            gradients.append(backward(w,cache,v.legal.index(dest)))
        return dest
    return duel.Policy(API,choose)


def checkpoint(name,seed,w,source):
    actor(w)
    return dict(contract=SPEC,name=name,seed=seed,weights=w,updates=8,training=source)


def restore(model,expected,name,seed,steps=None):
    require(sha(model)==expected and set(model)=={'contract','name','seed','weights','updates','training'}
            and model['contract']==SPEC and model['name']==name and model['seed']==seed
            and model['updates']==8 and len(model['training'])==64,'checkpoint identity')
    return actor(model['weights'],steps=steps)
