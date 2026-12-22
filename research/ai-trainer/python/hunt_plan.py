"""One registered attack-only comparison. No holdout rollouts during registration."""
import json
from pathlib import Path
import shutil

import numpy as np

from combat_main import validation_plan
from domain_plan import FIFTH, HERE, MAIN_LAYOUTS, RUNS, native, put, read, sha, code_paths
from domain_arena import DOMAINS, TRAIN, TEST
from endgame_audit import require
from endgame_plan import BASE, BASE_SHA, SOURCE
from graph_torch import canonical, pin
from hunt_arena import BLOCK, initial

SIXTH = RUNS/'guard-domain-kyLkrwXv'
ARMS = ('basic','hunt')
MODES = ('anchor', *ARMS)
STEPS, REPS = 8, 4
NOISE, SHUFFLE, BOOT = 1923010013, 1923010071, 1923010123
RADIUS, RATE, SCALE, LIMIT = .12, .075, .05, .27


def prior():
    old = read(SIXTH/'history.json')
    six = read(SIXTH/'plan.json')
    seeds = set(old['seeds']) | {six['preflight'],six['samplerSeed'],six['bootstrapSeed'],1918223001}
    starts = set(old['openings']) | set(read(SIXTH/'locked.json')['starts'].values())
    starts.update(read(SIXTH/'report.json')['openings'].values())
    for j in [*sum(six['train'],[]), *six['evaluation'], *six['probe'], *six['nativeJobs']]:
        seeds.add(j['seed'])
    starts.add('f42ebeb826685ba838fde3198e0925fffed04507de521ce3ab8ce08a925ae42e')
    return dict(seeds=sorted(seeds), openings=sorted(starts))


def schedule():
    maps = validation_plan()['trainingLayouts']
    rng = np.random.default_rng(SHUFFLE)
    order = [str(d) for _ in range(2) for d in rng.permutation(TRAIN)]
    rounds = []
    for i,d in enumerate(order):
        k = rng.integers(4)
        rounds.append([dict(step=i+1, layout=maps[(4*i+j)%9],seed=1931310401+i*10000+j*401,
                            domain=d if j==k else 'standard',arm=a,sign=v)
                       for j in range(4) for a in ARMS for v in (1,-1)])
    return rounds


def evaluation():
    return [dict(batch=b,layout=m,seed=1973210101+b*1000000+i*10000+j*503,domain=d,arm=a)
            for b in (0,1) for i,m in enumerate(MAIN_LAYOUTS) for j in range(REPS)
            for d in TEST for a in MODES]


def transfer():
    jobs = []
    for i,g in enumerate(native.schedule()[:6]):
        job = native.jobs([dict(g,order=['attack'],seed=2027121101+601*i)])[0]
        for name in (('anchor','hunt') if i in (0,1,5) else ('hunt','anchor')):
            jobs.append(dict(job,team1G1=name))
    # Avoid confounding all first launches with a single attacking faction.
    require(len({(j['map'],j['team1G1']) for j in jobs[::2]})==6 and
            len({(j['map'],j['team1Faction']) for j in jobs[::2]})==6 and
            len({(j['team1G1'],j['team1Faction']) for j in jobs[::2]})==4 and
            sum(j['team1G1']=='anchor' for j in jobs[::2])==3,'unbalanced transfer')
    return jobs


def sources():
    names = ['hunt_plan','hunt_arena','hunt_experiment','hunt_score','hunt_native','guard_runtime',
             'eval_sim','combat_block','sim_env']
    return code_paths()+[HERE/(n+'.py') for n in names]


