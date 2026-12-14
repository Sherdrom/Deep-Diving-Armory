"""Only the parent schedules processes. One immutable deployment, gate and receipt per PID."""
import sys,os,time,ctypes,threading,signal,subprocess,shutil,traceback,copy
from pathlib import Path
from xml.etree import ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from spec125 import *
from build125 import prior

def deps(t):
    global stage,sandbox,review,unit,mon,v,now,append,examine,meter
    sys.path.insert(0,str(HERE.parent/'probe108'))
    import stage
    from run import policy as sandbox
    sys.path.insert(0,str(t/'evidence/source'))
    import meter
    import check125 as review,unit124 as unit,supervise as mon,verify115 as v
    from watch import now,append
    need(hashes(t/'bin')==read(t/'evidence/build.json')['bin'],'observer hash')
    examine=mon.inspector(t/'bin/observe.dylib')

def lock(path,data):
    with path.open('xb') as f:
        f.write(encode(data))
        f.flush()
        os.fsync(f.fileno())

def render(t,i,test):
    w=t/KEYS[i]
    sb=sandbox(w).replace('/game/Probe"','/game/'+('Flow' if test else 'Probe')+'"')
    # Include siblings even if the private copies have not yet been created.
    foreign=' '.join(f'(subpath "{t/k}")' for k in KEYS if k!=KEYS[i])
    return sb+'(deny file-read* '+foreign+')\n'

def seal(t,test):
    p=t/'evidence'
    f=p/('dry' if test else 'native')
    prior(t)
    for k in FILES:need(pin(HERE/k)==pin(p/'source'/k),'source '+k)
    b=read(p/'build.json')
    need(hashes(t/'bin')==b['bin'] and stage.n.baseline()==b['base'],'original or observer drift')
    plan,grant,jobs=check(p,test)
    if not test:
        need(read(p/'precheck.json')['passed'] and key(review.group(p,True))==pin(p/'dry/receipt.json')
             and key(review.negatives(p))==pin(p/'dry/cancel.json'),'preflight')
    x='Flow' if test else 'Probe'
    slots=[]
    for i,k in enumerate(KEYS):
        sb=render(t,i,test)
        slots.append(dict(ordinal=i,job=key(plan['jobs'][i]),deployment=key([jobs[i]]),base=b['base'],
                   entry=pin(t/('bcl' if test else 'tree')/(x+'.dll')),exe=str(t/k/'game'/x),
                   sandbox=sha(sb.encode()),transport=sha(sb.replace(str(Path.home()),'$HOME').encode())))
        write(f/(k+'.sb'),sb.replace(str(Path.home()),'$HOME'))
    need(all(pin(HERE/k)==h for k,h in read(p/'recipe.json')['inputs'].items()),'recipe')
    z=dict(files=hashes(p),fixture=test,plan=key(plan),permit=key(grant),deployment=key(jobs),build=key(b),
           base=b['base'],limits=LIMITS,slots=slots)
    write(f/'freeze.json',z)
    need(review.frozen(p,test)==z,'preseal')
    for i,k in enumerate(KEYS):review.verify_profile(read(f/(k+'.sb')),slots,i)
    print('frozen',f.name,key(z),flush=True)
    return z

def match(c):
    g=c.w/'game'
    p=c.t/'evidence'
    b=read(p/'build.json')
    need(not any(k.is_symlink() for k in g.rglob('*')) and not (g/'DedicatedServer').exists() and
         not (g/'LocalMods/BarotraumaMCP').exists() and not (g/'guard.ready').exists(),'private')
    if not c.test:
        a=ET.parse(g/'serversettings.xml').getroot().attrib
        for k in ('requireauthentication','ispublic','enableupnp','autorestart'):
            need([v.lower() for name,v in a.items() if name.lower()==k]==['false'],k)
        need(not any((g/k).exists() for k in ('Flow','WorldTypes.cs','script.json','Flow.dll','policy.json')),'no fixture')
    need(not any((g/k).exists() for k in ('model.json','state.json','original.json')),'no learner')
    engine=b['bcl'] if c.test else read(p/'engine.json')
    if c.test:need(not any('Probe' in k or 'Barotrauma' in k or 'DedicatedServer' in k for k in engine),'BCL only')
    for k,h in {**engine,'jobs.json':c.slot['deployment'],'plan.json':c.z['plan'],'permit.json':c.z['permit']}.items():
        need(pin(g/k)==h and (g/k).stat().st_nlink==1,k)
    need(hashes(c.t/'bin')==b['bin'] and stage.n.baseline()==b['base'],'original fingerprints')
    need(pin(c.w/'policy.sb')==c.slot['sandbox'],'profile')

