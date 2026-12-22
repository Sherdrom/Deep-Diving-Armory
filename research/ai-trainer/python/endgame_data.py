"""Collect a batch of actual free proposals and branch returns. No gameplay model changes."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys
import time

import numpy as np

from combat_main import read, sha256_file, write
from endgame_plan import BASE, verify_plan
from endgame_rollout import evaluate_job, train_job


def collect(out, pool, cfg, step, bundle):
    path = out / f'samples-{step:02d}.npz'
    meta = out / f'jobs-{step:02d}.json'
    if path.exists() or meta.exists():
        raise FileExistsError(path)
    begin = time.monotonic()
    jobs = [(m, seed, side, bundle, step == 1 or j == (step-1) % 6)
            for j, (m, seed, side) in enumerate(cfg['train'][step-1])]
    records, arrays = zip(*pool.map(train_job, jobs))
    arrays = [a for a in arrays if a]
    data = {k: np.concatenate([a[k] for a in arrays]) for k in arrays[0]}
    np.savez_compressed(path, **data)
    write(meta, dict(rows=records, samples=sha256_file(path), seconds=time.monotonic()-begin))
    print('Collected', step, len(data['a']), 'free choices,', int((data['fork']>0).sum()),
          'branch choices,', round(time.monotonic()-begin, 1), 'seconds', flush=True)
    return data


def development(out, pool, cfg, step, bundle):
    path = out / f'dev-{step:02d}.json'
    if path.exists():
        raise FileExistsError(path)
    rows = list(pool.map(evaluate_job, [(m, seed, s, bundle, str(step), -1)
                                       for m, seed, s in cfg['development']]))
    write(path, rows)
    return rows


if __name__ == '__main__':
    out = Path(sys.argv[1])
    cfg = verify_plan(out)
    with ProcessPoolExecutor(6) as pool:
        collect(out, pool, cfg, 1, read(BASE))
        development(out, pool, cfg, 0, read(BASE))
