"""Read an unpacked diagnostic. Supply an independently pinned request, never a self-issued grant."""
import hashlib
import json
from pathlib import Path
import sys


def need(ok, why):
    if not ok:
        raise ValueError(why)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def inventory(root):
    return {f.relative_to(root).as_posix():sha(f.read_bytes()) for f in sorted(root.rglob('*')) if f.is_file()}


def consumption(t, pin, approval, v, e, s):
    # Future readback only. The old evaluation-approval object has a different schema and binding.
    need(s.head.valid_sha(approval) and not (t/'eval-claim.json').exists(), 'independent diagnostic approval')
    claim = s.load(t/'context-claim.json')
    at, expires = claim['at'], claim['expires']
    s.exact(claim, dict(schema='route-context-consumption/1', run=e['run'], request=pin,
                        approval=approval, at=at, expires=expires), 'claim')
    need(type(expires) is int and s.head.real(at) and 0 < at < expires, 'diagnostic expiry')
    scope = dict(schema='route-context-approval/1', run=e['run'], request=pin,
                 observation=v['observation'], evaluation=v['evaluation'], allow=e['allow'],
                 seeds=e['seeds'], lanes=e['lanes'], engineStarts=2, games=4, delay=4,
                 retries=0, training=False, holdout=False, updates=0, expires=expires)
    need(s.key(scope)==approval, 'diagnostic approval digest')
    return s.key(claim)


def verify(t, pin, fixture, approval=None):
    # Verify the tree before importing any archived code. Use a fresh -I -B -S interpreter.
    root = t/'pending'
    need(t.resolve() == t and not any(x.is_symlink() for x in t.rglob('*')), 'linked archive')
    request = (root/'request.json').read_bytes()
    need(sha(request) == pin, 'external request pin')
    v = json.loads(request)
    schema = 'route-context-fixture/1' if fixture else 'route-context-release/1'
    need(v['schema'] == schema and v['training'] is False and v['updates'] == 0 and
         v['mode']=='pair' and v['cap']==2 and v['groups']==[['a','b']] and
         v['model']=='frozen-eval/1' and not list(t.glob('unit-*')), 'wrong release')
    need(inventory(root) == dict(v['files'], **{'request.json':pin}), 'pending inventory')
    # The portable historical wait4 reader imports ctypes. Load the *standard library* before
    # the audit hook blocks dynamic-library lookups, then verify on saved values only.
    import ctypes
    sys.path.insert(0,str(root/'source'))
    import journal
    sys.addaudithook(journal.guard)
    import audit122, decode, evalspec as s, reconcile, wavecheck
    s.exact(v,s.load(root/'request.json',pin),'request')
    manifest = s.load(root/'observation.json', v['observation'])
    e = s.load(root/'eval.json', v['evaluation'])
    need(manifest['schema']=='route-context-source/1' and manifest['fixture'] is fixture
         and manifest['authorized'] is manifest['training'] is False and manifest['updates']==0
         and manifest['evaluation']==s.key(e) and e['code']==manifest['api']['upstream']
         and e['registry']['set'].startswith('ctxdev-') and e['run'].startswith('ctx')
         and (e['run']=='ctxfixture') is fixture and len(e['seeds'])==2
         and all(e['lanes'][k]['role']=='L' for k in s.LANES), 'observation scope')
    need(inventory(root/'source') == manifest['readers'] and inventory(root/'projected') == manifest['managed']
         and reconcile.API == s.key(manifest['api']) and
         sha(Path(__file__).read_bytes()) == manifest['api']['observer']['verify.py'], 'reader or observer identity')
    proof = None
    if fixture:
        need(approval is None, 'fixture has no grant')
        offline = s.load(root/'offline.json')
        need(offline['schema']=='route-context-bcl/1' and offline['compiledOnly'] is True
             and s.head.valid_sha(offline['full']), 'static image')
        for tag in ('control','observed'):
            b = offline['builds'][tag]
            need(s.head.valid_sha(b['image']) and b['image']!=offline['full'], 'fixture image')
            for name in ('Life.cs','Scorer.cs','Trust.cs','Binding.cs','HotPolicy.cs'):
                need(b['sources'][name]==manifest['managed'][name], 'BCL choice source')
            for name in ('HunterPatrol','ChoiceBridge','PatrolBridge'):
                need(b['sources'][name+'.cs']==manifest['api']['fields'][name], 'DDA origin')
        for name in ('Reach.cs','Capture.cs','RouteContextPort.cs','Resident.cs'):
            need(offline['builds']['observed']['sources'][name]==manifest['managed'][name], 'BCL observer')
        need(offline['builds']['control']['sources']['Resident.cs']==manifest['api']['managed']['Resident.cs'],
             'BCL control')
    else:
        need(not (root/'offline.json').exists(), 'fixture build in native evidence')
        claim = consumption(t,pin,approval,v,e,s)
        build = s.load(root/'build.json')
        need(build['registered']==manifest['managed'] and build['entry']==s.load(root/'engine.json')['Probe.dll']
             and e['template']['build']==manifest['api']['dda'],
             'actual deployed source')
        result = wavecheck.replay(t)
        need(result['request']==pin and result['status']=='PASS' and result['jobs']==4 and
             len(set(result['workers']))==2, 'incomplete native clearance')
        proof = dict(claim=claim,approval=approval,entry=build['entry'],summary=s.key(result))
    arms = {}
    for lane in s.LANES:
        p = t/'output'/lane
        docs = s.worker(p)
        plan = docs['plan']
        jobs = plan['jobs']
        same = {k:s.key(docs[k]) for k in ('plan','jobs','permit')}
        s.exact(manifest['workers'][lane], dict(same,keys=[j['episode'] for j in jobs]), 'worker identity')
        if fixture:
            items = tape(p,docs,decode,journal,s)
        else:
            decisions = s.load(p/'result.json')['decisions']
            need(len(decisions)==2 and all(not x['retained'] and not x['guard']['fault']
                 and x['evaluation']['pid']==result['workers'][s.LANES.index(lane)]
                 and x['index']==i and x['job']==jobs[i]['episode'] for i,x in enumerate(decisions)), 'round binding')
            items = [d['reach'] for d in decisions]
        reconcile.inventory(p/'capture',2)
        arms[lane] = dict(rounds=items,raw=inventory(p/'capture'))
    return dict(schema='route-context-audit/1', status='BCL_ONLY' if fixture else 'DIAGNOSTIC_ONLY',
                request=pin, observation=v['observation'], api=reconcile.API, arms=arms, native=proof,
                authorized=False, trainable=False, trainingEligible=False, holdout=False, updates=0, trainingDraws=0)


