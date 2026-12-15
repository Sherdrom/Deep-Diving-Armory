"""No host, game tree, real publication, approval, consumption, scheduler lock or engine invocation."""
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import zipfile
from unittest import mock

HERE = Path(__file__).resolve().parent
negatives = []


def refuse(label,fn,reason):
    try:
        fn()
    except (ValueError,FileNotFoundError) as err:
        if reason not in str(err):
            raise
        negatives.append(label)
        return
    raise AssertionError('unexpected acceptance '+label)


def private_gate(t):
    # An isolated interpreter imports the exact portable readers, not the upstream modules.
    sys.path.insert(0,str(t/'pending/source'))
    import evalguard as gate, evalspec as s, diagnostic, protocol, run, waves
    root = t.parent/'mock'
    gate.ARCH = root
    v = s.load(t/'pending/request.json')
    e = s.load(t/'pending/eval.json')
    pin = s.key(v)
    run.validate(t,pin)
    diagnostic.check(t,v,e)
    refuse('synthetic publication',lambda:diagnostic.chain(e,root),'not a published training wave')
    refuse('synthetic template',lambda:diagnostic.deployment(t,v),'not a native template')
    for k in 'ab':
        protocol.check(t/'output'/k,False,prelaunch=True)
    assert gate.ARCH==root
    with mock.patch.object(gate,'exclusive',return_value=contextlib.nullcontext()), \
         mock.patch.object(gate,'save',side_effect=AssertionError('claim')), \
         mock.patch.object(waves,'launch',side_effect=AssertionError('dispatch')):
        refuse('no grant',lambda:gate.launch(t,v,pin,'0'*64,None),'route-context-approvals')
        for schema in ('native-eval-release/1','resident-training/1','route-context-fixture/1'):
            other = dict(v,schema=schema)
            refuse(schema,lambda:gate.launch(t,other,s.key(other),'0'*64,None),'diagnostic scope')
        for name in ('spent.json','eval-claim.json','context-claim.json','revoked','pending/offline.json'):
            f = t/name
            f.touch()
            try:
                refuse(name,lambda:run.validate(t,pin),'request or reuse')
            finally:
                f.unlink()
    # In-memory scope vectors only. No approval file and no positive launcher call.
    terms = dict(schema='route-context-approval/1',run=e['run'],request=pin,observation=v['observation'],
                 evaluation=s.key(e),allow=e['allow'],seeds=e['seeds'],lanes=e['lanes'],
                 engineStarts=2,games=4,delay=4,retries=0,training=False,holdout=False,updates=0,expires=2)
    def test(**changes):
        diagnostic.authority(e,pin,v['observation'],dict(terms,**changes),1)
    test()
    for name,value in [('schema','native-eval-approval/1'),('schema','resident-training/1'),('schema','route-context-fixture/1'),
                       ('run','wk16'),('observation','0'*64),('training',True),('holdout',True),
                       ('retries',1),('delay',0),('seeds',list(reversed(e['seeds']))),('updates',1),('lane','b')]:
        refuse('authorization '+name,lambda:test(**{name:value}),'approval mismatch')
    refuse('expired',lambda:test(expires=1),'expired')
    f = t/'pending/projected/Reach.cs'
    old = f.read_bytes()
    try:
        f.write_bytes(old+b' ')
        refuse('source changed',lambda:run.validate(t,pin),'release bytes')
    finally:
        f.write_bytes(old)
    print(json.dumps(negatives))


def read_tapes(t,verify):
    sys.path.insert(0,str(t/'pending/source'))
    import audit122, decode, journal, evalspec as s, reconcile
    tape = runpy.run_path(verify)['tape']
    sys.addaudithook(journal.guard)
    reports = []
    for lane in 'ab':
        p = t/'output'/lane
        reconcile.inventory(p/'capture',2)
        records = tape(p,s.worker(p),decode,journal,s)
        assert [r['counts'] for r in records]==[dict(requests=3,noRankReturns=2,resumed=1),
                dict(requests=4,noRankReturns=1,resumed=1)]
        ev = journal.rows(p/'capture/events.jsonl')
        assert [r['data']['sample']['counter'] for r in ev if r['kind']=='proposal']==[0,1,2,0,1,2,3]
        assert records[0]['graph']!=records[1]['graph']
        reports.extend(records)
    assert len(set(r['seal']['episode'] for r in reports))==len(set(r['packet'] for r in reports))==4
    print(json.dumps([r['candidates'] for r in reports]))


