"""Read-only report from the two sealed, independently replayed development windows."""
from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
G=HERE.parent
sys.path.insert(0,str(HERE))
import spatial_release as kit
import point_model as network
from point_project import POINT_SHA, model_bytes

PINS={
    'ipt4b210dae561a': '5ae2ba3242e8a55055a5ac18bec3471f94a2dc8053b2ca2dd8f93d794079b730',
    'ipt8f121a4c2537': '2a5b81a12437997b1fab93cb30ced1d1aa2f7958be09cf2429c849545681625d',
}
HIGH='9372d4033351a26eefe71ac5321f67d4c0d6ffabf4a20c443b956750a45d3c3f'
ROUTE='a4f838220c3c1df13d6622e856d9784f4bf8fd16bc4ab4cb4f4093c25294e91e'


def need(ok, why):
    if not ok:
        raise ValueError(why)


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def load(p):
    return json.loads(p.read_bytes())


def inventory(root):
    before = (root/'SHA256SUMS').read_text().splitlines()
    entries = {k:v for v,k in (r.split('  ',1) for r in before)}
    files = {p.relative_to(root).as_posix():digest(p) for p in root.rglob('*')
             if p.is_file() and p!=root/'SHA256SUMS'}
    need(len(before)==len(entries) and files==entries, 'inventory')


def trajectory(capture, episode, choices):
    """Compare the previous representative and independent after-step positions, including unchanged points."""
    body={}
    endpoint=None
    for line,raw in enumerate((capture/'events.jsonl').read_bytes().splitlines(),1):
        ev=json.loads(raw)
        if ev['game']!=episode:
            continue
        if ev['kind']=='life_endpoint':
            need(endpoint is None and ev['data']['terminal'] is True,'terminal')
            endpoint=dict(tick=ev['tick'],success=ev['data']['win'])
        if ev['kind']!='life_motion':
            continue
        for p in ev['data']['positions']:
            key=(ev['tick'],p['id'])
            need(key not in body,'duplicate body')
            body[key]=(line,p)
    need(endpoint is not None,'missing terminal')
    result=[]
    receipts={}
    for raw in (capture/'actions.jsonl').read_bytes().splitlines():
        a=json.loads(raw)
        if a['episode']==episode:
            k=(a['actor'],a['seq'])
            need(k not in receipts,'duplicate room closure')
            receipts[k]=a
    exits=Counter()
    points=[json.loads(s) for s in (capture/('spatial'+episode.split('-')[-2]+'.jsonl')).read_bytes().splitlines()]
    for row in points:
        if row['kind']!='choice':
            continue
        d=row['data']
        candidates={n['id']:(n['transit'],math.hypot(n['x'],n['y']))
                    for n in d['graph'] if n['hull']==row['goal']}
        # Native public order breaks exact ties. Never infer it from compacted IDs.
        need(candidates.get(d['original'])==min(candidates.values()),'original point cost')
    for c in choices:
        if 'sent' not in c:
            continue
        receipt=receipts[c['seat'],c['seq']]
        need(receipt['target']==c['goal'] and c['sent']==receipt['issued'] and
             ('enter' in c)==(receipt['reason']=='entered'),'original room outcome')
        if c['changed']:
            exits[c['reason']+'/'+receipt['reason']]+=1
        d=points[c['line']-1]['data']
        by_id={a['id']:[a['x']+d['cx'],a['y']+d['cy']] for a in d['graph']}
        old=by_id[c['old']]
        xy=by_id[c['point']]
        need(xy==c['xy'] and (math.dist(xy,old)>.25)==c['changed'],'point identity')
        first=None
        for t in range(c['sent'],c['end']+1):
            sample=body.get((t,c['actor']))
            if sample is None:
                continue
            line,p=sample
            if p['hull']!=c['goal']:
                continue
            at=[p['x'],p['y']]
            if math.dist(at,xy)<=70:
                first=t
                result.append(dict(game=episode,choice=c,oldXY=old,body=at,oldDistance=math.dist(at,old),
                                   newDistance=math.dist(at,xy),motionLine=line))
                break
        need(first==c.get('bodyNear'),'secondary body check')
    return result,endpoint,dict(exits)


