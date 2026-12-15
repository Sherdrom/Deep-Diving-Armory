"""No deployment, real grant, reservation, optimization or live scheduling in these checks."""
import contextlib
import copy
import hashlib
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
PY = [sys.executable,'-I','-B','-S']
ME = [*PY,Path(__file__).resolve()]


def reject(fn, message):
    try:
        fn()
    except (ValueError, FileNotFoundError) as exc:
        if message not in str(exc):
            raise
        return
    raise AssertionError('not rejected: '+message)


def gate(t):
    sys.path.insert(0,str(t/'pending/source'))
    import evalguard as g, evalspec as s, diagnostic, protocol, run, waves
    v = s.load(t/'pending/request.json')
    e = s.load(t/'pending/eval.json')
    pin = s.key(v)
    run.validate(t,pin)
    diagnostic.check(t,v,e)
    diagnostic.chain(e,g.ARCH)
    reject(lambda:diagnostic.deployment(t,v),'not a native template')
    for k in 'ab':
        protocol.check(t/'output'/k,False,prelaunch=True)
    g.ARCH = t.parent/'mock'
    with mock.patch.object(g,'exclusive',return_value=contextlib.nullcontext()), \
         mock.patch.object(g,'save',side_effect=AssertionError('unexpected claim')), \
         mock.patch.object(waves,'launch',side_effect=AssertionError('dispatch')):
        reject(lambda:g.launch(t,v,pin,'0'*64,None),s.SCOPE+'-approvals')
        for schema in ('resident-training/1','native-eval-release/1','route-context-release/1',
                       'route-context-fixture/1','route-branch-other-release/1'):
            bad = dict(v,schema=schema)
            reject(lambda:g.launch(t,bad,s.key(bad),'0'*64,None),'diagnostic scope')
    for name in ('spent.json','context-claim.json','eval-claim.json',t.name[:3]+'-claim.json','revoked'):
        path = t/name
        path.touch()
        try:
            reject(lambda:run.validate(t,pin),'request or reuse')
        finally:
            path.unlink()
    # Expired in-memory structural test vectors only. No approval file or successful reserve.
    fields = dict(schema=s.SCOPE+'-approval/1',run=e['run'],request=pin,observation=v['observation'],
                  evaluation=s.key(e),allow=e['allow'],lanes=e['lanes'],seeds=e['seeds'],study=e['study'],
                  collector=e['collector'],training=False,holdout=False,updates=0,engineStarts=2,
                  games=4,delay=4,retries=0,expires=2)
    diagnostic.authority(e,pin,v['observation'],fields,1)
    portable = runpy.run_path(str(t/'pending/source/verify.py'))
    vector = dict(schema=s.SCOPE+'-consumption/1',run=t.name,request=pin,at=1,
                  expires=2,approval=s.key(fields))
    with mock.patch.object(s,'load',return_value=vector):
        assert portable['consumption'](t,pin,s.key(fields),v,e,s)==s.key(vector)
        reject(lambda:portable['consumption'](t,pin,'1'*64,v,e,s),'claim')
    for edit in [dict(schema='route-context-approval/1'),dict(training=True),dict(updates=1),
                 dict(study=None),dict(delay=0),dict(seeds=e['seeds'][::-1]),dict(collector='1'*64)]:
        reject(lambda:diagnostic.authority(e,pin,v['observation'],dict(fields,**edit),1),'approval mismatch')
    reject(lambda:diagnostic.authority(e,pin,v['observation'],fields,3),'expired')
    assert not list(g.ARCH.glob('*claims*'))


def read(t):
    sys.path.insert(0,str(t/'pending/source'))
    import audit122, decode, journal, evalspec as s, reconcile
    tape = runpy.run_path(str(t/'pending/source/verify.py'))['tape']
    sys.addaudithook(journal.guard)
    observations = []
    seen = set()
    for k in 'ab':
        p = t/'output'/k
        reconcile.inventory(p/'capture',2)
        docs = s.worker(p)
        rows = tape(p,docs,decode,journal,s)
        assert [r['counts'] for r in rows]==[dict(requests=3,noRankReturns=2,resumed=1),
                                           dict(requests=4,noRankReturns=1,resumed=1)]
        events = journal.rows(p/'capture/events.jsonl')
        proposals = [r['data'] for r in events if r['kind']=='proposal']
        assert [r['sample']['counter'] for r in proposals]==[0,1,2,0,1,2,3]
        assert rows[0]['graph']!=rows[1]['graph']
        for j in docs['plan']['jobs']:
            packet = s.snapshot(p,j)
            domain = s.SCOPE+'/1/'+j['episode']
            assert packet['domain']==domain and domain not in seen
            seen.add(domain)
            for row in proposals:
                if row['ticket']['game']==j['episode']:
                    sample = row['sample']
                    assert sample['draw']==s.head.unit(domain,sample['counter'])
        observations.extend(rows)
    assert len(seen)==4
    print(json.dumps([r['candidates'] for r in observations]))


