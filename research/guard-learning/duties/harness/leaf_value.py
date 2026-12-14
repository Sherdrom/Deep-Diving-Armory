"""Offline continuation values for the frozen two-ply seeker. No league writes."""
from collections import Counter
from math import fsum, isfinite, sqrt
from pathlib import Path
from zipfile import ZipFile
import json
import os
import subprocess
import sys

from harness import lookahead as q
from harness.lookahead import a, d, h, l, m, RUN, SEEK, ROLES, digest, encode, read, require, sha

ARCHIVE = '6620bf6817a2941cf05aff3da8f1f0e7cefbcd85d576d3f44d23eab7a893d258'
SEAL = '9c2cf3070c055190c676d7b465be3ce602129966269f9a52e0013b7cc5c23219'
MODEL = 'e3bb1bebac904fd322c2b39cbbe75880270249812126912313f85cdf93eef350'
PRIOR = '6c7928e93d92bc54ef3dcc1d7edc3c85a29e1ac026fa63e236b51f49e72a9631'
API = 'room-duel/1:visible-expectation/1:leaf-value/1'
ARMS = ('A','Q2','QK','QV')
FIELDS = ('remaining','own_exit','own_degree','on_exit','visible',
          'other_exit','gap','other_degree','other_exit_minus_own')
RIDGE = .01
CODE = digest(Path(__file__).read_bytes())


def origin(paths):
    require(len(paths)==17 and digest(paths[-1].read_bytes())==ARCHIVE, 'Wrong source archive')
    src,prior,blocked,bank,_ = q.origin(paths[:-1])
    # Only the archived protocol, frozen objects and ledgers. No old test rows or reports.
    with ZipFile(paths[-1]) as z:
        seal = z.read('sealed.sha256')
        require(digest(seal)==SEAL, 'Lookahead seal')
        for line in seal.decode().splitlines():
            key,name = line.split()
            require(digest(z.read(name))==key, 'Broken source seal')
        d.c.sources(z.read('source.sha256'))
        old = json.loads(z.read('plan.json'))
        require(sha(old)==q.PLAN and old['source']==src, 'Broken source lineage')
        def get(name):
            data = z.read('experiment/main/'+name+'.json')
            require(data==z.read('experiment/replay/'+name+'.json'), 'Source replica')
            return json.loads(data)
        frozen = get('frozen')
        q.reload_model(frozen,src,MODEL)
        prior = l.extend(prior,old['graphs'])
        blocked = l.extend(blocked,old['graphs'])
        require(bank==get('seats') and sha(bank)==src['bank'] and prior==get('retired')
                and sha(prior)==PRIOR and len(prior)==992, 'Identity or retirement drift')
        require(all(get(k)==src[k] for k in ('reserved','unused')) and
                len(blocked)==len(set(blocked.values()))==1088, 'Bad exclusions')
    meta = dict(archive=ARCHIVE,seal=SEAL,plan=q.PLAN,model=MODEL,prior=PRIOR,
                lineage=src,blocked=sha(blocked))
    return meta,prior,blocked,bank,frozen


def features(b,v):
    s,r,g = v.trail[-1],v.visible,v.exit
    dist = b.distance[s][g]
    common = (a.duel.TURNS+1-len(v.trail),dist,len(v.legal),int(s==g),int(r is not None))
    if r is None:
        return common+(0,0,0,0)
    other = b.distance[r][g]
    return common+(other,b.distance[s][r],len(b.links[r]),other-dist)


def samples(rows,graphs):
    boards = [a.sg.board(g['n'],g['edges']) for g in graphs]
    out = []
    for index,row in enumerate(rows):
        require(row['arm']=='Q2', 'Wrong sampling policy')
        score,path = row['game']
        j = row['j']
        b = boards[j]
        goal = graphs[j]['starts'][row['opening']][2]
        trail = (path[0][0],)
        for t,(s,r) in enumerate(path[1:-1],1):
            trail += (s,)
            x = features(b,a.duel.observe(b,trail,r,goal))
            out.append(dict(row=index,elapsed=t,x=x,y=score,weight=1/(len(path)-2)))
    require(out, 'No continuation samples')
    return out


def standardized(x,model):
    return [(v-mu)/sd if sd else 0. for v,mu,sd in zip(x,model['mean'],model['sd'])]


