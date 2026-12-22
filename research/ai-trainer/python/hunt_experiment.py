"""Bounded mirrored parameter search, deterministic replay, seal and evaluate once."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path

import numpy as np
from domain_score import check_starts
from endgame_audit import require
from graph_torch import canonical
from hunt_arena import initial, model, network, play
from hunt_plan import ARMS, MODES, put, read, register, registered, sha
from hunt_score import check, summarize, utility


def variants(cfg, i, parent):
    direction = np.asarray(cfg['directions'][i])
    return [(j,(parent[j['arm']]+j['sign']*cfg['radius']*direction).tolist())
            for j in cfg['training'][i]]


def update(cfg, i, start, parent, rows, starts):
    args = variants(cfg,i,parent)
    scores = {a:{1:[],-1:[]} for a in ARMS}
    for row,(job,w) in zip(rows,args,strict=True):
        check(row,job,w,starts)
        arm = job['arm']
        scores[arm][job['sign']].extend(utility(g,arm) for g in row['games'])
    updates = {}
    for arm in ARMS:
        plus,minus = (np.array(scores[arm][sign]) for sign in (1,-1))
        require(plus.shape==minus.shape==(96,),'unpaired signs')
        gap = float(np.mean(plus-minus))
        step = float(cfg['learningRate']*np.tanh(gap/cfg['scale']))
        next_w = np.clip(parent[arm]+step*np.asarray(cfg['directions'][i]),
                         start-cfg['limit'],start+cfg['limit'])
        updates[arm] = dict(parent=parent[arm].tolist(),plus=plus.tolist(),minus=minus.tolist(),
                            gap=gap,step=step,weights=next_w.tolist())
        parent[arm] = next_w
    return updates


def train(out, cfg, pool):
    raw = initial()
    start = np.array(raw['layers']['score'][0][:-1])
    parent = {a:start for a in ARMS}
    starts, history = {},read(out/'history.json')['openings']
    files = ['registered.json','started.json']
    for i in range(cfg['steps']):
        rows = list(pool.map(play,variants(cfg,i,parent)))
        if i==0:
            require(all(dict(rows[j],arm='hunt')==rows[j+2]
                        for j in range(len(rows)) if rows[j]['arm']=='basic'), 'unequal first perturbation trajectories')
        updates = update(cfg,i,start,parent,rows,starts)
        check_starts(starts,history)
        files.append(f'step-{i+1}.json')
        put(out/files[-1],dict(rows=rows,updates=updates))
        print('Step',i+1,{a:round(u['step'],6) for a,u in updates.items()},flush=True)
    registered(out)
    for arm,w in dict(anchor=start,**parent).items():
        artifact = model(raw,w.tolist())
        network(artifact)
        files.append(arm+'.json')
        with (out/files[-1]).open('xb') as f:
            f.write(canonical(artifact))
    require(len({sha(out/(a+'.json')) for a in MODES})==3,'indistinguishable models')
    put(out/'locked.json',dict(files={f:sha(out/f) for f in files},starts=starts))


def replay(out):
    cfg = registered(out)
    lock = read(out/'locked.json')
    require(all(sha(out/f)==h for f,h in lock['files'].items()) and
            read(out/'started.json')['registration']==sha(out/'registered.json'),'training lock drift')
    raw = initial()
    start = np.array(raw['layers']['score'][0][:-1])
    parent = {a:start for a in ARMS}
    starts,old = {},read(out/'history.json')['openings']
    for i in range(cfg['steps']):
        step = read(out/f'step-{i+1}.json')
        require(step['updates']==update(cfg,i,start,parent,step['rows'],starts),'mirrored update replay')
    check_starts(starts,old)
    require({str(k):v for k,v in starts.items()}==lock['starts'],'training opening drift')
    weights = {a:w.tolist() for a,w in dict(anchor=start,**parent).items()}
    for a,w in weights.items():
        require((out/(a+'.json')).read_bytes()==canonical(model(raw,w)), 'non-score change')
    require(sha(out/'anchor.json')==cfg['base'],'reference drift')
    return cfg,weights,old+list(starts.values())


def evaluate(out,pool):
    cfg,weights,old = replay(out)
    put(out/'opened.json',dict(lock=sha(out/'locked.json')))
    args = [(j,weights[j['arm']]) for j in cfg['evaluation']]
    rows = []
    with (out/'results.jsonl').open('x') as f:
        for i,r in enumerate(pool.map(play,args),1):
            print(json.dumps(r,allow_nan=False),file=f,flush=True)
            rows.append(r)
            if i%18==0:
                print('Evaluation',i,len(args),flush=True)
    registered(out)
    report = summarize(cfg,rows,weights,old)
    put(out/'report.json',report)
    put(out/'evaluated.json',{f:sha(out/f) for f in ('opened.json','results.jsonl','report.json')})
    print(report['verdict'],flush=True)


def audit(out):
    cfg,weights,old = replay(out)
    require(read(out/'opened.json')['lock']==sha(out/'locked.json') and
            all(sha(out/f)==h for f,h in read(out/'evaluated.json').items()), 'evaluation drift')
    rows = list(map(json.loads,(out/'results.jsonl').read_text().splitlines()))
    result = summarize(cfg,rows,weights,old)
    require(json.loads(json.dumps(result))==read(out/'report.json'),'metric drift')
    print('Verified scores, updates, models, openings and evaluation',len(rows),result['verdict'],flush=True)
    return cfg


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action',choices=('register','run','audit'))
    parser.add_argument('out',type=Path)
    args = parser.parse_args()
    directory = args.out.resolve()
    if args.action=='register':
        register(directory)
    elif args.action=='audit':
        audit(directory)
    else:
        config = registered(directory)
        put(directory/'started.json',dict(registration=sha(directory/'registered.json')))
        with ProcessPoolExecutor(config['workers']) as executor:
            train(directory,config,executor)
            evaluate(directory,executor)
