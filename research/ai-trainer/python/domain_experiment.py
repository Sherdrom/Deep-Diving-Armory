"""One-way stage-six run. No adaptive selection, resume or extra evaluation."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path

import numpy as np
import torch

from domain_plan import ARMS, BASE, LR, put, read, register, registered, sha
from domain_arena import check_probe, gate, reference, run_job, verify_samples
from domain_score import check_row, check_starts, summarize
from endgame_audit import require


class Learner:
    def __init__(self, weights):
        self.w = torch.tensor(weights, dtype=torch.float64, requires_grad=True)
        self.opt = torch.optim.Adam([self.w], lr=LR)

    def step(self, rows):
        n = sum(r['samples'] for r in rows)
        total = torch.tensor([r['gradientSum'] for r in rows], dtype=self.w.dtype).sum(0)
        self.opt.zero_grad()
        self.w.grad = -total/n
        self.opt.step()
        return dict(samples=n, gradient=self.w.grad.tolist(), weights=self.w.tolist())


def probe(out, cfg, pool):
    w = cfg['gate']['weights']
    base = pool.submit(reference, (cfg['probe'][0],w))
    rows = list(pool.map(run_job, [(spec, w, out/f'probe-{i}.npz') for i,spec in enumerate(cfg['probe'])]))
    put(out/'probe.json', dict(rows=rows, reference=base.result()))
    check_probe(rows, base.result())
    print('Verified unit, speed and impact probes', flush=True)


def learn(out, cfg, pool):
    init = cfg['gate']['weights']
    models = {a:Learner(init) for a in ARMS}
    starts = {cfg['probe'][0]['seed']:read(out/'probe.json')['rows'][0]['opening']}
    for i, jobs in enumerate(cfg['train'], 1):
        args = [(spec, models[spec['arm']].w.tolist(), out/f'samples-{i}-{j:02}.npz')
                for j,spec in enumerate(jobs)]
        rows = list(pool.map(run_job, args))
        for r, (spec,w,_) in zip(rows, args, strict=True):
            check_row(r, spec, w, starts)
        check_starts(starts, read(out/'history.json')['openings'])
        updates = {a:models[a].step([r for r in rows if r['arm']==a]) for a in ARMS}
        put(out/f'step-{i}.json', dict(rows=rows, updates=updates))
        print('Step', i, {a:u['samples'] for a,u in updates.items()}, flush=True)
    for a,model in models.items():
        require(model.w.tolist()!=init, 'no learning')
        put(out/(a+'.json'), dict(read(BASE), movementIntent=gate.config('learned',model.w.tolist(),8)))
    registered(out)
    files = ['registered.json','started.json','probe.json'] + [a+'.json' for a in ARMS]
    files += [f'step-{i+1}.json' for i in range(cfg['steps'])] + sorted(p.name for p in out.glob('*.npz'))
    put(out/'locked.json', dict(files={f:sha(out/f) for f in files}, starts=starts))


def replay(out):
    cfg = registered(out)
    lock = read(out/'locked.json')
    require(all(sha(out/f)==h for f,h in lock['files'].items()) and
            read(out/'started.json')['registration']==sha(out/'registered.json'), 'lock drift')
    init = cfg['gate']['weights']
    models = {a:Learner(init) for a in ARMS}
    starts = {}
    probe_data = read(out/'probe.json')
    check_probe(probe_data['rows'], probe_data['reference'])
    stages = [(cfg['probe'], probe_data)] + [(jobs, read(out/f'step-{i}.json'))
                                             for i,jobs in enumerate(cfg['train'],1)]
    for i,(jobs, saved) in enumerate(stages):
        for j,(r, spec) in enumerate(zip(saved['rows'], jobs, strict=True)):
            w = models[spec['arm']].w.tolist() if i else init
            check_row(r, spec, w, starts)
            name = f'samples-{i}-{j:02}.npz' if i else f'probe-{j}.npz'
            require(name==r['archive'] and name in lock['files'], 'archive mismatch')
            with np.load(out/name, allow_pickle=False) as data:
                grad = verify_samples(data, w, r['stats'])
                require(r['samples']==len(data['y']) and
                        np.allclose(grad,r['gradientSum'],atol=1e-10,rtol=1e-12), 'gradient mismatch')
                r['gradientSum'] = grad.tolist()
        if i:
            for a in ARMS:
                update = models[a].step([r for r in saved['rows'] if r['arm']==a])
                require(update == saved['updates'][a], 'Adam replay mismatch')
    check_starts(starts, read(out/'history.json')['openings'])
    require({str(k):v for k,v in starts.items()} == lock['starts'], 'training starts')
    weights = dict(anchor=init)
    for a in ARMS:
        weights[a] = models[a].w.tolist()
        require(read(out/(a+'.json')) == dict(read(BASE),movementIntent=gate.config('learned',weights[a],8)),
                'non-gate change')
    return cfg, weights, list(starts.values()) + read(out/'history.json')['openings']


def evaluate(out, pool):
    cfg, weights, old = replay(out)
    put(out/'opened.json', dict(lock=sha(out/'locked.json')))
    args = [(j,weights[j['arm']],None) for j in cfg['evaluation']]
    rows = []
    with (out/'results.jsonl').open('x') as f:
        for i,r in enumerate(pool.map(run_job, args),1):
            rows.append(r)
            print(json.dumps(r,allow_nan=False),file=f,flush=True)
            if i%18 == 0:
                print('Evaluation',i,len(args),flush=True)
    registered(out)
    report = summarize(cfg,rows,weights,old)
    put(out/'report.json',report)
    put(out/'evaluated.json',{f:sha(out/f) for f in ('opened.json','results.jsonl','report.json')})
    print(report['verdict'],flush=True)


def audit(out):
    cfg, weights, old = replay(out)
    require(read(out/'opened.json')['lock']==sha(out/'locked.json') and
            all(sha(out/f)==h for f,h in read(out/'evaluated.json').items()), 'evaluation drift')
    with (out/'results.jsonl').open() as f:
        rows = [json.loads(line) for line in f]
    result = summarize(cfg, rows, weights, old)
    require(json.loads(json.dumps(result)) == read(out/'report.json'), 'metric replay')
    print('Verified samples, updates, models, openings and outcomes',len(rows),result['verdict'], flush=True)
    return cfg


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action',choices=('register','run','audit'))
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    directory = args.out.resolve()
    torch.set_num_threads(1)
    if args.action == 'register':
        register(directory)
    elif args.action == 'audit':
        audit(directory)
    else:
        config = registered(directory)
        put(directory/'started.json', dict(registration=sha(directory/'registered.json')))
        with ProcessPoolExecutor(config['workers']) as executor:
            probe(directory,config,executor)
            learn(directory,config,executor)
            evaluate(directory,executor)