class Wave:
    def __init__(self,t,f,z,cut,mode):
        self.t,self.f,self.z,self.cut,self.mode=t,f,z,cut,mode
        need((mode=='native') is (not z['fixture']),'scope')
        self.lock=threading.RLock()
        self.decode=threading.Lock()
        self.failed=threading.Event()
        self.started=threading.Event()
        self.ready=threading.Barrier(2,timeout=60)
        self.owned={}
        self.first=None
        self.releasing=False
        self.meter=meter.Meter(t,f,mode,check(t/'evidence',z['fixture'])[0]['jobs'],self.fail)
        self.meter.lock=self.lock

    def fail(self,i,reason):
        with self.lock:
            if self.first is not None:return
            self.first=dict(at=now(),ordinal=i,reason=str(reason)[:400].replace(str(Path.home()),'$HOME'))
            self.failed.set()
            self.started.set()
            self.ready.abort()
            try:append(self.f/'STOP.jsonl','first',self.first)
            except OSError:
                try:lock(self.f/'emergency.json',self.first)
                except OSError:pass

    def active(self):
        need(not self.failed.is_set(),'peer cancellation')
        need(now()<self.cut-12,'batch reserve')

    def wait_first(self):
        need(self.started.wait(timeout=15),'first creation timed out')
        self.active()
        delay=self.owned[0].born+4-now()
        if delay>0:self.failed.wait(delay)
        self.active()
        need(now()>=self.owned[0].born+4,'delay')

