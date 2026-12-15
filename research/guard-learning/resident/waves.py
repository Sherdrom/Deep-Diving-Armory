"""Bounded admission, shared pressure accounting and cancellation for at most two Probes."""
import threading
from contract import *
import audit
import control as c
import meter
import verify115
import wavecheck
from watch import now


class Channel:
    """One guard clock and one resource ledger for both slot owners."""
    def __init__(self,wave,i):
        self.wave=wave
        self.i=i

    def take(self,site,index,pid,**kwargs):
        need(index==0,'foreign slot')
        with self.wave.lock:
            if site!='wait4.peak':self.wave.active()
            return self.wave.meter.take(site,self.i,pid,**kwargs)

    def sign(self,host):
        a=self.wave
        with a.lock:
            a.active()
            self.take('batch.after',0,host.pid,phase='review')
            row=self.take('sign.primary',0,host.pid,phase='review')
            f=a.folder/'resources.jsonl'
            c.lock(host.p/'resource-prefix.json',dict(count=row['seq'],last=key(row),
                   digest=pin(f),size=f.stat().st_size))


class Wave:
    def __init__(self,t,names,front,stop):
        self.t=t
        self.lock,self.monitor=front.lock,front.monitor
        self.review=front.review
        self.names=names
        self.folder=t/('wave-'+'-'.join(names))
        self.folder.mkdir(mode=0o700)
        self.cancel=threading.Event()
        self.condition=threading.Condition(self.lock)
        self.spawns={}
        self.owners={}
        self.results={}
        self.first=None
        self.stop=stop
        self.begin=now()
        self.meter=meter.Meter(t,self.folder,self.folder.name,wavecheck.slots(t,names),self.fail,self)
        self.barrier=threading.Barrier(len(names),timeout=90)

    def active(self):
        need(not self.cancel.is_set() and not (self.t/'revoked').exists(),'cancelled')
        need(now()<self.stop-15,'batch deadline')

    def fail(self,i,why):
        with self.condition:
            if self.first is None:
                self.first=dict(at=now(),slot=i,reason=str(why).replace(str(Path.home()),'$HOME')[:300])
                self.cancel.set()
                self.barrier.abort()
                self.condition.notify_all()
                c.lock(self.folder/'first.json',self.first)

    def wait_turn(self,i):
        self.barrier.wait()
        with self.condition:
            while True:
                self.active()
                if not i:break
                a=self.spawns.get(0)
                delta=4.0 if a is None else a['at']+4-now()
                if delta<=0:break
                self.condition.wait(min(.16,delta))
            self.active()

    def peer(self,h):
        left=self.owners[0]
        born=self.spawns[0]
        need(born['at']+4<=now() and left.pid==born['pid'] and left.birth and
             not left.first and not left.ended and not (left.w/'game/exit.ready').exists() and
             not (left.p/'finish.json').exists() and left.w!=h.w and left.game!=h.game and
             born['freeze']==key(left.z) and read(left.p/'claim.json')['freeze']==born['freeze'],'early peer')
        s=left.inspect_fn(left.pid)
        verify115.live(s,left.status,left.exe)
        need(s['birth']==left.birth and s['parent']==os.getpid(),'replacement')
        row=self.meter.take('peer.account',0,left.pid,sample=s,phase='peer')
        c.lock(self.folder/'peer.json',dict(sample=s,guard=row['seq'],source=born,recipient=h.game))
        self.active()


