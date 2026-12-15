"""No engine, deployed files, authorizations or network. Exercise the exact projected modules."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import itertools
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
from types import SimpleNamespace as Box
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SLOTS = 'abcd'


@contextmanager
def rejected(reason):
    try:
        yield
    except (ValueError, RuntimeError) as err:
        if reason not in str(err):
            raise
    else:
        raise AssertionError('accepted ' + reason)


def policy_checks(t, env, dot, workers, cp):
    """Execute only the pure C# scorer compiled without game or engine dependencies."""
    import hot, learner
    from controller import read
    for slot,host in enumerate(workers):
        root=t.parent/'pure'
        case=t.parent/('exercise-'+host.name)
        case.mkdir()
        (case/'capture').mkdir()
        for f in ('permit.json','jobs.json','plan.json'):
            shutil.copyfile(host.p/f,case/f)
        for i in range(5):
            file=f'packet{i}.json'
            shutil.copyfile(host.w/file,case/file)
        out=subprocess.check_output([dot,root/'Fixture.dll'],cwd=case,
            env=dict(env,N8_RESEARCH_OUTPUT=str(case/'capture'),CHALLENGE='BCL-only',
                     GAME=host.jobs[0]['episode']),timeout=20)
        samples=[json.loads(x) for x in out.splitlines()]
        assert len(samples)==5
        for i,sample in enumerate(samples):
            j=read(host.p/'plan.json')['jobs'][i]
            packet=hot.snapshot(host.p,j)
            rows=[[0.,1.,0.,1.,0.,.2],[1.,0.,0.,.5,1.,.6]]
            assert sample['counter']==packet['start']+4*i+slot
            assert learner._witness(json.loads(packet['weights']),rows,sample['counter'])[:2]==(
                sample['draw'],sample['index'])
            hot.check(packet,i,rows,[True,True],sample)
            with rejected('wrong draw'):
                hot.check(packet,i,rows,[True,True],dict(sample,counter=sample['counter']+1))
            with rejected('wrong packet'):
                hot.snapshot(host.p,dict(j,stream=dict(j['stream'],slot=(slot+1)%4)))
        assert hot.snapshot(host.p,read(host.p/'plan.json')['jobs'][0])['state']==hot.key(cp)


