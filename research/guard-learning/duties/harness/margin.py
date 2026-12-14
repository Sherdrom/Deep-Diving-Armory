"""Frozen cross-opponent margin forecast, with a separate historical gate diagnostic."""
from itertools import combinations
import json
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from harness import discrimination as h
from harness.discrimination import a, d, l, digest, encode, read, require, sha

ARCHIVE = 'cd4cdfe9018ec9863d6affd8160acd671a4cd21beb13d076665787932f6baae0'
PRIOR = 'd2133e8bd808b1690355ef44a75b4d1882902c614f6b14faa98d4acbab190c8a'
MEASURE = ('492d41d7','ac7a11c1','f9e87982','5715f27c')
PAIRS = tuple((x+str(seed),y+str(seed)) for seed in h.t.SEEDS for x,y in combinations('WGF',2))
SPLITS = {'total':range(32),a.sg.FAMILIES[0]:range(16),a.sg.FAMILIES[1]:range(16,32)}


def isolated(manifest,chosen):
    left = ('A','B','H',chosen)
    require(chosen=='b3537c9b' and tuple(k for k in h.POOL if k not in ('H',chosen))==MEASURE
            and all(len({manifest[k][field] for k in left+MEASURE})==8 for field in ('id','content')),
            'Forecast and measurement overlap')


def conditions(plan,prefix):
    result = []
    for j,g in enumerate(plan['graphs']):
        b = a.sg.board(g['n'],g['edges'])
        start, = a.duel.openings(b,prefix+'011/'+g['name'],1)
        require(g['start']==list(start) and plan['streams'][j]==[f'{prefix}013/{j}/{k}' for k in range(2)],
                'Wrong opening or stream')
        result.extend((g['name'],stream,b,start) for stream in plan['streams'][j])
    require(len(result)==64, 'Wrong test size')
    return result


def origin(paths):
    """Verify the archived selection and matches. C is read from the receipt, never fitted here."""
    require(digest(paths[-1].read_bytes())==ARCHIVE, 'Invalid discrimination archive')
    src,prior,blocked,actors,versions = h.origin(paths[:-1])
    manifest = src['manifest']
    with TemporaryDirectory() as tmp, ZipFile(paths[-1]) as z:
        d.c.sources(z.read('source.sha256'))
        old = json.loads(z.read('plan.json'))
        require(sha(old)==h.PLAN and old['source']==src, 'Old design mismatch')
        prior = l.extend(prior,old['graphs'])
        blocked = l.extend(blocked,old['graphs'])
        base = 'experiment/main/'
        require(len(prior)==736 and len(blocked)==768 and sha(prior)==PRIOR and
                encode(prior)==z.read(base+'retired.json') and encode(src['reserved'])==z.read(base+'reserved.json'),
                'Exclusions mismatch')
        z.extractall(tmp,[base+k for k in ('dev.jsonl','test.jsonl','selection.json')])
        folder = Path(tmp)/base
        receipt = read(folder/'selection.json')
        chosen = receipt['chosen']
        isolated(manifest,chosen)
        boards = {m:a.duel.Board.load(m) for m in a.duel.MAPS}
        slots = [(m,stream,boards[m],tuple(v)) for (m,v),stream in zip(src['starts'],old['dev_streams'])]
        dev,_ = h.matches(folder,'dev.jsonl',slots,h.DEV,{k:k for k in h.SEATS},actors,manifest,False)
        check = h.choose(h.score_grid(dev,old['dev_streams'],h.DEV,h.SEATS))
        check.update(log=digest((folder/'dev.jsonl').read_bytes()),plan=h.PLAN,frozen=manifest[chosen])
        require(encode(check)==encode(receipt), 'Historical selection drift')
        for tag in h.TEST:
            key,actors[tag] = h.t.player(versions,tag)
            require(manifest[tag]['id']==key, 'Version drift')
        panel = dict(A='A',B='B',H='H',C=chosen)
        rows,actions = h.matches(folder,'test.jsonl',conditions(old,'61'),h.TEST,panel,actors,manifest,False)
        source = dict(archive=ARCHIVE,plan=h.PLAN,selection=sha(receipt),history=sha(rows),actions=actions,
                      prior=PRIOR,blocked=sha(blocked),reserved=src['reserved'],panel=panel,
                      actors={k:manifest[k] for k in (*panel.values(),*MEASURE,*h.TEST)})
    grid = h.score_grid(rows,sum(old['streams'],[]),h.TEST,h.FINAL)
    return source,prior,blocked,{k:actors[k] for k in (*h.TEST,*MEASURE)},grid,old['streams']


