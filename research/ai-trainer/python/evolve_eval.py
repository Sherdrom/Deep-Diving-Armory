"""Frozen checkpoint curves, registered volume comparisons and masked/unmasked references."""
from pathlib import Path
import numpy as np

from combat_main import read, sha256_file as sha
from endgame_audit import require
from evolve_arena import originals
from evolve_panel import assemble, freeze, process, study
from evolve_scale import ARMS, SAVE, registered
from hunt_arena import initial


def exposure(data):
    n = data['games']
    return np.array([100*data[k]/n for k in ('wins','timeouts','remnants')]+[data['missing']])


def curve(metrics):
    base = exposure(metrics['anchor'])
    candidates, points = [],{}
    for a in ARMS:
        for step in SAVE:
            values = [exposure(metrics[f'{s}-{a}-{step}']) for s in range(3)]
            deltas = np.array(values)-base
            gain,timeout,rem,loss = deltas.mean(0)
            wins = [v[0] for v in values]
            median = wins.index(sorted(wins)[1])
            ok = bool(gain>=2 and (deltas[:,0]>0).sum()>=2 and timeout<=2 and rem<=2 and loss<=.10)
            points[f'{a}-{step}'] = dict(mean=np.mean(values,axis=0).tolist(),delta=deltas.mean(0).tolist(),
                                        positive=int((deltas[:,0]>0).sum()),median=median,eligible=ok)
            if step==32 and ok:
                candidates.append((float(gain),a=='basic',f'{median}-{a}-32'))
    return dict(axes=['winPercent','timeoutPercent','remnantPercent','missing'],checkpoints=points,
                selected=max(candidates)[2] if candidates else 'anchor')


def scale_roster(root,test):
    pack = dict(anchor=dict(score=initial()['layers']['score'][0][:-1]))
    for name,h in read(root/'locked.json')['models'].items():
        require(sha(root/name)==h,'checkpoint drift')
        if test and name.endswith('-16.json'):
            continue
        pack[Path(name).stem] = dict(score=read(root/name)['layers']['score'][0][:-1])
    if test:
        pack['champion'] = originals()
    return pack


def comparisons():
    result = {}
    for ref,alt in (('basic-8','basic-32'),('hunt-8','hunt-32'),('basic-32','hunt-32'),
                    ('anchor','basic-32'),('anchor','hunt-32'),('champion','basic-32'),('champion','hunt-32')):
        label = alt+'-vs-'+ref
        pairs = []
        for s in range(3):
            pair = [a if a in ('anchor','champion') else f'{s}-{a}' for a in (ref,alt)]
            result[f'{s}/'+label] = [pair]
            pairs.append(pair)
        result['all/'+label] = pairs
    result['all/anchor-vs-champion'] = [('champion','anchor')]
    return result


def verdict(groups):
    answer = {}
    for a in ARMS:
        label = f'/{a}-32-vs-{a}-8'
        tests = {}
        for d in ('standard','held'):
            key = d+'/all/all'
            all_streams = groups['all'+label][key]
            delta = all_streams['delta']
            tests[d+'Interval'] = all_streams['ci95']['wins'][0]>0
            tests[d+'Streams'] = sum(groups[str(s)+label][key]['delta']['wins']>0 for s in range(3))>=2
            tests[d+'Pace'] = delta['timeouts']<=0 and delta['remnants']<=0
            tests[d+'Missing'] = delta['missing']<=.10
        answer[a] = dict(tests=tests,passed=all(tests.values()))
    return answer


def evaluate_a(root,pool,test=False):
    cfg = registered(root)
    out = root/('a-test' if test else 'a-dev')
    roster = scale_roster(root,test)
    old = read(root/'history.json')['openings']+list(read(root/'locked.json')['openings'].values())
    start = dict(lock=sha(root/'locked.json'),roster=list(roster))
    if test:
        old.extend(read(root/'a-dev/sealed.json')['openings'].values())
        start['freeze'] = sha(root/'final-lock.json')
        panel = [dict(g,domain=d) for g in cfg['test'] for d in cfg['domains']]
    else:
        panel = cfg['development']
    freeze(out,'opened.json',start,pool is not None)
    args = [(dict(g,arm=k),v,None) for g in panel for k,v in roster.items()]
    rows,measures,seal = process(out/'jobs',args,pool,old)
    if test:
        result = study(rows,measures,comparisons(),cfg['bootstrapSeed'],cfg['draws'])
        result['volume'] = verdict(result['groups'])
    else:
        metrics = assemble(rows,measures)
        result = dict(metrics=metrics,curve=curve(metrics))
    freeze(out,'report.json',result,pool is not None)
    freeze(out,'sealed.json',dict(seal,report=sha(out/'report.json'),start=sha(out/'opened.json')),pool is not None)
    print(out.name,len(rows)*24,'games',result['volume'] if test else result['curve']['selected'],flush=True)
    return result