def example(q,w):
    s = q.spec
    initial = s.head.migrate()
    labels = []
    previous = dict(step=43,state=s.key('fixture parent'),model=s.key(initial))
    for k,n,step,weight in [('a',1001,45,0.25),('b',1003,47,-0.5)]:
        m = dict(initial,step=step,parent=s.key(initial),theta=initial['theta'][:-1]+[weight])
        suffix = str(n)+'-'+k*16
        name = 'resident-finished-'+suffix+'.json'
        pack = w/('resident-wave-'+suffix+'.zip')
        # Handwritten checkpoint and receipt shapes, only inside a disposable mock ARCH.
        # No grant, executable, trainer or engine, and never an installed publication.
        cp = dict(schema='six-checkpoint/1',seed=110,step=step,model=m,cursor=1000+n,
                  policy=s.key(m),previous=s.key([k,'test']),optimizer=s.head.OPT,velocity=[0.0]*64)
        head = dict(state=s.key(cp),model=s.key(m),step=step,cursor=cp['cursor'])
        auth = dict(plan=k*64,firstBatch=n-1)
        receipt = dict(status='PASS_RESIDENT_TRAINING',synthetic=True,request=s.key('test'),
                       authorization=auth,training=dict(parent=head),officialUpdates=2,parent=previous['state'])
        with zipfile.ZipFile(pack,'x') as bundle:
            bundle.writestr('evidence/receipt.json',s.raw(receipt))
            bundle.writestr('synthetic/child.json',s.raw(cp))
        record = dict(schema='resident-finished/1',status='PASS',synthetic=True,head=head,
                      previous=previous,request=receipt['request'],member='synthetic/child.json',
                      archive=dict(file=pack.name,sha256=q.ctx.pin(pack)),lastBatch=n,
                      authorization=auth,receipt=s.key(receipt))
        q.base.write(w/name,record)
        previous = dict(head,receipt=record['receipt'],file=name,pin=s.key(record))
        labels.append('L:'+name+':'+s.key(record))
    return labels