def graph_sums(grid,streams,seats):
    # q is a seeker score. Left minus right in runner coordinates equals q(right)-q(left).
    return [[sum(grid[s][right][k]-grid[s][left][k] for s in two for k in seats)
             for left,right in PAIRS] for two in streams]


def aggregate(matrix,indices):
    return [sum(values) for values in zip(*(matrix[j] for j in indices))]


def sign(n):
    return int(n>0)-int(n<0)


def forecast(grid,streams):
    matrices = {k:graph_sums(grid,streams,'AB'+k) for k in 'HC'}
    table = {}
    for tag,indices in SPLITS.items():
        n = 6*len(indices)
        x,y = (aggregate(matrices[k],indices) for k in 'HC')
        table[tag] = dict(n=n,H=[v/n for v in x],C=[v/n for v in y],
                          signs_agree=[sign(i)==sign(j) for i,j in zip(x,y)])
    return dict(pairs=[list(p) for p in PAIRS],graphs=matrices,table=table)


def draws(seed):
    rng = Random(seed)
    return [[base+rng.randrange(16) for base in (0,16) for _ in range(16)] for _ in range(4000)]


PLAN = 'e6af69b55048ef172e5e09cc6d22fa79385b63b763c6af8acd8f5c677b62b0da'
PROTOCOL = '4ff209239af61849506c9316012c9a325fd7d10faa53136dc3417a5d75cb21d1'


def direction(p,y):
    if p==0 or y==0:
        return 'both_tie' if p==y else ('forecast_tie' if p==0 else 'measured_tie')
    return 'agree' if sign(p)==sign(y) else 'opposite'


def errors(x,y,z):
    # Common denominator 24*m for 6*m prediction pairs and 8*m measured pairs.
    require(len(x)==len(y)==len(z)==12, 'Missing version pair')
    return [((4*u-3*w)**2,(4*v-3*w)**2) for u,v,w in zip(x,y,z)]


def point(matrices,actual,indices):
    x,y = (aggregate(matrices[k],indices) for k in 'HC')
    z = aggregate(actual,indices)
    terms = errors(x,y,z)
    n = len(indices)
    scale = (24*n)**2
    rows = []
    for pair,u,v,w,(e,f) in zip(PAIRS,x,y,z,terms):
        rows.append(dict(pair=list(pair),H=u/(6*n),C=v/(6*n),measured=w/(8*n),error_H=e/scale,
                         error_C=f/scale,delta=(e-f)/scale,dir_H=direction(u,w),dir_C=direction(v,w)))
    eh,ec = map(sum,zip(*terms))
    return dict(rows=rows,mse_H=eh/(12*scale),mse_C=ec/(12*scale),delta=(eh-ec)/(12*scale))


def resample(matrices,actual,indices):
    samples = []
    for old,new in zip(indices['old'],indices['new']):
        x,y = (aggregate(matrices[k],old) for k in 'HC')
        z = aggregate(actual,new)
        samples.append(sum(e-f for e,f in errors(x,y,z)))
    require(len(samples)==4000, 'Incomplete bootstrap')
    return samples


