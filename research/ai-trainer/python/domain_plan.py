"""Immutable protocol, including the separate native transfer diagnostic."""
import json
from pathlib import Path
import shutil
import sys

import numpy as np
from domain_arena import DOMAINS, TRAIN, TEST
from endgame_plan import BASE, BASE_SHA, EVAL, MAIN_LAYOUTS, RUNS, SOURCE, plan as baseline_plan
from endgame_audit import require
from combat_main import read, sha256_file as sha, validation_plan

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'native'))
import paired_accept as native
from paired_accept import put

FIFTH = RUNS/'guard-native-KADd5fUu'
ARMS = ('plain', 'randomized')
STEPS, REPS, LR, DRAW = 6, 3, .055, 1726107753
PREFLIGHT = 1703930111


def history():
    fourth = native.FOURTH
    cfg = read(fourth/'plan.json')
    seeds = set(read(FIFTH/'history.json')['seeds'])
    seeds.update(g['seed'] for g in read(FIFTH/'plan.json')['groups'])
    seeds.update([cfg['probeSeed'], PREFLIGHT, *cfg['serverSeeds']])
    seeds.update(s for row in cfg['trainSeeds'] for s in row)
    seeds.update(j[1] for j in cfg['development'])
    seeds.update(j[2] for j in cfg['evaluation'])
    starts = set(read(fourth/'history.json')['openings'])
    starts.update(read(fourth/'locked.json')['starts'].values())
    with (fourth/'results.jsonl').open() as f:
        starts.update(json.loads(line)['opening'] for line in f)
    return dict(seeds=sorted(seeds), openings=sorted(starts))


def native_schedule():
    spec = []
    for i, g in enumerate(native.schedule()[:6]):
        role = ('defense', 'attack')[i % 2]
        # Same defending faction for both roles within each map. Reverse the
        # model order on the other role and rotate which role goes first by map.
        f0, f1 = ('sep','co') if i % 3 == 1 else ('co','sep')
        job = native.jobs([dict(g, order=[role], seed=1911770101+i*503,
                                team0Faction=f0, team1Faction=f1)])[0]
        for arm in (ARMS if i in (0,4,5) else ARMS[::-1]):
            spec.append(dict(job, **{f'team{i%2}Combat':arm}))
    first = spec[::2]
    def learner(j):
        return 'team0' if j['arm']=='defense' else 'team1'
    require(len({(j['map'],j['arm']) for j in first}) == 6 and
            sum(j[learner(j)+'Faction']=='co' for j in first) == 3 and
            sum(j[learner(j)+'Combat']=='plain' for j in first) == 3 and
            len({(j['arm'],j[learner(j)+'Combat']) for j in first}) == 4, 'native imbalance')
    return spec


def training(layouts):
    rng = np.random.default_rng(DRAW)
    return [[dict(step=i+1, layout=layouts[(4*i+j) % 9], seed=1711002001+10000*i+401*j,
                  side=side, arm=a, domain='standard' if a == 'plain' else TRAIN[k])
             for j, k in enumerate(rng.permutation(len(TRAIN))) for side in (0, 1) for a in ARMS]
            for i in range(STEPS)]


def evaluation():
    return [dict(batch=b, layout=m, seed=1804017101+b*1000000+i*10000+j*503,
                 domain=d, side=s, arm=a)
            for b in (0, 1) for i, m in enumerate(MAIN_LAYOUTS) for j in range(REPS)
            for d in TEST for s in (0, 1) for a in ('anchor', *ARMS)]


def code_paths():
    files = ('domain_plan domain_experiment domain_arena domain_native domain_score '
             'combat_intent combat_main combat_override graph_torch selfplay_env selfplay_train '
             'intent_experiment endgame_rollout endgame_plan endgame_report endgame_audit '
             'league_score arena_pace').split()
    return [HERE/(k+'.py') for k in files] + [native.HERE/k for k in (*native.CODES,'paired_report.py')]


def plan():
    base = baseline_plan()
    cfg = native.frozen(FIFTH)
    layouts = validation_plan()['trainingLayouts']
    require(base['baseline'] == BASE_SHA and base['gate'] == cfg['gate'], 'wrong baseline')
    return dict(schema='domain/1', anchor=BASE_SHA, weights=cfg['weights'], inputs=base['inputs'],
                code={p.name:sha(p) for p in code_paths()}, previousNative=sha(FIFTH/'registered.json'),
                gate=base['gate'], opponent='unmodified g78', teamSize=5, tier=7, seconds=120, lanes=EVAL,
                probe=[dict(layout='deep_close_combat_4#0', seed=1705841201, domain=d, side=0)
                       for d in ('standard','fast','light')],
                preflight=PREFLIGHT, axes=['speed','hit_chance'],
                multipliers={k:list(v) for k,v in DOMAINS.items()}, samplerSeed=DRAW,
                sampler='balanced random permutation each step, shared by side, independent of arena seed',
                steps=STEPS, train=training(layouts), evaluation=evaluation(), replicates=20000,
                optimizer='Adam float64 on 15 gate weights, stage-one ordered returns and Bernoulli gradient',
                learningRate=LR, selection='final only, no development, tuning or retries',
                bootstrapSeed=1730261033, repeats=REPS,
                interval='percentile paired within batch x map, resample whole seeds across all lanes, roles and domains',
                criterion='held pooled wins DR minus plain lower 95% > 0, positive in each held domain and batch, '
                          'pooled gain vs anchor > 0, standard vs both wins >= -2pp and timeouts <= +2pp, safe',
                scope='one diagnostic, one paired training run, one sealed evaluation. No champion changes.',
                nativeJobs=native_schedule(), workers=8, nativeWorkers=6,
                nativeRule='descriptive even on offline failure of effect. One isolated server per game. '
                           'Retain all initial differences including XY, inventory, IDs and lighting. '
                           'Apply P5 comparator for diagnostics only. No replacement. Stop on invalid route, '
                           'roster, load, hash, clock, terminal, crash, timeout or illegal continuation. '
                           'Zero choices limits interpretation. No native selection.')


def verify_split(cfg, old):
    jobs = [cfg['probe'], sum(cfg['train'], []), cfg['evaluation'], cfg['nativeJobs']]
    seeds = [{j['seed'] for j in group} for group in jobs]
    require(list(map(len, seeds)) == [1, 4*STEPS, 6*REPS, 6] and
            len(set.union(*seeds)) == sum(map(len, seeds)) and
            not (set.union(*seeds) | {DRAW, cfg['bootstrapSeed']}) & set(old['seeds']),
            'seed collision')
    require(not set(TRAIN) & set(TEST) and not {j['layout'] for j in jobs[1]} & set(MAIN_LAYOUTS),
            'holdout contamination')


def register(out):
    cfg, old = plan(), history()
    verify_split(cfg, old)
    (out/'source').mkdir()
    for p in code_paths():
        shutil.copy2(p, out/'source'/p.name)
    put(out/'history.json', old)
    put(out/'plan.json', cfg)
    put(out/'registered.json', dict(plan=sha(out/'plan.json'), history=sha(out/'history.json'),
                                   excludedSeeds=len(old['seeds']), excludedOpenings=len(old['openings'])))
    print(read(out/'registered.json'), flush=True)


def registered(out):
    seal = read(out/'registered.json')
    require(all(sha(out/(k+'.json')) == seal[k] for k in ('plan','history')), 'registration changed')
    cfg = read(out/'plan.json')
    require(cfg == plan() and all(sha(out/'source'/f) == h for f,h in cfg['code'].items()), 'plan drift')
    verify_split(cfg, read(out/'history.json'))
    return cfg
