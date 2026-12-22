"""Post-registration cross-checks from the saved samples and games. No arena imports."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

import numpy as np


def read(path):
    return json.loads(path.read_text())


def check(ok, why):
    if not ok:
        raise ValueError(why)


def probability(x, w):
    return 1/(1+np.exp(-np.clip(np.einsum('ij,j->i',x,w),-40,40)))


def training(out, plan):
    result = {}
    for arm in ('plain','randomized'):
        start = np.asarray(plan['gate']['weights'])
        w = start.copy()
        m, v = np.zeros_like(w), np.zeros_like(w)
        records, stats = [], Counter()
        for step, jobs in enumerate(plan['train'],1):
            log = read(out/f'step-{step}.json')
            gradient = np.zeros_like(w)
            n = 0
            for row, spec in zip(log['rows'],jobs,strict=True):
                if spec['arm'] != arm:
                    continue
                check(np.allclose(row['weights'],w,rtol=0,atol=1e-10), 'pre-step weights')
                stats.update(row['stats'])
                with np.load(out/row['archive'],allow_pickle=False) as d:
                    slot,tick,x,y = d['slot'],d['tick'],d['x'],d['y']
                    ids = (spec['seed'] + slot + spec['side']*120)%65535 + 1
                    check(np.array_equal(ids,d['actor']) and np.all((slot>=0)&(slot<120)) and
                          np.all(np.diff(tick*120+slot)>0), 'actor, time or repeat')
                    check(np.all(tick*.25 < np.array([g['seconds'] for g in row['games']])[slot//5]),
                          'post-terminal sample')
                    p = probability(x,w)
                    check(np.allclose(p,d['p'],atol=1e-11,rtol=0),'probability replay')
                    gradient += np.sum(x*((p-y)*d['value'])[:,None],axis=0)
                    n += len(y)
            gradient /= n
            # Independent Adam recurrence using the original defaults, no torch optimizer.
            m = .9*m + .1*gradient
            v = .999*v + .001*gradient**2
            w -= plan['learningRate']*(m/(1-.9**step))/(np.sqrt(v/(1-.999**step))+1e-8)
            update = log['updates'][arm]
            err = float(np.max(np.abs(w-update['weights'])))
            check(update['samples']==n and err<1e-10,'Adam replay')
            records.append(dict(step=step, samples=n, maxWeightError=err,
                                movementL2=float(np.linalg.norm(w-start))))
        check(np.allclose(w,read(out/(arm+'.json'))['movementIntent']['weights'],atol=1e-10,rtol=0),
              'export mismatch')
        result[arm] = dict(steps=records, stats=dict(stats))
    return result


def same_states(out, plan):
    # Secondary sensitivity check only. Freeze each TRAINING observation and
    # its actor/tick draw. Do not propagate a different decision to later states.
    weights = {a:read(out/(a+'.json'))['movementIntent']['weights'] for a in ('plain','randomized')}
    weights['anchor'] = plan['gate']['weights']
    totals = defaultdict(Counter)
    for i in range(1,plan['steps']+1):
        for r in read(out/f'step-{i}.json')['rows']:
            sample = totals[r['arm']]
            with np.load(out/r['archive'],allow_pickle=False) as d:
                x = d['x']
                # Replay the same 32-bit actor/tick draw with wrapping arithmetic.
                z = d['actor'].astype(np.uint32)*397 + d['tick'].astype(np.uint32) + 0x9e3779b9
                z = (z^(z>>16))*0x7feb352d
                z = (z^(z>>15))*0x846ca68b
                u = ((z^(z>>16)).astype(float)+.5)/2**32
                check(np.array_equal(u<d['p'],d['y']),'wrong draw')
                p = {a:probability(x,w) for a,w in weights.items()}
                sample['samples'] += len(x)
                for a,t in p.items():
                    sample[a] += float(t.sum())
                sample['absDiff'] += float(np.abs(p['randomized']-p['plain']).sum())
                sample['different'] += int(np.count_nonzero((u<p['randomized'])!=(u<p['plain'])))
    result = {}
    for arm,c in totals.items():
        n = c.pop('samples')
        result[arm] = dict(samples=n, different=c.pop('different'), mean={k:v/n for k,v in c.items()})
    return result


def verdict_for_side(alive0, alive1, side):
    # In the frozen score the defending team wins if both reach zero.
    winner = 0 if not alive1 else 1 if not alive0 else None
    return int(winner == side) - int(winner == 1-side)


def independent(out, plan):
    # Derive paired differences directly from every terminal lane. Draw complete
    # seeds in each stratum and sum integer counts, without the reporting helper.
    rep = read(out/'report.json')
    arms = ['anchor','plain','randomized']
    domains = ['standard','fastLight','slowHeavy']
    keys = ['wins','losses','timeouts','seconds','noContact','stalemate','remnants']
    seeds = defaultdict(set)
    all_rows = {}
    double_ko = Counter()
    for line in (out/'results.jsonl').read_text().splitlines():
        r = json.loads(line)
        seeds[r['batch'],r['layout']].add(r['seed'])
        tag = r['seed'],r['domain'],r['side'],r['arm']
        check(tag not in all_rows,'duplicate evaluation')
        arr = []
        for g in r['games']:
            # Engine adjudication checks an eliminated attacking team first.
            # A simultaneous wipe is a defense win even from the attacking arm.
            if not g['alive0'] and not g['alive1']:
                double_ko[f"{r['arm']}/{r['domain']}/{r['side']}"] += 1
            result = verdict_for_side(g['alive0'],g['alive1'],r['side'])
            check(result==g['outcome'], 'terminal perspective')
            win,loss,tie = result>0,result<0,result==0
            blind = tie and g['sight'] is None
            few = tie and not blind and min(g['alive0'],g['alive1'])<=2
            arr.append([win,loss,tie,g['seconds'],blind,tie and not (few or blind),few])
        all_rows[tag] = np.array(arr)
    check(len(seeds)==6 and len(all_rows)==len(plan['evaluation']),'missing strata')
    groups = [sorted(v) for v in seeds.values()]
    n = plan['repeats']
    draws = np.random.default_rng(plan['bootstrapSeed']).multinomial(n,[1/n]*n,
                                                                   size=(len(groups),plan['replicates']))
    maximum = 0.
    for d in [*domains,'held']:
        subset = domains[1:] if d=='held' else [d]
        data = {a:np.array([[np.concatenate([all_rows[i,j,s,a] for j in subset for s in (0,1)])
                            for i in group] for group in groups]) for a in arms}
        for key, reports in rep['groups'].items():
            a,b = key.split('-')
            label = d+'/all/all/both'
            g = reports[label]
            for arm, k in ((a,'candidate'),(b,'baseline')):
                counts = data[arm].sum(axis=(0,1,2))
                counts[3] /= counts[:3].sum()
                check(np.array_equal(counts,[g[k][z] for z in keys]),'whole-match counts')
            T = np.zeros((3,3),int)
            np.add.at(T,(data[b][...,:3].argmax(-1),data[a][...,:3].argmax(-1)),1)
            check(T.tolist()==rep['transitions'][key][label], 'transition drift')
            delta = (data[a]-data[b]).sum(2)
            units = np.array([100,100,100,1,100,100,100])/g['baseline']['games']
            sample = sum(w@v for w,v in zip(draws,delta,strict=True))*units
            pct = np.percentile(sample,[2.5,97.5],axis=0)
            maximum = max(maximum,float(np.abs(pct-np.array([g['ci95'][z] for z in keys]).T).max()))
    check(maximum<1e-9,'paired intervals')
    return dict(rows=len(all_rows), strata=len(groups), seedGroups=sum(map(len,groups)),
                maxIntervalError=maximum, bothEliminated=dict(double_ko))


def review(out):
    plan = read(out/'plan.json')
    return dict(training=training(out,plan), sameTrainingStates=same_states(out,plan),
                evaluation=independent(out,plan))


if __name__ == '__main__':
    print(json.dumps(review(Path(sys.argv[1])),indent=2,allow_nan=False))