def fit(data):
    """Solve the centered normal equations with a free intercept by Cholesky."""
    require(data, 'No continuation samples')
    w = [r['weight'] for r in data]
    total = fsum(w)
    def avg(seq):
        return fsum(t*v for t,v in zip(w,seq))/total
    cols = list(zip(*(r['x'] for r in data)))
    mu = [avg(col) if min(col)!=max(col) else float(col[0]) for col in cols]
    sd = [sqrt(avg((v-mu[j])**2 for v in col)) for j,col in enumerate(cols)]
    k = avg(r['y'] for r in data)
    model = dict(mean=mu,sd=sd,K=k)
    z = list(zip(*(standardized(r['x'],model) for r in data)))
    n = len(FIELDS)
    L = [[0.]*n for _ in range(n)]
    y = []
    for i in range(n):
        for j in range(i+1):
            v = avg(x*t for x,t in zip(z[i],z[j])) + RIDGE*(i==j)
            v -= fsum(L[i][r]*L[j][r] for r in range(j))
            L[i][j] = sqrt(v) if i==j else v/L[j][j]
        rhs = avg(v*(r['y']-k) for v,r in zip(z[i],data))
        y.append((rhs-fsum(L[i][j]*y[j] for j in range(i)))/L[i][i])
    beta = [0.]*n
    for i in reversed(range(n)):
        beta[i] = (y[i]-fsum(L[j][i]*beta[j] for j in range(i+1,n)))/L[i][i]
    return dict(**model,intercept=k,beta=beta)


def predict(model,x):
    v = model['intercept']+fsum(b*t for b,t in zip(model['beta'],standardized(x,model)))
    require(isfinite(v), 'Nonfinite continuation')
    return min(1.,max(-1.,v))


def mse(rows,data,model):
    games = len({r['row'] for r in data})
    require(games>0 and abs(fsum(r['weight'] for r in data)-games)<1e-9, 'Wrong game weights')
    def loss(fn):
        return fsum(r['weight']*(r['y']-fn(r['x']))**2 for r in data)/games
    return dict(games=games,empty=len(rows)-games,views=len(data),visible=sum(r['x'][4] for r in data),
                K=loss(lambda x:model['K']),V=loss(lambda x:predict(model,x)))


def values(b,v,theta,leaf,count,depth=2):
    """The second action can depend on the first joint move but not the second runner move."""
    s,r = v.trail[-1],v.visible
    moves = b.links[r]
    probs = q.q.u.probabilities(theta,q.features(b,v))
    count['root_pairs' if depth==2 else 'future_pairs'] += len(v.legal)*len(moves)
    def branch(i,j):
        if q.hit(s,r,i,j):
            return 1
        if j==v.exit:
            return -1
        if len(v.trail)==a.duel.TURNS:
            return 0
        nxt = a.duel.observe(b,v.trail+(i,),j,v.exit)
        if depth==2 and nxt.visible is not None:
            count['continuations'] += 1
            return max(values(b,nxt,theta,leaf,count,1))
        count['hidden_cut' if depth==2 else 'depth_cut'] += 1
        return leaf(b,nxt)
    return [fsum(p*branch(i,j) for p,j in zip(probs,moves)) for i in v.legal]


def planner(base,theta,tag,model,count):
    if tag=='Q2':
        return q.planner(base,theta,2,count)
    require(tag in ('QK','QV'), 'Unknown planner')
    def leaf(b,v):
        return model['K'] if tag=='QK' else predict(model,features(b,v))
    def choose(b,v,draw):
        original = base.choose(b,v,draw)
        count['moves'] += 1
        if v.visible is None:
            count['hidden'] += 1
            return original
        count['visible'] += 1
        action = q.tie(v.legal,values(b,v,theta,leaf,count),original,draw)
        count['changed_from_A'] += action!=original
        return action
    return a.duel.Policy(API+'/'+tag,choose)


PLAN = '2533cc9ac1fdacf5800a76b9f612c660ec4c79ad8f2756046beb9ba2ab7019e6'


def sealed(root,key):
    seal = (root/'sealed.sha256').read_bytes()
    require(digest(seal)==key, 'Broken seal')
    for line in seal.decode().splitlines():
        checksum,name = line.split()
        require(digest((root/name).read_bytes())==checksum, 'Changed design')
    d.c.sources((root/'source.sha256').read_bytes())
    plan = read(root/'plan.json')
    require(sha(plan)==PLAN and plan['protocol']==digest((root/'protocol.md').read_bytes())
            and plan['attempts']<=256 and tuple(plan['arms'])==ARMS and plan['interface']==API
            and tuple(plan['fields'])==FIELDS and plan['ridge']==RIDGE and plan['tolerance']==q.TOL
            and plan['bootstrap']==68025 and plan['draws']==sha(m.draws(68025)), 'Bad plan')
    return plan