def handwritten(q,w):
    # Two hand-set outputs, no policy gradient or training. Use the exact parent, never a live record.
    m = q.ext
    pub = m.PUBLICATION
    _, cp, _ = q.prep.series.load_parent(pub['file'],pub['pin'])
    zero = q.branch.attach(cp,pub['state'],8)
    digests = {}
    files = []
    for lane, output in [('a',-3.),('b',2.)]:
        b = copy.deepcopy(zero)
        b.update(previous=m.ZERO,updates=1)
        b['theta'][64] = b['velocity'][64] = output
        path = w/('example-'+lane+'.json')
        q.base.write(path,b)
        digests[lane] = dict(input=m.COLUMN[lane],branch=q.key(b))
        files.extend([str(path),q.key(b)])
    fit = dict(run='fit000000000000',**{k:q.key(['fixture',k]) for k in ('request','approval','zip','audit','receipt')})
    receipt = dict(schema='route-branch-update/1',fit=fit,updateApproval=q.key('fixture only'),width=8,
                   games=4,parent=pub['state'],initial=m.ZERO,arms=digests,constant=.25,rate=1.,updates=1,officialUpdates=0)
    f = w/'example-receipt.json'
    q.base.write(f,receipt)
    return [str(f),q.key(receipt),*files]


def invoke(mode,w):
    sys.path.insert(0,str(HERE))
    import collect as q
    win = q.Window(mode)
    s,ctx,prep,base = win.spec,q.ctx,q.prep,q.base
    assert ctx.pin(q.up.CTX/'check.py')=='bf94678b357029e229e127c8854cc968d38104867f502dd6dc47130a539d3fb8'
    assert ctx.pin(q.up.CTX/'Fixture.cs')=='1ed7c8586adde9e63972f34d761213a4f3473ec03a62d4561ced268ca5280453'
    bcl = runpy.run_path(str(q.up.CTX/'check.py'))
    root = w/'mock'
    (root/'scheduler').mkdir(parents=True)
    files = handwritten(q,w) if mode=='check' else []
    args = [*PY,HERE/'collect.py',mode]
    out = w/'draft.json'
    result = json.loads(subprocess.check_output([*args,'draft',win.prefix+'00000000beef',out,*files],timeout=30))
    e = s.load(out,result['draft'])
    engine = prep.template()[1]
    s.validate(e,engine)
    other = q.Window('fit' if mode=='check' else 'check')
    for contract in [other.spec,q.up.spec,prep.spec]:
        reject(lambda:contract.validate(e,engine),'evaluation scope')
    for patch in [dict(run='ctx00000000beef'),dict(training=True),dict(holdout=True),
                  dict(seeds=[27262,27255]),dict(study=dict(e['study'],domain='sample'))]:
        reject(lambda:s.validate(dict(e,**patch),engine),'')
    bad = copy.deepcopy(e)
    bad['lanes']['a']['published']['step'] -= 1
    reject(lambda:s.validate(bad,engine),'pinned common publication')
    bad = copy.deepcopy(e)
    bad['extension']['initial']['base']['cursor'] += 1
    reject(lambda:s.validate(bad,engine),'initial branch')
    if mode=='check':
        reject(lambda:win.draft(e['run'],files[:2]+files[4:]+files[2:4]),'receipt or slot')
        reject(lambda:win.draft(e['run'],files[:1]+['a'*64]+files[2:]),'wrong bytes')
        for k,v in [('previous','0'*64),('updates',2),('width',16)]:
            bad = copy.deepcopy(e)
            bad['extension']['snapshots']['b'][k] = v
            reject(lambda:s.validate(bad,engine),'')
        bad = copy.deepcopy(e)
        bad['extension']['snapshots']['a']['velocity'][64] = 0.
        reject(lambda:s.validate(bad,engine),'first readout')
    d,_,_ = base.boot.prior.seed(w)
    sys.path[:0] = [str(d/'source'),str(base.HERE)]
    import control as c
    source = s.load(d/'source.json')
    base.write(w/'template.json',dict(archives=base.boot.prior.ARCHIVES,sources=c.hashes(d/'source'),
               projected=c.hashes(d/'projected'),original=base.boot.prior.BASIS,offline=True))
    for k in ('tree/Probe','tree/Probe.dll','bin/observe.dylib'):
        (w/k).parent.mkdir(exist_ok=True)
        (w/k).write_bytes(('not executable '+k).encode())

    def inert(t,src,b,flags):
        base.write(t/'pending/build.json',dict(entry=ctx.pin(t/'tree/Probe.dll'),host=ctx.pin(t/'tree/Probe'),
                   observer=ctx.pin(t/'bin/observe.dylib'),registered=c.hashes(src)))

    # Keep native exclusivity and host checks out of the workspace. Guard tests below use unmodified readers.
    with mock.patch.object(prep.evalguard,'exclusive',return_value=contextlib.nullcontext()), \
         mock.patch.object(prep.evalguard,'idle',return_value=None), \
         mock.patch.object(c,'baseline',return_value=source['base']), \
         mock.patch.object(c,'inventory',return_value={}), \
         mock.patch.object(c,'check_tree',return_value=s.load(d/'inventory.json')), \
         mock.patch.object(base,'compile_probe',side_effect=inert), \
         mock.patch.object(win.diagnostic,'deployment',return_value=None), \
         contextlib.redirect_stdout(io.StringIO()):
        t = win.prepare(w,e)
        p = t/'pending'
        sys.modules.pop('run',None)
        win.inspect(t,ctx.pin(p/'request.json'))
    subprocess.run([*ME,'gate',t],check=True,timeout=30)
    dest = w/(win.tag+'-'+t.name+'.zip')
    bad = subprocess.run([*args,'pack',t,ctx.pin(p/'request.json'),'0'*64,dest],capture_output=True,timeout=30)
    assert bad.returncode and ('missing or linked '+win.claim).encode() in bad.stderr and not dest.exists(), bad.stderr
    src = p/'projected'
    dot,env,build = bcl['compiler'](w,d)
    build(src,w/'static-only.dll',True)  # never run
    obs = w/'observed'
    bcl['bcl'](src,d,obs,True)
    shutil.copyfile(q.ROOT/'route_context_cpu/RouteContextCpu.cs',obs/'RouteContextCpu.cs')
    if mode=='check':
        demo(q,obs)
    else:
        zero_test(q,obs)
    build(obs,w/'observed.dll')
    for k in 'ab':
        lane = t/'output'/k
        bcl['drive'](dot,env,w/'observed.dll',lane,lane/'capture','pair')
    bcl['drive'](dot,env,w/'observed.dll',t/'output/a',w/'negative/capture','far')
    cmd = [*ME,'read',t]
    result = subprocess.check_output(cmd,timeout=25)
    assert json.loads(result)==[18,12,18,12]
    a = t/'output/a'
    for target, content, why in [
        (a/'packet0.json',s.raw(dict(s.load(a/'packet0.json'),domain=other.tag+'/1/other')),'substituted'),
        (a/'packet1.json',(t/'output/b/packet1.json').read_bytes(),'substituted'),
        (a/'capture/reach1.jsonl',(a/'capture/reach0.jsonl').read_bytes(),'reach order or identity')]:
        saved = target.read_bytes()
        try:
            target.write_bytes(content)
            failure = subprocess.run(cmd,capture_output=True,timeout=25)
            assert failure.returncode and why.encode() in failure.stderr, failure.stderr
        finally:
            target.write_bytes(saved)
    # Even the constant arm must reject re-sealed synthetic columns inconsistent with the graph.
    capture = t/'output/b/capture'
    side, events = capture/'reach0.jsonl',capture/'events.jsonl'
    old, tape = side.read_bytes(),events.read_bytes()
    try:
        rows = [json.loads(x) for x in old.splitlines()]
        rows[0]['reach'][0] = .25 if rows[0]['reach'][0]!=.25 else .5
        side.write_bytes(b''.join(map(s.raw,rows)))
        digest = lambda b: hashlib.sha256(b).hexdigest().encode()
        assert tape.count(digest(old))==1
        events.write_bytes(tape.replace(digest(old),digest(side.read_bytes())))
        failure = subprocess.run(cmd,capture_output=True,timeout=25)
        assert failure.returncode and b'side row' in failure.stderr, failure.stderr
    finally:
        side.write_bytes(old)
        events.write_bytes(tape)
    archive = w/'test-only.zip'
    with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED) as z:
        for path in sorted(t.rglob('*')):
            if path.is_file() and path.suffix in ('.cs','.py','.json','.jsonl','.registration'):
                z.write(path,'run/'+path.relative_to(t).as_posix())
    with zipfile.ZipFile(archive) as z:
        z.extractall(w/'unit')
    assert subprocess.check_output([*ME,'read',w/'unit/run'],timeout=25)==result
    api = s.key(s.load(p/'observation.json')['api'])
    return dict(code=q.CODE,api=api,mode=mode,allow=e['allow'],requests=14,candidates=json.loads(result),
                initial=q.ext.ZERO,compiled=True,noGrant=True,readback=True,nonzeroFlip=mode=='check',
                pins={name:ctx.pin(p/'source'/name) for name in
                      ('evalguard.py','evalspec.py','run.py','verify.py','branch.py','branch_spec.py')},
                policy=ctx.pin(src/'HotPolicy.cs'))


