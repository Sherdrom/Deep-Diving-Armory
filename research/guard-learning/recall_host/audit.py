"""Read-only scalar reconstruction of the retained BCL vectors. No compiler, process or torch."""
from hashlib import sha256
from itertools import zip_longest
from pathlib import Path
import json
import math
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
TOL=2e-11


def need(ok,name):
    if not ok:
        raise ValueError(name)


def dense(rows,x,activation=math.tanh):
    return [activation(math.fsum([row[-1]]+[a*b for a,b in zip(row,x)])) for row in rows]


def trace(inp,old,used,weights):
    g1,g2,delta=weights
    def layer(k,v):
        return dense(g1[k],v,lambda x:x) if k in ('value','score','neighbor1') else dense(g1[k],v)
    x,links,here,keep=(inp[k] for k in ('x','links','at','keep'))
    region=[i for i,v in enumerate(x) if v[6] or v[8]]
    def mean(a,indices):
        return [math.fsum(a[i][j] for i in indices)/max(1,len(indices)) for j in range(len(a[0]))]
    def pool(a):
        return a[here]+mean(a,region)+(a[keep] if keep is not None else [0.]*len(a[0]))
    def neighbors(k,a):
        return [layer(k,v+mean(a,links[i])) for i,v in enumerate(a)]
    e=layer('encoder2',layer('encoder1',inp['scene']+pool(x)+inp['extra']))
    z,r=[dense(g1[k],e+old,lambda t:.5+.5*math.tanh(t/2)) for k in ('update','reset')]
    candidate=layer('proposal',e+[a*b for a,b in zip(r,old)])
    h=[(1-b)*a+b*c for a,b,c in zip(old,z,candidate)]
    u=neighbors('neighbor1',[v+layer('graphContext',e) for v in x])
    add=[[a*row[0]+b*row[1] for a,b in delta] for row in used]
    first=[[math.tanh(a+b) for a,b in zip(v,m)] for v,m in zip(u,add)]
    g=neighbors('neighbor2',first)
    f=layer('fusion',h+pool(g))
    scores=[layer('score',layer('actor',f+t+v+[v[9],(1-v[9])*v[10]]))[0] for t,v in zip(g,x)]
    value=layer('value',layer('critic',f))[0]
    modules=[]
    for p in inp['probes']:
        item=dict(node=p['node'])
        for name,v in zip(('space','cooperation','state','interaction'),p['local']):
            head=g2[name]
            hidden=dense(head['hidden'],f+g[p['node']]+v)
            item[name]=dense(head['score'],hidden,lambda q:q)[0]
        modules.append(item)
    return dict(encoded=e,after=h,u=u,addition=add,first=first,nodes=g,fused=f,value=value,
                scores=scores,modules=modules)


def error(a,b):
    if type(b) is list:
        need(type(a) is list and len(a)==len(b),'shape')
        return max((error(u,v) for u,v in zip(a,b)),default=0.)
    if type(b) is dict:
        need(type(a) is dict and set(a)==set(b) and a['node']==b['node'],'module binding')
        return max(error(a[k],v) for k,v in b.items())
    need(type(a) in (float,int) and math.isfinite(a) and abs(a-b)<=TOL,'numeric mismatch')
    return abs(a-b)


def audit(folder):
    receipt=json.loads((folder/'receipt.json').read_bytes())
    for name in ('input.jsonl','vectors.jsonl','pairs.json','cases.json','build.json'):
        need(sha256((folder/name).read_bytes()).hexdigest()==receipt['files'][name],name)
    weights=[]
    for folder_name,key,pin in [
        ('intent_graph','layers','2bec95e1b172dfed03bc45cfe7858a90d8e2e991ee47c984982516fa40942688'),
        ('intent_modules','heads','4acbf74c773db8e8d4ba714ff9591a1dda07e6ba5201a6d139002bdf060e76fd'),
        ('intent_recall','projection','f0f2230c4ffe9fcbf96063cf0ffbb09a560bbe155300b692a95dd6ec87b66b9f')]:
        blob=(ROOT/folder_name/'model.json').read_bytes()
        need(sha256(blob).hexdigest()==pin,'model')
        weights.append(json.loads(blob)[key])
    states={}
    retired=set()
    worst={}
    n=0
    with (folder/'input.jsonl').open() as a,(folder/'vectors.jsonl').open() as b:
        for i,j in zip_longest(a,b):
            inp,y=json.loads(i),json.loads(j)
            scope=tuple(inp['scope'])
            need(scope==tuple(y['scope']) and scope not in retired,'owner')
            if inp.get('op')=='release':
                need(y['released'] and scope in states,'release')
                del states[scope]
                retired.add(scope)
                continue
            n+=1
            old,records=states.get(scope,([0.]*64,{}))
            now=inp['now']
            cue=inp['signal']
            pending={}
            rows=[]
            allowed={k for k,ok in zip(inp['legal'],inp['mask']) if ok and k!=inp['keep']}
            free=not any(inp['scene'][q] for q in (0,8,10)) and len(allowed)>=2
            used=[]
            readable=[]
            for k,room in enumerate(inp['ids']):
                visit=inp['own'][k]
                def fresh(age):
                    return k!=inp['at'] and 0<=age<4 and (visit is None or visit>age+1e-5)
                row=[0.,0.]
                current=cue and cue['goal']==room
                if room in records and fresh(now-records[room][0]):
                    t,covered=pending[room]=records[room]
                    if not current or cue['age']>=4:
                        row[0]=1-(now-t)/4
                        row[1]=row[0] if covered else 0.
                if current and cue['confirmed'] and fresh(cue['age']):
                    t=now-cue['age']
                    if room not in pending or t>pending[room][0]+1e-5:
                        pending[room]=(t,cue['covered'])
                rows.append(row)
                v=inp['x'][k]
                take=free and k in allowed and not v[8] and v[6]>=1/6 and not (v[5] and v[4]<1)
                readable.append(inp['mode']=='raw' or (inp['mode']=='guarded' and take))
                used.append(row if readable[-1] else [0.,0.])
            need((y['mode'],y['ids'],y['commit'],y['hasDomain'])==(inp['mode'],inp['ids'],inp['commit'],True) and
                 (y['rows'],y['used'],y['readable'])==(rows,used,readable),'personal input')
            out=trace(inp,old,used,weights)
            for name,t in out.items():
                worst[name]=max(worst.get(name,0.),error(y[name],t))
            order=([inp['keep']] if inp['keep'] is not None else [])+[v for v in inp['legal'] if v in allowed]
            need(max(order,key=out['scores'].__getitem__,default=None)==y['choice'],'selected index')
            if inp['commit']:
                states[scope]=(out['after'],pending)
    need(not states and n>0 and retired,'unclosed sequence')
    return dict(schema='offline-recall-scalar/1',observations=n,released=len(retired),maximum=worst,
                receipt=sha256((folder/'receipt.json').read_bytes()).hexdigest())


if __name__=='__main__':
    print(json.dumps(audit(Path(sys.argv[1])),sort_keys=True,separators=(',',':')))