def plan():
    cfg = native.frozen(FIFTH)
    files = native.roster()
    require(sha(BASE)==BASE_SHA and cfg['weights']=={k:sha(v) for k,v in files.items()},'frozen weights')
    rng = np.random.default_rng(NOISE)
    return dict(schema='hunt/1',source=str(SOURCE),champion=78,weights=cfg['weights'],
                inputs=sha(SOURCE/'inputs.json'),base=pin(canonical(initial())),mask=BLOCK,
                nativeLock=sha(FIFTH/'registered.json'),sixthLock=sha(SIXTH/'evaluated.json'),
                code={p.name:sha(p) for p in sources()},tier=7,team=5,lanes=24,seconds=120,workers=8,
                training=schedule(),evaluation=evaluation(),nativeJobs=transfer(),nativeWorkers=6,
                noiseSeed=NOISE,domainSeed=SHUFFLE,bootstrapSeed=BOOT,replicates=20000,reps=REPS,
                factors={k:list(v) for k,v in DOMAINS.items()},
                directions=rng.choice([-1,1],size=(STEPS,32)).tolist(),steps=STEPS,radius=RADIUS,
                learningRate=RATE,scale=SCALE,limit=LIMIT,
                search='score weights only. Matched +/- directions. step=rate*tanh(mean paired reward gap/scale), '
                       'clip coordinates about start. Last model only. No development, retries or extra training.',
                basic='attack win=1 timeout=0 loss=-1',
                hunt='basic minus .15*peak missing attackers/5. Nonloss only: +.10 early routed sight with >=4, '
                     '+.12 routed reacquisition, +.18 split followed by shared sight. Once favorable with free '
                     'choice: +.25 win, -.10 otherwise. All binary, no distance or separation reward.',
                policy='both trained arms and reference mask combatHeat and covered inside attack G1 only. '
                       'Original frozen G2 local inputs remain. Fixed G78 defender, phase-one attack gate.',
                criterion='held win gain vs basic and anchor lower paired 95% >0 and positive each batch/domain, '
                          'standard wins >= -2pp vs both, pooled held and standard timeouts and remnant timeouts '
                          'not higher vs either, mean missing attackers not higher by >0.10. Safe execution.',
                bootstrap='stratify by map x batch. Sample four seeds per stratum preserving all lanes, arms, domains. '
                          'Percentile limits. Favorable conversion uses resampled numerator/denominator.',
                native='12 offline games, six paired seeds. Faction balanced per map. Same attack gate, only G1 differs. '
                       'P5 comparator descriptive only. Keep all initial differences. Stop on load, process, route, '
                       'safety, identity or terminal error. Zero calls limit interpretation. No native selection.')


def split(cfg,history):
    jobs = sum(cfg['training'],[])
    groups = [jobs,cfg['evaluation'],cfg['nativeJobs']]
    seeds = [{j['seed'] for j in group} for group in groups]
    require(list(map(len,seeds))==[32,24,6] and len(set.union(*seeds))==62 and
            not (set.union(*seeds)|{NOISE,SHUFFLE,BOOT})&set(history['seeds']), 'seed overlap')
    require(len({j['layout'] for j in jobs})==9 and not {j['layout'] for j in jobs}&set(MAIN_LAYOUTS)
            and not {j['domain'] for j in jobs}&set(TEST[1:]), 'split overlap')


def register(out):
    c,h = plan(),prior()
    split(c,h)
    (out/'source').mkdir()
    for p in sources():
        shutil.copy2(p,out/'source'/p.name)
    put(out/'history.json',h)
    put(out/'plan.json',c)
    put(out/'registered.json',dict(plan=sha(out/'plan.json'),history=sha(out/'history.json'),
                                   excludedSeeds=len(h['seeds']),excludedOpenings=len(h['openings'])))
    print(read(out/'registered.json'),flush=True)


def registered(out):
    reg = read(out/'registered.json')
    require(all(sha(out/(k+'.json'))==reg[k] for k in ('plan','history')), 'registration changed')
    cfg = read(out/'plan.json')
    require(cfg==plan() and all(sha(out/'source'/k)==v for k,v in cfg['code'].items()),'program or plan drift')
    split(cfg,read(out/'history.json'))
    return cfg
