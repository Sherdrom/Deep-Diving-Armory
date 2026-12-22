"""Independent replay of all 8A pair rewards and update directions, including exact ties."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np

from hunt_review import check, read, reward


def sensitivity(gaps,standard):
    """Input is integer reward hundredths summed over 24 lanes per sign pair."""
    values = np.asarray(gaps,dtype=np.int64)
    mask = np.asarray(standard,dtype=bool)
    def score(use):
        x,y = values[use&mask],values[use&~mask]
        return (3*Fraction(int(x.sum()),len(x))+Fraction(int(y.sum()),len(y)))/(4*2400)
    active = np.ones(len(mask),bool)
    gap = score(active)
    cases = []
    for j in range(len(values)):
        if not mask[j] and sum(~mask)==1:
            continue
        alt = score(np.arange(len(values))!=j)
        status = ('bothTie' if not gap and not alt else 'fromTie' if not gap else 'toTie' if not alt
                  else 'reverse' if alt*gap<0 else 'same')
        cases.append(dict(removed=j,standard=bool(mask[j]),status=status,gap=float(alt)))
    return dict(gap=float(gap),originalTie=not gap,omissions=cases)


def describe(steps):
    out = {}
    for label in ('all','standard','single'):
        counts = Counter()
        for s in steps:
            changes = [x['status'] for x in s['omissions'] if label=='all' or (label=='standard')==x['standard']]
            if not changes:
                continue
            counts.update(changes)
            counts.update(steps=1,omissions=len(changes),anyReverse=int('reverse' in changes),
                          tiedSteps=int(s['originalTie']),anyToTie=int('toTie' in changes))
        if counts:
            for key in ('reverse','bothTie','fromTie','toTie','same'):
                counts.setdefault(key,0)
            counts['fractionOfSteps'] = counts['anyReverse']/counts['steps']
            counts['perOmissionReverse'] = counts['reverse']/counts['omissions']
            counts['perOmissionTie'] = (counts['toTie']+counts['bothTie'])/counts['omissions']
        out[label] = dict(counts)
    return out


def integer_gap(plus,minus,a):
    def total(r):
        return sum(round(100*reward(g,a=='hunt')) for g in r['games'])
    return total(plus)-total(minus)


def previous(p):
    result = {}
    for a in ('basic','hunt'):
        steps = []
        for i in range(1,9):
            rows = [r for r in read(p/f'step-{i}.json')['rows'] if r['arm']==a]
            gap = [integer_gap(x,y,a) for x,y in zip(rows[::2],rows[1::2],strict=True)]
            steps.append(sensitivity(gap,[r['domain']=='standard' for r in rows[::2]]))
        result[a] = describe(steps)
    return result


def inspect(root,full=True):
    cfg = read(root/'plan.json')
    prior = root.parent/'guard-hunt-5rZ0TOeB'
    reference = read(prior/'anchor.json')
    start = np.array(reference['layers']['score'][0][:-1])
    steps = 32 if full else len(list(root.glob('step-??.json')))
    results = {}
    starts = {}
    for s,stream in enumerate(cfg['streams']):
        for a in ('basic','hunt'):
            paths,detail = [],[]
            w = start.copy()
            usage = Counter()
            name = f'{s}-{a}'
            for i in range(steps):
                number = i+1
                step = read(root/f'step-{number:02}.json')
                u = step['updates'][name]
                check(np.allclose(u['parent'],w,atol=1e-10,rtol=0),'parent drift')
                direction = np.array(stream['directions'][i])
                gaps,standard = [],[]
                for j,spec in enumerate(stream['rounds'][i]):
                    rows = []
                    for v in (1,-1):
                        path = f'raw/{number:02}/{name}-{j}-{v:+d}.json'
                        raw = (root/path).read_bytes()
                        check(sha256(raw).hexdigest()==step['raw'][path],'job digest')
                        r = json.loads(raw)['row']
                        check(all(r[k]==value for k,value in dict(spec,stream=s,step=number,arm=a,sign=v).items())
                              and len(r['games'])==24 and starts.setdefault(r['seed'],r['opening'])==r['opening'],
                              'pair mismatch')
                        check(np.allclose(w+v*.12*direction,r['score'],rtol=0,atol=1e-10),'perturbation')
                        check(np.allclose([reward(g,a=='hunt') for g in r['games']],
                                          u['returns'][j][int(v<0)],atol=1e-12,rtol=0),'reward mismatch')
                        rows.append(r)
                        usage.update(r['route'])
                    gaps.append(integer_gap(*rows,a))
                    standard.append(spec['domain']=='standard')
                diag = sensitivity(gaps,standard)
                check(abs(diag['gap']-u['gap'])<1e-12,'mean pair gap')
                w = np.clip(w+.075*np.tanh(diag['gap']/.05)*direction,start-.27,start+.27)
                err = float(np.max(np.abs(w-u['weights'])))
                check(err<1e-10,'update mismatch')
                exact = any(x['status']=='reverse' for x in diag['omissions'])
                tolerant = any(abs(y)>1e-10 and abs(u['gap'])>1e-10 and y*u['gap']<0 for y in u['omit'])
                check(tolerant==exact and np.allclose([x['gap'] for x in diag['omissions']],
                                                      u['omit'],atol=1e-12,rtol=0),'omission replay')
                detail.append(dict(diag,maxError=err,rawReverse=u['reverse'],reclassified=exact!=u['reverse'],
                                   pairHundredths=gaps))
                if number in (8,16,32):
                    m = read(root/f'models/{name}-{number}.json')
                    got = np.array(m['layers']['score'][0][:-1])
                    m['layers']['score'][0][:-1] = start.tolist()
                    check(reference==m and np.allclose(w,got,atol=1e-10,rtol=0),'changed frozen module')
                    paths.append(dict(step=number,l2=float(np.linalg.norm(got-start)),
                                      clipped=int((np.abs(got-start)>.2699999).sum())))
            results[name] = dict(detail=detail,checkpoints=paths,usage=usage,summary=describe(detail))
    check(len(starts)==steps*24==len(set(starts.values())),'unexpected openings')
    return dict(steps=steps,openingGroups=len(starts),games=steps*2304,streams=results,
                previous=previous(prior),
                prefixes={str(i):{a:describe([x for k,v in results.items() if k.endswith(a)
                                               for x in v['detail'][:i]]) for a in ('basic','hunt')}
                          for i in (8,16,32) if i<=steps},
                aggregate={a:describe([x for k,v in results.items() if k.endswith(a)
                                                               for x in v['detail']]) for a in ('basic','hunt')})


if __name__=='__main__':
    print(json.dumps(inspect(Path(sys.argv[1])),indent=2,allow_nan=False))
