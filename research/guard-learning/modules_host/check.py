"""Compile the projected managed host without its apphost. Check pinned BCL tapes only."""
from collections import Counter
from pathlib import Path
import hashlib
from copy import deepcopy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from zipfile import ZipFile

FIXTURES='05b89d884e41bb497e8ffb2ab6f91ff0817d9f482383392576d5b9a65034c968'
ROOT=Path(__file__).resolve().parent.parent
NAME='igm4acbf74c773d'


def need(v,label):
    if not v:
        raise ValueError(label)


def sha(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()


def read(f):
    return json.loads(f.read_bytes())


def prepare(work,archive):
    sys.path.insert(0,str(work/'kit'))
    import window as w
    driver=w.Window(work)
    plan=driver.draft(NAME,'graph')
    if (work/'draft.json').exists():
        driver.spec.exact(driver.spec.load(work/'draft.json'),plan,'stale draft')
    need(not (work/'spent.json').exists(),'not a review workspace')
    models=driver.resolve(plan)
    with tempfile.TemporaryDirectory(dir='/private/tmp',prefix='g2-code-') as tmp:
        temp=Path(tmp)/'dda-resident.BCLcheck'
        temp.mkdir(mode=0o700)
        d,_,_=w.base.boot.prior.seed(temp)
        sys.path[:0]=[str(d/'source'),str(w.base.HERE)]
        import project
        need(Path(project.__file__).resolve()==w.base.HERE/'project.py','resident origin')
        t=temp/NAME
        p=t/'pending'
        p.mkdir(parents=True)
        w.base.write(p/'eval.json',plan)
        eng=w.template()[1]
        trust,table=w.rebound(w.pr.workers,spec=driver.spec)(t,plan,eng,models)
        src=driver.observe(d,t,trust)
        driver.readers(project.project(t,d,table,True),d,table)
        tree=t/'tree'
        tree.mkdir()
        b=read(d/'build.json')
        for f in b['refs']:
            shutil.copyfile(ROOT.parents[3]/f,tree/f)
        (tree/w.gate.DDA).parent.mkdir(parents=True)
        shutil.copyfile(work/'live-image/module.dll',tree/w.gate.DDA)
        from types import SimpleNamespace
        rebuild=w.rebound(w.up.reproduce,spec=driver.spec,observe=driver.observe,readers=driver.readers,
                          prep=SimpleNamespace(template=w.template))
        rebuild(t,dict(observation=sha(p/'observation.json')),plan)
        output=os.dup(1)
        try:
            os.dup2(2,1)
            w.compile_both(t,src,b,read(d/'Probe.build'))
        finally:
            os.dup2(output,1)
            os.close(output)
        eng['Probe.dll']=sha(tree/'Probe.dll')
        w.base.write(p/'engine.json',eng)
        need(not (tree/'Probe').exists(),'offline only')
        # Deliberately lacks a release schema, grants, apphost and every launch binding.
        w.base.write(p/'request.json',dict(schema='host-unit-only',evaluation=sha(p/'eval.json')))
        need(sha(archive)==FIXTURES,'original BCL only')
        with ZipFile(archive) as z:
            for lane,mode,case in [('a','shadow','zero'),('b','active','fit')]:
                out=t/'fixture'/lane/'capture'
                out.mkdir(parents=True)
                for k in ('intent','point','modules','graph','joint'):
                    f=f'evidence/{mode}/{case}/{k}.jsonl'
                    (out/(('spatial' if k=='point' else k)+'0.jsonl')).write_bytes(
                        z.read(f) if f in z.NameToInfo else b'')
        result=subprocess.check_output([sys.executable,'-I','-B','-S',__file__,'--read',p,archive],
                                       timeout=180)
        report=json.loads(result)
        report.update(schema='modules-host-offline/1',draft=sha(p/'eval.json'),collector=plan['collector'],
                      managed=sha(tree/'Probe.dll'),manifest=read(p/'observation.json'),
                      helpers={f.name:sha(f) for f in (work/'kit').iterdir()},
                      metadata=read(p/'build.json')['metadata'],approval=None,nativeStarts=0)
    print(json.dumps(report,sort_keys=True,allow_nan=False,separators=(',',':')))


def records_for(raw,events,graph):
    # This is a hand-authored tape with no physical-world or life attestation.
    # Use the original journal and real wire. Supply only its per-case request offsets.
    import journal, reference
    observations=[x['data'] for x in graph if x['kind']=='observation']
    def domain(origin):
        ids=observations[0]['ids']
        return [ids[k] for k in reference.domain(ids,observations[0]['links'],ids.index(origin))[1]]
    journal.domain=domain
    req=[]
    for line,row in enumerate(events,1):
        if row['kind']=='choice':
            ticket=row['data']['ticket']
            req.append(dict(proposal=line-1,choice=line,**ticket))
    j=dict(episode=raw[0]['episode'],arm='L',source='graph',scope='bcl',trainable=False)
    for r in raw:
        if r['channel']=='route_inputs':
            context=json.loads(r['data']['wire'])['context']
            j.update(opening=context['opening'],geometry=context['geometry'])
            break
    offsets=dict(verdict=dict(ticks=raw[-3]['frame']),requests=req,deaths=[])
    records,executions,stats=journal.runtime(j,raw,events,offsets,dict(step=219))
    need(stats['draws']==0 and len(executions)==stats['closed'],'parent or closure')
    return records,stats



def rejected(fn):
    try:
        fn()
    except (ValueError,AssertionError,RuntimeError):
        return
    raise AssertionError('corruption was accepted')


def supervisor():
    # Exercise the projected dispatcher's blocking review path, not any live owner/inspector.
    import threading
    import waves
    from types import SimpleNamespace
    wave=SimpleNamespace(names=['a'],owners={},t=Path('synthetic'),lock=threading.RLock(),
                         review=threading.Lock(),stop=waves.now()+10,active=lambda:None)
    checks=[]
    class Test:
        def __init__(self,*args):
            self.cut=wave.stop
            self.audit_start=waves.now()
        def verify(self,status,sample,complete):
            if status.get('fault'):raise ValueError('fixture rejection')
            need(poll.wait(2),'review paused monitoring')
            return sample()
        def check(self,k):
            need(k=='host.before_sample','guard order')
            checks.append('pressure')
    poll=threading.Event()
    def sample():
        checks.append('sample')
        poll.set()
        return len(checks)
    worker=waves.guarded(Test,wave,0)
    need(worker.verify(dict(hard=wave.stop),sample,False)==len(checks) and
         checks[-1:] == ['sample'] and checks[:-1]==['pressure','sample']*(len(checks)//2) and
         len(checks)>=3,'unmonitored or missing final check')
    count=len(checks)
    rejected(lambda:worker.verify(dict(hard=wave.stop,fault=True),sample,True))
    worker.audit_start=waves.now()-181
    rejected(lambda:worker.verify(dict(hard=wave.stop),sample,False))
    need(len(checks)==count,'released after rejection')
    return dict(polls=count//2,final=1,rejections=2)


def timing(p):
    import reference as r, intent_spec as policy
    w=r.model((p/'graph.json').read_bytes(),policy.GRAPH)
    costs={}
    for n in (12,34,39):
        ids=list(range(1,n+1))
        links=[sorted({(i+j)%n for j in (-2,-1,1,2)}) for i in range(n)]
        dist,legal=r.domain(ids,links,0)
        x=[[1.,0.,.25,1.,1.,0.,1/dist[i] if i in dist and i else 0.,.8,int(i==0),0.,0.,.4,.5,.3]
           for i in range(n)]
        obs=dict(ids=ids,links=links,at=0,goal=None,x=x,scene=[0.]*16,mask=[True]*len(legal),
                 legal=[ids[i] for i in legal],vitality=99,maximum=100,oxygen=95)
        start=time.monotonic()
        for _ in range(40):
            r.forward(w,obs,r.ZERO)
        costs[n]=(time.monotonic()-start)/40
    return dict(python=sys.version.split()[0],secondsPerForward=costs,repeats=40,
                estimate690DoubleForward=costs[39]*2*690)


def framed(p,mode,case,raw,events,recs,stats,v,e):
    # Synthetic outer envelope only. Neither an engine journal nor a permit.
    lane='a' if mode=='shadow' else 'b'
    worker=p.parent/'fixture'/lane
    job=dict(episode='bcl_'+case,ordinal=0)
    seal=dict(index=0,episode=job['episode'],actors=[31,52],job=v.key(job),detached=True,parentDraws=0)
    for k,role,digest in [('intent','resume',v.gate.POLICY),('spatial','active',e['study']['point']),
                          ('graph','active',v.gate.GRAPH),('modules',mode,v.gate.MODULES),('joint','ordered',None)]:
        f=worker/'capture'/(k+'0.jsonl')
        seal[k]=dict(name=f.name,mode=role,rows=len(f.read_bytes().splitlines()),sha=sha(f),policy=digest)
    tail=['life_endpoint','reach_seal','before_clear','drained','intent_seal','native_end']
    need(events[-1]['kind']=='drained','BCL detach')
    ev=events[:-1]+[dict(kind='stage',data=dict(ids=[31,52,88]))]+[
        dict(kind=k,data=seal if k=='intent_seal' else events[-1]['data'] if k=='drained' else {},
             game=job['episode'],tick=raw[-1]['frame']) for k in tail]
    def check():
        return v.reconstruct(worker,job,ev,raw,recs,stats)
    result=check()
    need(result['seal']==seal and result['calls']==stats['choose'],'fixture readback')
    ev[-2],ev[-3]=ev[-3],ev[-2]
    rejected(check)
    ev[-2],ev[-3]=ev[-3],ev[-2]
    seal['actors'].reverse()
    rejected(check)
    seal['actors'].reverse()
    seal['joint']['rows']+=1
    rejected(check)
    return 3


def review(p,archive):
    import ctypes
    sys.path.insert(0,str(p/'source'))
    import journal
    sys.addaudithook(journal.guard)
    import verify_gate as v, evalspec as s, diagnostic
    e=s.load(p/'eval.json')
    manifest=s.load(p/'observation.json')
    s.validate(e,s.load(p/'engine.json'))
    v.binding(p,manifest,e)
    need(manifest['managed']==read(p/'build.json')['registered'],'managed inputs')
    for folder,k in [('source','readers'),('projected','managed')]:
        need(manifest[k]=={str(f.relative_to(p/folder)):sha(f) for f in (p/folder).rglob('*') if f.is_file()},k)
    for slot in 'ab':
        out=p.parent/'output'/slot
        model=json.loads(s.load(out/'packet0.json')['weights'])
        docs=s.project(e,s.load(p/'engine.json'),'BCLcheck',slot,model)
        for k,vv in docs.items(): s.exact(s.load(out/(k+'.json')),vv,'reconstructed '+k)
        need(all(j['source']=='graph' for j in docs['plan']['jobs']),'G1 only')
    need(sha(archive)==FIXTURES,'unrecognized fixture')
    replay_clock=timing(p)
    monitor=supervisor()
    import rules, boundary, run
    rejected(lambda:run.validate(p.parent,sha(p/'request.json')))
    need('patrol-modules-approval/1' in (p/'source/diagnostic.py').read_text()
         and 'patrol-modules-approvals' in (p/'source/evalguard.py').read_text()
         and 'patrol-modules-claims' in (p/'source/evalguard.py').read_text()
         and 'igm-claim.json' in (p/'source/verify.py').read_text(),'review namespace')
    need(rules.LIMITS['total']==600 and rules.LIMITS['gate']==boundary.LIMITS['gate']==180,'time policy')
    rejected(lambda:diagnostic.authority(e,'0'*64,'0'*64,None,1))
    wrong=deepcopy(e)
    wrong['study']['matrix']['a'].reverse()
    rejected(lambda:s.validate(wrong,s.load(p/'engine.json')))
    rejected(lambda:v.reuse('fixture','x',lambda:need(False,'not accepted')))
    need(not v._verified,'cached failure')
    v.reuse('fixture','x',lambda:dict(test=True))
    need(v.reuse('fixture','x',lambda:need(False,'miss'))==dict(test=True),'cache hit')
    rejected(lambda:v.reuse('fixture','y',lambda:dict()))
    stats=Counter()
    bad=0
    errors=[0.]*5
    start=time.monotonic()
    with ZipFile(archive) as z:
        for name in sorted(z.namelist()):
            fields=name.split('/')
            if len(fields)!=4 or fields[1] not in ('shadow','active') or fields[3]!='runtime.jsonl':continue
            _,mode,case,_=fields
            base=name[:-len('runtime.jsonl')]
            def rows(n):
                f=base+n+'.jsonl'
                return [json.loads(x) for x in z.read(f).splitlines()] if f in z.NameToInfo else []
            raw,events=rows('runtime'),rows('events')
            streams={k:rows('point' if k=='spatial' else k) for k in ('graph','modules','joint','intent','spatial')}
            records,counts=records_for(raw,events,streams['graph'])
            result=v.review(mode,'bcl_'+case,[31,52],streams,raw,events,records,p,
                            dict(spatial=dict(policy=e['study']['point'])))
            errors=[max(a,b) for a,b in zip(errors,result['errors']+[result['spatial']['maxScoreError'],
                                                                     result['review']['maxG1'],result['review']['maxG2']])]
            if (mode,case) in (('active','fit'),('shadow','zero')):
                bad+=framed(p,mode,case,raw,events,records,counts,v,e)
            if mode=='active' and case=='fit':
                def mutated(changes):
                    test=deepcopy(streams)
                    changes(test)
                    rejected(lambda:v.review(mode,'bcl_'+case,[31,52],test,raw,events,records,p,
                                              dict(spatial=dict(policy=e['study']['point']))))
                mutated(lambda x:x['spatial'][0]['data'].update(applied=not x['spatial'][0]['data']['applied']))
                mutated(lambda x:x['spatial'][0]['data'].update(selected=-1))
                mutated(lambda x:x['spatial'][0]['data']['scores'].__setitem__(0,10.))
                mutated(lambda x:x['intent'][0]['h'].__setitem__(0,10.))
                mutated(lambda x:x['joint'].pop())
                rejected(lambda:v.review(mode,'bcl_'+case,[31,52],streams,raw,events,[dict(records[0],counter=0)],p,
                                         dict(spatial=dict(policy=e['study']['point']))))
                bad+=6
            stats.update({mode:1,'ranks':len(records),'calls':result['calls'],'joint':len(streams['joint']),'feedback':counts['feedback'],'closed':counts['closed']})
    need(stats['active']==stats['shadow']==40,'BCL matrix')
    need(bad==12,'mutant coverage')
    print(json.dumps(dict(bcl=stats,fixture=FIXTURES,elapsed=time.monotonic()-start,mutations=bad,
                          maxErrors=errors,monitor=monitor,timing=replay_clock)))


if __name__=='__main__':
    os.umask(0o077)
    if sys.argv[1]=='--read':
        review(Path(sys.argv[2]),Path(sys.argv[3]))
    else:
        need(ROOT==Path.cwd(),'run from guard-learning')
        prepare(Path(sys.argv[1]),Path(sys.argv[2]))
