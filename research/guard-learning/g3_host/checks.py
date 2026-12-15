"""Small in-process transport checks. No host, approval, process inspection or engine."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch


def need(ok,message):
    if not ok:raise AssertionError(message)


def reject(f,reason):
    try:f()
    except ValueError as ex:
        need(reason in str(ex),(reason,str(ex)))
        return
    raise AssertionError(reason)


@contextmanager
def replace(path,body):
    original=path.read_bytes()
    path.write_bytes(body)
    try:yield
    finally:path.write_bytes(original)


def stream_case(t):
    """Use real prefix, release, ordering, weak-cohort and acknowledgement logic.

    Only the unavailable physical/engine attestations are replaced with hand records.
    The artificial plan and terminal cannot pass the native verifier.
    """
    import streaming as st
    import boundary,delta,protocol,audit122,evalspec
    from contract import pin,encode,read,key
    p,w=t/'output/a',t/'synthetic'
    d=w/'capture'
    d.mkdir(parents=True)
    p.mkdir(parents=True)
    (t/'pending').mkdir()
    jobs=[dict(episode=f'hand-{i}',geometry='test',opening='test') for i in range(25)]
    plan=dict(cap=25,jobs=jobs)
    m=dict(pid=10,entry='synthetic',nonce='never-native',plan=key(plan))
    def put(f,data):
        f.parent.mkdir(exist_ok=True)
        f.write_bytes(encode(data))
    put(p/'jobs.json',jobs)
    put(p/'plan.json',plan)
    put(p/'manifest.json',m)
    for name in ('source/route-v6.json','history/reference.json','engine.json','freeze.json','permit.json'):
        put(p/name,{'fixture':True})
    put(t/'pending/build.json',{'test':True})
    q=delta.Progress(w,p)
    clock=0
    game=''
    tick=0
    world=0
    def emit(kind,**data):
        nonlocal clock
        clock+=1
        with (d/'events.jsonl').open('ab') as f:
            f.write(encode(dict(kind=kind,tick=tick,wall=clock,mono=clock,worlds=world,game=game,pid=10,data=data)))
    def inspect(p,ev,raw,pre,i,test,m):
        need(raw==[dict(channel='positions',data={'episode':gameFor(i)})],'misaligned runtime')
        return dict(episode=gameFor(i),arm='L',stats=dict(new=0,draws=0),requests=[],verdict=dict(ticks=30,complete=True),reach={})
    def gameFor(i):return jobs[i]['episode']
    def finish(part,i,r):
        r.update(plugin=dict.fromkeys(('hooks','root','module','token','source','context'),0),cohorts=list(range(i+1)))
    def diag(ev,build,test,base,ordinal=0):
        return [dict(index=ordinal,start=ev.index(e),line=ev.index(e)+1,diagnostic={}) for e in ev if e['kind']=='retention']
    ev=Path(audit122.__file__).read_text()
    names=ev.split("else ('session ",1)[1].split("')",1)[0].replace("'",'')
    counts=dict.fromkeys(('session '+names).split(),0)
    table=dict(n=[0]*3,bindings=[False]*3,handles=[False]*4,counters=[0]*9,labels=[0]*5)
    mem=dict(heap=5000,rss=7000,gen2=3)
    prior=[]
    emit('boot',entry=m['entry'])
    for k in ('hook','hook','content','ready'):emit(k)
    with patch.object(audit122,'inspect_round',inspect),patch.object(protocol,'inspect_round',finish),\
            patch.object(protocol,'diagnoses',diag),patch.object(boundary,'jobs',lambda o:[j['episode'] for j in o['jobs']]),\
            patch.object(evalspec,'detail',lambda r:r['episode']):
        for i,j in enumerate(jobs):
            tick=0
            game=gameFor(i)
            emit('binding',episode=game,index=i)
            emit('load')
            emit('loaded',round=0)
            world+=180
            emit('stage')
            runtime={'episode':game}
            for name,body in [('runtime',dict(channel='positions',data=runtime)),('positions',runtime)]:
                with (d/(name+'.jsonl')).open('ab') as f:f.write(encode(body))
            tick=30
            world+=tick
            emit('life_endpoint')
            emit('before_clear',mem=dict(gen2=1))
            emit('isolated',table=table,counts=counts)
            emit('clear_check',table=table,counts=counts)
            old=[False]*((i+1)*6)
            emit('clear',mem=mem,old=old,seconds=.1)
            info=dict(alive=old,index=i,subscribers=0)
            emit('retention_start',**info)
            emit('retention',**info,after=old,mem=mem,trace=None,seconds=.01)
            emit('round_end')
            put(d/(game+'.registration'),dict(game=game,geometry='test',opening='test'))
            for name in st.sides(i+1)-st.sides(i):
                (d/name).write_bytes(b'' if i%2 else encode({'test':i}))
            ready=p/f'gate{i}.ready'
            put(ready,dict(index=i,episode=game,pid=m['pid'],nonce=m['nonce'],
                events=pin(d/'events.jsonl'),runtime=pin(d/'runtime.jsonl')))
            put(p/f'packet{i}.json',{'synthetic':i})
            q.snapshot(prior)
            put(p/f'prefix{i}.json',dict(**q.prefix(),index=i,offer=pin(ready),pid=10,freeze=pin(p/'freeze.json'),beforeAck=True))
            prior,part=boundary.review(p,m,i+1,False,False,delta=q,prior=prior)
            put(p/f'decision{i}.json',prior[-1])
            put(p/f'trace{i}.json',q.diagnosis(part,{},i)[0])
            put(p/f'release{i}.json',{'fixture':i})
            q.commit(prior)
            last=i==24
            emit('ack',index=i,seconds=419,offer=pin(ready))
            phase='final' if last else 'between'
            emit(phase+'_check',table=table,counts=counts)
            emit(phase,old=old,mem=mem)
        emit('done',worlds=world,updates=0,authorized=False)
        q.snapshot(prior)
        prior,end=boundary.review(p,m,25,True,False,delta=q,prior=prior)
        q.commit(prior)
        summary=q.tail(d,jobs[0]['episode'],10,False)
        st.mirror(w,p)
        records,proof,times,tail=st.replay(p,m,{})
        need(tail==summary and prior==records and len(records)==25 and
             all(pin(p/f'trace{i}.json')==key(a) for i,a in enumerate(proof)),'cold replay')
        need([r['game'] for r in times if r['kind']=='ack']==list(map(gameFor,range(25))),'ack order')
        need([read(k)['fixture'] for k in st.numbered(p,'release')]==list(range(25)),'lexical release')
        (p/'release00.json').touch()
        reject(lambda:st.numbered(p,'release'),'release windows')
        (p/'release00.json').unlink()
        f=p/'capture/events.jsonl'
        with replace(f,b'"seconds":421'.join(f.read_bytes().rsplit(b'"seconds":419',1))):
            reject(lambda:st.replay(p,m,{}),'unbound acknowledgement')
        with replace(f,f.read_bytes()[:-1]):reject(lambda:st.replay(p,m,{}),'torn suffix')
        with replace(p/'prefix10.json',(p/'prefix1.json').read_bytes()):
            reject(lambda:st.replay(p,m,{}),'unsealed prefix')
        f=d/'graph24.jsonl'
        with replace(f,b'xxxxxxxxxxxx\n'):reject(lambda:st.mirror(w,p),'native prefix rewrite')
        reject(lambda:q.snapshot(prior),'stale delta')
        (p/'capture/graph25.jsonl').touch()
        reject(lambda:st.replay(p,m,{}),'stream inventory')
    return dict(handRounds=len(records),acks=25,sidecars=len(st.sides(25)),tamper=7,worldProof=False)


def guards(t):
    import meter,waves,wavecheck,run,streaming,rules,diagnostic
    from contract import pin,key,encode,read
    import threading
    need(run.schedule('quad')==([list('abcd')],25),'quad')
    reject(lambda:run.schedule('pair'),'unknown mode')
    expected=dict(cap=25,disk=12<<30,gate=420,grace=5,growth=64<<20,heap=512<<20,
         load=177,one=1536<<20,physical=12<<30,pressure='4e922531499faae19953d3b31d850bfd21c10ea2de7e6105bc6ed99a82b4a95e',
         process=5400,rss=4<<30,pairRSS=2560<<20,total=6000,watch=5365)
    need(rules.LIMITS==expected,'limits')
    slots=[[(n*10+i,n*10+8+i) for n in range(25)] for i in range(4)]
    need(wavecheck.cross(*slots)==125,'quad overlap')
    reject(lambda:wavecheck.cross(*slots[:2]),'four-way')
    raw=dict(pressure=2,physical=12<<30,disk=12<<30)
    def bad(values):
        return meter.violations(raw,{},'host.account',values[-1],sum(values),'warning',
             {i:{'bytes':v} for i,v in enumerate(values)})
    need(not bad([1<<30]*4) and 'rss' in bad([1<<30]*3+[(1<<30)+1]) and
         'pairRSS' in bad([1300<<20]*2) and 'one' in bad([1537<<20]),'RSS')
    jobs=[dict(episode='fiction'+s) for s in 'abcd']
    q=meter.Meter(t,t,'fake',jobs,lambda *_:need(False,'guard stopped'))
    with patch.object(meter,'snapshot',lambda _: (raw,{})):
        for i in range(4):
            q.take('host.account',i,i+1,sample=dict(rss=1000,code=0,at=0),number=1)
        x=q.take('sign.primary',2,3)
        f=t/'resources.jsonl'
        prefix=dict(size=f.stat().st_size,digest=pin(f),count=x['seq'],last=key(x))
        q.take('batch.after',3,4)
        q.seal()
    need(len(meter.audit(t,'fake',jobs,prefix))==5 and len(meter.audit(t,'fake',jobs))==6,'ledger')
    reject(lambda:meter.audit(t,'fake',jobs,dict(prefix,digest='4'*64)),'signed prefix')
    wave=SimpleNamespace(names=list('abcd'),owners={},t=t,lock=threading.RLock(),review=threading.Lock(),
                         stop=1000,active=lambda:None)
    clock=[500.]
    class Owner:
        def __init__(self,*_):
            self.audit_start=100.
            self.cut=wave.stop
        def verify(self,status,sample,complete):
            clock[0]+=status['cost']
            return sample()
    with patch.object(waves,'now',lambda:clock[0]):
        actor=waves.guarded(Owner,wave,3)
        need(actor.verify(dict(hard=1000,cost=1),lambda:1,False)==1,'wait inside 420')
        actor.audit_start=clock[0]
        reject(lambda:actor.verify(dict(hard=1000,cost=180),lambda:1,False),'single audit deadline')
        clock[0]=actor.audit_start+420
        reject(lambda:actor.verify(dict(hard=1000,cost=0),lambda:1,False),'review queue')
    return dict(resourceReplay=6,lanes=4,waitLimit=420,heldLimit=180)


def archive(t):
    import io,pack
    d=t/'tree'
    d.mkdir()
    for name in ('summary','spent','window','ig3-claim'):(d/(name+'.json')).write_bytes(b'{}\n')
    for name in ('pending','output','wave-a-b-c-d'):(d/name).mkdir()
    payload='样'.encode()*500000+b'\n'
    (d/'output/archive.jsonl').write_bytes(payload)
    out=t/'sample.zip'
    sha=pack.publish(d,pack.files(d),{'fixture.json':b'{}\n'},out)
    need(sha==hashlib.sha256(out.read_bytes()).hexdigest(),'ZIP checksum')
    reject(lambda:pack.publish(d,pack.files(d),{},out),'new destination')
    reject(lambda:pack.digest(io.BytesIO(b'x'*(pack.BLOCK-3)+b'/Users/user'),io.BytesIO()),'private member')
    return dict(zip=True,signed=False)


def main(folder):
    sys.path[:0]=[str(folder/'source'),str(Path(__file__).resolve().parent)]
    import intent_spec as gate
    need(not gate.capture_ok() and gate.KIT_REVIEW is None,'offline only')
    with tempfile.TemporaryDirectory(prefix='g3-transport-',dir='/private/tmp') as temp:
        t=Path(temp)
        print(json.dumps(dict(transport=stream_case(t),guards=guards(t),package=archive(t)),sort_keys=True))


if __name__=='__main__':main(Path(sys.argv[1]))