def freeze(model,rows,data):
    obj = dict(value=model,training=sha(rows),samples=sha(data),spec=PLAN,code=CODE,
               parent=MODEL,api=API,fields=list(FIELDS),ridge=RIDGE)
    return dict(model=obj,id=sha(obj))


def reload_value(receipt,key,rows,data):
    model = receipt['model']['value']
    require(key==receipt['id'] and encode(receipt)==encode(freeze(model,rows,data)), 'Bad value identity')
    require(all(len(model[k])==len(FIELDS) for k in ('mean','sd','beta')) and min(model['sd'])>=0
            and all(map(isfinite,model['mean']+model['sd']+model['beta']+[model['intercept'],model['K']]))
            and -1<=model['K']==model['intercept']<=1, 'Invalid parameters')
    return model


def slots(plan,stage):
    for j,g in enumerate(plan['jobs'][stage]):
        b = a.sg.board(g['n'],g['edges'])
        require(g['n']==32+j%16 and g['name']==f"r68/{stage}/{g['family']}/{g['n']}"
                and 0<=g['attempt']<4, 'Bad graph cell')
        starts = a.duel.openings(b,'68011/'+g['name'],2)
        require(g['starts']==list(map(list,starts)) and len({tuple(sorted(s[:2])) for s in starts})==2,
                'Bad openings')
        for i,start in enumerate(starts):
            for k in range(2):
                stream = g['streams'][i][k]
                require(stream==f'68013/{stage}/{j}/{i}/{k}', 'Wrong stream')
                yield j,i,b,start,stream


def batch(plan,folder,stage,make,model=None):
    source = plan['source']['lineage']
    bank = read(folder/'seats.json')
    require(sha(bank)==source['bank'], 'Changed seats')
    theta = q.reload_model(read(folder/'predictor.json'),source,MODEL)
    base = q.q.player(bank,SEEK,source['A'])
    train = stage=='train'
    require(train==(model is None), 'Stage leakage')
    foes = {k:q.q.player(bank,RUN,source['ids'][k]) for k in (ROLES[:2] if train else ROLES)}
    work = {}
    def cases():
        work.clear()
        policies = {}
        for tag in (('Q2',) if train else ARMS):
            if tag=='A':
                policies[tag] = base
            else:
                work[tag] = Counter()
                policies[tag] = planner(base,theta,tag,model,work[tag])
        for j,i,b,start,stream in slots(plan,stage):
            for role,opp in foes.items():
                for tag,actor in policies.items():
                    info = dict(j=j,opening=i,stream=stream,role=role,foe=source['ids'][role],arm=tag)
                    yield info,(b,start,actor,opp,stream)
    rows,actions = h.records(folder/(stage+'.jsonl'),cases,256 if train else 1536,make)
    h.artifact(folder,stage+'-counts.json',dict(actions=actions,work=work),make)
    return rows


def distances(data,graphs,tag):
    boards = [a.sg.board(g['n'],g['edges']) for g in graphs]
    out = {k:Counter() for k in ('farther','equal','closer','same_trace')}
    for j,i,role,games in data:
        (x,s),(y,t) = games['A'],games[tag]
        goal = graphs[j]['starts'][i][2]
        dist = boards[j].distance[goal]
        kind = 'same_trace'
        for (u,_),(v,_) in zip(s,t):
            if u!=v:
                kind = 'farther' if dist[u]>dist[v] else 'closer' if dist[u]<dist[v] else 'equal'
                break
        require(kind!='same_trace' or s==t, 'Unpaired runner')
        row = out[kind]
        row['n'] += 1
        row['net'] += y-x
        row['better' if y>x else 'worse' if y<x else 'same'] += 1
    return out


