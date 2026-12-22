"""One-shot team training batches and independent training-map development arms."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys
import time

import numpy as np

from combat_main import read, write, sha256_file
from endgame_rollout import evaluate_job
from team_plan import BASE, verify
from team_rollout import initial, play


def collect(out, pool, cfg, step, bundle):
    start = time.monotonic()
    path = out/f'step-{step:02d}.npz'
    if path.exists():
        raise FileExistsError(path)
    jobs = [(*task,bundle,step,'train',step) for task in cfg['train'][step-1]]
    rows, samples = zip(*pool.map(play,jobs))
    arrays = {f'{j}_{k}':a for j,d in enumerate(samples) for k,a in d.items()}
    np.savez_compressed(path, **arrays)
    write(out/f'step-{step:02d}.json',dict(rows=rows,samples=sha256_file(path),wall=time.monotonic()-start))
    print('Collected',step,round(time.monotonic()-start,1),'seconds',flush=True)
    return samples


def replay(out, step):
    path = out/f'step-{step:02d}.npz'
    if sha256_file(path) != read(path.with_suffix('.json'))['samples']:
        raise ValueError('sample hash mismatch')
    samples = [{} for _ in range(6)]
    with np.load(path, allow_pickle=False) as data:
        for key in data.files:
            j,name = key.split('_',1)
            samples[int(j)][name] = data[key]
    return samples


def development(out, pool, cfg, step, bundle):
    path = out/f'dev-{step:02d}.json'
    if path.exists():
        raise FileExistsError(path)
    jobs = [(*task,bundle,0,str(step),-1) for task in cfg['development']]
    rows = [r for r,_ in pool.map(play,jobs)]
    write(path,rows)
    return rows


def baseline(out, pool, cfg):
    rows = development(out,pool,cfg,0,initial())
    refs = list(pool.map(evaluate_job,[(*task,read(BASE),'0',-1) for task in cfg['development'][4:6]]))
    for r,old in zip(rows[4:6],refs,strict=True):
        if {k:r[k] for k in old} != old:
            raise ValueError('not equivalent to frozen baseline')
    write(out/'equivalence.json',refs)
    print('Original rollout verified for both roles, including all games and intent counters',flush=True)


if __name__ == '__main__':
    out = Path(sys.argv[1])
    cfg = verify(out)
    with ProcessPoolExecutor(6) as pool:
        baseline(out,pool,cfg)
        collect(out,pool,cfg,1,initial())
