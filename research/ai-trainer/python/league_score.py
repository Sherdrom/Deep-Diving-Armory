"""Whole-match outcomes. Resample the same 24 lanes, sides and opponents together."""
from collections import Counter
from itertools import product

import numpy as np

from combat_main import MAIN_LAYOUTS
from endgame_audit import require
from endgame_report import METRICS, measure
from league_arena import TEST, route

ARMS = ('baseline','candidate')
ROLES = {'both':(0,1), 'defense':(0,), 'attack':(1,)}
FOLLOW = ('repick','retask','order','contact','inactive','reset','reached','end')


def check(row, spec, learner, opponent):
    require(all(row[k] == v for k,v in spec.items()) and len(row['teams']) == 2, 'schedule drift')
    for s, team in enumerate(row['teams']):
        target = route(learner if s == row['side'] else opponent, s)
        u, stats = team['used'], team['stats']
        require(team['route'] == target and len(team['trace']) == 64, 'wrong mounted weights')
        require(u['g2Calls'] > 0 and u.get('commandCalls', 0)==(0 if s else u['g2Calls'])
                and u['picks'] == u['commits'] == sum(u[k] for k in FOLLOW)
                and stats['decisions'] == sum(u[f'act{i}'] for i in range(6)), 'dispatch mismatch')
        require(stats['choices'] == stats['early'] + stats['heldChanges']
                and not stats['illegal'] and not stats['safetyFault'], 'unsafe continuation')
        if target['gate'] is None:
            require(not stats['kept'] and not stats['choices'], 'original acquired a gate')
        elif target['gate']['mode'] == 'fixed':
            require(not stats['early'], 'fixed gate changed')
    return measure(dict(row, stats=row['teams'][row['side']]['stats']))


def verdict(groups):
    tests = ['%s/all/all/both'%b for b in range(2)]
    tests += [f'all/{k}/all/both' for k in TEST] + [f'all/all/{m}/both' for m in MAIN_LAYOUTS]
    margins = {k:groups[k]['candidate']['wins']-groups[k]['baseline']['wins'] for k in tests}
    return dict(winMargins=margins, passed=min(margins.values())>0,
                positiveLowerBound=groups['all/all/all/both']['ci95']['wins'][0]>0)


def paired(data, weights):
    # arm, stratum, replicate within stratum, metric. All cells are balanced.
    totals = data.sum(axis=(1,2))
    n = int(totals[0,:3].sum())
    units = np.array([100,100,100,1,100,100,100])/n
    result = {a:dict(games=n, **dict(zip(METRICS,t.tolist()))) for a,t in zip(ARMS,totals)}
    for arm in ARMS:
        result[arm]['seconds'] /= n
    flat = (data[1]-data[0]).reshape(-1,len(METRICS))
    deltas = (weights @ flat)*units
    result['delta'] = dict(zip(METRICS, (flat.sum(0)*units).tolist()))
    result['ci95'] = dict(zip(METRICS, np.percentile(deltas,[2.5,97.5],axis=0).T.tolist()))
    return result


def summarize(cfg, records):
    measures, switches, behavior, traces = {}, {}, {}, {}
    for r in records:
        b,m,seed,opp,s,arm = (r[k] for k in ('batch','layout','seed','opponent','side','arm'))
        key = b,m,seed,opp,s
        require((*key,arm) not in measures, 'duplicate result')
        measures[*key,arm] = measure(dict(r,stats=r['teams'][s]['stats']))
        switches[*key,arm] = [g['outcome'] for g in r['games']]
        for j,t in enumerate(r['teams']):
            name = '/'.join((opp,arm,'player' if j == s else 'opponent',str(j)))
            behavior.setdefault(name,Counter()).update(t['used'])
            behavior[name].update(t['stats'])
            traces[*key,arm,j] = t['trace']
    cross, transitions, action_changes = {}, {}, {}
    for opp in TEST:
        matrix = np.zeros((3,3),int)
        changed = 0
        for b,m,seed in cfg['evaluation']:
            for s in (0,1):
                key = b,m,seed,opp,s
                changed += int(traces[*key,'baseline',s]!=traces[*key,'candidate',s])
                for i,j in zip(switches[*key,'baseline'], switches[*key,'candidate'],strict=True):
                    matrix[[1,-1,0].index(i),[1,-1,0].index(j)] += 1
        transitions[opp] = matrix.tolist()
        action_changes[opp] = changed
    for i,opp in enumerate(TEST):
        for alt in TEST[:i]:
            for s in (0,1):
                diff = sum(traces[b,m,seed,opp,s,'baseline',1-s] != traces[b,m,seed,alt,s,'baseline',1-s]
                           for b,m,seed in cfg['evaluation'])
                cross[f'{opp}/{alt}/side{1-s}'] = diff
    require(min(cross.values())>0 and min(action_changes.values())>0, 'no actual strategy difference')
    rng = np.random.default_rng(cfg['bootstrapSeed'])
    strata = {}
    for b,m,seed in cfg['evaluation']:
        strata.setdefault((b,m),[]).append(seed)
    # One common matrix of bootstrap multiplicities across all subgroups.
    copies = {k:rng.multinomial(4, [.25]*4, size=cfg['replicates']).astype(float) for k in strata}
    groups = {}
    for batch,opp,layout,role in product(('all',0,1),('all',*TEST),('all',*MAIN_LAYOUTS),ROLES):
        chosen = [(b,m) for b,m in strata if batch in ('all',b) and layout in ('all',m)]
        foes = TEST if opp=='all' else (opp,)
        data = np.array([[[sum(measures[b,m,seed,k,s,a] for s in ROLES[role] for k in foes)
                           for seed in strata[b,m]] for b,m in chosen] for a in ARMS])
        groups[f'{batch}/{opp}/{layout}/{role}'] = paired(data, np.hstack([copies[k] for k in chosen]))
    return dict(**verdict(groups), groups=groups, behavior=behavior, differentOpponentTraces=cross,
                units='arm counts except mean seconds per game; deltas/CI in pp except seconds per game',
                differentPlayerTraces=action_changes, transitionsWLT=transitions)
