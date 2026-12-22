"""Pre-register one bounded joint-policy experiment against the frozen generation-78 roster."""
from pathlib import Path
import json
import sys

from combat_main import MAIN_LAYOUTS, read, write, sha256_file, checked_files
import endgame_plan as prior

BASE, SOURCE = prior.BASE, prior.SOURCE
SECOND = prior.RUNS / 'guard-endgame-4FvOpCFP'
HEADS = ('command', 'space', 'combat')
STEPS, TRAIN, BATCH = 9, 32, 24
PICKS = (3, 6, 9)
SEED = 631203721
START = dict(command=1, space=2, combat=3)
TEMP = dict(command=.12, space=.095, combat=.35)
LR = dict(command=.0025, space=.032, combat=.00075)
HORIZON = dict(command=36, space=16, combat=8)
ABI = dict(command='t0_cmd', space='t0_g2', combat='t0_cmb')


def historical():
    seeds, fp = prior.history()
    for path in [*SECOND.glob('jobs-*.json'), SECOND/'dev-00.json']:
        rows = read(path)
        for r in (rows['rows'] if isinstance(rows, dict) else rows):
            seeds.add(r['seed'])
            fp.add(r['opening'])
    for r in map(json.loads, (SECOND/'results.jsonl').read_text().splitlines()):
        seeds.add(r['seed'])
        fp.add(r['opening'])
    return seeds, fp


def plan():
    checked_files(SOURCE)
    cfg = prior.plan()
    pool = read(prior.PREVIOUS/'plan.json')['train']
    if (len(pool)!=9 or set(pool) & set(MAIN_LAYOUTS) or cfg['baseline']!=prior.BASE_SHA or
            cfg['inputs']['weights']['t0_g2'] != cfg['inputs']['weights']['t1_g2']):
        raise ValueError('wrong generation or layout split')
    return dict(schema='joint-team/1', inputs=cfg['inputs'], baseline=cfg['baseline'], tier=7,
                roles=5, seconds=120, trainBatch=TRAIN, evalBatch=BATCH, steps=STEPS, seed=SEED,
                unfreeze=START, lr=LR, temperatures=TEMP, horizonTicks=HORIZON, checkpoints=list(PICKS),
                train=[[[pool[(3*i+j)%9], SEED+i*1000+j*100+s*40, s] for j in range(3) for s in (0,1)]
                       for i in range(STEPS)],
                development=[[m,729122813+i*100,s] for i,m in enumerate(pool) for s in (0,1)],
                ablateLayouts=[pool[i] for i in (1,4,6)],
                evaluation=[[b,m,seed+j*100+1000*i] for b,seed in enumerate((813172731,927127381))
                            for i in range(8) for j,m in enumerate(MAIN_LAYOUTS)],
                actor='joint on-policy, command four actions, space best two, N7 free combat proposals',
                critic='independent team state value; outcome plus damage potential and head-specific TD windows',
                constraints='on training samples, mean combat TV <= .04, hold probability >= .80 of anchor',
                selection='max total wins then fewer timeouts then earlier checkpoint, development only',
                criterion='strictly more wins in EACH batch, equal attack and defense; report pooled CI separately',
                bootstrapSeed=44827, replicates=20000, serverSeeds=[41552741,41552847])


def register(out):
    out.mkdir(exist_ok=True)
    if (out/'plan.json').exists():
        raise ValueError('use an empty output directory')
    cfg = plan()
    old, openings = historical()
    groups = [[s for jobs in cfg['train'] for _,s,_ in jobs],
              sorted({s for _,s,_ in cfg['development']}), [s for _,_,s in cfg['evaluation']]]
    flat = sum(groups, [])
    if [len(g) for g in groups] != [STEPS*6,9,48] or len(set(flat))!=len(flat) or old.intersection(flat):
        raise ValueError('seed overlap')
    write(out/'plan.json', cfg)
    write(out/'registered.json', dict(sha=sha256_file(out/'plan.json'), priorSeeds=len(old),
                                      priorOpenings=len(openings), overlap=0))
    print(read(out/'registered.json'))


def verify(out):
    cfg = read(out/'plan.json')
    if cfg != plan() or sha256_file(out/'plan.json') != read(out/'registered.json')['sha']:
        raise ValueError('changed plan')
    return cfg


if __name__ == '__main__':
    register(Path(sys.argv[1]))
