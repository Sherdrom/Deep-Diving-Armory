"""Pre-register the endgame experiment without opening the formal holdout."""
from pathlib import Path
import json
import sys

from combat_main import MAIN_LAYOUTS, checked_files, read, sha256_file, validation_plan, write

RUNS = Path(__file__).resolve().parents[1] / "runs"
SOURCE = RUNS / "guard-overnight-RJ0FlhCd/through80"
PREVIOUS = RUNS / "guard-intent8-ySoBGtAr"
BASE = PREVIOUS / "learned.json"
BASE_SHA = "42642a63d2be96bd9ac1a0bdb00ef06c9cd229f5a4c9e7eef214b0a986827224"
STEPS = 12
CHECKPOINTS = (4, 8, 12)
FORKS = (60, 90)
SIZE = 48
EVAL = 24
ACTOR_LR = .012
SEED = 231771901


def scoring():
    return [[batch, layout, start + 1000 * rep + i * 100]
            for batch, start in enumerate((412107313, 516873331))
            for rep in range(8) for i, layout in enumerate(MAIN_LAYOUTS)]


def plan():
    checked_files(SOURCE)
    info = read(PREVIOUS / 'plan.json')
    gate = read(BASE)
    policy = gate.pop("movementIntent")
    layouts = validation_plan()['trainingLayouts']
    if (sha256_file(BASE) != BASE_SHA or policy['window'] != 8 or policy['mode'] != 'learned'
            or gate != read(SOURCE / "initial.json") or info['inputs']['champion'] != 78
            or layouts != info['train'] or set(layouts).intersection(MAIN_LAYOUTS) or len(layouts) != 9):
        raise ValueError("wrong anchor or split")
    train = [[[layouts[(3 * step + j) % 9], SEED + step * 1000 + j * 100 + side * 50, side]
              for j in range(3) for side in (0, 1)] for step in range(STEPS)]
    dev = [[name, 319114827 + i * 100, side] for i, name in enumerate(layouts) for side in (0, 1)]
    return dict(schema='endgame/1', champion=78, baseline=BASE_SHA, inputs=info['inputs'], gate=policy,
                train=train, development=dev, evaluation=scoring(), jobsPerUpdate=6, trainingBatch=SIZE,
                evaluationBatch=EVAL, seconds=120, tier=7, teamSize=5, seed=SEED,
                forks=list(FORKS), forkPolicy='first eligible after sight, both teams live, either 1-2; no clock reset',
                steps=STEPS, checkpoints=list(CHECKPOINTS), actorLR=ACTOR_LR, actorEpochs=3,
                actor='free six-way only, N7 temperature, clipped PPO, frozen 2s gate, anchor KL',
                critic='independent central combat MLP, Monte Carlo, preceding updates only',
                mix=[.5, .5], reward='win 3 + remaining fraction, timeout -1, loss -2; low-water damage and delay',
                select='maximize 2*winGain - timeoutGain on development, prefer non-decreasing wins, earlier breaks ties',
                criteria='unrounded paired equal roles win gain >= 0 and timeout gain <= -5pp, full games only',
                bootstrapSeed=118127, replicates=20000, serverSeeds=[41552741,41552847])


def history():
    old = read(PREVIOUS / 'seed-check.json')
    seeds = set(old['oldSeeds']) | set(old['newSeeds'])
    openings = set()
    for path in old['history']:
        for arm in read(RUNS / Path(path).relative_to('../runs'))['batches'].values():
            for r in arm:
                seeds.add(r['seed'])
                openings.add(r['opening'])
    for run in (Path(old['first']), PREVIOUS):
        for r in map(json.loads, (run / 'results.jsonl').read_text().splitlines()):
            seeds.add(r['seed'])
            openings.add(r['opening'])
        for step in read(run / 'training.json'):
            for r in step['rows']:
                seeds.add(r['seed'])
                openings.add(r['opening'])
    return seeds, openings


def preregister(out):
    out.mkdir(exist_ok=True)
    if (out / 'plan.json').exists():
        raise ValueError('new run directory required')
    cfg = plan()
    seeds, openings = history()
    groups = [{row[1] for step in cfg['train'] for row in step}, {r[1] for r in cfg['development']},
              {r[2] for r in cfg['evaluation']}]
    used = seeds.copy()
    for block, size in zip(groups, (STEPS * 6, 9, 48)):
        if block & used or len(block) != size:
            raise ValueError('opening reused')
        used |= block
    write(out / 'plan.json', cfg)
    write(out / 'registered.json', dict(plan=sha256_file(out / 'plan.json'), priorSeeds=len(seeds),
                                        priorOpenings=len(openings), groups=[sorted(g) for g in groups]))
    print(read(out / 'registered.json')['plan'])


def verify_plan(out):
    cfg = read(out / 'plan.json')
    if cfg != plan() or sha256_file(out / 'plan.json') != read(out / 'registered.json')['plan']:
        raise ValueError('plan changed')
    return cfg


if __name__ == '__main__':
    preregister(Path(sys.argv[1]))
