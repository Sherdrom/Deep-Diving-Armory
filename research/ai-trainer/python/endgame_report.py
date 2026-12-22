"""Paired whole-game audit and isolated safety gate for the locked endgame actor."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import product
import json
from pathlib import Path

import numpy as np

from arena_pace import category
from combat_main import MAIN_LAYOUTS, checked_files, read, sha256_file, write
from endgame_plan import BASE, CHECKPOINTS, EVAL, SOURCE, STEPS, history, verify_plan
from endgame_rollout import actor, begin, evaluate_job, opening
from endgame_train import choose, code_hashes, counts

ARMS = ('baseline', 'candidate')
METRICS = ('wins', 'losses', 'timeouts', 'seconds', 'noContact', 'stalemate', 'remnants')


def locked(out):
    cfg = verify_plan(out)
    seal = read(out / 'locked.json')
    if seal['code'] != code_hashes() or any(sha256_file(out / p) != h for p, h in seal['hashes'].items()):
        raise ValueError('locked candidate or inputs changed')
    scores = {}
    _, prior = history()
    used = set()
    for n in range(1, STEPS+1):
        rows = read(out / f'jobs-{n:02d}.json')['rows']
        if [[r['layout'], r['seed'], r['side']] for r in rows] != cfg['train'][n-1]:
            raise ValueError('unexpected training schedule')
        used.update(r['opening'] for r in rows)
    if len(used) != 6*STEPS or prior & used:
        raise ValueError('training isolation')
    previous = None
    for step in (0, *CHECKPOINTS):
        rows = read(out / f'dev-{step:02d}.json')
        if [[r['layout'], r['seed'], r['side']] for r in rows] != cfg['development']:
            raise ValueError('unexpected development schedule')
        starts = [r['opening'] for r in rows]
        if (len(set(starts)) != 9 or previous is not None and previous != starts
                or any(len(r['games']) != EVAL for r in rows)):
            raise ValueError('development starts')
        previous = starts
        scores[step] = counts(rows)
    if (used | prior) & set(previous):
        raise ValueError('development isolation')
    step = choose(scores)
    if read(out / 'selection.json') != dict(scores={str(k): v for k,v in scores.items()}, selected=step):
        raise ValueError('selection does not replay')
    bundle = read(out / 'candidate.json')
    actor(bundle)
    if bundle != read(out / f'actor-{step:02d}.json'):
        raise ValueError('candidate changed')
    base = read(BASE)
    if base['layers']['logits'] == bundle['layers']['logits']:
        raise ValueError('unchanged combat head')
    base['layers']['logits'] = bundle['layers']['logits']
    if base != bundle:
        raise ValueError('changes outside six action logits')
    return cfg, prior | used | set(previous), bundle


def evaluate(out, workers):
    cfg, prior, bundle = locked(out)
    if (out / 'results.jsonl').exists() or (out / 'openings.json').exists():
        raise ValueError('cannot repeat validation')
    baseline = read(BASE)
    starts = [opening(begin(m, seed, baseline, EVAL).env) for _, m, seed in cfg['evaluation']]
    if len(set(starts)) != 48 or set(starts) & prior:
        raise ValueError('evaluation isolation')
    write(out / 'openings.json', dict(history=len(prior), overlap=0, hashes=starts,
                                     evaluator=sha256_file(Path(__file__)), seal=sha256_file(out/'locked.json')))
    jobs = [(m, seed, s, model, arm, b) for b, m, seed in cfg['evaluation']
            for arm, model in zip(ARMS, (baseline, bundle)) for s in (0, 1)]
    with ProcessPoolExecutor(workers) as pool, (out / 'results.jsonl').open('x') as stream:
        for n, row in enumerate(pool.map(evaluate_job, jobs)):
            if row['opening'] != starts[n//4]:
                raise ValueError('unpaired start')
            print(json.dumps(row, allow_nan=False), file=stream, flush=True)
            if (n+1) % 12 == 0:
                print(n+1, '/', len(jobs), flush=True)
    report = summarize(out)
    write(out / 'report.json', report)
    print(report['groups']['all/all/both'], flush=True)


def measure(row):
    stats = row['stats']
    if (stats.get('illegal') or stats.get('safetyFault') or stats['choices'] !=
            stats.get('early', 0)+stats.get('heldChanges', 0)):
        raise ValueError('unsafe policy')
    result = Counter()
    seconds = 0.
    if [g['game'] for g in row['games']] != list(range(EVAL)):
        raise ValueError('missing game')
    for g in row['games']:
        a, b = g['alive0'], g['alive1']
        expected = (1 if b == 0 else -1 if a == 0 else 0) * (1-2*row['side'])
        if (expected != g['outcome'] or not 0 < g['seconds'] <= 120 or (expected == 0 and g['seconds'] != 120)
                or g['sight'] is not None and not 0 <= g['sight'] <= g['seconds']):
            raise ValueError('invalid game termination')
        result[{1:'wins', -1:'losses', 0:'timeouts'}[expected]] += 1
        result[category(dict(g, timeout=expected == 0))] += 1
        seconds += g['seconds']
    result['seconds'] = seconds
    return np.array([result[k] for k in METRICS], dtype=float)


def paired(rows, keys, sides, cfg):
    # Resample independent opening groups, never individual lanes or roles.
    totals, matrices = {}, []
    for arm in ARMS:
        matrix = np.array([[sum(rows[b, m, seed, s, arm] for s in sides)
                            for seed in seeds] for (b,m), seeds in keys])
        games = int(matrix[..., :3].sum())
        stats = dict(zip(METRICS, matrix.sum((0, 1)).astype(int).tolist()))
        stats.update(games=games, seconds=float(matrix[..., 3].sum() / games))
        totals[arm] = stats
        matrices.append(matrix)
    delta = (matrices[1]-matrices[0]) * np.array([100,100,100,1,100,100,100]) / (EVAL * len(sides))
    rng = np.random.default_rng(cfg['bootstrapSeed'])
    samples = np.zeros((cfg['replicates'], len(METRICS)))
    for group in delta:
        p = np.full(len(group), 1/len(group))
        samples += rng.multinomial(len(group), p, size=len(samples)) @ group
    interval = np.percentile(samples / (len(delta) * delta.shape[1]), [2.5, 97.5], axis=0)
    return dict(**totals, delta=dict(zip(METRICS, delta.mean((0, 1)).tolist())),
                ci95=dict(zip(METRICS, interval.T.tolist())))


def passed(baseline, candidate):
    if candidate['games'] != baseline['games'] or not baseline['games']:
        raise ValueError('unequal denominators')
    return (candidate['wins'] >= baseline['wins'] and
            100*(baseline['timeouts'] - candidate['timeouts']) >= 5*baseline['games'])


def summarize(out):
    cfg, prior, _ = locked(out)
    openings = read(out / 'openings.json')
    if (openings['evaluator'] != sha256_file(Path(__file__)) or openings['seal'] != sha256_file(out/'locked.json')
            or len(set(openings['hashes'])) != 48 or prior & set(openings['hashes'])
            or openings['history'] != len(prior)):
        raise ValueError('isolation or lock mismatch')
    starts = {}
    strata = {}
    for item, fp in zip(cfg['evaluation'], openings['hashes'], strict=True):
        b, m, seed = item
        starts[b,m,seed] = fp
        strata.setdefault((b,m), []).append(seed)
    rows = {}
    behavior = {a:Counter() for a in ARMS}
    raw = out / 'results.jsonl'
    for r in map(json.loads, raw.read_text().splitlines()):
        k = r['batch'], r['layout'], r['seed']
        key = (*k, r['side'], r['mode'])
        if key in rows or starts[k] != r['opening'] or r['side'] not in (0,1):
            raise ValueError('duplicate or mismatched rollout')
        rows[key] = measure(r)
        behavior[r['mode']].update(r['stats'])
    if len(rows) != 192:
        raise ValueError('incomplete comparison')
    groups = {}
    for batch, layout in product(('all', 0, 1), ('all', *MAIN_LAYOUTS)):
        keys = [(k, v) for k, v in strata.items() if batch in ('all', k[0]) and layout in ('all', k[1])]
        for role, sides in (('both',[0,1]), ('defense',[0]), ('attack',[1])):
            groups[f'{batch}/{layout}/{role}'] = paired(rows, keys, sides, cfg)
    main = groups['all/all/both']
    return dict(passed=passed(main['baseline'], main['candidate']), groups=groups, behavior=behavior,
                rawSHA256=sha256_file(raw), games=len(rows)*EVAL, openingGroups=len(starts))


def safety(data, bundle, dll, cfg):
    if (data['games'] != 6 or len(data['rows']) != 6 or sha256_file(dll) != data['dll']
            or any(data['weights'][f't{s}_cmb'] != sha256_file(bundle) for s in (0, 1))
            or any(data['weights'][k] != h for k,h in cfg['inputs']['weights'].items() if not k.endswith('_cmb'))):
        raise ValueError('native inputs changed')
    counters = Counter()
    pairs = set()
    for r in data['rows']:
        job = r['job']
        if job['recordTraj'] or job['tier'] != 7 or job['arm'] != 'mirror':
            raise ValueError('wrong safety configuration')
        pairs.add((job['map'], job['seed']))
        for team in ('neural0', 'neural1'):
            stats = r[team]
            if (stats['combat'] != 'override' or stats['mode'] != 'on' or
                    min(int(stats[k]) for k in ['combatDec','inferences','intentHeld','intentEarly']) <= 0 or
                    int(stats['intentChoices']) != int(stats['intentHeld']) + int(stats['intentEarly'])):
                raise ValueError('inactive policy')
            for k in ('inferences','combatDec','intentChoices','intentHeld','intentEarly','intentForced',
                      'intentIllegal','intentSafety','sameFrameSafetyYield'):
                counters[k] += int(stats[k])
    if (len(pairs) != 6 or len({m for m,_ in pairs}) != 3 or {s for _,s in pairs} != set(cfg['serverSeeds'])
            or counters['intentIllegal'] or counters['sameFrameSafetyYield'] or not counters['intentSafety']):
        raise ValueError('safety check failed')
    return dict(games=6, model=sha256_file(bundle), dll=data['dll'], **counters)


def native(out, workers, dll):
    from combat_block import run_arena
    cfg, _, _ = locked(out)
    if summarize(out) != read(out/'report.json') or (out/'native.json').exists() or not dll.is_file():
        raise ValueError('need complete offline results, scratch DLL and unused server check')
    candidate = out / 'candidate.json'
    files = dict(checked_files(SOURCE), t0_cmb=candidate, t1_cmb=candidate)
    data, _ = run_arena(out, 'native', files, cfg['serverSeeds'], workers, server_dll=dll, record_traj=False)
    locked(out)
    write(out / 'safety.json', safety(data, candidate, dll, cfg))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase', choices=['evaluate','native','verify'])
    parser.add_argument('out', type=Path)
    parser.add_argument('--workers', type=int, default=6)
    parser.add_argument('--server-dll', type=Path)
    args = parser.parse_args()
    d = args.out.resolve()
    if args.phase == 'evaluate':
        evaluate(d, args.workers)
    elif args.phase == 'native':
        native(d, args.workers, args.server_dll.resolve())
    elif summarize(d) != read(d/'report.json'):
        raise ValueError('offline report mismatch')
    else:
        print('Offline paired results verified')