def tape(p,docs,decode,journal,s):
    """Fixture only. Do not fabricate a boot, isolation, a barrier or a successful collection."""
    ev,raw = [journal.rows(p/'capture'/(k+'.jsonl')) for k in ('events','runtime')]
    out = []
    for i,j in enumerate(docs['plan']['jobs']):
        a = next(n for n,x in enumerate(ev) if x['kind']=='round_end')+1
        b = next(n for n,x in enumerate(raw) if x['channel']=='positions')+1
        part = ev[:a]
        need(part[0]['kind']=='binding' and all(x['game']==j['episode'] and x['pid']==part[0]['pid']
             for x in part),'fixture event identity')
        if i:
            need(pid==part[0]['pid'], 'fixture process changed')
        pid = part[0]['pid']
        s.exact(part[0]['data'], dict(episode=j['episode'],index=i,job=s.key(j),
                deployment=s.key(docs['jobs'][i]),permit=s.key(docs['permit']),plan=s.key(docs['plan']),
                baseline=decode.WEIGHTS,cursor=0,source=j['source'],packet=j['packet'],authorized=False),
                'fixture resident binding')
        r = decode.analyze(p,part,raw[:b],docs['plan'],j,docs['jobs'][i],docs['permit'],True,None,[])
        need(r['verdict']['complete'] and r['verdict']['ticks']==390 and r['frames']==391 and
             r['stats']['closed']==r['stats']['executions'] and len(r['stats']['deadlines'])==1, 'fixture endpoint')
        out.append(r['reach'])
        ev,raw = ev[a:],raw[b:]
    need(not ev and not raw, 'fixture trailing records')
    return out


if __name__=='__main__':
    mode,root,pin,*approval = sys.argv[1:]
    need(mode in ('fixture','native'), 'verification mode')
    receipt = verify(Path(root).resolve(),pin,mode=='fixture',*approval)
    print(json.dumps(receipt,sort_keys=True,separators=(',',':'),allow_nan=False))