class Control:
    def __init__(self,wave,i):
        self.wave=wave
        self.t,self.z,self.test=wave.t,wave.z,wave.z['fixture']
        self.i=i
        self.slot=self.z['slots'][i]
        self.w=self.t/KEYS[i]
        self.p=self.t/'evidence'
        self.f=self.p/('dry' if self.test else 'native')
        self.d=wave.f/KEYS[i]
        plan,grant,jobs=check(self.p,self.test)
        self.job=plan['jobs'][i]
        self.game=self.job['episode']
        self.deploy=[jobs[i]]
        self.approved=False
        self.pid=None
        self.created=False
        self.reaped=False
        self.poll=None
        self.n=0
        self.state=None
        self.phase='prepare'

    def check(self,site):
        with self.wave.lock:
            self.wave.active()
            ispoll=site=='host.before_sample'
            if ispoll:self.n+=1
            inject=ispoll and self.i==0 and (self.wave.mode=='early' and self.n==2 or
                        self.wave.mode=='pre' and len(self.wave.owned)==2)
            row=self.wave.meter.take(site,self.i,self.pid,number=self.n if ispoll else None,
                                     phase=self.phase,inject=inject)
            if ispoll:self.poll=row['seq']

    def fail(self,reason):self.wave.fail(self.i,reason)

    def prepare(self):
        begin=now()
        self.check('private.start')
        self.d.mkdir()
        lock(self.d/'spent.json',individual(self.z,self.i))
        self.w.mkdir(mode=0o700)
        self.created=True
        for k in ['home/saves','tmp','capture']:(self.w/k).mkdir(parents=True)
        g=self.w/'game'
        subprocess.run(['/bin/cp','-cR',self.t/('bcl' if self.test else 'tree'),g],check=True,timeout=min(90,self.wave.cut-now()-10))
        for k in ('plan.json','permit.json'):shutil.copyfile(self.f/k,g/k)
        write(g/'jobs.json',self.deploy)
        sb=read(self.f/(KEYS[self.i]+'.sb'))
        (self.d/'policy.sb').write_text(sb)
        (self.w/'policy.sb').write_text(sb.replace('$HOME',str(Path.home())))
        write(self.w/'sentinel',individual(self.z,self.i))
        match(self)
        self.check('private.ready')
        write(self.d/'prepared.json',dict(start=begin,ready=now(),slot=key(self.slot)))
        self.wave.ready.wait()
        self.phase='launch'
        if self.i:self.wave.wait_first()

    def create(self,cmd,**opts):
        wave=self.wave
        with wave.lock:
            self.check('dispatch')
            need(read(self.d/'spent.json')==individual(self.z,self.i) and self.i not in wave.owned,'unique launch')
            if self.i:
                peer=wave.owned[0]
                need(not wave.releasing and not peer.reaped and peer.state is not None and
                     peer.state['pid']==peer.pid and now()>=peer.born+4 and
                     read(peer.d/'spent.json')==individual(self.z,0) and read(peer.d/'intent.json')['freeze']==key(self.z)
                     and not (peer.w/'game/exit.ready').exists(),'P1 lifecycle')
                # No wait4 or release from this thread. P1 owns its descriptor and wait throughout.
                proof=examine(peer.pid)
                if wave.mode=='owner':proof=dict(proof,parent=0)
                lock(self.d/'peer.json',dict(first=peer.born,sample=proof,slot=key(peer.slot),freeze=key(self.z)))
                v.live(proof,peer.state,peer.slot['exe'])
                need(peer.state['samples'] and peer.state['samples'][-1]['birth']==proof['birth'],'peer birth')
                wave.meter.take('peer.account',0,peer.pid,sample=proof,phase='launch')
                wave.active()
                need(now()-proof['at']<.25 and not wave.releasing,'stale peer')
            lock(self.d/'launch.json',dict(at=now(),slot=key(self.slot),owner=os.getpid()))
            if self.test:append(self.t/'children.jsonl','fixture',dict(game=self.game,mode=wave.mode))
            wave.active()
            child=subprocess.Popen(cmd,**opts)
            self.born=now()
            self.pid=child.pid
            return child

    def spawned(self,pid,status):
        with self.wave.lock:
            need(pid==self.pid and all(x.pid!=pid for x in self.wave.owned.values()),'reused pid')
            self.state=status
            self.wave.owned[self.i]=self
            lock(self.d/'created.json',dict(pid=pid,at=self.born,owner=os.getpid(),nonce=status['nonce'],job=self.game))
            if self.i==0:self.wave.started.set()
            self.phase='cold'

    def inspect(self,fn,pid):
        need(self.pid==pid==self.wave.owned[self.i].pid,'foreign pid')
        return fn(pid)

    def measure(self,s,w):
        if w['staged'] is not None:self.phase='task' if not self.approved else 'exit'
        r=self.wave.meter.take('host.account',self.i,self.pid,sample=s,number=len(w['samples']),phase=self.phase)
        s.update(r['raw'],guard=r['seq'],rssAt=r['at'],combined=r['combined'],poll=self.poll)
        self.poll=None
        self.measured=r

    def account(self,s,w):
        r=self.measured
        need(not r['hit'],'resource host.account '+','.join(r['hit'])+' #'+str(r['seq']))
        need(r['number']==len(w['samples']) and s['guard']==r['seq'] and
             r['one']==s['rss'] and s['combined']==r['combined'],'sample decision')
        self.wave.active()

    def closing(self):
        with self.wave.lock:
            self.check('host.before_release')
            if self.i==0:self.wave.releasing=True

    def peak(self,high):
        try:self.wave.meter.take('wait4.peak',self.i,self.pid,peak=high,phase='reap')
        except Exception as e:
            # Never throw from collect after wait4. The supervisor must still verify absence.
            self.fail(e)
    def checkpoint(self,cwd,d,status,fixture,sample):
        if self.approved:return
        request=cwd/'gate0.ready'
        if not request.exists():return
        start=now()
        need(not request.is_symlink() and request.stat().st_nlink==1 and not (cwd/'gate0.ack').exists(),'stale offer')
        shutil.copyfile(request,d/request.name)
        incoming=read(d/request.name)
        need(incoming['nonce']==status['nonce'] and incoming['pid']==status['pid']==self.pid and
             incoming['index']==0 and incoming['episode']==self.game,'foreign gate')
        with self.wave.decode:
            self.check('gate.decode')
            results,ev=unit.tapes(self.p,self.w/'capture',fixture,status,self.slot,1,False)
        (record,offer),=results
        need(offer==incoming and record['episode']==self.game and record['pid']==self.pid,'round commitment')
        digest=pin(d/request.name)
        live=sample()
        v.live(live,status,self.slot['exe'])
        need(pin(request)==digest and now()<status['hard'] and now()-start<24,'gate deadline')
        row=dict(begin=start,live=live['at'],sample=len(status['samples']),sent=now(),digest=digest,offer=incoming,record=key(record))
        append(d/'approvals.jsonl','verified',row)
        tmp=cwd/'gate0.tmp'
        with tmp.open('x') as out:out.write(digest)
        self.check('gate.send')
        os.rename(tmp,cwd/'gate0.ack')
        self.approved=True

    def execute(self):
        self.prepare()
        self.check('intent')
        w,d=self.w,self.d
        g=w/'game'
        cmd=['/usr/bin/sandbox-exec','-f',str(w/'policy.sb'),self.slot['exe'],'formal']
        home=str(w/'home')
        env=dict(HOME=home,TMPDIR=str(w/'tmp')+'/',DOTNET_EnableDiagnostics='0',DOTNET_CLI_TELEMETRY_OPTOUT='1',
            N8_RESEARCH_OUTPUT=str(w/'capture'),PATH='/usr/bin:/bin',LANG='en_US.UTF-8',CFFIXED_USER_HOME=home,
            DOTNET_CLI_HOME=home,XDG_DATA_HOME=home,XDG_CONFIG_HOME=home,XDG_CACHE_HOME=home,
            MONOMOD_HelperDropPath=str(w/'tmp'),BAROTRAUMA_GAME_DIR=str(g))
        if self.test:
            env['FOREIGN']=str(self.t/KEYS[1-self.i]/'sentinel')
        begin=now()
        write(d/'intent.json',dict(began=begin,job=self.job,exe=cmd[3],profile=pin(w/'policy.sb'),entry=self.slot['entry'],
              deployment=pin(g/'jobs.json'),freeze=key(self.z),fixture=self.test))
        def stage():
            path=w/'capture/events.jsonl'
            return path.exists() and b'"kind":"stage"' in path.read_bytes()
        limit=min(begin+(32 if self.test else 565),self.wave.cut-15)
        status=mon.supervise(cmd,env,g,d,examine,limit,stage,control=self,test='normal' if self.test else None)
        self.reaped=(status['gone'] and status.get('waitPid')==self.pid==status['pid'])
        with self.wave.lock:
            status['dropped']=now()
        status.update(began=begin,trust=None if self.test else pin(g/'Data/approvedassemblies.xml'))
        write(d/'observed.json',status)
        try:
            need(read(w/'sentinel')==individual(self.z,self.i),'foreign write')
            for k in (w/'capture').iterdir():
                need(k.is_file() and not k.is_symlink() and k.stat().st_nlink==1 and
                    (k.name==self.game+'.registration' or k.suffix=='.jsonl' and
                     k.stem in unit.judge107.CHANNELS+['runtime','events']),'foreign capture')
                shutil.copyfile(k,d/k.name)
                need(pin(k)==pin(d/k.name),'preserve')
            need(not status['fault'] and self.reaped,'watch '+status['fault'])
        finally:
            if self.reaped:
                shutil.rmtree(w)
                status.update(removedAt=now(),deleted=not w.exists())
                write(d/'watch.json',status)
                post=examine(self.pid)
                base=stage_base()
                write(d/'finish.json',dict(pid=self.pid,absent=post,baseline=base,deleted=not w.exists(),end=now()))
                need(post['code']==1 and base==self.z['base'] and not w.exists(),'recovery')
        self.phase='review'
        self.check('sign.primary')
        at=now()
        with self.wave.decode:
            receipt,record=review.unit(self.p,self.test,self.i)
        write(d/'round1.json',record)
        write(d/'receipt.json',receipt)
        reread=now()
        result=subprocess.check_output([sys.executable,'-I','-B','source/check125.py',self.f.name,KEYS[self.i]],
                        cwd=self.p,timeout=min(24,self.wave.cut-now()-3,begin+595-now()))
        need(result==encode(receipt) and now()<begin+600,'independent receipt')
        self.check('sign.reread')
        write(d/'accepted.json',dict(receipt=sha(result),review=at,reread=reread,end=now()))
        print('verified',KEYS[self.i],self.pid,record['verdict']['ticks'],record['stats']['new'],flush=True)

    def run(self):
        try:self.execute()
        except BaseException as exc:
            self.fail(exc)
            try:append(self.wave.f/'STOP.jsonl','error',dict(at=now(),ordinal=self.i,detail=safe_trace()))
            except OSError:pass
            if self.created and self.w.exists() and (self.pid is None or self.reaped):
                shutil.rmtree(self.w)
                append(self.wave.f/'STOP.jsonl','removed',dict(ordinal=self.i,deleted=not self.w.exists()))
            raise

