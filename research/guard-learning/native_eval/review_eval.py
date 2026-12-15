"""Read a complete frozen native evaluation without resolving the game or a live grant."""
import hashlib
import json
import math
from pathlib import Path
import sys


def require(ok,reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def paired(e,records):
    n = len(e['seeds'])
    require(set(records)=={'a','b'} and all(len(v)==n for v in records.values()), 'incomplete pair')
    pairs,seen = [],set()
    for i,seed in enumerate(e['seeds']):
        a,b = (records[lane][i] for lane in ('a','b'))
        for lane,r in (('a',a),('b',b)):
            require(r['episode'] not in seen and r['pair']==e['run']+'-'+str(i) and
                    r['arm']==e['lanes'][lane]['role'] and r['verdict']['complete'] is True
                    and type(r['verdict']['win']) is bool and not r['trainable']
                    and r['updates']==r['trainingDraws']==0,'incomplete or mixed episode')
            seen.add(r['episode'])
        x,y = a['opening'],b['opening']
        require(a['pid']!=b['pid'] and a['scenario']==b['scenario'] and x['map']==y['map']
                and len(x['spawn'])==len(y['spawn'])==3, 'unmatched world')
        delta = max(abs(u[k]-v[k]) for u,v in zip(x['spawn'],y['spawn']) for k in (1,2))
        require(math.isfinite(delta) and delta<=2 and all(u[3]==v[3] for u,v in zip(x['spawn'],y['spawn'])),
                'spawn mismatch')
        wins = [r['verdict']['win'] for r in (a,b)]
        pairs.append(dict(pair=a['pair'],seed=seed,scenario=a['scenario'],maxSpawnDelta=delta,
                          a=a['episode'],b=b['episode'],wins=wins,difference=int(wins[0])-int(wins[1])))
    return pairs


def review(t,pin,approval):
    root = t/'pending'
    request = (root/'request.json').read_bytes()
    require(digest(request)==pin,'external request digest')
    v = json.loads(request)
    require(v['schema']=='native-eval-release/1' and v['groups']==[['a','b']] and
            v['mode'] in ('duo','pair') and v['model']=='frozen-eval/1' and
            v['training'] is False and v['updates']==0 and not list(t.glob('unit-*')), 'not settled evaluation')
    for f in t.rglob('*'):
        require(not f.is_symlink(),'linked evidence')
    require({str(f.relative_to(root)):digest(f.read_bytes()) for f in root.rglob('*') if f.is_file()}
            ==dict(v['files'],**{'request.json':pin}),'unsealed sources')
    sys.path.insert(0,str(root/'source'))
    import journal, audit, wavecheck, evalspec as s, evalguard
    sys.addaudithook(journal.guard)
    e = s.load(root/'eval.json',v['evaluation'])
    c = s.load(t/'eval-claim.json')
    require(c['request']==pin and c['run']==e['run'] and c['evaluation']==s.key(e) and
            c['approval']==approval and s.head.real(c['at']) and c['at']>0,'consumption')
    attested = dict(schema='native-eval-approval/1',run=e['run'],request=pin,evaluation=s.key(e),
                    allow=e['allow'],seeds=e['seeds'],lanes=e['lanes'],engineStarts=2,delay=4,retries=0,
                    games=2*v['cap'],training=False,updates=0,expires=c['expires'])
    require(s.key(attested)==approval,'external approval digest')
    evalguard.authority(e,pin,attested,c['at'])
    summary = wavecheck.replay(t)
    require(summary['status']=='PASS' and summary['request']==pin and
            summary['jobs']==2*v['cap'] and len(set(summary['workers']))==2,'unverified workers')
    records,raw = {},{}
    for k in s.LANES:
        p = t/'output'/k
        signed = s.load(p/'result.json')
        jobs = s.worker(p)['plan']['jobs']
        records[k] = []
        for i,d in enumerate(signed['decisions']):
            r = d['evaluation']
            require(d['job']==jobs[i]['episode']==r['episode'] and d['index']==i and
                    r['pid']==summary['workers'][s.LANES.index(k)] and d['stats']==r['stats']
                    and r['scenario']==jobs[i]['scenario'] and d['firstEndpoint']==r['verdict']['ticks']
                    and not d['retained'] and not d['guard']['fault'],'episode binding')
            records[k].append(r)
        raw[k] = {f.name:digest(f.read_bytes()) for f in (p/'capture').iterdir() if f.is_file()}
    pairs = paired(e,records)
    return dict(schema='native-eval-receipt/1',status='PASS_NATIVE_EVALUATION',request=pin,
                approval=approval,evaluation=v['evaluation'],run=e['run'],registry=e['allow'],
                collection=e['registry']['set'],lanes=e['lanes'],pairs=pairs,records=records,raw=raw,
                direction='a-b',engineRandomnessLocked=False,holdout=False,authorized=False,
                trainable=False,updates=0,trainingDraws=0,engine=summary)


if __name__=='__main__':
    r = review(Path(sys.argv[1]).resolve(),*sys.argv[2:])
    print(json.dumps(r,sort_keys=True,separators=(',',':'),allow_nan=False))
