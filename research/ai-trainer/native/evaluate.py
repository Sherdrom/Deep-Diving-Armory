"""Drive paired, offline DedicatedServer worlds and publish only complete batches."""
import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import random
import shutil
import signal
import subprocess
import tempfile
import time

from stage import GAME, MOD, DLL, MODELS, ROOT, PLAYER, build, check, compile_probe, prepare, sha

ARMS = ('ppo', 'parent', 'handwritten')
MAPS = ('deep_close_combat_3', 'deep_contract_room', 'deep_meet_on_the_battleground')
SEEDS = (27255, 27256, 27257, 27258)
# Ordered hunter room / entrant room. The first arena opening reproduces probe108 seed 27255.
OPENINGS = {
    MAPS[0]: [(80,84),(84,16),(16,80),(79,84)],
    MAPS[1]: [(59,104),(161,60),(161,61),(60,161)],
    MAPS[2]: [(71,40),(97,128),(119,95),(120,42)],
    'deep_frozen_armory': [(434,438)],
    'deep_103_shipyard': [(73,93)],
    'deep_farport_shipyard-fl': [(2407,1788)],
    'deep_close_combat_4': [(114,142),(158,114),(158,486),(114,158)],
}


def fixture(name, seed):
    choices = OPENINGS[name]
    i = (seed-SEEDS[0]) % len(choices)
    home, target = choices[i]
    rng = random.Random(seed)
    side, kit = rng.choice([-1,1]), rng.randrange(5)
    if name==MAPS[2] and seed==27255:
        side, kit = -1, 1
    if name=='deep_close_combat_4' and seed==27262:
        home, target, side, kit = 114, 142, 1, 2
    return dict(map=name, seed=seed, home=home, target=target, side=side, kit=kit)


def snapshot():
    files = [GAME/'config_player.xml', GAME/'serversettings.xml', GAME/'Data/approvedassemblies.xml',
             MOD/DLL, *MODELS.values()]
    return ([sha(f) for f in files], sorted((str(f), f.stat().st_size, f.stat().st_mtime_ns)
                                         for f in PLAYER.rglob('*.save')))


def stop(proc):
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    proc.wait()


def run(tmp, plans, timeout):
    instances = []
    try:
        for i, (dll, jobs) in enumerate(plans):
            work = tmp/f'w{i}'
            options = prepare(work, dll, jobs)
            with (work/'server.log').open('wb') as log:
                p = subprocess.Popen(**options, stdin=subprocess.DEVNULL, stdout=log,
                                     stderr=subprocess.STDOUT, start_new_session=True)
            now = time.monotonic()
            instances.append(dict(p=p, start=now, work=work, jobs=jobs, deadline=now+150, n=-1))
            print('worker',i,'pid',p.pid,len(jobs),'games',flush=True)
        remaining = len(instances)
        while remaining:
            for i, w in enumerate(instances):
                if 'elapsed' in w:
                    continue
                game = w['work']/'game'
                p = w['p']
                if (game/'ready').exists() and w['n']<0:
                    w.update(n=0, deadline=time.monotonic()+timeout)
                path = game/'results.jsonl'
                if path.exists():
                    with path.open('rb') as file:
                        file.seek(w.get('offset',0))
                        for line in file:
                            if not line.endswith(b'\n'):
                                break
                            row = json.loads(line)
                            check(row['job']==w['jobs'][w['n']], 'out-of-order result')
                            w.setdefault('rows',[]).append(row)
                            w.update(n=w['n']+1, offset=w.get('offset',0)+len(line), deadline=time.monotonic()+timeout)
                            print(i, w['n'],row['job']['arm'],row['job']['map'],row['job']['seed'],
                                  row['outcome'],row['frames'],round(row['wall'],2),flush=True)
                if p.poll() is not None:
                    if p.returncode!=0 or w['n']!=len(w['jobs']):
                        raise RuntimeError(f"worker {i} exited {p.returncode} after {w['n']} games\n"+
                                           (w['work']/'server.log').read_text(errors='replace')[-3200:])
                    w['elapsed'] = time.monotonic()-w['start']
                    remaining -= 1
                elif time.monotonic()>w['deadline']:
                    where = 'during startup' if w['n']<0 else f"after {w['n']} games"
                    raise TimeoutError(f"worker {i} timed out {where}")
            time.sleep(.1)
    finally:
        for w in instances:
            stop(w['p'])
    check(str(tmp) not in subprocess.check_output(['ps','-axo','pid,comm'],text=True), 'worker left behind')
    processes = [dict(pid=w['p'].pid, exitCode=w['p'].returncode, games=w['n'], wall=w['elapsed'])
                 for w in instances]
    return [r for w in instances for r in w['rows']], processes