def execute(w):
    sys.path.insert(0,str(HERE))
    import trial as q
    from trial import prep,base,ctx,spec as s
    bcl = runpy.run_path(str(q.CTX/'check.py'))
    root = w/'mock'
    (root/'scheduler').mkdir(parents=True)
    labels = example(q,root)
    d,_,_ = base.boot.prior.seed(w)
    sys.path[:0] = [str(d/'source'),str(base.HERE)]
    import control as c
    source = s.load(d/'source.json')
    base.write(w/'template.json',dict(archives=base.boot.prior.ARCHIVES,sources=c.hashes(d/'source'),
               projected=c.hashes(d/'projected'),original=base.boot.prior.BASIS,offline=True))
    for k in ('tree/Probe','tree/Probe.dll','bin/observe.dylib'):
        (w/k).parent.mkdir(exist_ok=True)
        (w/k).write_bytes(('not executable '+k).encode())

    def no_build(t,src,b,flags):
        base.write(t/'pending/build.json',dict(entry=ctx.pin(t/'tree/Probe.dll'),host=ctx.pin(t/'tree/Probe'),
                   observer=ctx.pin(t/'bin/observe.dylib'),registered=c.hashes(src)))

    with mock.patch.object(prep.series,'ARCH',root), \
         mock.patch.object(prep.evalguard,'exclusive',return_value=contextlib.nullcontext()), \
         mock.patch.object(q.diagnostic,'publication',return_value=None), \
         mock.patch.object(q.diagnostic,'deployment',return_value=None), \
         mock.patch.object(prep.evalguard,'idle',return_value=None), \
         mock.patch.object(c,'baseline',return_value=source['base']), \
         mock.patch.object(c,'inventory',return_value={}), \
         mock.patch.object(c,'check_tree',return_value=s.load(d/'inventory.json')), \
         mock.patch.object(base,'compile_probe',side_effect=no_build):
        e = q.draft('ctx00000000beef',*labels)
        engine = prep.template()[1]
        jobs = s.validate(e,engine)
        for seed,job,crew in zip((27255,27262),jobs,('1 40 -100','2 142 100')):
            assert job['seed']==seed and s.exact_job(job)
            data = [dict(kind='load',data=dict(seed=job['opening'],sub=job['start']['sub_path']))]
            f = job['fixture']
            for cmd in ['hunter 0 %d %d'%(f['home'],-f['side']*n) for n in (70,30)]+['crewkit '+crew]:
                data.append(dict(kind='command',data=dict(cmd='fixture '+cmd,answer=['DDAFIXTURE queued'])))
            s.placement(data,job)
            data[-1]['data']['cmd']='fixture crewkit 1 142 100'
            refuse('wrong crew '+str(seed),lambda:s.placement(data,job),'spawn offsets')
        for name,changes in [('ordinary',dict(schema='native-eval/1')),('training',dict(training=True)),
                ('holdout',dict(holdout=True)),('wk16',dict(run='wk16')),('fixture',dict(run='ctxfixture')),
                ('swapped',dict(seeds=e['seeds'][::-1])),('N',dict(lanes=dict(e['lanes'],b=dict(role='N',published=None)))),
                ('reversed publications',dict(lanes=dict(zip('ba',e['lanes'].values()))))]:
            refuse(name,lambda:s.validate(dict(e,**changes),engine),'')
        reg = e['registry']
        altered = dict(reg,openings=[reg['openings'][0],dict(reg['openings'][1],profile=jobs[0]['profile'])])
        refuse('profile swap',lambda:s.validate(dict(e,registry=altered,allow=s.key(altered)),engine),'W107')
        refuse('old gate',lambda:prep.spec.validate(e,engine),'evaluation scope')
        refuse('wrong lineage',lambda:q.diagnostic.chain(dict(e,lanes=dict(zip('ba',e['lanes'].values()))),root),'direct published')
        with contextlib.redirect_stdout(io.StringIO()):
            q.prepare(w,e)
        t = w/e['run']
        p = t/'pending'
        # In the real CLI inspect starts fresh. Import the sealed run and reach_id in the same order.
        sys.modules.pop('run',None)
        with contextlib.redirect_stdout(io.StringIO()):
            q.inspect_trial(t,ctx.pin(p/'request.json'))
    py = [sys.executable,'-I','-B','-S',str(Path(__file__).resolve())]
    negatives.extend(json.loads(subprocess.check_output([*py,'gate',t],timeout=20)))
    # No real authority or claims, including in the temporary archive.
    assert not list((root/'scheduler').iterdir()) and not list(root.glob('*claims*')) and not list(root.glob('*approvals*'))
    src = p/'projected'
    dot,env,build = bcl['compiler'](w,d)
    build(src,w/'static-only.dll',True)  # never executed
    bcl['bcl'](src,d,w/'observed',True)
    build(w/'observed',w/'observed.dll')
    for k in 'ab':
        lane = t/'output'/k
        bcl['drive'](dot,env,w/'observed.dll',lane,lane/'capture','pair')
    bcl['drive'](dot,env,w/'observed.dll',t/'output/a',w/'negative/capture','far')
    negatives.append('far Link changed at same call')
    read = [*py,'read',t,q.CTX/'verify.py']
    candidates = json.loads(subprocess.check_output(read,timeout=20))
    side = t/'output/a/capture/reach1.jsonl'
    original = side.read_bytes()
    try:
        side.write_bytes((side.parent/'reach0.jsonl').read_bytes())
        bad = subprocess.run(read,timeout=20,capture_output=True)
        assert bad.returncode and b'observer seal' in bad.stderr, bad.stderr
        negatives.append('replayed first sidecar')
    finally:
        side.write_bytes(original)
    dest = w/'ctx-fake.zip'
    attempt = subprocess.run([sys.executable,'-I','-B','-S',HERE/'trial.py','pack',t,
                              ctx.pin(p/'request.json'),'0'*64,dest],capture_output=True,timeout=30)
    assert attempt.returncode and b'missing or linked context-claim.json' in attempt.stderr and not dest.exists(), attempt.stderr
    negatives.append('packing without proof')
    return dict(status='OFFLINE_ONLY',source=s.key(q.source_identity()),registry=e['allow'],
                api=s.key(s.load(p/'observation.json')['api']),
                reader=ctx.pin(p/'source/evalspec.py'),guard=ctx.pin(p/'source/evalguard.py'),
                candidates=candidates,requests=14,negativeChecks=len(negatives),native=0,training=0)


if __name__=='__main__':
    os.umask(0o077)
    if len(sys.argv)>1:
        if sys.argv[1]=='gate':
            private_gate(Path(sys.argv[2]))
        else:
            read_tapes(Path(sys.argv[2]),sys.argv[3])
    else:
        scratch = Path('/private/tmp')/('dda-resident.'+os.urandom(4).hex())
        scratch.mkdir(mode=0o700)
        try:
            result = execute(scratch)
        finally:
            shutil.rmtree(scratch)
        assert not scratch.exists()
        print(json.dumps(dict(result,scratchRemoved=True),sort_keys=True))
