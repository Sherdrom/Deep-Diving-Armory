"""Single-core compilation and BCL-only exercise. No live scheduler, engine, grants or checkpoints."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from projector import ROOT, BASE, MANAGED, base, spec as s, pr, pin, prep, project, require, inventory, scope


def example():
    template,engine = prep.template()
    # Two handwritten initializations. The labels exist only inside this temporary fixture.
    initial = s.head.migrate()
    models,lanes = {},{}
    for k,weight in zip('ab',(.25,-.5)):
        model = dict(initial, step=1,parent=s.key(initial),theta=initial['theta'][:-1]+[weight])
        models[k] = model
        lanes[k] = dict(role='L',published=dict(step=1,model=s.key(model),
            file='resident-finished-0000-'+k*16+'.json',pin=s.key([k,'fixture']),
            state=s.key([k,'state']),receipt=s.key([k,'no-receipt'])))
    seeds = [80001,80002]
    reg = dict(schema='native-eval-openings/1',set='ctxdev-bcl',
               openings=[dict(seed=n,sub=template['sub'],fixture=template['fixture']) for n in seeds])
    e = dict(schema='native-eval/1',run='ctxfixture',base=s.BASE,code=BASE,registry=reg,allow=s.key(reg),
             seeds=seeds,lanes=lanes,template=template,training=False,holdout=False,updates=0,engineRandomnessLocked=False)
    scope(e,engine)
    return e,models,engine


def compiler(w,d):
    dot = Path(shutil.which('dotnet')).resolve()
    sdk = sorted(dot.parent.glob('sdk/11.*/Roslyn/bincore/csc.dll'))[-1]
    refs = sorted((Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0').glob('*.dll'))
    b = s.load(d/'build.json')
    require(pin(sdk)==b['compiler'] and s.key({p.name:pin(p) for p in refs})==b['reference'],'compiler')
    env = dict(PATH='/usr/bin:/bin', HOME=str(w),TMPDIR=str(w)+'/',DOTNET_CLI_HOME=str(w),
               DOTNET_PROCESSOR_COUNT='1',DOTNET_EnableDiagnostics='0',DOTNET_NOLOGO='1',
               DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_gcServer='0',DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1',
               DOTNET_GENERATE_ASPNET_CERTIFICATE='false')
    def compile_to(src,dest,full=False):
        opts = s.load(d/'Probe.build')['options']
        require('-parallel-' in opts, 'single-core only')
        libs = []
        if full:
            libs = sorted(HERE.parents[4]/k for k in b['refs'])
            require(all(pin(f)==b['refs'][f.name] for f in libs), 'static references')
        else:
            opts.append('-resource:'+str(ROOT/'duties/route-v6.json')+',DDA.HunterPatrolWeights')
        subprocess.run([dot,sdk,*opts,'-out:'+str(dest),'-pathmap:'+str(src)+'=/__resident',
                        *['-r:'+str(p) for p in refs+libs],*[p.name for p in sorted(src.glob('*.cs'))]],
                       env=env,cwd=src,check=True,timeout=60)
        if not full:
            base.write(dest.with_suffix('.runtimeconfig.json'),dict(runtimeOptions=dict(tfm='net11.0',
                       framework=dict(name='Microsoft.NETCore.App',version='11.0.0'))))
    return dot,env,compile_to


def bcl(src,d,folder,tapped):
    # Reconstruct only the eight DDA route units. Do not substitute a fake choice or reply.
    import runpy
    code = ROOT/'route_context_capture/check.py'
    require(pin(code)=='11679a4f821058a8b829a86b12c03021192449fe70f9f1f94528af0fa43bdeea', 'route sources')
    # Both old project.py files deliberately use the same name. Keep the imports distinct.
    original = sys.modules.pop('project')
    try:
        inputs = runpy.run_path(str(code))['original']()
    finally:
        sys.modules['project'] = original
    witness = s.load(d/'source.json')['tree']
    folder.mkdir()
    for k,v in inputs.items():
        h, = [h for name,h in witness.items() if name.endswith('/EnemyAI/'+k+'.cs')]
        require(s.sha(v.encode())==h,'DDA source '+k)
        (folder/(k+'.cs')).write_text(v)
    types = ROOT/'duties/training/LinkProbe.cs.in'
    require(pin(types)=='16d46eb762d195f1b95cd2e1ef749c25d8143c8762b170dae426caf2d8c746ae', 'BCL fixture')
    world = types.read_text().split('// Same additive taps')[0]
    for a,b in [('public bool IsDead => false;', 'public bool IsDead {get;set;}'),
                ('internal class Submarine {','internal class Submarine { public static Submarine MainSub;'),
                ('internal static class GuardSystem\n{','internal static class GuardSystem\n{\n    internal static readonly Dictionary<Character,GuardHolder> guards=new();')]:
        world = base.once(world,a,b)
    (folder/'World.cs').write_text(world)
    for name in ['Scorer','Life','Binding','HotPolicy','Trust','Resident']+(['Reach','Capture','RouteContextPort'] if tapped else []):
        shutil.copyfile(src/(name+'.cs'),folder/(name+'.cs'))
    entry = (src/'Entry.cs').read_text()
    publish = entry[entry.index('    static void Publish('):entry.index('    static Character[] roster;')]
    fixture = (HERE/'Fixture.cs').read_text()
    if tapped:
        op = 'OpenReach(job,ids,graph,sink);'
        body = 'ObserveRound(index,port,sink=>Scenario(job,index,sink));'
    else:
        op,body = '', 'Scenario(job,index,null);'
        publish = base.once(publish,'            reach.Confirm(ticket);\n','')
        pr.alter(folder/'Resident.cs', ('        Probe.ObserveRank(wire,side,origin);\n',''))
        require(pin(folder/'Resident.cs')==MANAGED['Resident.cs'], 'control choice drift')
    for a,b in [('    // PUBLISH',publish),('// OPEN',op),('// ROUND',body)]:
        fixture = base.once(fixture,a,b)
    (folder/'Fixture.cs').write_text(fixture)


def drive(dot,env,unit,p,dest,mode):
    dest.mkdir(parents=True)
    game = s.load(p/'jobs.json')[0]['episode']
    if dest.parent!=p:
        for name in ('packet0.json','packet1.json'):
            shutil.copyfile(p/name,dest.parent/name)
    subprocess.run([dot,unit,mode],cwd=p,env=dict(env,GAME=game,N8_RESEARCH_OUTPUT=str(dest)),timeout=20,check=True)


def main():
    os.umask(0o077)
    with tempfile.TemporaryDirectory(dir='/private/tmp',prefix='ctx-') as tmp:
        w = Path(tmp)/'dda-resident.ctxzero1'
        w.mkdir(mode=0o700)
        e,models,engine = example()
        t = project(w,e,s.key(e),fixture_models=models)
        d = w/'pending'
        root = t/'pending'
        src = root/'projected'
        dot,env,build = compiler(w,d)
        build(src,w/'static-only.dll',True)
        for name in ('control','observed'):
            bcl(src,d,w/name,name=='observed')
            build(w/name,w/(name+'.dll'))
        for k in s.LANES:
            p = t/'output'/k
            base.write(p/'engine.json',engine)
            (p/'source').mkdir()
            shutil.copyfile(d/'source/route-v6.json',p/'source/route-v6.json')
            drive(dot,env,w/'observed.dll',p,p/'capture','pair')
        report = check(w,t,engine,dot,env,e)
        print(json.dumps(report,sort_keys=True,separators=(',',':')))


def check(w,t,engine,dot,env,e):
    root = t/'pending'
    # The fixture process and the (never executed) full entry are different builds.
    builds = {name:dict(sources=inventory(w/name), image=pin(w/(name+'.dll')))
              for name in ('control','observed')}
    base.write(root/'offline.json',dict(schema='route-context-bcl/1', full=pin(w/'static-only.dll'),
               compiledOnly=True, fixture=pin(HERE/'Fixture.cs'), test=pin(HERE/'check.py'), builds=builds))
    req = dict(root='/private/tmp/'+w.name+'/'+t.name,schema='route-context-fixture/1',training=False,
               updates=0,mode='pair',cap=2,groups=[['a','b']],model='frozen-eval/1',
               observation=pin(root/'observation.json'),evaluation=s.key(e),files=inventory(root))
    base.write(root/'request.json',req)
    def read(folder, error=None, mode='fixture', script=HERE/'verify.py'):
        r = subprocess.run([sys.executable,'-I','-B','-S',script,mode,folder,s.key(req)],
                           capture_output=True,timeout=20)
        if error:
            require(r.returncode and error.encode() in r.stderr, 'expected '+error+' '+r.stderr[-180:].decode())
            return
        require(not r.returncode, r.stderr.decode())
        return r.stdout

    receipt = read(t)
    result = json.loads(receipt)
    for lane in s.LANES:
        p = t/'output'/lane
        control = w/('reference-'+lane)/'capture'
        drive(dot,env,w/'control.dll',p,control,'pair')
        target = p/'capture'
        original = inventory(control)
        actual = inventory(target)
        for name in ('reach0.jsonl','reach1.jsonl'):
            actual.pop(name)
        for items in (original,actual):
            items.pop('events.jsonl')
        require(actual==original, 'runtime or auxiliary stream changed')
        def events(folder):
            return [{k:v for k,v in item.items() if k!='pid'} for item in load_rows(folder/'events.jsonl')
                    if item['kind']!='reach_seal']
        s.exact(events(control),events(target),'observer affected events')
        rounds = result['arms'][lane]['rounds']
        require([x['counts'] for x in rounds]==[dict(requests=3,noRankReturns=2,resumed=1),
                dict(requests=4,noRankReturns=1,resumed=1)], 'request and cache accounting')
        left,right = [load_rows(target/f'reach{i}.jsonl') for i in range(2)]
        require(left[1]['reach']!=right[1]['reach'] and left[1]['graph']!=right[1]['graph']
                and right[0]['reach']==right[2]['reach']==[], 'far edge and empty coverage')
        packets = [json.loads(x['data']['wire'])['packet'] for x in load_rows(target/'runtime.jsonl')
                   if x['channel']=='route_inputs']
        s.exact(packets[1],packets[4], 'equal local input')
        require([x['data']['sample']['counter'] for x in events(target) if x['kind']=='proposal']
                ==[0,1,2,0,1,2,3], 'evaluation counters')

    p = t/'output/a'
    for fault in ('far','owner'):
        dst = w/fault/'capture'
        drive(dot,env,w/'observed.dll',p,dst,fault)
        require((dst/'reach0.jsonl').read_bytes()==b'' and
                not any(x['kind'] in ('proposal','choice','reach_seal') for x in load_rows(dst/'events.jsonl')),
                'observation fault reached policy')

    cases = negatives(t,p/'capture',read,e,engine)
    # Copy only disposable text evidence, then use the verifier from the detached unpacked archive.
    package = w/'fixture.zip'
    with ZipFile(package,'x',compression=ZIP_DEFLATED,compresslevel=1) as z:
        for f in sorted(t.rglob('*')):
            if f.is_file():
                z.write(f,'run/'+f.relative_to(t).as_posix())
        z.writestr('receipt.json',receipt)
        z.write(HERE/'verify.py','verify.py')
    with ZipFile(package) as z:
        z.extractall(w/'unpacked')
    out = w/'unpacked'
    require(read(out/'run',script=out/'verify.py') == (out/'receipt.json').read_bytes(), 'isolated archive replay')
    m = s.load(root/'observation.json')
    return dict(status='PASS_BCL_ONLY',compiled=pin(w/'static-only.dll'),manifest=req['observation'],
                request=s.key(req), offline=pin(root/'offline.json'),
                api=result['api'],sourceCount=len(m['managed']),workerPolicy=m['managed']['HotPolicy.cs'],
                rounds=[x['counts'] for x in result['arms']['a']['rounds']],lanes=2,
                candidates=sum(x['candidates'] for a in result['arms'].values() for x in a['rounds']),
                unchanged=True,rejected=cases+['live-far-edge','route-owner'],archiveReplay=True,
                receipt=s.sha(receipt),authorized=False,training=False)


def load_rows(f):
    return [json.loads(line) for line in f.read_bytes().splitlines()]


def negatives(t,folder,read,e,engine):
    failed = []
    def test(label,path,operation,error):
        before=path.read_bytes()
        try:
            operation(path)
            read(t,error)
            failed.append(label)
        finally:
            path.write_bytes(before)

    def replace(rows,f):
        f.write_bytes(b''.join(s.raw(x) for x in rows))

    def event(rows,kind):
        return next(x['data'] for x in rows if x['kind']==kind)
    side = folder/'reach0.jsonl'
    events = folder/'events.jsonl'
    runtime = folder/'runtime.jsonl'
    def on_disk(label,fn,error):
        before=events.read_bytes()
        def change(path):
            rows=load_rows(path)
            fn(rows)
            replace(rows,path)
            ev=load_rows(events)
            event(ev,'reach_seal').update(sha=pin(path))
            replace(ev,events)
        try:
            test(label,side,change,error)
        finally:
            events.write_bytes(before)
    on_disk('missing',lambda r:r.pop(),'observer seal')
    on_disk('out-of-order',lambda r:r.reverse(),'side row')
    on_disk('other-seat',lambda r:r[0].update(seat='h1'),'side row')
    on_disk('other-episode',lambda r:r[0].update(game=load_rows(folder/'reach1.jsonl')[0]['game']),'episode order')
    on_disk('duplicate',lambda r:r.__setitem__(1,r[0]),'side row')
    on_disk('wrong-graph',lambda r:r[0].update(graph='0'*64),'side row')
    on_disk('wrong-reach',lambda r:r[0].update(reach=[.5]*6),'side row')
    test('missing-file',side,lambda p:p.unlink(),'sidecar path')
    test('torn',side,lambda p:p.write_bytes(p.read_bytes()[:-1]),'torn sidecar')
    def host(label,kind,field,value,error):
        def change(path):
            rows=load_rows(path)
            d=event(rows,kind)
            (d['sample'] if kind=='proposal' else d)[field]=value
            replace(rows,path)
        test(label,events,change,error)
    host('draw','proposal','draw',.0,'wrong evaluation draw')
    host('counter','proposal','counter',1,'wrong evaluation draw')
    host('wrong-api','reach_seal','api','0'*64,'observer seal')
    host('not-detached','reach_seal','detached',False,'observer seal')
    def wire(path):
        rows=load_rows(path)
        d=next(x['data'] for x in rows if x['channel']=='route_inputs')
        item=json.loads(d['wire'])
        values=item['packet']['rows'][0]['values']
        values[0]+=1e-7 if values[0]<.5 else -1e-7
        d['wire']=s.raw(item).decode().strip()
        d['binding']=s.sha(d['wire'].encode())
        replace(rows,path)
        # Rebind both ordinary tickets and the column ticket, not the original computed scores.
        ev=load_rows(events)
        for kind in ('choice','proposal'):
            event(ev,kind)['ticket']['binding']=d['binding']
        col=load_rows(side)
        col[0]['binding']=d['binding']
        replace(col,side)
        event(ev,'reach_seal')['sha']=pin(side)
        replace(ev,events)
    old=events.read_bytes(),side.read_bytes()
    try:
        test('rebound-six',runtime,wire,'policy replay')
    finally:
        events.write_bytes(old[0])
        side.write_bytes(old[1])
    test('source',t/'pending/projected/Reach.cs',lambda p:p.write_bytes(p.read_bytes()+b' '),'pending inventory')
    test('wrong-model-packet',folder.parent/'packet1.json',
         lambda p:p.write_bytes((p.parent/'packet0.json').read_bytes()),'substituted packet1')
    extra=folder/'reach2.jsonl'
    extra.touch()
    try:
        read(t,'sidecar count')
        failed.append('third-sidecar')
    finally:
        extra.unlink()
    read(t,'wrong release','native')
    failed.append('fixture-as-native')
    for name,bad in [('wrong-arm',dict(e,lanes=dict(e['lanes'],b=dict(role='N',published=None)))),
                     ('normal-eval',dict(e,run='regular')),('short',dict(e,seeds=e['seeds'][:1]))]:
        try:
            scope(bad,engine)
        except ValueError:
            failed.append(name)
        else:
            raise AssertionError('accepted '+name)
    return failed


if __name__=='__main__':
    main()
