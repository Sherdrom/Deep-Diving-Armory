"""One-shot whole-game acceptance of a locked team actor and isolated native safety audit."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import product
import json
from pathlib import Path

from combat_main import MAIN_LAYOUTS, checked_files, read, write, sha256_file
from endgame_report import ARMS, measure, paired
from endgame_audit import transition_table, require
from endgame_rollout import begin, opening
from endgame_train import counts
from team_plan import BASE, BATCH, HEADS, PICKS, SOURCE, STEPS, historical, verify
from team_rollout import initial, play, restore
from team_train import hashes, select


def locked(out):
    cfg = verify(out)
    seal = read(out/'locked.json')
    require(seal['code']==hashes() and all(sha256_file(out/p)==h for p,h in seal['hashes'].items()),
            'source or selection changed')
    _,previous = historical()
    seen = set()
    for i in range(1,STEPS+1):
        rows = read(out/f'step-{i:02d}.json')['rows']
        require([[r['layout'],r['seed'],r['side']] for r in rows]==cfg['train'][i-1], 'training split')
        seen.update(r['opening'] for r in rows)
    require(len(seen)==6*STEPS and not previous & seen,'training isolation')
    scores = {}
    dev = read(out/'dev-00.json')
    base_starts = [r['opening'] for r in dev]
    require(len(set(base_starts))==9 and not (seen | previous) & set(base_starts),'dev isolation')
    for i in (0,*PICKS):
        rows = read(out/f'dev-{i:02d}.json')
        require([[r['layout'],r['seed'],r['side']] for r in rows]==cfg['development']
                and [r['opening'] for r in rows]==base_starts and all(len(r['games'])==BATCH for r in rows),
                'development split')
        scores[i] = counts(rows)
    step = select(scores)
    require(read(out/'selection.json')==dict(scores={str(k):v for k,v in scores.items()},selected=step),
            'selection does not replay')
    candidate = {k:read(out/(k+'.json')) for k in HEADS}
    restore(candidate)
    require(read(out/f'model-{step}.json')==candidate,'candidate differs')
    base = initial()
    require(all(base[k]!=candidate[k] for k in HEADS),'frozen actor')
    for k in ('command','combat'):
        base[k]['layers']['logits'] = candidate[k]['layers']['logits']
    base['space']['heads']['space']['score'][0][:-1] = candidate['space']['heads']['space']['score'][0][:-1]
    require(base==candidate,'outside authorized output layers')
    return cfg,previous | seen | set(base_starts),candidate


def evaluate(out,workers):
    cfg,prior,candidate = locked(out)
    if (out/'results.jsonl').exists() or (out/'openings.json').exists():
        raise ValueError('evaluation already started')
    base = initial()
    starts = [opening(begin(m,s,base['combat'],BATCH).env) for b,m,s in cfg['evaluation']]
    require(len(starts)==len(set(starts))==48 and not set(starts)&prior,'evaluation isolation')
    write(out/'openings.json',dict(hashes=starts,prior=len(prior),overlap=0,lock=sha256_file(out/'locked.json'),
                                   evaluator=sha256_file(Path(__file__))))
    jobs = [(m,seed,s,model,0,arm,b) for b,m,seed in cfg['evaluation']
            for arm,model in zip(ARMS,(base,candidate)) for s in (0,1)]
    with ProcessPoolExecutor(workers) as pool,(out/'results.jsonl').open('x') as f:
        for i,(row,_) in enumerate(pool.map(play,jobs)):
            require(row['opening']==starts[i//4],'changed start')
            print(json.dumps(row,allow_nan=False),file=f,flush=True)
            if (i+1)%12==0:
                print(i+1,'/',len(jobs),flush=True)
    result = summarize(out)
    write(out/'report.json',result)
    print(result['passed'],result['groups']['all/all/both'],flush=True)


def verdict(groups):
    pairs = [groups[f'{b}/all/both'] for b in range(2)]
    return (all(p['candidate']['wins']>p['baseline']['wins'] for p in pairs),
            groups['all/all/both']['ci95']['wins'][0]>0)


def summarize(out):
    cfg,prior,_ = locked(out)
    log = read(out/'openings.json')
    require(log['evaluator']==sha256_file(Path(__file__)) and log['lock']==sha256_file(out/'locked.json')
            and len(set(log['hashes']))==48 and not prior & set(log['hashes']) and len(prior)==log['prior'],
            'evaluation lock')
    strata,starts,rows = {},{},{}
    for item,h in zip(cfg['evaluation'],log['hashes'],strict=True):
        b,m,s = item
        starts[b,m,s] = h
        strata.setdefault((b,m),[]).append(s)
    raw = out/'results.jsonl'
    records = list(map(json.loads,raw.read_text().splitlines()))
    behavior = {f'{arm}/{side}':Counter() for arm in ARMS for side in (0,1)}
    for r in records:
        key = r['batch'],r['layout'],r['seed']
        index = (*key,r['side'],r['mode'])
        require(index not in rows and starts[key]==r['opening'],'unpaired row')
        u = r['used']
        require(u['space']==u['committed'] and u['executedCombat']==r['stats']['decisions']
                and not (r['side']==1 and u.get('commands')),'invalid execution trace')
        if r['mode']=='baseline':
            require(not u.get('changedCommands') and not u.get('changedSpace'),'baseline drift')
        behavior[f"{r['mode']}/{r['side']}"].update(u)
        rows[index] = measure(r)
    require(len(rows)==192,'incomplete games')
    groups = {}
    for batch,layout in product(('all',0,1),('all',*MAIN_LAYOUTS)):
        keys = [(k,v) for k,v in strata.items() if batch in ('all',k[0]) and layout in ('all',k[1])]
        for role,sides in (('both',[0,1]),('defense',[0]),('attack',[1])):
            groups[f'{batch}/{layout}/{role}'] = paired(rows,keys,sides,cfg)
    passed,strong = verdict(groups)
    return dict(passed=passed,positivePooledLowerBound=strong,groups=groups,games=BATCH*len(records),
                behavior=behavior,transitions=transition_table(records),rawSHA256=sha256_file(raw))


def check_native(data,out,dll,cfg):
    require(len(data['rows'])==data['games']==6 and data['dll']==sha256_file(dll),'native count or DLL')
    expected = native_files(out)
    require(data['weights']=={k:sha256_file(v) for k,v in expected.items()},'native bundles')
    totals = [Counter(),Counter()]
    pairs = set()
    for row in data['rows']:
        j = row['job']
        pairs.add((j['map'],j['seed']))
        require(j['arm']=='mirror' and not j['recordTraj'] and j['tier']==7,'native scope')
        for s in (0,1):
            v = row[f'neural{s}']
            require(v['mode']=='on' and v['combat']=='override' and int(v['g2Override'])==1
                    and (v['sector']=='override+cmd' if not s else v['weights']=='override'),'weights')
            require(min(int(v[k]) for k in ('inferences','combatDec','spatialPicks'))>0
                    and (s or int(v['commandCalls'])>0),'inactive neural module')
            require(int(v['intentChoices'])==int(v['intentHeld'])+int(v['intentEarly'])
                    and not int(v['intentIllegal']) and not int(v['sameFrameSafetyYield']),'native safety')
            for k in ('inferences','commandCalls','spatialPicks','reachedPoint','cmdHold','cmdPush',
                      'cmdConverge','cmdOverwatch','combatDec','intentHeld','intentEarly','intentSafety',
                      'intentForced','intentIllegal','sameFrameSafetyYield'):
                totals[s][k] += int(v[k])
    require(len(pairs)==6 and len({m for m,_ in pairs})==3 and {s for _,s in pairs}==set(cfg['serverSeeds']),
            'wrong safety sample')
    require(all(t['intentEarly'] and t['intentHeld'] for t in totals) and sum(t['intentSafety'] for t in totals),
            'inactive intent')
    return dict(games=6,weights=data['weights'],dll=data['dll'],defense=totals[0],attack=totals[1])


def native_files(out):
    return dict(checked_files(SOURCE),t0_cmd=out/'command.json',t0_g2=out/'space.json',t1_g2=out/'space.json',
                t0_cmb=out/'combat.json',t1_cmb=out/'combat.json')


def native(out,dll,workers):
    from combat_block import run_arena
    cfg,_,_ = locked(out)
    require(summarize(out)==read(out/'report.json') and not (out/'native.json').exists()
            and dll.is_file(),'need complete acceptance and unused safety check')
    data,_ = run_arena(out,'native',native_files(out),cfg['serverSeeds'],workers,server_dll=dll,record_traj=False)
    locked(out)
    write(out/'safety.json',check_native(data,out,dll,cfg))


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('phase',choices=['evaluate','native','verify'])
    p.add_argument('out',type=Path)
    p.add_argument('--server-dll',type=Path)
    p.add_argument('--workers',type=int,default=6)
    a = p.parse_args()
    d = a.out.resolve()
    if a.phase=='evaluate':
        evaluate(d,a.workers)
    elif a.phase=='native':
        native(d,a.server_dll.resolve(),a.workers)
    else:
        require(summarize(d)==read(d/'report.json'),'report differs')
        print('Whole-game result verified')