def stage_base():return stage.n.baseline()
def safe_trace():return traceback.format_exc().replace(str(Path.home()),'$HOME')


def pair(t,f,z,cut,mode):
    wave=Wave(t,f,z,cut,mode)
    try:
        wave.meter.take('batch.before')
        with ThreadPoolExecutor(max_workers=2) as pool:
            work=[pool.submit(Control(wave,i).run) for i in range(2)]
            try:
                for x in work:x.result(timeout=max(.1,min(595,cut-now()-5)))
            except BaseException as exc:
                wave.fail(None,exc)
                raise
        need(not wave.failed.is_set() and all(not (t/k).exists() for k in KEYS),'wave cleanup')
        wave.meter.take('batch.after')
    except BaseException as e:
        wave.fail(None,e)
        raise
    finally:
        wave.meter.seal()

def micro(t,f,z):
    # Deterministic values for comparison logic, never fed to any production guard.
    checks={}
    equal={k:LIMITS[k] for k in meter.FIELDS}
    for label,changes,one,total,want in [
         ('equal',{},LIMITS['one'],LIMITS['rss'],[]),
         ('pressure',{'pressure':2},1,1,['pressure']),('disk',{'disk':LIMITS['disk']-1},1,1,['disk']),
         ('physical',{'physical':LIMITS['physical']-1},1,1,['physical']),
         ('rss',{},1,LIMITS['rss']+1,['rss']),('one',{},LIMITS['one']+1,LIMITS['rss'],['one']),
         ('low-pressure',{'pressure':0},1,1,['pressure']),
         ('multi',{'physical':0,'pressure':4,'disk':0},0,0,['physical','pressure','disk','one','rss'])]:
        got=meter.violations(dict(equal,**changes),{},'host.account',one,total)
        need(got==want,label)
        checks[label]=got
    for field in meter.FIELDS:
        calls=[]
        def reader(k,path):
            calls.append(k)
            if k==field:raise OSError(5,'fixture read')
            return equal[k]
        raw,errors=meter.snapshot(None,reader)
        need(calls==list(meter.FIELDS) and errors[field]['errno']==5 and
             meter.violations(raw,errors,'private.start',None,None)==[field],'unreadable')
        checks['read-'+field]=dict(errors=errors,raw=raw,calls=calls)
    a=f/'io'
    a.mkdir()
    demo=Wave(t,a,z,now()+60,'io')
    def broken(*_):raise OSError(5,'fixture storage')
    demo.meter.sink=broken
    try:demo.meter.take('broken-file')
    except RuntimeError:pass
    else:raise ValueError('log loss')
    demo.fail(0,'second')
    need(demo.failed.is_set() and demo.first['reason']=='guard storage broken-file' and
         len(unit.rows(a/'STOP.jsonl'))==1 and unit.rows(a/'storage.jsonl')[0]['data']['errno']==5,'first failure')
    checks['io-and-first']=demo.first
    return checks