def diagnostics(grid,streams,matrices,indices):
    results = []
    for i,(left,right) in enumerate(PAIRS):
        item = dict(pair=[left,right])
        for seat in 'HC':
            groups = {k:[] for k in ('total',*a.sg.FAMILIES,*a.ROLES)}
            for j,two in enumerate(streams):
                for stream in two:
                    for role,k in zip(a.ROLES,'AB'+seat):
                        pair = (-grid[stream][right][k],-grid[stream][left][k])
                        for label in ('total',a.sg.FAMILIES[j//16],role):
                            groups[label].append(pair)
            scores = {tag:a.compare(pairs) for tag,pairs in groups.items()}
            sums = [g[i] for g in matrices[seat]]
            require(scores['total']['delta']==sum(sums)/192, 'Gate orientation')
            boot = sorted(sum(sums[j] for j in sample) for sample in indices)
            data = dict(scores=scores,interval=[boot[99]/192,boot[3899]/192])
            checks = l.gates(data)
            item[seat] = dict(**data,gates=checks,promote=all(checks.values()))
        item['changed'] = item['H']['promote']!=item['C']['promote']
        results.append(item)
    return results


def batch(paths,root,folder,make):
    source,prior,blocked,actors,grid,streams = origin(paths)
    plan = read(root/'plan.json')
    estimates = read(root/'forecast.json')
    indices = read(root/'draws.json')
    require(sha(plan)==PLAN and plan['protocol']==PROTOCOL==digest((root/'protocol.md').read_bytes()) and
            plan['source']==source and plan['old_streams']==streams and plan['attempts']<=128 and
            tuple(plan['seats'])==MEASURE and tuple(plan['movers'])==h.TEST, 'Invalid protocol')
    require(sha(estimates)==plan['forecast'] and encode(estimates)==encode(forecast(grid,streams)),
            'Historical prediction drift')
    require(sha(indices)==plan['draws'] and indices==dict(old=draws(62025),new=draws(62026)) and
            indices['old']!=indices['new'], 'Sampling drift')
    l.extend(blocked,plan['graphs'])
    retired = l.extend(prior,plan['graphs'])
    require(len(retired)==768 and set(actors)==set(MEASURE+h.TEST), 'Panel or ledger mismatch')
    if make:
        folder.mkdir()
    _,actions = h.matches(folder,'measured.jsonl',conditions(plan,'62'),h.TEST,{k:k for k in MEASURE},
                          actors,source['actors'],make)
    for name,value in [('retired',retired),('reserved',source['reserved']),('actions',actions),
                       ('delta',{k:v for k,v in retired.items() if k not in prior})]:
        h.h.artifact(folder,name+'.json',value,make)
    return grid


def run(root,paths,make):
    d.c.sources((root/'source.sha256').read_bytes())
    for line in (root/'sealed.sha256').read_text().splitlines():
        expected,name = line.split()
        require(digest((root/name).read_bytes())==expected, 'Broken seal: '+name)
    dest = root/'experiment'
    if make:
        dest.mkdir()
    main,replay = dest/'main',dest/'replay'
    old = batch(paths,root,main,make)
    again = batch(paths,root,replay,make)
    require(old==again and l.files(main)==l.files(replay) and
            all(p.read_bytes()==(replay/p.name).read_bytes() for p in main.iterdir()), 'Replica mismatch')
    plan = read(root/'plan.json')
    matrices = read(root/'forecast.json')['graphs']
    indices = read(root/'draws.json')
    grid = h.score_grid(d.log_rows(main/'measured.jsonl'),sum(plan['streams'],[]),h.TEST,MEASURE)
    actual = graph_sums(grid,plan['streams'],MEASURE)
    stats = {k:point(matrices,actual,ix) for k,ix in SPLITS.items()}
    samples = resample(matrices,actual,indices)
    boot = sorted(samples)
    scale = 12*(24*32)**2
    interval = [boot[j]/scale for j in (99,3899)]
    checks = dict(lower=boot[99]>0,families=all(stats[k]['delta']>=0 for k in a.sg.FAMILIES))
    result = dict(stats=stats,interval=interval,gates=checks,supported=all(checks.values()),scale=scale,
                  diagnostic=diagnostics(old,plan['old_streams'],matrices,indices['old']))
    for name,value in [('measured_sums',actual),('bootstrap_numerators',samples),('report',result)]:
        h.h.artifact(dest,name+'.json',value,make)


if __name__=='__main__':
    require(len(sys.argv)==14 and sys.argv[1] in ('run','check'), 'run|check ROOT ZIP48 49 52 53 55 56 57 58 59 60 61')
    if sys.argv[1]=='check':
        def forbidden(*args):
            raise RuntimeError('No new games in audit')
        a.gen.game = a.duel.play = forbidden
    run(Path(sys.argv[2]),list(map(Path,sys.argv[3:])),sys.argv[1]=='run')
    print('Verified frozen predictions, new panel, independent graph samples, historical gates and replica')