def assess(plan,folder):
    rows = d.log_rows(folder/'test.jsonl')
    graphs = plan['jobs']['test']
    data = []
    for ix in range(0,len(rows),4):
        group = rows[ix:ix+4]
        head = group[0]
        require(tuple(t['arm'] for t in group)==ARMS and all(len({t[k] for t in group})==1
                for k in ('j','opening','stream','role','foe')), 'Bad pairing')
        data.append((head['j'],head['opening'],head['role'],{t['arm']:t['game'] for t in group}))
    reports = {}
    draws = m.draws(plan['bootstrap'])
    for i,after in enumerate(ARMS):
        for before in ARMS[:i]:
            groups = {k:[] for k in ('total',*a.sg.FAMILIES,*ROLES)}
            blocks = [0]*32
            for j,_,role,games in data:
                x,y = games[before],games[after]
                blocks[j] += y[0]-x[0]
                for k in ('total',graphs[j]['family'],role):
                    groups[k].append((j,x,y))
            require([len(v) for v in groups.values()]==[384,192,192,128,128,128], 'Wrong denominators')
            scores = {k:q.compare(v) for k,v in groups.items()}
            boot = sorted(sum(blocks[j] for j in ix) for ix in draws)
            reports[after+'-'+before] = dict(scores=scores,blocks=blocks,interval=[boot[k]/384 for k in (99,3899)])
    main = l.gates(reports['QV-Q2'])
    del main['opponents']
    extra = reports['QV-QK']['interval'][0]>0
    gates = l.gates(reports['QV-A'])
    model = read(folder/'value.json')['model']['value']
    test = [r for r in rows if r['arm']=='Q2']
    return dict(contrasts=reports,primary=main,improves=all(main.values()),extra_interval=extra,
                state_benefit=extra and all(main.values()),gates=gates,challenge=all(gates.values()),
                loss=mse(test,samples(test,graphs),model),
                distance={tag:distances(data,graphs,tag) for tag in ('Q2','QV')})


def worker(plan,folder,key,make):
    rows = d.log_rows(folder/'train.jsonl')
    data = read(folder/'samples.json')
    require(len(rows)==256 and all(r['arm']=='Q2' and r['role'] in ROLES[:2] for r in rows),
            'Bad training roster')
    model = reload_value(read(folder/'value.json'),key,rows,data)
    batch(plan,folder,'test',make,model)


def run(root,key,paths,make):
    plan = sealed(root,key)
    src,prior,blocked,bank,predictor = origin(paths)
    require(src==plan['source'] and len({r[-1] for k in plan['jobs'] for r in slots(plan,k)})==256,
            'Source or stream mismatch')
    original = prior
    for stage in ('train','test'):
        blocked = l.extend(blocked,plan['jobs'][stage])
        prior = l.extend(prior,plan['jobs'][stage])
    dest = root/'experiment'
    if make:
        dest.mkdir()
    main,replay = tracks = [dest/k for k in ('main','replay')]
    for folder in tracks:
        if make:
            folder.mkdir()
        for name,obj in [('seats',bank),('predictor',predictor),('reserved',src['lineage']['reserved']),
                         ('unused',src['lineage']['unused'])]:
            h.artifact(folder,name+'.json',obj,make)
        rows = batch(plan,folder,'train',make)
        data = samples(rows,plan['jobs']['train'])
        h.artifact(folder,'samples.json',data,make)
        model = fit(data)
        receipt = freeze(model,rows,data)
        h.artifact(folder,'value.json',receipt,make)
        h.artifact(folder,'training.json',mse(rows,data,model),make)
    require(l.files(main)==l.files(replay), 'Frozen tracks differ')
    for folder in tracks:
        pid = subprocess.check_output([sys.executable,'-B','-m','harness.leaf_value',
                                       'evaluate' if make else 'audit',str(root),key,folder.name,
                                       receipt['id']],text=True)
        require(int(pid)!=os.getpid(), 'Not reloaded')
        if make:
            l.write(dest,folder.name+'-process.json',dict(parent=os.getpid(),worker=int(pid)))
        h.artifact(folder,'retired.json',prior,make)
        h.artifact(folder,'delta.json',{k:v for k,v in prior.items() if k not in original},make)
    require(l.files(main)==l.files(replay) and all(p.read_bytes()==(replay/p.name).read_bytes()
            for p in main.iterdir()), 'Replica mismatch')
    h.artifact(dest,'report.json',assess(plan,main),make)


if __name__=='__main__':
    mode,root,key = sys.argv[1],Path(sys.argv[2]),sys.argv[3]
    require(mode in ('run','check','evaluate','audit'), 'Wrong mode')
    if mode in ('check','audit'):
        def forbidden(*args):
            raise RuntimeError('No new games allowed')
        a.gen.game = a.duel.play = forbidden
    if mode in ('audit','evaluate'):
        name,expected = sys.argv[4:]
        require(name in ('main','replay'), 'Wrong track')
        worker(sealed(root,key),root/'experiment'/name,expected,mode=='evaluate')
        print(os.getpid())
    else:
        run(root,key,list(map(Path,sys.argv[4:])),mode=='run')
        print('Verified archive, Q2, equal game weights, frozen value, worker, referee and byte identity')
