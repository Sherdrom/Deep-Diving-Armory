"""Independent post-run calculation. Reads JSON only. No simulator or torch."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from math import fsum, tanh
from pathlib import Path
import sys

import numpy as np


def read(p):
    return json.loads(p.read_text())


def check(good, message):
    if not good:
        raise ValueError(message)


def reward(g, shaped):
    attack = 1 if g['alive0']==0 and g['alive1'] else 0 if min(g['alive0'],g['alive1'])>0 else -1
    check(attack==g['outcome'],'terminal')
    if not shaped:
        return attack
    terms = [100*attack, -3*(5-g['lowAttack'])]
    if attack!=-1:
        terms.extend(w for attr,w in zip(('search','routeReacquire','jointSight'),(10,12,18))
                     if g[attr] is not None)
    if g['freeFavored'] is not None:
        terms.append(25 if attack==1 else -10)
    return sum(terms)/100


def replay(out, cfg):
    src = out.parent.parent/'league/atk_gen70_g1.json'
    check(sha256(src.read_bytes()).hexdigest()==cfg['weights']['t1_g1'],'wrong original')
    anchor = read(src)
    for k,cols in [('encoder1',[14,33,51,69]),('neighbor1',[17,51]),('actor',[113])]:
        for row in anchor['layers'][k]:
            for col in cols:
                row[col] = 0.
    check(anchor==read(out/'anchor.json'),'input guard changed')
    orig = anchor['layers']['score'][0][:-1]
    results = {}
    for arm in ('basic','hunt'):
        theta = list(orig)
        details = []
        stats = Counter()
        for i,direction in enumerate(cfg['directions'],1):
            data = read(out/f'step-{i}.json')
            u = data['updates'][arm]
            values = defaultdict(list)
            for r in data['rows']:
                if r['arm']!=arm:
                    continue
                proposal = [x+.12*r['sign']*y for x,y in zip(theta,direction,strict=True)]
                check(np.allclose(proposal,r['score'],rtol=0,atol=1e-12),'perturbation')
                values[r['sign']].extend(reward(g,arm=='hunt') for g in r['games'])
                stats.update(r['route'])
            plus, minus = values[1], values[-1]
            check(len(plus)==len(minus)==96 and np.allclose(plus,u['plus'],atol=1e-14,rtol=0)
                  and np.allclose(minus,u['minus'],atol=1e-14,rtol=0),'reward replay')
            gap = (fsum(plus)-fsum(minus))/96
            step = .075*tanh(gap/.05)
            theta = [min(x+.27,max(x-.27,w+step*d)) for x,w,d in zip(orig,theta,direction,strict=True)]
            error = max(abs(a-b) for a,b in zip(u['weights'],theta,strict=True))
            check(error<1e-12,'update replay')
            details.append(dict(step=i, gap=gap, update=step, maxError=error))
        candidate = read(out/(arm+'.json'))
        w = candidate['layers']['score'][0][:-1]
        candidate['layers']['score'][0][:-1] = orig
        check(candidate==anchor and np.allclose(theta,w,atol=1e-12,rtol=0),'non-score drift')
        results[arm] = dict(steps=details, training=stats,changed=sum(x!=y for x,y in zip(w,orig)),
                            l2=float(np.linalg.norm(np.subtract(w,orig))))
    return results


def observed(rows):
    observed = Counter()
    for g in rows:
        x = reward(g,False)
        tie = x==0
        rem = tie and g['sight'] is not None and min(g['alive1'],g['alive0'])<=2
        observed.update(wins=int(x>0),losses=int(x<0),timeouts=int(tie),remnants=int(rem),
                        missing=5-g['alive1'],seconds=g['seconds'],lastBlind=int(rem and not g['lastSight']),
                        noFree=int(rem and g['freeRem'] is None),
                        blindFree=int(rem and g['blindFreeRem'] is not None),
                        movedInRemTO=int(rem and g['movedRem'] is not None),
                        noAttackerSight=int(g['attackSight'] is None),
                        freeFavoredWin=int(x>0 and g['freeFavored'] is not None),
                        favoredWin=int(x>0 and g['favored'] is not None))
        for k in ('search','reacquire','routeReacquire','split','jointSight','jointFire','favored','freeFavored'):
            observed[k] += int(g[k] is not None)
    return observed


def outcomes(out, cfg):
    report = read(out/'report.json')
    rows = list(map(json.loads,(out/'results.jsonl').read_text().splitlines()))
    strata = defaultdict(set)
    records, starts = {},{}
    for r in rows:
        seed = r['seed']
        strata[r['batch'],r['layout']].add(seed)
        records[seed,r['domain'],r['arm']] = r['games']
        check(starts.setdefault(seed,r['opening'])==r['opening'],'unpaired opening')
    check(len(rows)==len(records)==216 and len(set(starts.values()))==24 and len(strata)==6,'missing lane groups')
    draws = np.random.default_rng(cfg['bootstrapSeed']).multinomial(4,[.25]*4,size=(6,20000))
    results = {}
    for scope,domains in [('held',['fastLight','slowHeavy']),('standard',['standard']),
                          ('fastLight',['fastLight']),('slowHeavy',['slowHeavy'])]:
        by_arm, cards = {}, {}
        for a in ('hunt','basic','anchor'):
            games = [[[g for d in domains for g in records[seed,d,a]] for seed in sorted(v)]
                     for v in strata.values()]
            by_arm[a] = np.array([[[g['outcome'] for g in group]for group in s] for s in games])
            cards[a] = observed([g for s in games for group in s for g in group])
        maxerr = 0.
        for key,groups in report['groups'].items():
            alt,ref = key.split('-')
            label = scope+'/all/all'
            g = groups[label]
            n = by_arm[alt].size
            for a,k in ((alt,'candidate'),(ref,'baseline')):
                for name,value in cards[a].items():
                    if name in g[k]:
                        expected = value/n if name in ('missing','seconds') else value
                        check(abs(expected-g[k][name])<1e-12,'result totals')
                check((cards[a]['lastBlind'],cards[a]['noFree'],cards[a]['blindFree'])==
                      tuple(g[k][x] for x in ('remTOBlind','remTONoChoice','remTOBlindOpportunity')),
                      'residual timeouts')
            matrix = [[int(((by_arm[ref]==x)&(by_arm[alt]==y)).sum()) for y in (1,-1,0)] for x in (1,-1,0)]
            check(matrix==report['transitions'][key][label],'transition matrix')
            for x,k in [(1,'wins'),(-1,'losses'),(0,'timeouts')]:
                diffs = (by_arm[alt]==x).sum(2)-(by_arm[ref]==x).sum(2)
                samples = sum(w@d for w,d in zip(draws,diffs,strict=True))*100/n
                limits = np.percentile(samples,[2.5,97.5])
                maxerr = max(maxerr,float(np.abs(limits-g['ci95'][k]).max()))
        check(maxerr<1e-10,'paired interval')
        results[scope] = dict(counts=cards,maxIntervalError=maxerr)
    return results


if __name__=='__main__':
    folder = Path(sys.argv[1])
    plan = read(folder/'plan.json')
    print(json.dumps(dict(training=replay(folder,plan),evaluation=outcomes(folder,plan)),indent=2,allow_nan=False))
