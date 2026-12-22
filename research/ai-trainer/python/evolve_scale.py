"""Stage 8A. Immutable 3-stream, paired 32-step Hunter budget with job-level recovery."""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
import time

import numpy as np

from domain_score import check_starts
from endgame_audit import require
from graph_torch import canonical
from hunt_arena import initial, model, play
from hunt_plan import (ARMS, HERE, MAIN_LAYOUTS, RUNS, TEST, TRAIN, RATE, RADIUS, SCALE, LIMIT,
                       read, sha, sources, validation_plan, plan as prior_plan)
from hunt_score import check, utility

SEVENTH = RUNS/'guard-hunt-5rZ0TOeB'
STREAMS = (2041031311,2042111633,2043182177)
STEPS, WORKERS = 32, 9
SAVE = (8,16,32)


def publish(p, data):
    """Atomic create only. A completed result cannot be replaced on resume."""
    p.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=p.parent,prefix='.part-',delete=False) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    try:
        os.link(f.name,p)
    finally:
        Path(f.name).unlink()


def seal(p, value):
    data = canonical(value)
    if p.exists():
        require(data==p.read_bytes(),'immutable record mismatch '+str(p))
    else:
        publish(p,data)


@contextmanager
def exclusive(path):
    with path.open('a') as f:
        fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


def prior():
    old = read(SEVENTH/'history.json')
    cfg = read(SEVENTH/'plan.json')
    seeds = set(old['seeds']) | {cfg[k] for k in ('noiseSeed','domainSeed','bootstrapSeed')}
    seeds.update(j['seed'] for j in [*sum(cfg['training'],[]),*cfg['evaluation'],*cfg['nativeJobs']])
    opens = set(old['openings'])|set(read(SEVENTH/'locked.json')['starts'].values())
    opens.update(read(SEVENTH/'report.json')['openings'].values())
    return dict(seeds=sorted(seeds),openings=sorted(opens))


def schedule(root, maps):
    a,b,c = [np.random.default_rng(s) for s in np.random.SeedSequence(root).spawn(3)]
    directions = a.choice([-1,1],size=(STEPS,32)).tolist()
    domains = [str(d) for _ in range(16) for d in b.permutation(TRAIN)]
    rounds = []
    for i in range(STEPS):
        selected = b.permutation(8)[:2]
        labels = {int(k):domains[2*i+j] for j,k in enumerate(selected)}
        rounds.append([dict(layout=maps[(8*i+j)%9],seed=int(c.integers(2045000000,2100000000)),
                            domain=labels.get(j,'standard')) for j in range(8)])
    return dict(root=root,rounds=rounds,directions=directions)


def paths():
    return [*sources(),HERE/'evolve_scale.py']


def plan():
    old = prior_plan()
    require(old==read(SEVENTH/'plan.json') and sha(SEVENTH/'anchor.json')==old['base'],'stage 7 drift')
    train = validation_plan()['trainingLayouts']
    dev = [dict(layout=train[i],seed=2101050011+503*i,
                domain={2:'slow',6:'heavy'}.get(i,'standard')) for i in range(8)]
    test = [dict(batch=b,layout=m,seed=2104071011+b*100000+i*10000+j*503)
            for b in range(2) for i,m in enumerate(MAIN_LAYOUTS) for j in range(3)]
    return dict(schema='scale/1', base=old['base'], weights=old['weights'], inputs=old['inputs'],
                code={p.name:sha(p) for p in paths()}, prior=sha(SEVENTH/'registered.json'),
                streams=[schedule(k,train) for k in STREAMS], development=dev, test=test, domains=list(TEST),
                steps=STEPS, save=list(SAVE), lanes=24, workers=WORKERS, trainingGames=73728,
                radius=RADIUS, rate=RATE, scale=SCALE, limit=LIMIT, arms=list(ARMS),
                task='stage 7 masked Hunter last 32 score coefficients; attack learned 2s vs frozen g78 defense',
                rewards=[old['basic'],old['hunt']], physics='frozen', bootstrapSeed=2106001411, draws=20000,
                sensitivity='delete one whole seed pair, preserve 75:25 domain mass; strict sign reversal and zero separately',
                developmentRule='report anchor and all 8/16/32 arms on fixed 8 starts. No feedback from test. '
                  'B uses only a development-supported 32-step G1: highest mean win gain vs anchor over streams '
                  'with >=2 positive streams, mean gain >=2pp, mean timeout and remnant timeout <=anchor+2pp, '
                  'mean missing <=anchor+0.10. Use median win stream, ties basic then lower stream. Else use anchor.',
                acceptance='locked 8 and 32 only, both arms each stream, common masked anchor and original g78 '
                  'without gate. Held and standard separately. Mean over streams 32 minus 8 within arm, hunt32 minus '
                  'basic32, each 32 minus masked anchor. Also each stream, each map, batch, domain. Resample '
                  'opening groups within batch x map preserving domains, lanes and training streams. Positive volume '
                  'evidence requires both standard and held win lower 95% >0, >=2 streams positive in both, '
                  'no higher timeout or remnant timeout and <=0.10 increase in mean missing. No promotion on A.',
                stop='fixed budget only, no reseeding. Stop on evidence, actor, legality, terminal or route failure. '
                     'After interruption validate completed jobs and reconstruct all optimizer steps before missing work.')