def summarize(rows):
    counts, reasons = Counter(), Counter()
    for r in rows:
        counts.update(r['metrics']['counts'])
        reasons.update(r['metrics']['reasons'])
    wins = [r for r in rows if r['win']]
    def rate(key, total):
        return counts[key]/counts[total] if counts[total] else None
    return dict(games=len(rows), wins=len(wins), winRate=len(wins)/len(rows),
                meanCatchSeconds=sum(r['seconds'] for r in wins)/len(wins) if wins else None,
                sameGoalRate=rate('sameGoal','bothGoals'), sameRoomRate=rate('sameRoom','bothRooms'),
                issuedRate=rate('issuedTasks','newTasks'), outcomes=Counter(r['outcome'] for r in rows),
                coLocatedGames=sum(r['coLocated'] is not None for r in rows),
                counts=counts, taskEnds=reasons)


def report(rows, arms, maps):
    pairs = defaultdict(list)
    grouped = defaultdict(list)
    for row in rows:
        j, m = row['job'], row['metrics']['counts']
        check(row['frames']==row['metrics']['frame'] and 0<row['frames']<=5400 and
              0<=m['reachedPoint']<=m['reachedRoom']<=m['issuedTasks']<=m['newTasks'] and
              m['issuedTasks']<=m['moveCommands'] and m['sameFrameSafetyYield']<=m['newTasks']-m['issuedTasks'] and
              sum(row['metrics']['reasons'].values())==m['newTasks'], 'invalid action totals')
        if j['arm']=='handwritten':
            check(m['g1Decisions']==0,'learned baseline')
        else:
            check(m['g1Decisions']>=m['newTasks'],'missing model calls')
        check(j['g2'] or m['moduleEvents']==0, 'unexpected G2')
        pairs[j['map'],j['seed']].append(row)
        grouped[j['arm'], j['map']].append(row)
        grouped[j['arm'], 'total'].append(row)
    for group in pairs.values():
        check(sorted(x['job']['arm'] for x in group)==sorted(arms),'unpaired arms')
        for x in group:
            check(x['missingItem']==group[0]['missingItem'], 'mismatched content')
            check({k:v for k,v in x['job'].items() if k not in ('arm','g2')}==
                  {k:v for k,v in group[0]['job'].items() if k not in ('arm','g2')},'unpaired fixture')
    summary = {arm:{name:summarize(grouped[arm,name]) for name in [*maps,'total']} for arm in arms}
    for arm in arms:
        counts = summary[arm]['total']['counts']
        if any(r['job']['g2'] for r in grouped[arm,'total']) and counts['newTasks']:
            check(counts['moduleEvents']>0, 'inactive G2')
    return summary


