"""Build a review-only cold plan or replay sealed evidence. No host import or process calls."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from project134 import *
from copy import deepcopy

MODES=('strong','shadow','stale','cut','empty')
BUDGET=dict(groups=36,compiles=2,processes=6,native=0)
def load(p):return json.loads(p.read_bytes())
def pin(p):return sha(p.read_bytes())
def hashes(s):return {k:sha(v.encode()) for k,v in s.items()}


def emit(p,x,review):
    data=x if isinstance(x,bytes) else enc(x)
    if review:
        need(p.read_bytes()==data,'changed '+p.name)
    else:
        with p.open('xb') as f:f.write(data)


def stage(d,review):
    prod,unit,anchors,m,r,_=project()
    host=supervisor(r,m,anchors)
    b=load(d/'build.json')
    src=d/'source'
    if not review:src.mkdir()
    for n,v in host.items():emit(src/n,v.encode(),review)
    need(pins(src)==hashes(host),'supervisor set')
    for k,v in m.items():need((d/(k+'.json')).read_bytes()==enc(v),'plan '+k)
    need(load(d/'coverage.json')==anchors,'anchors')
    trial=load(d/'trial.lock')
    for k,h in trial['sources'].items():
        raw=(HERE/k).read_bytes()
        if k=='project134.py':raw=raw.split(b'\n\ndef supervisor')[0]
        need(h==sha(raw),'compiled source '+k)
    need(trial['build']==pin(d/'build.json') and trial['order']==list(MODES) and
         trial['limits']==[150000,1000000,56,3,32] and not trial['host'] and trial['runs']==0,'trial')
    native=load(d/'Probe.build')
    fixture=load(d/'Fixture.build')
    need(b['registered']==native['sources']==hashes(prod) and fixture['sources']==hashes(unit) and
         native['references']==fixture['references']+5 and native['options']==fixture['options'] and
         not any('define:' in s for s in native['options']) and
         all(native['sources'][k]==fixture['sources'][k] for k in ('Scope.cs','Identity.cs','Reads.cs','Fair.cs','Paths.cs')),
         'production binding')
    need('Fixture' not in prod['Cycle.cs'] and 'SetValue(' not in prod['Cleanup.cs'] and
          'CleanUpStaticReferences' not in prod['Entry.cs'] and 'GetMethod("Clear"' not in prod['Entry.cs']
          and 'GetValue(' not in prod['Scope.cs'] and 'static void Main(' not in prod['Scope.cs'],'observer')
    old=json.loads(r['build.json'])
    need(all(old[k]==b[k] for k in ('compiler','reference','host','observer')) and
         b['refs']=={k:x['sha'] for k,x in old['metadata'].items() if k not in (DDA,'Probe.dll')} and
         all(b['metadata'][k]==x for k,x in old['metadata'].items() if k!='Probe.dll') and
         b['entry']==b['metadata']['Probe.dll']['sha']!=old['entry'],'versions')
    engine=json.loads(r['engine.json'])
    need(engine['Probe.dll']==old['entry'] and engine['Probe']==b['host'] and
         engine[DDA]==m['jobs'][0]['build'] and hashes(host)['macos_pressure.py']==m['permit']['limits']['pressure']
         and hashes(host)['route-v6.json']==m['permit']['baseline'],'host and policy')
    engine['Probe.dll']=b['entry']
    emit(d/'engine.json',engine,review)
    freeze=dict(schema='cold-content/134',inputs=PINS,registered=b['registered'],host=hashes(host),
        sources=pins(HERE),build=pin(d/'build.json'),engine=key(engine),oldEntry=old['entry'],
        history=sha(r['history/reference.json']),normalizedInventory=json.loads(r['inventory.json']),
        plan=key(m['plan']),jobs=key(m['jobs']),permit=key(m['permit']),
        controls={k:key(v) for k,v in m.items()},budget=BUDGET,scope=key(anchors),entry=b['entry'],
        slots=['session','world','main','h0','h1','entrant'],limits=m['permit']['limits'],
        nativeRun=False,approval=[],training=False,releaseOnSurvivor=False)
    emit(d/'freeze.json',freeze,review)
    sys.path.insert(0,str(src))
    import evidence,boundary,spec122
    need(not spec122.REVIEWED and boundary.jobs(m['plan'])==[GAME] and
         spec122.EXPECTED==tuple(key(m[k]) for k in ('plan','jobs','permit')) and
         spec122.PROPOSAL==key(m['proposed']),'cold registration')
    need(not any(x in sys.modules for x in ('supervise','control','watch','meter')),'host imported')
    return b,freeze,m,evidence


def variants(streams,b,api):
    results={}
    def reject(label,name,fn):
        ev=deepcopy(streams[name])
        d=ev[2]['data']
        t=d['trace']
        g=t['searches'][0]
        fn(ev,d,d['ledger']['fields'][0],t,g['stats'],t['proofs'][0])
        try:api.classify(ev,b,True)
        except ValueError as ex:results[label]=str(ex)
        else:raise AssertionError('mutation accepted '+label)
    def change(cost,value):
        def fn(ev,d,r,t,g,h):
            c=g['byRoot'][0]
            if cost=='seconds':
                g[cost]=value
                t['seconds']=d['seconds']=value+0.1
            elif cost=='maxDepth':
                g[cost]=c[cost]=value
            else:
                g[cost]+=value-c[cost]
                c[cost]=value
                if cost=='nodes':
                    g['cursor']=c['cursor']=value
                    c['reads']=value
                    g['reads']=value+1
        return fn
    cases={
        'epoch':lambda e,d,r,t,g,h:d['ledger'].update(round=1),
        'stale stamp':lambda e,d,r,t,g,h:r['witness'].update(round=1),
        'site':lambda e,d,r,t,g,h:r['witness'].update(site='twin.read'),
        'module':lambda e,d,r,t,g,h:r.update(module='wrong'),
        'field':lambda e,d,r,t,g,h:r.update(token=r['token']+1),
        'context':lambda e,d,r,t,g,h:r.update(context=0),
        'wrong instance':lambda e,d,r,t,g,h:r['root'].update(instance=0),
        'duplicate active':lambda e,d,r,t,g,h:d['proof']['instances'][0].update(active=['Store']),
        'context transplant':lambda e,d,r,t,g,h:r['witness'].update(instance=0),
        'false constructor':lambda e,d,r,t,g,h:r.update(cctor=False),
        'missing stamp':lambda e,d,r,t,g,h:(r.update(witness=None),g['byRoot'][0].update(witness=None)),
        'wrong proof':lambda e,d,r,t,g,h:h['edges'][0].update(field='Sleeping'),
        'missing replay':lambda e,d,r,t,g,h:h['replay'].pop(),
        'missing proof':lambda e,d,r,t,g,h:t['proofs'].clear(),
        'duplicate proof':lambda e,d,r,t,g,h:t['proofs'].append(h),
        'truncated lane':lambda e,d,r,t,g,h:g['byRoot'][0].update(stop='nodes'),
        'lost ledger':lambda e,d,r,t,g,h:d['ledger']['fields'].pop(),
        'foreign job':lambda e,d,r,t,g,h:e[1].update(game='fixture-other'),
        'owner':lambda e,d,r,t,g,h:e[0].update(pid=17),
        'clock':lambda e,d,r,t,g,h:e[1].update(tick=12),
        'nodes':change('nodes',150001),'reads with replay':change('reads',999999),
        'seconds':change('seconds',3),'depth':change('maxDepth',57),
        'slice':lambda e,d,r,t,g,h:t['limits'].update(slice=33)}
    for label,fn in cases.items():reject(label,'strong',fn)
    reject('cut lost first edge','cut',lambda e,d,r,t,g,h:h['edges'][0].update(field=None))
    reject('cut promoted','cut',lambda e,d,r,t,g,h:h.update(confirmed=True,reason='same-object'))
    return results


def checks(d,b,api):
    streams={}
    result={}
    last=0
    for name in MODES:
        f=d/(name+'.jsonl')
        lock=load(d/(name+'.lock'))
        need(last<lock['start']<lock['stop'] and lock['stop']-lock['start']<20*10**9 and
             lock['code']==0 and lock['image']==b['fixture']['sha'] and lock['stream']==pin(f),'serial capture')
        last=lock['stop']
        ev=streams[name]=api.rows(f)
        need([e['kind'] for e in ev]==['clear','retention_start','retention','round_end','result']
             and all(e['game']=='fixture-'+name and e['pid']==134 for e in ev),'test prefix')
        report,=api.classify(ev,b,True)
        v=report['diagnostic134']
        pe=b['fixture']
        images=ev[2]['data']['proof']['instances']
        need(len(images)==2 and all(x['sameImage']==x['sameName']==2 and x['mvid']==pe['mvid'] for x in images)
             and [x['context'] for x in images]==[0,1] and images[0]['source'] is None and
             images[1]['source']==pe['sha'] and all(x['root']['instance']==1 for x in v['coverage']),'ALC')
        need(ev[4]['data']['released']==(name=='empty') and v['retained']==int(name!='empty')
             and v['alive']==[False,name!='empty']+[False]*4 and v['after']==[False,name not in ('empty','cut')]+[False]*4
             and v['blocked']==(name!='empty') and not v['canReuse'] and not v['authorized'],'boundary')
        expected=name in ('strong','cut')
        need(len(v['paths'])==int(expected) and v['pathConfirmed']==(name=='strong') and
             v['confirmed']==int(name=='strong') and [bool(x['witness']) for x in v['coverage']]==
             [name not in ('stale','shadow'),False,False],'scope '+name)
        if expected:
            proof,=v['paths']
            need(proof['target']==1 and [(e['owner'],e['field'],e['index'],e['type']) for e in proof['edges']]==
                 [('Store','Anchor',-1,'Branch'),('Branch','link',-1,'System.Object[]'),('[]',None,0,'World')] and
                 proof['reason']==('same-object' if name=='strong' else 'changed-reference'),'specific edge')
        if name!='empty':
            need([c['cost']['read'] for c in v['costs']]==[expected,False,True],'access bitmap')
        result[name]=v
    rejected=variants(streams,b,api)
    # A valid truncated lane is still a refusal, even if a candidate had already been found.
    ev=deepcopy(streams['strong'])
    t=ev[2]['data']['trace']
    t['proofs']=[]
    g=t['searches'][0]['stats']
    g.update(cursor=2,replayBudget=0,cutoff='time',seconds=2.86)
    g['byRoot'][0].update(cursor=2,pending=1,replayBudget=0,discarded=1,stop='time')
    t['seconds']=ev[2]['data']['seconds']=2.87
    report,=api.classify(ev,b,True)
    x=report['diagnostic134']
    need(x['blocked'] and x['first'] is None and not x['pathConfirmed'] and not x['canReuse'],'bounded')
    return dict(cases=result,rejected=rejected,truncated=x['gaps'])


def no_grant(d,m):
    import spec122
    need(not spec122.REVIEWED,'nonempty trust')
    try:spec122.check(d,False,True)
    except ValueError as e:
        need(str(e)=='new external review required','wrong refusal '+str(e))
    else:raise ValueError('implicit approval')
    bad=deepcopy(m['plan'])
    bad['jobs']*=2
    try:spec122.jobs(bad)
    except ValueError:pass
    else:raise ValueError('second game')
    with zipfile.ZipFile(OLD) as z:
        r=json.loads(z.read('evidence/pending/request.json'))
    need(all(tuple(t[1:4])!=spec122.EXPECTED and t[0]!=spec122.PROPOSAL for t in r['tuples']),'old license')


def bundle(d,review):
    b,f,m,api=stage(d,review)
    no_grant(d,m)
    out=checks(d,b,api)
    size=len(out['cases'])+len(out['rejected'])+1+3
    need(size<=BUDGET['groups'],'test budget')
    emit(d/'observations.json',out,review)
    request=dict(schema='unapproved-cold-review/134',pending=True,enabled=False,authorized=False,
        approved=[],startsTaken=0,requestedBoots=1,games=1,episode=GAME,reuse=0,retries=0,
        mode='N',seed=27255,model=None,updates=0,training=False,source=PASS,
        columns=['proposal','plan','jobs','permit','contentFreeze','entry'],
        content=[key(m[n]) for n in ('proposed','plan','jobs','permit')]+[key(f),b['entry']],
        host=b['host'],observer=b['observer'],requires=['private-tree','path-and-sandbox','original-fingerprints',
        'independently-sealed-launcher','single-external-review','exclusive-consumption'])
    emit(d/'request.json',request,review)
    return dict(status='PASS-OFFLINE-PENDING',inputs=PINS,request=key(request),freeze=key(f),entry=b['entry'],
        cases=size,bcl=5,builds=2,negative=len(out['rejected']),observations=key(out),
        roots=len(load(d/'coverage.json')),stampsRequired=34,noInitializer=19,runtimeOnlyTokens=sum(
            a['token'] is None for a in load(d/'coverage.json')),native=0,actualSurvivors=None,
        actualStrongPath=None,canReuse=False,authorized=False,updates=0)


if __name__=='__main__':
    need(sys.argv[1]=='package' and len(sys.argv)==3,'package new evidence only')
    d=Path(sys.argv[2]).resolve()
    need(d.parent.parent==Path('/private/tmp') and d.name=='evidence' and not (d/'request.json').exists(),'private case')
    try:
        (d.parent/'first.json').exists() and sys.exit('prior fault')
        receipt=bundle(d,False)
        emit(d/'receipt.json',receipt,False)
        print(enc(receipt).decode())
    except Exception as exc:
        with (d.parent/'first.json').open('xb') as f:f.write(enc(dict(kind=type(exc).__name__,message=str(exc)[:128])))
        raise