def split(cfg,old):
    groups = [sum(s['rounds'],[]) for s in cfg['streams']]+[cfg['development'],cfg['test']]
    seeds = [j['seed'] for group in groups for j in group]
    require(len(seeds)==len(set(seeds))==794 and not (set(seeds)|set(STREAMS)|{cfg['bootstrapSeed']})&
            set(old['seeds']),'duplicate seed')
    require(all(not set(MAIN_LAYOUTS)&{j['layout'] for j in group} for group in groups[:-1]),
            'layout contamination')
    for stream in cfg['streams']:
        for jobs in stream['rounds']:
            require(len({j['layout'] for j in jobs})==8 and
                    sum(j['domain']=='standard' for j in jobs)==6 and
                    all(j['domain'] not in TEST[1:] for j in jobs),'unbalanced grouping')


def register(out):
    cfg,old = plan(),prior()
    split(cfg,old)
    for p in paths():
        publish(out/'source'/p.name,p.read_bytes())
    seal(out/'history.json',old)
    seal(out/'plan.json',cfg)
    seal(out/'registered.json',dict(plan=sha(out/'plan.json'),history=sha(out/'history.json'),
                                    seeds=len(old['seeds']),openings=len(old['openings'])))
    print(read(out/'registered.json'),flush=True)


def registered(out):
    cfg,reg = read(out/'plan.json'),read(out/'registered.json')
    require(all(sha(out/(k+'.json'))==reg[k] for k in ('history','plan')) and plan()==cfg and
            all(sha(out/'source'/k)==h for k,h in cfg['code'].items()),'registration drift')
    split(cfg,read(out/'history.json'))
    return cfg


def saved_job(args):
    path, spec, w = args
    row = play((spec,w))
    check(row,spec,w,{})
    seal(path,dict(row=row,digest=sha256(canonical(row)).hexdigest()))
    return path.name


def checked_row(path,spec,w,starts):
    item = read(path)
    r = item['row']
    require(item['digest']==sha256(canonical(r)).hexdigest(),'corrupt job '+str(path))
    check(r,spec,w,starts)
    return r


def schedule_step(out,cfg,i,parents):
    for j in range(8):
        for s,stream in enumerate(cfg['streams']):
            entry = stream['rounds'][i][j]
            for a in ARMS:
                for v in (1,-1):
                    theta = parents[s,a]+v*RADIUS*np.array(stream['directions'][i])
                    name = f'raw/{i+1:02}/{s}-{a}-{j}-{v:+d}.json'
                    yield out/name,dict(entry,stream=s,step=i+1,arm=a,sign=v),theta.tolist()


def estimate(gaps, standard):
    return float(.75*gaps[standard].mean()+.25*gaps[~standard].mean())