def save(target, result):
    target.parent.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile('w',dir=target.parent,delete=False) as out:
        json.dump(result,out,separators=(',',':'),allow_nan=False)
        out.write('\n')
    os.replace(out.name,target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--arm', choices=(*ARMS,'all'), default='all')
    parser.add_argument('--g2',choices=('on','off'),default='on')
    parser.add_argument('--maps','--map',nargs='+',choices=OPENINGS,default=[MAPS[0], 'deep_close_combat_4', MAPS[2]])
    parser.add_argument('--seeds','--seed',nargs='+',type=int,default=SEEDS)
    parser.add_argument('--workers',type=int,choices=(1,2,3,4),default=3)
    parser.add_argument('--per-process',type=int,default=12,help='recycle each server after this many games')
    parser.add_argument('--timeout',type=int,default=90)
    parser.add_argument('--before',action='store_true',help='build the pre-fix controller for a matched control')
    parser.add_argument('--ppo-model',type=Path,help='alternate hunt checkpoint under runs/ for paired comparisons')
    parser.add_argument('--no-replan',action='store_true',help='diagnostic control only, keep the original G1 selector')
    parser.add_argument('--paths',action='store_true',help='trace native patrol A* searches and rejected edges')
    parser.add_argument('--out',type=Path)
    args = parser.parse_args()
    check(args.per_process>0 and args.timeout>0 and len(set(args.maps))==len(args.maps) and len(set(args.seeds))==len(args.seeds)
          and all(0<s<2**31 for s in args.seeds), 'invalid seeds, maps or timeout')
    arms = ARMS if args.arm=='all' else (args.arm,)
    if args.ppo_model:
        checkpoint = args.ppo_model.resolve()
        check('ppo' in arms and args.out and (ROOT/'runs').resolve() in checkpoint.parents and
              checkpoint.is_file() and checkpoint.name=='hunt_best_g1.json', 'expected runs/**/hunt_best_g1.json and --out')
        MODELS['ppo'] = checkpoint
    jobs = [dict(fixture(name,seed),arm=arm,g2=args.g2=='on' and arm!='handwritten')
            for name in args.maps for seed in args.seeds for arm in arms]
    if args.no_replan:
        check(args.paths and args.out, 'use --paths and --out for the original selector control')
        for job in jobs:
            job['noReplan'] = True
    target = args.out or ROOT/'runs'/('native_paths.json' if args.paths else 'native_before.json' if args.before else 'native_eval.json')
    check(target.resolve().parent==(ROOT/'runs').resolve() and target.name.startswith('native_') and
          target.suffix=='.json' and not target.is_symlink(), 'choose runs/native_*.json')
    initial = snapshot()
    start = time.monotonic()
    with tempfile.TemporaryDirectory(dir='/tmp',prefix='dda-native-') as folder:
        tmp = Path(folder).resolve()
        version = compile_probe(tmp)
        dll = build(tmp,args.before,paths=args.paths)
        image = sha(dll)
        n = min(len(jobs),args.workers)
        rows, processes = [], []
        size = n*args.per_process
        for start_at in range(0,len(jobs),size):
            batch = jobs[start_at:start_at+size]
            plans = [(dll,batch[i::n]) for i in range(min(n,len(batch)))]
            games, workers = run(tmp,plans,args.timeout)
            rows.extend(games)
            processes.extend(workers)
            for i in range(len(plans)):
                shutil.rmtree(tmp/f'w{i}')
        check(len(rows)==len(jobs),'incomplete batch')
        summary = report(rows,arms,args.maps)
    check(not tmp.exists() and initial==snapshot(), 'isolation/cleanup failure')
    elapsed = time.monotonic()-start
    result = dict(engine=version,dda=image,before=args.before,models={k:sha(p) for k,p in MODELS.items()},
                  arm=args.arm,g2=args.g2,paths=args.paths,perProcess=args.per_process,maps=args.maps,seeds=args.seeds,limitFrames=5400,hz=60,
                  processes=processes,clean=True,wall=elapsed,wallPerGame=elapsed/len(rows),
                  gamesPerHour=3600*len(rows)/elapsed,meanWorkerSeconds=sum(r['wall'] for r in rows)/len(rows),
                  summary=summary, games=rows)
    save(target,result)
    print(target,len(rows),round(result['gamesPerHour'],1),'games/hour',processes,flush=True)


if __name__=='__main__':
    def interrupt(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,interrupt)
    main()