def zero_test(q,obs):
    # Only the BCL fixture looks at the offline draft. The fit host has no seventh-column scorer.
    q.pr.alter(obs/'Fixture.cs', ('        mode=args.Single();','''        mode=args.Single();
        using var draft=JsonDocument.Parse(File.ReadAllBytes("../../pending/eval.json"));
        var init=draft.RootElement.GetProperty("extension").GetProperty("initial");
        var parent=init.GetProperty("base");
        var model=parent.GetProperty("policy").GetString();
        var six=new Residual(System.Text.Encoding.UTF8.GetBytes(parent.GetProperty("model").GetRawText()+"\\n"),model);
        var seven=new RouteContextCpu(System.Text.Encoding.UTF8.GetBytes(init.GetRawText()+"\\n"),
            "'''+q.ext.ZERO+'''",init.GetProperty("anchor").GetString(),model);
        foreach (int n in new[]{0,1,7,64}) {
            var rows=Enumerable.Range(0,n).Select(i=>new double[]{i/64d,1,1,1,.8,1}).ToArray();
            var mask=Enumerable.Range(0,n).Select(i=>i%3!=2).ToArray();
            var x=six.Evaluate(rows,mask,.54);
            var y=seven.Evaluate(rows,mask,Enumerable.Repeat(.7,n).ToArray(),.54);
            Need(x.index==y.index && x.greedy==y.greedy && x.scores.SequenceEqual(y.scores)
              && x.probabilities.SequenceEqual(y.probabilities),"zero readout drift");
        }'''))