def advance(parent,start,direction,rows,a):
    gaps, standard, returns = [],[],[]
    for plus,minus in zip(rows[::2],rows[1::2],strict=True):
        require(plus['seed']==minus['seed'] and plus['sign']==1 and minus['sign']==-1,'sign pairing')
        vals = np.array([[utility(g,a) for g in r['games']] for r in (plus,minus)])
        returns.append(vals.tolist())
        gaps.append(float((vals[0]-vals[1]).mean()))
        standard.append(plus['domain']=='standard')
    x,mask = np.array(gaps),np.array(standard)
    gap = estimate(x,mask)
    omit = [estimate(np.delete(x,j),np.delete(mask,j)) for j in range(8)]
    step = float(RATE*np.tanh(gap/SCALE))
    w = np.clip(parent+step*direction,start-LIMIT,start+LIMIT)
    return dict(parent=parent.tolist(),returns=returns,gaps=gaps,gap=gap,omit=omit,
                reverse=any(y*gap<0 for y in omit),zero=any(y==0 for y in omit),
                step=step,weights=w.tolist())


def run(out, pool=None):
    cfg = registered(out)
    if pool is not None:
        require(not (out/'locked.json').exists(),'training complete')
        seal(out/'started.json',dict(registration=sha(out/'registered.json')))
    require(read(out/'started.json')['registration']==sha(out/'registered.json'),'start drift')
    old = read(out/'history.json')['openings']
    base = initial()
    start = np.array(base['layers']['score'][0][:-1])
    parents = {(s,a):start.copy() for s in range(3) for a in ARMS}
    starts,chain,models = {},{},{}
    for i in range(STEPS):
        jobs = list(schedule_step(out,cfg,i,parents))
        stamp = out/f'step-{i+1:02}.json'
        missing = [j for j in jobs if not j[0].exists()]
        if missing:
            require(pool is not None and not stamp.exists() and
                    not any((out/f'step-{k:02}.json').exists() for k in range(i+2,STEPS+1)), 'incomplete history')
            for p,j,w in jobs:
                if p.exists():
                    checked_row(p,j,w,starts)
            print('Begin',i+1,'remaining',len(missing),time.strftime('%T'),flush=True)
            fs = [pool.submit(saved_job,j) for j in missing]
            for k,t in enumerate(as_completed(fs),1):
                t.result()
                if k%32==0:
                    print('Jobs',i+1,k,len(missing),time.strftime('%T'),flush=True)
        rows = {k:[] for k in parents}
        for path,j,w in jobs:
            rows[j['stream'],j['arm']].append(checked_row(path,j,w,starts))
        check_starts(starts,old)
        if i==0:
            for s in range(3):
                require(all(dict(x,arm='hunt')==y for x,y in zip(rows[s,'basic'],rows[s,'hunt'],strict=True)),
                        'unmatched initial arms')
        updates = {}
        for (s,a),parent in parents.items():
            direction = np.array(cfg['streams'][s]['directions'][i])
            u = advance(parent,start,direction,rows[s,a],a)
            updates[f'{s}-{a}'] = u
            parents[s,a] = np.array(u['weights'])
            if i+1 in SAVE:
                name = f'models/{s}-{a}-{i+1}.json'
                artifact = model(base,u['weights'])
                if pool is not None:
                    seal(out/name,artifact)
                require((out/name).read_bytes()==canonical(artifact),'non-score or checkpoint drift')
                models[name] = sha(out/name)
        record = dict(step=i+1,updates=updates,raw={str(p.relative_to(out)):sha(p) for p,_,_ in jobs})
        if pool is not None:
            seal(stamp,record)
            print('Completed',i+1,(i+1)*2304,time.strftime('%T'),flush=True)
        require(read(stamp)==record,'step drift')
        chain[stamp.name] = sha(stamp)
    require(len(starts)==768 and len(models)==18 and len(set(models.values()))==18,'budget or model failure')
    lock = dict(registration=sha(out/'registered.json'),started=sha(out/'started.json'),steps=chain,
                models=models,openings={str(k):v for k,v in starts.items()},games=73728)
    if pool is not None:
        registered(out)
        seal(out/'locked.json',lock)
    require(read(out/'locked.json')==lock,'lock drift')
    return cfg


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action',choices=('register','train','audit'))
    parser.add_argument('out',type=Path)
    args = parser.parse_args()
    root = args.out.resolve()
    if args.action=='audit':
        run(root)
        print('Verified 73,728 games and 18 checkpoints')
    else:
        with exclusive(root/'.scale.lock'):
            if args.action=='register':
                register(root)
            else:
                with ProcessPoolExecutor(WORKERS) as executor:
                    run(root,executor)
