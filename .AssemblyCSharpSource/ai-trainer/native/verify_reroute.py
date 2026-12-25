"""Check the paired reroute experiment against raw episodes and native search traces."""
import gzip
import json
from itertools import product
from xml.etree import ElementTree as ET

from evaluate import ARMS, OPENINGS, summarize, save
from stage import ROOT, MOD, MODELS, check, sha

RUNS = ROOT/'runs'
ARENA = 'deep_close_combat_4'


def read(name):
    data = json.loads((RUNS/f'native_{name}.json').read_bytes())
    check(data['clean'] and all(p['exitCode']==0 for p in data['processes']), 'unclean '+name)
    return data


def doors(name):
    data = read('survey_'+name)
    scene = data['survey']
    with gzip.open(MOD/f'sub/{name}.sub') as f:
        root = ET.parse(f).getroot()
    items = {int(n.get('ID')):n for n in root.findall('Item')}
    denied = []
    for d in scene['gates']:
        if not d['rejected']:
            continue
        item = items[d['door']]
        inputs = item.findall('./ConnectionPanel/input')
        wires = [int(link.get('w')) for p in inputs if p.get('name') in ('toggle','set_state')
                 for link in p.findall('link')]
        denied.append(dict(d,rect=item.get('rect'),inputWires=wires))
    return dict(origin=scene['origin'],missingItems=data['missingItem'],nodes=scene['nodes'],
                rejectedEdges=len(scene['rejected']),rejectedGates=denied)


def controls():
    traces = {}
    for label in ('before','no_g2','old_fixed'):
        data = read('paths_'+label)
        check(data['models']['ppo']==sha(RUNS/'pre_lock/hunt_best_g1.json') and
              data['models']['g2']==sha(MODELS['g2']), 'changed control weights')
        games = data['games']
        check(len(games)==2 and {g['job']['seed'] for g in games}=={27256,27258}, 'diagnostic fixtures')
        traces[label] = {}
        for g in games:
            j, p, c = g['job'], g['metrics']['paths'], g['metrics']['counts']
            seed = j['seed']
            check(j['arm']=='ppo' and j['map']==ARENA and j['g2']==(label!='no_g2'), 'wrong control')
            if label!='before':
                check(g['positions']==traces['before'][seed]['positions'], 'control spawn changed')
            rejected = [e for cut in p['cuts'].values() for e in cut['edges']
                        if e['door']==122 and e['gap']==242 and e['to']==333 and e['state']==-1 and
                        not e['canAccess'] and not e['obstruction'] and e['single'] is None]
            check(any(e['from']==(58 if seed==27256 else 44) for e in rejected),'missing native cut')
            failed = sum(v for k,v in p['searches'].items() if k.endswith(':fail'))
            passed = sum(p['searches'].values())-failed
            check(failed>0,'missing failed search')
            if label=='old_fixed':
                check(c['blockedReplans']>0 and passed>0 and c['reachedRoom']>0,'no recovery')
            traces[label][seed] = dict(positions=g['positions'],failed=failed,passed=passed,counts=c,outcome=g['outcome'])
    return traces


def main():
    old, new = read('eval'), read('reroute')
    check(old['engine']==new['engine'] and new['models']=={k:sha(p) for k,p in MODELS.items()} and
          old['models']['ppo']==sha(RUNS/'pre_lock/hunt_best_g1.json'), 'model or engine mismatch')
    check(not new['paths'] and not new['before'] and new['arm']=='all' and new['g2']=='on', 'diagnostic build')
    check(set(old['maps'])==set(new['maps']) and set(old['seeds'])<=set(new['seeds']), 'missing openings')
    selected = {}
    opening, positions = {}, {}
    for data in (old,new):
        seen = set()
        for g in data['games']:
            j = g['job']
            key = j['map'],j['seed']
            check(not g['missingItem'] and not j.get('noReplan') and not g['metrics'].get('paths'), 'diagnostic episode')
            check(j['g2']==(j['arm']!='handwritten') and (*key,j['arm']) not in seen,'duplicate or unpaired arm')
            seen.add((*key,j['arm']))
            fixture = {k:j[k] for k in ('home','target','side','kit')}
            check(opening.setdefault(key,fixture)==fixture, 'unpaired fixture '+str(key))
            positions.setdefault(key,[]).append(g['positions'])
            check(g['win']==(g['outcome']=='caught') and g['seconds']==g['frames']/60 and
                  g['metrics']['counts']['sameFrameSafetyYield']==0,'endpoint or safety')
        check(seen==set(product(data['maps'],data['seeds'],ARMS)), 'incomplete matrix')
        check(sum(p['games'] for p in data['processes'])==len(seen),'worker accounting')
        for arm in ARMS:
            for name in data['maps']+['total']:
                rows = [g for g in data['games'] if g['job']['arm']==arm and name in ('total',g['job']['map'])]
                check(summarize(rows)==data['summary'][arm][name], 'summary mismatch')
                if data is new:
                    selected.setdefault(arm,{})[name] = summarize([g for g in rows if g['job']['seed'] in old['seeds']])
    # Compare actual post-settle coordinates separately from the paired setup.
    # Keep any variation visible at the probe's 0.1-unit recording precision.
    drift = []
    for (name,seed),samples in positions.items():
        flat = [[x for pair in actors for x in pair] for actors in samples]
        delta = round(max(max(v)-min(v) for v in zip(*flat)),1)
        if delta:
            drift.append(dict(map=name,seed=seed,maxCoordinateDelta=delta))
    result = dict(paired=len(opening),settledPositionDifferences=drift,matchedSeeds=old['seeds'],matchedAfter=selected,
                  controls=controls(),surveys={name:doors(name) for name in OPENINGS})
    save(RUNS/'native_reroute_checks.json',result)
    print(len(opening),'paired openings,',len(new['games']),'games,',len(result['surveys']),'access surveys')


if __name__=='__main__':
    main()