def window(folder, name, pin):
    archive=folder/f'patrol-point-{name}.zip'
    need(digest(archive)==pin,'window pin')
    with TemporaryDirectory(prefix='point-verify-') as temp:
        with ZipFile(archive) as z:
            names=z.namelist()
            need(len(names)==len(set(names)) and all(s.startswith('evidence/') and '..' not in Path(s).parts
                                                     for s in names),'archive path')
            z.extractall(temp)
        evidence=Path(temp)/'evidence'
        inventory(evidence)
        pending=evidence/'run/pending'
        e=load(pending/'eval.json')
        obs=load(pending/'observation.json')
        pins=obs['api']['trial']['sources']['control']
        for f,b in kit.generate().items():
            need(pins['intent_control/'+f]==sha256(b.encode()).hexdigest(),'host '+f)
        for f in kit.SOURCES:
            need(pins['spatial_move/'+f]==digest(HERE/f),'source '+f)
        pf=load(folder/'preflight'/(name+'.json'))
        s=e['study']
        need(e['run']==name and e['seeds']==[27255,27262] and
             s['active']==pf['study']==kit.RUNS[name]['guarded'] and s['other']=='shadow' and s['high']=='resume' and
             s['controller']==pf['model']==digest(pending/'intent.json')==HIGH and
             all(x['published']['model']==pf['lower']==ROUTE and x['published']['step']==219
                 for x in e['lanes'].values()) and pf['request']==digest(pending/'request.json') and
             s['point']==POINT_SHA and s['stability']==kit.PLAN and s['build']==kit.LIVE and
             pf['totals']['cases']==64 and pf['totals']['denied']==21 and pf['peDenied']==3 and
             pf['rootDenials']==2 and pf['fields']==kit.MEASURED and pf['roots']==kit.ROOTS and
             pf['nativeStarts']==0 and e['training'] is e['holdout'] is e['engineRandomnessLocked'] is False,
             'preflight')
        raw=subprocess.check_output(['sh','verify.sh'],cwd=evidence,timeout=150)
        r=json.loads(raw)
        need(raw==(evidence/'receipt.json').read_bytes() and r['status']=='INTENT_DEVELOPMENT_ONLY'
             and r['authorized'] is r['trainingEligible'] is r['trainable'] is False and
             r['trainingDraws']==r['updates']==0,'sealed replay')
        workers=[]
        games=[]
        traces=[]
        for slot in 'ab':
            p=evidence/'run/output'/slot
            w=load(p/'observed.json')
            need(w['gone'] and not w['fault'] and w['exit']==0 and w['waitPid']==w['pid'],'cleanup')
            workers.append(w['pid'])
            rounds=r['arms'][slot]['rounds']
            need(len(rounds)==2,'incomplete window')
            for i, item in enumerate(rounds):
                high=item['intent']
                sp=high['spatial']
                game=high['game']
                mode='active' if slot==s['active'] else 'shadow'
                need(sp['mode']==mode==high['seal']['spatial']['mode'] and high['mode']=='resume'
                     and high['seal']['spatial']['policy']==POINT_SHA and
                     game.endswith(f'-{slot}-{i}-L') and sp['maxScoreError']<=2e-12,'lane')
                counts=Counter(sp['counts'])
                need(counts['rankedTargets']==len(sp['choices'])==counts['fallback']+counts['multi']+counts['single']
                     and counts['arrive']<=counts['enter']<=counts['active']
                     and counts['sent']<=counts['active'] and counts['active']==(
                         counts['multi']+counts['single'] if mode=='active' else 0),'count')
                trace,endpoint,exits=trajectory(p/'capture',game,sp['choices'])
                traces.extend(trace)
                games.append(dict(game=game,slot=slot,index=i,seed=e['seeds'][i],mode=mode,
                                  calls=high['calls'],ranks=high['ranks'],maxScoreError=sp['maxScoreError'],
                                  counts=dict(counts),endpoint=endpoint,changedOutcomes=exits))
        need(len(set(workers))==2,'duplicate worker')
        return dict(window=name,archive=pin,receipt=sha256(raw).hexdigest(),workers=workers,
                    request=pf['request'],games=games,physical=traces)


def verify(folder):
    results=[window(folder,n,h) for n,h in PINS.items()]
    totals={}
    for mode in ('active','shadow'):
        counts=Counter()
        games=[g for w in results for g in w['games'] if g['mode']==mode]
        exits=Counter()
        for g in games:
            counts.update(g['counts'])
            exits.update(g['changedOutcomes'])
        need(sum(exits.values())==counts['differentSent'],'changed outcomes')
        totals[mode]=dict(games=len(games),calls=sum(g['calls'] for g in games),
                          ranks=sum(g['ranks'] for g in games),zero=sum(g['ranks']==0 for g in games),
                          counts=dict(counts),changedOutcomes=dict(exits),
                          successes=sum(g['endpoint']['success'] for g in games))
    a=Counter(totals['active']['counts'])
    s=Counter(totals['shadow']['counts'])
    need(a['multiDifferentSent']>0 and s['active']==s['final']==s['sent']==0,'control')
    physical=[item for win in results for item in win['physical']]
    changed=sum(item['choice']['changed'] for item in physical)
    need(a['differentBodyNear']>0 and a['differentBodyNear']==changed and a['bodyNear']==len(physical),
         'physical evidence')
    return dict(schema='spatial-development/1',weights=network.sha(model_bytes()),totals=totals,windows=results)


if __name__=='__main__':
    sys.stdout.buffer.write(network.canonical(verify(Path(sys.argv[1]))))
