"""Registered single-use 5v5 DedicatedServer comparisons. A fresh offline process per game."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import permutations
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

from eval_arena import ARENA_MAPS, OPENINGS, compile_arena_probe, prepare_arena
from evaluate import SEEDS, stop
from paired_score import ARMS, require, summarize, validate
from stage import DLL, GAME, HERE, MOD, ROOT, sha

sys.path.insert(0,str(ROOT/'python'))
from combat_main import checked_files, read
from endgame_plan import BASE, BASE_SHA, RUNS, SOURCE

FOURTH = RUNS/'guard-league-3a2hEC22'
ROUTE = dict(team0G1='t0_g1',team0Cmd='t0_cmd',team0G2='t0_g2',team0Combat='t0_cmb',team0Tactics='t0_tac',
             team1G1='t1_g1',team1G2='t1_g2',team1Combat='t1_cmb',team1Tactics='t1_tac')
COUNTERS = ('inferences','commandCalls','spatialPicks','reachedPoint','combatDec','intentChoices','intentHeld',
            'intentEarly','intentForced','intentSafety','intentIllegal','sameFrameSafetyYield','preUrgentSkipped')
CODES = ('paired_accept.py','paired_score.py','eval_arena.py','stage.py','evaluate.py','ArenaProbe.cs','host.c')


def put(path,obj):
    with path.open('x') as f:
        json.dump(obj,f,ensure_ascii=False,allow_nan=False,indent=2)
        f.write('\n')


def history():
    prior = read(FOURTH/'history.json')
    seeds = set(prior['seeds']) | set(SEEDS) | set(range(27255,27263))
    seeds.update((41552741,41552847,1001340341))
    sources = {}
    # Include the native arena and probe archives as well as simulator runs. Ignore
    # compiler products, staged games and other runs of this same frozen protocol.
    pattern = re.compile(rb'"(?:[a-zA-Z]*[sS]eeds?|SEEDS)"\s*:\s*(\d+|\[[\s\d,]+\])')
    for path in sorted(RUNS.rglob('*.json*')):
        rel = path.relative_to(RUNS)
        if (rel.parts[0].startswith('guard-native-') or path.suffix not in ('.json','.jsonl') or
                set(rel.parts) & {'unit','obj-tmp','source','dotnet','scratch','obj','bin'}):
            continue
        found = {int(s) for val in pattern.findall(path.read_bytes()) for s in re.findall(rb'\d+',val)}
        if found:
            seeds.update(found)
            sources[str(rel)] = sorted(found)
    return dict(seeds=sorted(seeds),sources=sources)


def roster():
    files = checked_files(SOURCE)
    bundle = read(BASE)
    gate = bundle.pop('movementIntent')
    require(sha(BASE)==BASE_SHA and gate['mode']=='learned' and gate['window']==8
            and read(SOURCE/'inputs.json')['champion']==78
            and bundle==read(files['t0_cmb'])==read(files['t1_cmb']), 'incorrect champion or extension')
    return dict(files,learned=BASE)


def schedule():
    orders = list(permutations(ARMS))
    groups = []
    for b,start in enumerate((1507430101,1606593301)):
        for i in range(4):
            for j,m in enumerate(ARENA_MAPS):
                seed = start+100*j+i
                home,target = OPENINGS[m][i%len(OPENINGS[m])]
                f0,f1 = ('co','sep') if (i+b+j)%2==0 else ('sep','co')
                order = list(orders[(3*i+j+3*b)%6])
                groups.append(dict(batch=b,map=m,seed=seed,home=home,target=target,
                                   side=1 if (i//2+b+j)%2==0 else -1,team0Faction=f0,team1Faction=f1,
                                   tier=7,team0Neural=True,team1Neural=True,recordTraj=False,
                                   openingStats=True,pairedAudit=True,maxFrames=10800 if j==2 else 7200,order=order))
    return groups


def jobs(groups):
    result = []
    for g in groups:
        for arm in g['order']:
            job = dict(g,arm=arm,**ROUTE)
            del job['order']
            if arm in ARMS[1:]:
                job[f'team{ARMS.index(arm)-1}Combat']='learned'
            result.append(job)
    return result


def plan(out):
    files = roster()
    deps = read(GAME/'DedicatedServer.deps.json')
    version = next(k.split('/')[1] for k in deps['targets'][deps['runtimeTarget']['name']]
                   if k.startswith('DedicatedServer/'))
    return dict(schema='native-paired/1',champion=78,baseline='unmodified combat_gen78',candidate=BASE_SHA,
                weights={k:sha(v) for k,v in files.items()},routes=ROUTE,gate=read(BASE)['movementIntent'],
                inputs=sha(SOURCE/'inputs.json'),engine=version,dll=sha(out/'scratch'/DLL),
                sources={p:sha(HERE/p) for p in CODES},
                binaries={p.name:sha(p) for p in sorted((out/'probe').glob('Probe*'))},
                runtime={f:sha(GAME/f) for f in ('DedicatedServer.dll','BarotraumaCore.dll','DedicatedServer.deps.json')},
                maps={m:sha(MOD/'sub'/(m+'.sub')) for m in ARENA_MAPS},
                slots=['leader','sniper','heavy','grenadier','soldier'],counters=list(COUNTERS),
                groups=schedule(),workers=6,physicalGames=72,positionTolerance=.1,numericTolerance=.001,
                comparator='all triples retained. Compare release and spawn XY, team, hull, prefab, role, slot, '
                           'tier, facing, health, radio, heat, inventory, weapons, ammo, armor, talents. '
                           'Ignore entity ID and item enumeration. Compare hull geometry and visibility.',
                threshold='all 48 pair checks comparable, live safety, pooled >=3pp and paired 95% lower >0, '
                          'both batches >0, each role >=0. Non-comparable or inactive => descriptive only.',
                metrics='full denominator, dead and incapacitated units are counted separately and both '
                        'excluded from active strength. Sight = sampled eng '
                        'every 15 frames. Timeouts: no sight, else any side <=2, else stalemate.',
                bootstrapSeed=5205701,replicates=20000,
                methods='stratify batch x map, resample four whole triples with replacement, pair both roles '
                        'with their shared mirror, percentile CI. No exclusion or replacement.',
                server='one new isolated process per game. No recording, no network, 180s ready + 360s game deadline')


def register(out):
    history_log = history()
    cfg = plan(out)
    seeds = {g['seed'] for g in cfg['groups']}
    require(len(seeds)==24 and not seeds.intersection(history_log['seeds']), 'historical seed collision')
    require(len(cfg['binaries'])>=4 and (out/'probe/Probe').is_file(),'missing probe')
    put(out/'history.json',history_log)
    put(out/'plan.json',cfg)
    put(out/'registered.json',dict(plan=sha(out/'plan.json'),history=sha(out/'history.json'),
                                   excluded=len(history_log['seeds']),overlap=0))
    print(read(out/'registered.json'))


def frozen(out):
    cfg,reg = read(out/'plan.json'), read(out/'registered.json')
    require(reg['plan']==sha(out/'plan.json') and reg['history']==sha(out/'history.json') and cfg==plan(out),
            'experiment inputs, code or registration changed')
    require(not {j['seed'] for j in cfg['groups']} & set(read(out/'history.json')['seeds']), 'seed reused')
    return cfg


def execute(out, tmp, cfg, files, number, job, cancel):
    work, dest = tmp/f'w{number:02}', out/f'game-{number:02}'
    if cancel.is_set():
        return
    dest.mkdir()
    proc = None
    try:
        put(dest/'request.json',job)
        options = prepare_arena(work,out/'scratch'/DLL,[job],files)
        game = options['cwd']
        require(options['args'][0]=='/usr/bin/sandbox-exec' and sha(game/'Probe.dll')==cfg['binaries']['Probe.dll']
                and sha(game/'LocalMods'/MOD.name/'sub'/(job['map']+'.sub'))==cfg['maps'][job['map']],
                'staging failure')
        if cancel.is_set():
            return
        with (dest/'server.log').open('xb') as log:
            proc = subprocess.Popen(**options,stdin=subprocess.DEVNULL,stdout=log,
                                    stderr=subprocess.STDOUT,start_new_session=True)
        start = time.monotonic()
        deadline = start+180
        ready = False
        while proc.poll() is None:
            if cancel.is_set():
                raise RuntimeError('another process failed')
            if not ready and (game/'ready').exists():
                ready = True
                deadline = time.monotonic()+360
            if time.monotonic()>deadline:
                raise TimeoutError('dedicated server deadline')
            time.sleep(.25)
        put(dest/'exit.json',dict(status=proc.returncode,ready=(game/'ready').exists(),
                                   wall=time.monotonic()-start,pid=proc.pid))
        require(proc.returncode==0 and (game/'ready').exists(), 'native exit '+str(proc.returncode))
        row = read(game/'results.jsonl')
        validate(row,job,cfg)
        require(read(game/'opening.json')=={k:row[k] for k in ('job','opening','release')},'opening changed')
    except BaseException as exc:
        cancel.set()
        put(dest/'error.json',dict(error=repr(exc)))
        raise RuntimeError(f'game {number} failed, see {dest}') from exc
    finally:
        if proc is not None:
            stop(proc)
        for name in ('opening.json','results.jsonl','jobs.json'):
            path = work/'game'/name
            if path.is_file():
                shutil.copy2(path,dest/name)
        if (work/'policy.sb').is_file():
            shutil.copy2(work/'policy.sb',dest/'policy.sb')
        if work.exists():
            shutil.rmtree(work)
    print(f"completed {number:02} batch={job['batch']} {job['map']} {job['arm']}",flush=True)


def batch_digest(out, b):
    return {str(p.relative_to(out)):sha(p) for n in range(b*36,b*36+36)
            for p in sorted((out/f'game-{n:02}').iterdir()) if p.is_file()}


def run(out):
    cfg = frozen(out)
    files = roster()
    put(out/'started.json',dict(registration=sha(out/'registered.json')))
    cancel = threading.Event()
    with tempfile.TemporaryDirectory(dir='/tmp',prefix='dda-native-') as folder:
        tmp = Path(folder).resolve()
        for f in (out/'probe').glob('Probe*'):
            shutil.copy2(f,tmp)
        for b in (0,1):
            frozen(out)
            with ThreadPoolExecutor(max_workers=cfg['workers']) as pool:
                tasks = [pool.submit(execute,out,tmp,cfg,files,n,j,cancel)
                         for n,j in enumerate(jobs(cfg['groups'])) if j['batch']==b]
                try:
                    for task in as_completed(tasks):
                        task.result()
                finally:
                    if not all(t.done() for t in tasks):
                        cancel.set()
            require(not cancel.is_set(),'failed batch')
            put(out/f'batch-{b}.json',batch_digest(out,b))
            print('sealed batch',b,flush=True)
    frozen(out)


def audit(out):
    cfg = frozen(out)
    require(read(out/'started.json')['registration']==sha(out/'registered.json'), 'wrong registration')
    rows = []
    for b in (0,1):
        require(read(out/f'batch-{b}.json')==batch_digest(out,b), 'sealed evidence changed')
    for i,job in enumerate(jobs(cfg['groups'])):
        dest = out/f'game-{i:02}'
        row = read(dest/'results.jsonl')
        require(read(dest/'request.json')==job and read(dest/'exit.json')['status']==0 and read(dest/'exit.json')['ready']
                and read(dest/'jobs.json')==dict(jobs=[row['job']],dll=cfg['dll'])
                and read(dest/'opening.json')=={k:row[k] for k in ('job','opening','release')},'invalid raw game')
        validate(row,job,cfg)
        rows.append(row)
    return summarize(cfg,rows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('phase',choices=['build-probe','register','run','score','verify'])
    p.add_argument('out',type=Path)
    a = p.parse_args()
    out = a.out.resolve()
    if a.phase=='build-probe':
        (out/'probe').mkdir()
        print(compile_arena_probe(out/'probe'))
    elif a.phase=='register':
        register(out)
    elif a.phase=='run':
        run(out)
    else:
        report = audit(out)
        if a.phase=='score':
            put(out/'report.json',report)
        require(report==read(out/'report.json'),'score drift')
        print(report['physicalGames'],report['checks'],report['groups']['all/all/both'])


if __name__=='__main__':
    main()