def sample(cp,slot,k):
    import learner
    rows=[[0.,1.,0.,1.,0.,.2],[1.,0.,0.,.5,1.,.6]][:([2,1,0,2][k%4])]
    n=cp['cursor']+4*k+slot
    draw,idx,scores,p,_=learner._sample(cp['model'],rows,n)
    return dict(counter=n,draw=draw,index=idx,scores=scores,probabilities=p,rows=rows,
                seat='h'+str(k%2),call=k//2+1)


def train(t,pin,dot,env):
    sys.path.insert(0,str(t/'pending/source'))
    import broker,cold,hot,lease,learner,meter,protocol,review_long,run,wavecheck
    from controller import read,save,digest,encode
    assert Path(learner.__file__)==t/'pending/source/learner.py'
    v=run.validate(t,pin)
    plan=lease.validate(t,v,pin)
    assert plan['groups']==[list(SLOTS)] and plan['games']==20 and plan['limits']['combinedSamples']==19488
    assert v['officialUpdates']==0 and v['privateUpdates']==5
    assert not (t/'tree/Probe').exists() and not (t/'tree/Probe.dll').exists()
    for changes in [dict(cap=4),dict(officialUpdates=1),dict(groups=[['a','b'],['c','d']]),
                    dict(schema='endurance/1'),dict(privateUpdates=10)]:
        bad=dict(v,**changes)
        with rejected('study scope'):
            lease.validate(t,bad,hot.key(bad))
    with rejected('external grant'):
        lease.check_grant({'expires':1},v,pin,'0'*64)
    with rejected('study identity'):
        lease.study('en000000000001',plan['code'])
    for i,k in enumerate(SLOTS):
        p=t/'output'/k
        data,_,jobs=protocol.check(p,False,prelaunch=True)
        assert [x['stream']['slot'] for x in data['jobs']]==[i]*5
        assert len(jobs)==5 and all(j['seed']==27255 for j in jobs)
        sb=protocol.profile(t,k,False)
        assert sb==(p/'transport.sb').read_text()
        assert '(deny network*)' in sb and '(deny process-fork)' in sb and str(lease.REGISTRY) in sb
    resources(t)
    cp=read(t/'pending/fork.json')
    initial=cp
    # Inert files stand in for native decision evidence. No production lease is used.
    def stub(self,req):
        self.t=t
        self.v=req
        self.plan=plan
        self.pin=pin
        self.next=0
        self.active=None
    workers=[]
    for slot,k in enumerate(SLOTS):
        p=t/'output'/k
        w=t/('inert-'+k)
        (w/'capture').mkdir(parents=True)
        (p/'capture').mkdir()
        pid=100+slot
        status=dict(pid=pid,nonce='fixture'+k,stageSend=140.,cold=177.,hard=553.,staged=None,
                    samples=[dict(pid=pid,at=21.,exe=k,kind='live')])
        h=Box(p=p,w=w,pid=pid,name=k,exe=k,jobs=read(p/'jobs.json'),status=status,
              check=lambda site: site)
        workers.append(h)
        save(p/'manifest.json',dict(pid=pid))
        rows=[dict(kind=kind,pid=pid,game='',tick=0,mono=22.) for kind in ('boot','hook','hook','content','ready')]
        rows[-1]['data']=dict(peer=None,started=False,steam=False,clients=0,errors=[])
        (w/'capture/events.jsonl').write_bytes(b''.join(map(encode,rows)))

    def emit(h,kind,i,mono,**data):
        with (h.w/'capture/events.jsonl').open('ab') as out:
            out.write(encode(dict(kind=kind,game=h.jobs[i]['episode'],pid=h.pid,mono=mono,data=dict(index=i,**data))))
        shutil.copyfile(h.w/'capture/events.jsonl',h.p/'capture/events.jsonl')

    with patch.object(lease.Lease,'__init__',stub),patch.object(lease.Lease,'check',lambda self:None):
        b=broker.Broker(t,v)
        try:
            b.wait(0)
            for h in workers:
                b.deliver(h,0)
            with patch.object(broker.time,'clock_gettime',return_value=100.):
                for h in workers[:-1]:
                    assert not b.start_ready(h)
                assert not any((h.w/'packet0.json').exists() for h in workers)
                for h in reversed(workers):
                    assert b.start_ready(h)
                    emit(h,'binding',0,101.,packet=digest((h.w/'packet0.json').read_bytes()))
                    h.status['staged']=140.
                    h.status['samples'].append(dict(at=150.,pid=h.pid,exe=h.exe,kind='live'))
                    save(h.p/'observed.json',h.status)
            review_long.check_cold_join(t)
            for i in range(5):
                actual=[]
                with patch.object(broker.time,'clock_gettime',return_value=170.+20*i):
                    for h in workers:
                        assert not b.clear_ready(h,h.w,i)
                        emit(h,'retention',i,161.+20*i)
                        marker=h.w/f'pair{i}.ready'
                        marker.write_text('wrong')
                        with rejected('marker identity'):
                            b.clear_ready(h,h.w,i)
                        marker.write_text(digest(f"{h.pid}:{h.status['nonce']}:{h.jobs[i]['episode']}".encode()))
                    for h in workers[:-1]:
                        assert not b.clear_ready(h,h.w,i)
                    assert not any((h.w/f'pair{i}.open').exists() for h in workers)
                    for h in reversed(workers):
                        assert b.clear_ready(h,h.w,i)
                        emit(h,'round_end',i,171.+20*i)
                review_long.check_clear_join(t,i,{h.name:itertools.islice(cold.joins(h.p,[]),i,None) for h in workers})
                for slot,h in enumerate(workers):
                    packet=read(h.w/f'packet{i}.json')
                    game=h.jobs[i]['episode']
                    assert packet==hot.packet(cp,game,i,slot)
                    n=[0,1,3,6][(slot+i)%4]
                    ep=dict(model=cp['policy'],start=cp['cursor'],slot=slot,game=game,
                            reward=(-1)**(slot+i),requests=[sample(cp,slot,k) for k in range(n)])
                    r=dict(job=game,index=i,guard=dict(fault=''),retained=0,stats=dict(new=n,draws=n,valid=0),episodeData=ep)
                    save(h.p/f'decision{i}.json',r)
                    actual.append(r)
                episodes=[a['episodeData'] for a in actual]
                child,metrics=learner.advance(cp,episodes)
                assert metrics['denominator']==4 and metrics['draws']==10 and len(metrics['skipped'])==14
                assert encode(child)==encode(review_long.expected(cp,episodes))
                assert child['step']==220+i and child['cursor']==cp['cursor']+24
                for order in itertools.permutations(episodes):
                    assert encode(learner.advance(cp,list(order)))==encode((child,metrics))
                corrupt(cp,episodes)
                with patch('verify115.live'):
                    with ThreadPoolExecutor(max_workers=4) as pool:
                        order=[(3+i+j)%4 for j in range(4)]
                        pending=[pool.submit(b.barrier,workers[k],i,[actual[k]],lambda:{},workers[k].status) for k in order]
                        for f in pending:
                            f.result(timeout=25)
                b.wait(i+1)
                assert b.cp==child
                cp=child
            b.done()
            result=read(t/'hot/result.json')
            assert result['phase']=='COMPLETE' and result['accepted']==20 and result['updates']==5
            assert b.dispatch.drive()==read(b.dispatch.file) and b.lease.next==5
            with rejected('pair order'):
                b.lease.reserve({},t)
        finally:
            if b.thread.is_alive():
                b.abort(ValueError('fixture aborted'))
                b.thread.join(3)
    policy_checks(t,env,dot,workers,initial)
    print('PASS: 4 slots, 5 commits, 120 permutations, 20 pure C# decisions, no native dispatch')


def corrupt(cp,ep):
    import learner
    with rejected('four episodes'):
        learner.advance(cp,ep[:2])
    with rejected('duplicate game'):
        learner.advance(cp,[*ep[:3],dict(ep[3],game=ep[2]['game'])])
    for k in [dict(slot=1),dict(start=cp['cursor']+1),dict(model='0'*64),dict(reward=0)]:
        with rejected('episode binding'):
            learner.advance(cp,[dict(ep[0],**k),*ep[1:]])
    j=next(i for i,x in enumerate(ep) if x['requests'])
    q=ep[j]['requests']
    bad=list(ep)
    bad[j]=dict(bad[j],requests=[dict(q[0],counter=q[0]['counter']+2),*q[1:]])
    with rejected('identity'):
        learner.advance(cp,bad)
    quiet=[dict(x,requests=[]) for x in ep]
    assert learner.advance(cp,quiet)[0]==cp


def resources(t):
    import wavecheck, meter
    from controller import read, save
    raw=dict(physical=16<<30,disk=20<<30,pressure=1)
    def hits(mb):
        basis={i:dict(bytes=val<<20) for i,val in enumerate(mb)}
        return meter.violations(raw,{},'host.account',mb[-1]<<20,sum(mb)<<20,'normal',basis)
    assert not hits([900]*4)
    assert hits([900,900,300,1600])==['one']
    assert hits([1050]*4)==['rss']
    assert hits([1300,1300,600,600])==hits([600,600,1300,1300])==['pairRSS']
    d=t/'peer-fixture'
    scope='wave-a-b-c-d'
    f=d/scope
    f.mkdir(parents=True)
    log=[]
    created=[]
    results=[]
    save(f/'ledger.json',{})
    def event(site,i,at,**data):
        log.append(dict(site=site,ordinal=i,pid=500+i,at=at,hit=[],errors={},injected=None,
                        raw=raw,decision='normal',seq=len(log)+1,game=created[i]['job'],**data))
    for i,k in enumerate(SLOTS):
        p=d/'output'/k
        p.mkdir(parents=True)
        for file in ('jobs.json','freeze.json'):
            shutil.copyfile(t/'output'/k/file,p/file)
        pid=500+i
        birth=10+5*i
        created.append(dict(pid=pid,at=birth,job=read(p/'jobs.json')[0]['episode'],name=k,scope=scope,
                            freeze=wavecheck.pin(p/'freeze.json')))
        save(p/'created.json',created[i])
        save(p/'observed.json',dict(pid=pid,nonce=k,owner=88,started=birth-1,reapedAt=150,
                                     birth=birth,samples=[dict(at=birth+.1)]))
        if i:
            h=d/'output'/SLOTS[i-1]
            event('peer.account',i-1,birth-.5,one=30)
            sample=dict(pid=pid-1,at=birth-.75,parent=88,birth=birth-5,kind='live',code=0,ip=0,
                        children=0,state=2,exe=read(h/'freeze.json')['exe'],fds=2,rss=30)
            save(f/f'peer{i}.json',dict(sample=sample,source=created[i-1],guard=len(log),recipient=created[i]['job']))
        event('dispatch',i,birth-.2)
        event('host.account',i,birth+.1,combined=30*(i+1))
        results.append(dict(pid=pid,peak=50,heaps=[10]*5,rss=[30]*5,cpu=dict(userCPU=1,systemCPU=1,pageIns=0),
                       intervals=[(30+10*j+i,38+10*j) for j in range(5)]))
    for i in range(4):
        event('wait4.peak',i,130+i,combined=50*(i+1))
    with patch.object(meter,'audit',return_value=log):
        report=wavecheck.review(d,list(SLOTS),results)
        assert report['overlap']==25 and report['launchGap']==[5]*3
        data=read(f/'peer3.json')
        save(f/'peer3.json',dict(data,source=created[0]),replace=True)
        with rejected('staggered dispatch'):
            wavecheck.review(d,list(SLOTS),results)


def main():
    import prepare_sync4 as app
    sys.path.insert(0,str(app.ROOT/'endurance'))
    import test_endurance as tf
    if not __debug__:
        raise ValueError('assertions required')
    with rejected('five games'):
        app.Case(25)
    w=Path('/private/tmp')/('dda-resident.'+secrets.token_hex(4))
    w.mkdir(mode=0o700)
    try:
        fixture=tf.adapt(tf.fixture,5,('en000000000001','sf000000000001'),app=app)
        t,pin=fixture(w,app.Case(5))
        _,dot,env=tf.compile_project(w,t,5)
        print('PASS projected entry compile only',app.sha(w/'NeverRun.dll'),flush=True)
        subprocess.run([sys.executable,'-I','-B','-S',__file__,'inert',t,pin,dot,json.dumps(env)],
                       check=True,timeout=100)
    finally:
        shutil.rmtree(w)


if __name__=='__main__':
    os.umask(0o077)
    if sys.argv[1:]:
        mode,root,pin,dot,env=sys.argv[1:]
        t=Path(root)
        if (mode!='inert' or t.name!='sf000000000001' or not (t/'tree/placeholder').is_file()
                or (t/'tree/Probe').exists() or (t/'bin/observe.dylib').read_bytes()!=b'NONEXECUTABLE'):
            raise ValueError('inert fixture only')
        train(t,pin,dot,json.loads(env))
    else:
        sys.path.insert(0,str(HERE))
        main()