def demo(q,obs):
    # Extra BCL-only microcase with equal sixes. The entry's actual Choose path runs unmodified.
    q.pr.alter(obs/'Fixture.cs', ('        mode=args.Single();','''        mode=args.Single();
        if (mode=="pair" && Environment.GetEnvironmentVariable("GAME").Contains("-a-0-L")) {
            using var doc = JsonDocument.Parse(File.ReadAllBytes("packet0.json"));
            var p=doc.RootElement;
            string model=p.GetProperty("model").GetString();
            var six=new Residual(System.Text.Encoding.UTF8.GetBytes(p.GetProperty("weights").GetString()),model);
            var seven=new RouteContextCpu(System.Text.Encoding.UTF8.GetBytes(p.GetProperty("snapshot").GetString()),
                p.GetProperty("branch").GetString(),"'''+q.ext.PUBLICATION['state']+'''",model);
            double[][] rows={new double[]{1,1,1,1,.8,1},new double[]{1,1,1,1,.8,1}};
            bool[] mask={true,true};
            double draw=0.49999999999999994;
            var x=six.Evaluate(rows,mask,draw);
            var y=seven.Evaluate(rows,mask,new double[]{.1,.9},draw);
            Need(x.index==0 && y.index==1,"nonzero branch must change the sample");
        }'''))


if __name__=='__main__':
    os.umask(0o077)
    if len(sys.argv)>1 and sys.argv[1] in ('gate','read'):
        (gate if sys.argv[1]=='gate' else read)(Path(sys.argv[2]))
    elif len(sys.argv)>1:
        w = Path('/private/tmp')/('dda-resident.'+os.urandom(4).hex())
        w.mkdir(mode=0o700)
        try:
            report = invoke(sys.argv[1],w)
        finally:
            shutil.rmtree(w)
        assert not w.exists()
        print(json.dumps(dict(report,scratchRemoved=True),sort_keys=True))
    else:
        for mode in ('fit','check'):
            subprocess.run([*ME,mode],check=True,timeout=120)
