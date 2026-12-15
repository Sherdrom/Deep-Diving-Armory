"""Only two pure compiler invocations and one BCL process. No native entry, lease or optimizer."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace as Box
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import wave as app
from wave import base, digest, encode, key, need, read, save, sha


@contextmanager
def rejected(message):
    try:
        yield
    except (ValueError, RuntimeError) as err:
        need(message in str(err), 'wrong rejection '+str(err))
        return
    raise AssertionError('accepted '+message)


def fixture(w):
    d,_,_=base.boot.prior.seed(w)
    sys.path.insert(0,str(d/'source'))
    import control as c
    raw = read(d/'source.json')['base']
    save(w/'template.json',dict(archives=base.boot.prior.ARCHIVES,projected=c.hashes(d/'projected'),
         sources=c.hashes(d/'source'),original=key(raw),count=4390))
    (w/'bin').mkdir()
    (w/'bin/observe.dylib').write_bytes(b'NONEXECUTABLE')
    (w/'tree').mkdir()
    (w/'tree/placeholder').write_text('no native tree')
    def stamp(t,src,b,_):
        b['registered']=c.hashes(src)
        b['entry']=digest(b'absent')
        save(t/'pending/build.json',b)
    with patch.object(c,'baseline',return_value=raw), patch.object(c,'check_tree',return_value=read(d/'inventory.json')), \
         patch.object(base,'compile_probe',stamp):
        t=app.assemble(w,app.draft('lw000000000001'),time.monotonic())
    pin=sha(t/'pending/request.json')
    v=app.verify.checked(t,pin)
    plan=app.gate.validate(t,v,pin)
    app.reconstruct(t,v,plan)
    need(not (t/'tree/Probe').exists() and not (t/'tree/Probe.dll').exists(), 'test isolation')
    return t,pin


def build(w,t):
    # Resolve only the five pinned metadata references. Never load the resulting entry.
    dot=Path(shutil.which('dotnet')).resolve()
    sdk=sorted(dot.parent.glob('sdk/11.*/Roslyn/bincore/csc.dll'))[-1]
    d=w/'pending'
    meta=read(d/'build.json')
    refs=sorted((Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0').glob('*.dll'))
    libs=sorted(HERE.parents[4]/k for k in meta['refs'])
    need(sha(sdk)==meta['compiler'] and key({p.name:sha(p) for p in refs})==meta['reference']
         and all(sha(p)==meta['refs'][p.name] for p in libs), 'compiler metadata')
    opts=read(d/'Probe.build')['options']
    need('-parallel-' in opts,'serial compile')
    env=dict(PATH='/usr/bin:/bin',HOME=str(w),TMPDIR=str(w)+'/',DOTNET_CLI_HOME=str(w),
             DOTNET_PROCESSOR_COUNT='1',DOTNET_EnableDiagnostics='0',DOTNET_NOLOGO='1',
             DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_gcServer='0',DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1',
             DOTNET_GENERATE_ASPNET_CERTIFICATE='false')
    def compile_only(dest,src,files,images):
        subprocess.run([dot,sdk,*opts,'-out:'+str(dest),'-pathmap:'+str(src)+'=/__resident',
                        *['-r:'+str(f) for f in refs+images],*files],env=env,cwd=src,timeout=60,check=True)
    src=t/'pending/projected'
    compile_only(w/'NeverRun.dll',src,sorted(f.name for f in src.glob('*.cs')),libs)
    bcl=w/'pure'
    bcl.mkdir()
    for k in ('Scorer.cs','HotPolicy.cs','PairGate.cs'):
        shutil.copyfile(src/k,bcl/k)
    shutil.copyfile(HERE/'Fixture.cs',bcl/'Fixture.cs')
    compile_only(bcl/'Fixture.dll',bcl,sorted(f.name for f in bcl.glob('*.cs')),[])
    save(bcl/'Fixture.runtimeconfig.json',dict(runtimeOptions=dict(tfm='net11.0',
         framework=dict(name='Microsoft.NETCore.App',version='11.0.0'))))
    return bcl,dot,env


def load(t,pin,compiled):
    sys.path.insert(0,str(t/'pending/source'))
    # The builder imports the previous math checker. Exercise the fresh-process projected module.
    sys.modules.pop('learner',None)
    import audit122, boundary, broker, control, hot, lease, measure, protocol, review_long, run, wavecheck
    need(Path(review_long.learner.__file__).parent == t/'pending/source', 'projected arithmetic')
    from controller import save
    v = run.validate(t,pin)
    cp = read(t/'pending/fork.json')
    need(not (t/'claim.json').exists() and not (t/'hot').exists(), 'no spent')
    for k in 'ab':
        p=t/'output'/k
        plan,_,_=protocol.check(p,False,prelaunch=True)
        need(protocol.profile(t,k,False)==(p/'transport.sb').read_text(), 'actual sandbox')
        with rejected('one unique'):
            boundary.jobs(dict(plan,cap=2))
        with rejected('one unique'):
            boundary.jobs(dict(plan,cap=8))
        with rejected('study scope'):
            bad=dict(v,schema='resident-training/1')
            lease.validate(t,bad,key(bad))
    with patch.object(lease,'REGISTRY',t/'missing_registry'):
        with rejected('approval directory'):
            lease.external(t,v,pin,'0'*64)
    with rejected('external grant'):
        lease.check_grant({'schema':'bounded-pair-approval/1','expires':1},v,pin,'0'*64)
    with rejected('study scope'):
        bad=dict(v,parent=v['fork'])
        lease.validate(t,bad,key(bad))
    with rejected('request or reuse'):
        run.validate(t,'0'*64)
    need(wavecheck.LIMITS['cap']==4 and boundary.LIMITS['growth']==67108864 and
         wavecheck.LIMITS['gate']==24 and wavecheck.LIMITS['process']==600,'resource caps')
    b = broker.Broker.__new__(broker.Broker)
    b.current,b.failure,b.t,b.cp,b.keys = 0,None,t,cp,v['table']
    b.pairs,b.request,b.condition,b.lease = [['a','b']]*4,v,threading.Condition(),Box(check=lambda:None)
    b.cleared,b.arrived,b.loaded = [{} for _ in range(4)],[set() for _ in range(4)],{}
    hosts=[]
    for i,k in enumerate('ab'):
        p=t/'output'/k
        w=t/('fake-'+k)
        (w/'capture').mkdir(parents=True)
        (p/'capture').mkdir()
        pid=100+i
        h=Box(p=p,w=w,pid=pid,name=k,exe=k,jobs=read(p/'jobs.json'),status=dict(
            nonce='test'+k,hard=580.,pid=pid,staged=None,stageSend=140.,cold=177.,
            samples=[dict(at=21.,pid=pid,exe=k,kind='live')]))
        hosts.append(h)
        b.deliver(h,0)
        initial=[dict(kind=k,game='',pid=pid,tick=0,mono=22.) for k in ('boot','hook','hook','content','ready')]
        initial[-1]['data']=dict(peer=None,started=False,steam=False,clients=0,errors=[])
        (w/'capture/events.jsonl').write_bytes(b''.join(map(encode,initial)))
    a,c=hosts
    def emit(h,k,i,at,**data):
        with (h.w/'capture/events.jsonl').open('ab') as out:
            out.write(encode(dict(kind=k,game=h.jobs[i]['episode'],mono=at,pid=h.pid,data=dict(index=i,**data))))
        shutil.copyfile(h.w/'capture/events.jsonl',h.p/'capture/events.jsonl')
    with patch.object(broker.time,'clock_gettime',return_value=100.):
        need(not b.start_ready(a) and not (a.w/'packet0.json').exists(),'hold on cold skew')
        for h in (c,a):
            need(b.start_ready(h),'boot handshake')
            emit(h,'binding',0,101.,packet=sha(h.w/'packet0.json'))
            h.status['staged']=140.
            h.status['samples'].append(dict(at=150.,pid=h.pid,exe=h.exe,kind='live'))
            save(h.p/'observed.json',h.status)
    review_long.check_cold_join(t)
    for i in range(4):
        b.current=i
        expected=b.prepare(hot.anchor(cp),i)['window']
        need(expected['games']==[h.jobs[i]['episode'] for h in hosts],'ordinal indexing')
        if i:
            for h in hosts:b.deliver(h,i)
        for h in hosts:
            need(sha(h.p/f'packet{i}.json')==sha(h.w/f'packet{i}.json'),'packet delivery')
            need(not b.clear_ready(h,h.w,i),'stale join accepted')
        with patch.object(broker.time,'clock_gettime',return_value=170.+i*20):
            for h in hosts:
                game=h.jobs[i]['episode']
                emit(h,'retention',i,161.+i*20)
                stamp=digest(f"{h.pid}:{h.status['nonce']}:{game}".encode())
                path=h.w/f'pair{i}.ready'
                path.write_text('old')
                with rejected('marker identity'): b.clear_ready(h,h.w,i)
                path.write_text(stamp)
                if h is a: need(not b.clear_ready(h,h.w,i),'single slot release')
            for h in (c,a):
                need(b.clear_ready(h,h.w,i) and read(h.w/f'pair{i}.open')==(h.w/f'pair{i}.ready').read_text(),
                     'same pair')
                emit(h,'round_end',i,171.+i*20)
            review_long.check_clear_join(t,i)
            record=a.p/f'clear-join{i}.json'
            old=record.read_bytes()
            record.write_bytes(encode(dict(read(record),sample=0)))
            with rejected('cleanup sample'): review_long.check_clear_join(t,i)
            record.write_bytes(old)
        with rejected('duplicate gate'): b.barrier(a,(i+1)%4,[],None,None)
    with rejected('cleanup order'): b.clear_ready(a,a.w,0)
    b.abort(ValueError('cancelled'))
    with rejected('cancelled'): b.authorize()
    # All four packets use the exact same published weights. No child or optimizer here.
    directory,dot,env=compiled
    (directory/'capture').mkdir()
    for i in range(4):
        shutil.copyfile(a.w/f'packet{i}.json',directory/f'packet{i}.json')
    result=subprocess.check_output([dot,directory/'Fixture.dll'],cwd=directory,
        env=dict(env,N8_RESEARCH_OUTPUT=str(directory/'capture'),CHALLENGE='BCL-only'),timeout=20)
    samples=[json.loads(x) for x in result.splitlines()]
    need(len(samples)==4,'BCL rows')
    for i,sample in enumerate(samples):
        j=read(a.p/'plan.json')['jobs'][i]
        packet=hot.snapshot(a.p,j)
        rows=[[0.,1.,0.,1.,0.,.2],[1.,0.,0.,.5,1.,.6]]
        need(sample['counter']==cp['cursor']+2*i and sample['draw']==
             review_long.learner._sample(cp['model'],rows,sample['counter'])[0], 'BCL stream')
        need(review_long.learner._witness(cp['model'],rows,sample['counter'])[:2]==
             (sample['draw'],sample['index']),'independent draw and selection')
        hot.check(packet,i,rows,[True,True],sample)
        with rejected('wrong draw'):
            hot.check(packet,i,rows,[True,True],dict(sample,draw=hot.head.unit('sample',sample['counter'])))
        with rejected('wrong packet'):
            hot.snapshot(a.p,dict(j,stream=dict(j['stream'],slot=1)))
    fault_cases(t,hosts)
    barriers(b,hosts)
    clocks(t)
    # A relocated, incomplete directory must fail inside raw replay, not enter the launcher.
    offline(t,pin)
    print('PASS four paired prefixes, exact ordinals, cold skew, four BCL draws and peer stamps, cleanup faults')


def fault_cases(t,hosts):
    import audit122,boundary,protocol,measure,review_long
    empty=dict(table={k:[0]*n for k,n in zip(('n','handles','bindings','counters','labels'),(3,4,3,9,5))},
               counts=dict.fromkeys(('session world level started entities items characters subs bodies ways events '
               'unique buffered coroutines peer clients respawn traitor guards guardSession subscribed actors life '
               'rosterRefs lights smoke pickBodies distances mains patrolRecord previous errors').split(),0))
    audit122.empty(empty,False)
    for k in ('events','unique','buffered','coroutines','previous','subscribed'):
        with rejected('active tables'):
            audit122.empty(dict(empty,counts=dict(empty['counts'],**{k:1})),False)
    with rejected('bridge not empty'):
        audit122.empty(dict(empty,table=dict(empty['table'],handles=[1,0,0,0])),False)
    alive=[False]*24
    alive[2]=True
    data=dict(index=3,alive=alive,after=[False]*24,subscribers=0,mem=dict(heap=16,rss=16),
              trace=dict(before=alive,after=[False]*24,proofs=[]),proof=dict(instances=[]),seconds=.1)
    need(boundary.inspect(data,dict(old=alive,mem=data['mem']),3,16)['fault']=='retained',
         'later release masks a dirty first GC')
    with rejected('memory gate'):
        boundary.memory(dict(heap=128*2**20,rss=256*2**20),63*2**20)
    with rejected('inherited receipt'):
        boundary.feedback(dict(episode='x',stats=dict(draws=1),verdict=dict(complete=True),
            requests=[dict(seat='h0',ticket=dict(game='x'),seq=1,sample={},previous={})]),'x')
    with rejected('coroutine boundary'):
        protocol.check_callbacks(dict(round=3,before=1,pending=1,stopped=0,owners=[],after=1,
            refusal='unknown',**{'pass':0}),3,dict(coroutines=1),1,[dict(live=True,
            active=['Barotrauma.GameMain'])])
    keys={h.name:[j['episode'] for j in h.jobs] for h in hosts}
    with rejected('worker budget'):review_long.Wave(keys,8)
    w=review_long.Wave(keys,4)
    with rejected('wrong or repeated'):w.accept('a',10,2,keys['a'][2],{},released=True)
    for i in range(4):
        for pid,k in enumerate('ab',10):w.accept(k,pid,i,keys[k][i],{},released=True)
    for pid,k in enumerate('ab',10):w.retire(k,pid,True)
    need(len(w.collect())==8,'game budget')


def barriers(b,hosts):
    import verify115,broker
    # Use call probes for post-commit notification, never simulate a valid new weight file.
    for h in hosts:
        h.check=lambda site: site
    b.failure=None
    with patch.object(verify115,'live') as live, patch.object(b,'wait') as wait, patch.object(b,'deliver') as give:
        for i in range(4):
            b.current=i
            for h in hosts:
                record=dict(index=i,job=h.jobs[i]['episode'])
                save(h.p/f'decision{i}.json',record)
                b.barrier(h,i,[record],lambda: {},h.status)
                need(wait.call_args.args[:2]==(i+1,20) and h.guard=='gate.send','commit wait')
                with rejected('duplicate gate'):b.barrier(h,i,[record],lambda: {},h.status)
        need(live.call_count==8 and wait.call_count==8 and
             [x.args for x in give.call_args_list]==[(h,i) for i in (1,2,3) for h in hosts],
             'missing or excess delivery')
    with patch.object(broker.learner,'advance',side_effect=AssertionError('unexpected optimizer')):
        for i in range(4):
            b.current=i-1
            job=b.t/('pair-fixture-'+str(i))
            job.mkdir()
            proposal=b.prepare(broker.hot.anchor(b.cp),i)
            for n,h in enumerate(hosts):
                game=h.jobs[i]['episode']
                r=dict(job=game,index=i,guard=dict(fault=''),retained=0,
                       stats=dict(new=0,draws=0,valid=0),episodeData=dict(game=game,slot=n,requests=[]))
                save(h.p/f'decision{i}.json',r,replace=True)
            # The two ledgers are synthetic. No reservation or update code is called.
            b.lease=Box(check=lambda:None,reserve=lambda w,j:None)
            b.dispatch=Box(limit=time.monotonic()+1)
            path=b.execute(proposal,job,lambda:None)
            need([x['game'] for x in read(path)['episodes']]==proposal['window']['games'],'pair data')


def clocks(t):
    import measure
    p=t/'timing-fixture'
    p.mkdir()
    save(p/'observed.json',dict(began=8,started=10,reapedAt=100,samples=[dict(at=23,rss=700)]))
    save(p/'result.json',dict(pid=42,preparation=2,resources=dict(peak=1300)))
    save(p/'finish.json',dict(at=101))
    ds,events=[],[]
    for i in range(4):
        game='fake'+str(i)
        start=20+i*20
        phases=['binding','load','loaded','stage','life_endpoint','before_clear','clear','retention',
                'round_end','ack','between_check','between']
        if i==3: phases[-2:]=['final_check','final']
        events.extend(dict(game=game,kind=k,mono=start+j) for j,k in enumerate(phases))
        save(p/f'release{i}.json',dict(begin=start+8,sent=start+8.5))
        ds.append(dict(job=game,firstEndpoint=5100,stats=dict(new=0),guard=dict(fault='',liveCount=0,
                    heap=521,rss=720),retained=0,cohorts=[dict(alive=0)]*(11*(i+1)),deferred=dict(after=0,stopped=5)))
    r=measure.timeline(p,events,ds)
    need(r['total']==93 and r['preBind']==10 and len(r['games'])==4 and
         r['games'][0]['sampledPeak']==700 and r['games'][3]['sampledPeak'] is None and
         sum(j['throughBoundary'] for j in r['games'])+r['exit']+r['cleanup']+r['preparation']==r['total'],
         'monotonic accounting')
    ds[2]['cohorts'][0]['alive']=1
    with rejected('residual'):measure.timeline(p,events,ds)
    with rejected('missing phase'):measure.timeline(p,events[:-4],ds[:2]+[dict(ds[2],cohorts=[dict(alive=0)]*33),ds[3]])


def offline(t,pin):
    relocated=t.parent/'archive/run'
    shutil.copytree(t/'pending',relocated/'pending')
    script=relocated.parent/'verify.py'
    shutil.copyfile(HERE/'verify.py',script)
    need(app.verify.checked(relocated,pin)['cap']==4,'moved')
    r=subprocess.run([*app.PYTHON,script,relocated,pin,'0'*64],capture_output=True,timeout=15)
    need(r.returncode!=0 and not r.stdout and b'spent.json' in r.stderr, 'broken offline import '+r.stderr.decode()[-500:])
    (relocated/'pending/source/learner.py').write_text('replacement')
    with rejected('unsealed reader'):app.verify.checked(relocated,pin)


if __name__=='__main__':
    os.umask(0o077)
    if len(sys.argv)>1:
        t=Path(sys.argv[1])
        load(t,sys.argv[2],(t.parent/'pure',Path(sys.argv[3]),json.loads(sys.argv[4])))
    else:
        with tempfile.TemporaryDirectory(prefix='dda-resident.',dir='/private/tmp') as tmp:
            w=Path(tmp)
            if not w.name.split('.')[-1].isalnum():
                other=w.with_name('dda-resident.'+secrets.token_hex(4))
                w.rename(other)
                w=other
            try:
                t,pin=fixture(w)
                bcl,dot,env=build(w,t)
                subprocess.run([*app.PYTHON,HERE/'test_wave.py',t,pin,dot,json.dumps(env)],check=True,timeout=50)
                print('PASS full static Roslyn compilation',sha(w/'NeverRun.dll'),'code',key(app.SOURCE))
            finally:
                if w!=Path(tmp):shutil.rmtree(w)