def test_suite(t,p,f,z,marker,cut):
    checks=micro(t,f,z)
    def reject(name,fn):
        try:fn()
        except (ValueError,FileExistsError) as exc:checks[name]=str(exc)[:128]
        else:raise ValueError('unexpected pass '+name)
    reject('batch-reentry',lambda:lock(marker,{}))
    reject('job-reentry',lambda:lock(f/'P1/spent.json',{}))
    w=read(f/'P1/watch.json')
    sample=w['samples'][-1]
    for k in ['pid','parent','birth','children','ip']:
        reject(k,lambda:v.live(dict(sample,**{k:sample[k]+1}),w,z['slots'][0]['exe']))
    logs=review.logs(f,'dry',check(p,True)[0]['jobs'])
    for site in ['host.before_sample','host.account','wait4.peak']:
        shortened=list(logs)
        shortened.remove(next(x for x in logs if x['site']==site and x['ordinal']==0))
        reject('missing-'+site,lambda:meter.confirm(shortened,w,0))
    for mode in ('early','owner','pre'):
        d=f/mode
        d.mkdir()
        try:pair(t,d,z,cut,mode)
        except (ValueError,RuntimeError,threading.BrokenBarrierError):pass
        else:raise ValueError('negative not rejected '+mode)
        need(not any((t/k).exists() for k in KEYS),'negative cleanup')
    rejected=review.negatives(p)
    write(f/'cancel.json',rejected)
    write(f/'checks.json',checks)
    shutil.copyfile(t/'children.jsonl',p/'children.jsonl')
    count=len(unit.rows(t/'children.jsonl'))
    total=len(checks)+count+5
    need(count<=12 and total<=48,'preflight budget')
    write(p/'precheck.json',dict(passed=True,children=count,cases=total,dry=pin(f/'receipt.json'),fault=key(rejected),
            checks=key(checks),prelaunch=0,starts=0))
    print('controls',len(checks),count,total,flush=True)

