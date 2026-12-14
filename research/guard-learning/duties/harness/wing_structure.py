"""Static two-bit role policies. Isolated worker has stdin/stdout only."""
from hashlib import sha256
from itertools import product
import json
import sys

API = 'crew-wing/2:2*b+d'
ROLES = ['outpost','hunter']
OLD = ('00','01','10','11')
FOUR = tuple(''.join(z) for z in product('01',repeat=4))
SPACE = tuple(a+'/'+b for a,b in product(FOUR,repeat=2))
PARENT = '37219e4a1e5479487daf01f2dd40892e6db7031fd0f7511921c6955251476556'


def need(test,why):
    if not test:
        raise ValueError(why)


def encode(o):
    return (json.dumps(o,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()


def key(o):
    return sha256(encode(o)).hexdigest()


def expand(pair):
    need(len(pair)==2 and all(s in OLD for s in pair),'legacy tables')
    return [''.join(c*2 for c in table) for table in pair]


def move(table,fallback,b,d=None):
    """Exactly one role receives its own observation. 0 keeps station, 1 assigns patrol."""
    need(type(b) is int and b in (0,1) and (d is None or type(d) is int and d in (0,1)),'input')
    return fallback[b] if d is None else table[2*b+d]


def choose(pair,fallback,views):
    need(len(views)==2,'two private inputs')
    return ''.join(move(pair[j],fallback[j],*views[j]) for j in range(2))


def support(views):
    counts = [[0]*4 for _ in ROLES]
    for row in views:
        for j,(b,d) in enumerate(row):
            need(b in (0,1) and d in (0,1),'invalid cell')
            counts[j][2*b+d]+=1
    return counts


def score_all(batch,previous=None):
    # Full import supplies old totals for exactly the 16 embedded points.
    scores = {} if previous is None else {'/'.join(expand(name.split('/'))):v for name,v in previous.items()}
    retained = len(scores)
    for name in SPACE:
        if name in scores:
            continue
        pair = name.split('/')
        z = [0]*4
        for views,arms in batch:
            arm = choose(pair,(None,None),views)
            for i,v in enumerate(arms[arm]):
                z[i] += v
        scores[name] = z
    return dict(scores=scores,reused=retained*len(batch),calculated=(256-retained)*len(batch))


def freeze(method,tables,base,source,prior):
    return dict(api=API,roles=ROLES,method=method,tables=tables,fallback=base,source=source,parent=prior)


def migration(batch,cp,digest):
    need(key(cp)==digest and len(batch)==24,'native parent')
    w = cp['weights']
    links = {'/'.join(expand(k.split('/'))):k for k in w['scores']}
    need(len(links)==16 and cp['line']=='native' and cp['generation']==0,'parent space')
    m = freeze('native',expand(w['tables']),w['tables'],key(batch),digest)
    for expanded,original in links.items():
        for pair in product(product((0,1),(0,1,None)),repeat=2):
            need(choose(expanded.split('/'),original.split('/'),pair)==
                 ''.join(t[obs[0]] for t,obs in zip(original.split('/'),pair)),'embedding')
    return dict(model=m,identity=key(m),links=links,**score_all(batch,w['scores']))


def fit(batch):
    need(len(batch)==12,'training fold')
    for views,arms in batch:
        need(len(views)==2 and all(len(v)==2 for v in views) and set(arms)==set(OLD)
             and all(len(t)==4 and all(type(z) is int for z in t) for t in arms.values()),'fold schema')
    coverage = support([v for v,_ in batch])
    out = score_all(batch)
    scores = out['scores']
    names = list(product(OLD,repeat=2))
    def metric(vals):
        return tuple(-v for v in vals)
    s = list(min(names,key=lambda pair:(metric(scores['/'.join(expand(pair))]),pair)))
    initial = expand(s)
    def diff(name):
        return [(j,k) for j,tab in enumerate(name.split('/')) for k in range(4) if initial[j][k]!=tab[k]]
    allowed = [name for name in SPACE if all(coverage[j][k] for j,k in diff(name))]
    e = min(allowed,key=lambda name:(metric(scores[name]),len(diff(name)),name))
    base = freeze('S',initial,s,key(batch),None)
    extra = freeze('E',e.split('/'),s,key(batch),key(base))
    return dict(out,models=[base,extra],support=coverage,allowed=len(allowed),distance=len(diff(e)))


def predict(models,ids,views):
    need(len(views)==12 and list(map(key,models))==ids and len(ids)==2,'model identity')
    s,e = models
    need(s['method']=='S' and e['method']=='E' and s['parent'] is None and e['parent']==ids[0]
         and e['source']==s['source'] and all(t['roles']==ROLES and t['api']==API for t in models)
         and s['tables']==expand(s['fallback']) and s['fallback']==e['fallback'],'wrong model binding')
    need(all(len(v)==2 and all(len(z)==2 and z[1] is not None for z in v) for v in views),'mapping')
    return dict(ids=ids,inputs=key(views),actions=[[choose(m['tables'],m['fallback'],v) for m in models]
                                                for v in views])


def deploy(model,pin):
    need(key(model)==pin and model['api']==API and model['roles']==ROLES and model['method']=='native'
         and model['tables']==expand(model['fallback']),'native model')
    return [choose(model['tables'],model['fallback'],obs)
            for obs in product(product((0,1),(0,1,None)),repeat=2)]


def worker():
    def restrict(event,args):
        if event in ('open','subprocess.Popen','socket.connect','os.system'):
            raise RuntimeError('stdin only')
    sys.addaudithook(restrict)
    job = json.load(sys.stdin)
    cmd = job.pop('op')
    if cmd=='migrate':
        need(job['digest']==PARENT,'wrong parent')
    elif cmd=='synthetic':
        need(job['cp'].get('synthetic') is True,'fixtures only')
    funcs = dict(fit=fit,predict=predict,migrate=migration,synthetic=migration,deploy=deploy)
    sys.stdout.buffer.write(encode(funcs[cmd](**job)))


if __name__=='__main__':
    worker()