def guarded(base,wave,idx):
    class Worker(base):
        def __init__(self):
            name=wave.names[idx]
            super().__init__(wave.t,wave.t/'output'/name,name,False,wave)
            self.cut=min(self.cut,wave.stop)
            self.meter=Channel(wave,idx)
            with wave.lock:wave.owners[idx]=self

        def fault(self,_,reason):
            try:wave.fail(idx,reason)
            finally:super().fault(None,reason)

        def slot_wait(self):wave.wait_turn(idx)

        def create(self,cmd,**opts):
            with wave.lock:
                wave.active()
                need(not self.pid and idx not in wave.spawns and
                     self.game==wave.meter.jobs[idx]['episode'],'worker reuse')
                if idx:wave.peer(self)
                return super().create(cmd,**opts)

        def spawned(self,pid,status):
            created=now()
            super().spawned(pid,status)
            self.status=status
            with wave.condition:
                need(pid>1 and not any(pid==s['pid'] for s in wave.spawns.values()),'PID reuse')
                v=dict(at=created,pid=pid,job=self.game,scope=wave.folder.name,
                       name=self.name,freeze=key(self.z))
                c.lock(self.p/'created.json',v)
                wave.spawns[idx]=v
                wave.condition.notify_all()

        def verify(self,*args):
            with wave.review:
                wave.active()
                return super().verify(*args)

        def sign(self):
            self.meter.sign(self)
            with wave.review:
                wave.active()
                return c.outcome(self.p,read(self.d/'build.json'),False,None)
    return Worker()

def run_wave(base,t,names,front,stop):
    wave=Wave(t,names,front,stop)
    def task(i):
        try:
            h=guarded(base,wave,i)
            need(h.execute(None)['status']=='PASS','admission')
            with wave.review:
                wave.active()
                v=audit.worker(h.p,h.d)
                need(v['pid']==h.pid and now()<h.cut,'review deadline')
                wave.results[i]=v
        except BaseException as ex:
            wave.fail(i,type(ex).__name__+': '+str(ex))
    workers=[threading.Thread(target=task,args=(i,),name='guard-'+n) for i,n in enumerate(names)]
    try:
        for thread in workers:
            wave.active()
            thread.start()
        for thread in workers:
            thread.join(max(0,min(wave.begin+580,stop-10)-now()))
            if thread.is_alive():wave.fail(None,'absolute worker budget')
    except BaseException as ex:
        wave.fail(None,'parent '+str(ex))
        raise
    finally:
        for thread in workers:
            if thread.is_alive():thread.join(max(0,min(wave.begin+599,stop)-now()))
        need(all(not w.is_alive() for w in workers),'unknown worker')
        wave.meter.seal()
    need(not wave.first and len(wave.results)==len(names),str(wave.first))
    result=wavecheck.review(t,names,[wave.results[j] for j in range(len(names))])
    result.update(begin=wave.begin,end=now())
    need(result['end']<stop and result['end']-wave.begin<600,'wave budget')
    c.lock(wave.folder/'signed.json',result)
    return result

def launch(t,v,pin_,base):
    class Front:
        monitor=meter.PressureGuard()
        lock=threading.RLock()
        review=threading.Lock()
    front=Front()
    start=now()
    stop=start+900
    root=c.baseline()
    for label,bind in v['table'].items():
        p=t/'output'/label
        z=read(p/'freeze.json')
        c.spec122.check(p,False,prelaunch=True)
        need(key(z)==bind['freeze'] and z['base']==root and z['observer']==v['helper'] and
             z['host']==pin(t/'tree/Probe') and z['entry']==pin(t/'tree/Probe.dll'),'preflight identity')
    c.lock(t/'spent.json',dict(request=pin_,at=now(),keys=v['table'],training=False))
    data=[]
    try:
        for labels in v['groups']:
            need(now()<stop-210 and not (t/'revoked').exists(),'remaining window')
            for label in labels:
                c.lock(t/'output'/label/'claim.json',dict(request=pin_,freeze=v['table'][label]['freeze'],
                       label=label,at=now()))
            r=run_wave(base,t,labels,front,stop)
            data.append(r)
            print(r['scope'], 'verified',sum(item['frames'] for item in r['members']),r['end']-r['begin'],
                  'seconds, overlap',r['overlap'],flush=True)
        need(now()<stop and c.baseline()==root,'final fingerprints')
        result=wavecheck.summary(v,data)
        c.lock(t/'summary.json',result)
        c.lock(t/'window.json',dict(begin=start,end=now(),request=pin_,summary=key(result)))
    except BaseException as ex:
        c.lock(t/'failed.json',dict(at=now(),admitted=len(data),type=type(ex).__name__,request=pin_,
               error=str(ex).replace(str(Path.home()),'$HOME')[:400]))
        raise