def run(t,test):
    p=t/'evidence'
    mode='dry' if test else 'native'
    f=p/mode
    deps(t)
    need(not any((t/k).exists() for k in KEYS),'stale tree')
    if test:need(not (t/'children.jsonl').exists() or len(unit.rows(t/'children.jsonl'))<=6,'child budget')
    elif not (p/'precheck.json').exists():raise ValueError('no precheck')
    marker=(t if test else t.parent)/('dda-p125-spent-'+('dry' if test else PERMIT))
    need(not marker.exists(),'spent')
    before=f/'before'
    before.mkdir()
    front=meter.Meter(t,before,mode,check(p,test)[0]['jobs'],lambda i,e:append(before/'STOP.jsonl','blocked',dict(detail=e)))
    try:front.take('preseal')
    finally:front.seal()
    z=seal(t,test)
    start=now()
    lock(marker,consumption(z))
    lock(f/'spent.json',consumption(z))
    cut=start+900
    try:
        def alarm(*_):raise TimeoutError('outer signing deadline')
        signal.signal(signal.SIGALRM,alarm)
        signal.setitimer(signal.ITIMER_REAL,cut-now()-1)
        need(review.frozen(p,test)==z and read(marker)==consumption(z),'seal')
        pair(t,f,z,cut,mode)
        write(f/'window.json',dict(begin=start,end=now(),freeze=key(z)))
        receipt=review.group(p,test)
        write(f/'receipt.json',receipt)
        if test:test_suite(t,p,f,z,marker,cut)
        actual=subprocess.check_output([sys.executable,'-I','-B','source/check125.py',mode],cwd=p,timeout=min(24,cut-now()))
        need(actual==encode(receipt) and now()<cut,'batch verification')
        write(f/'signed.json',dict(hash=sha(actual),end=now(),elapsed=now()-start,claim=pin(marker)))
        print(mode,receipt['status'],sha(actual),flush=True)
    except BaseException:
        append(f/'STOP.jsonl','stopped',dict(at=now(),detail=safe_trace(),trees=[k for k in KEYS if (t/k).exists()]))
        raise
    finally:signal.setitimer(signal.ITIMER_REAL,0)

if __name__=='__main__':
    need(sys.argv[2:] in (['dry'],['native']),'mode')
    run(root(sys.argv[1]),sys.argv[2]=='dry')
