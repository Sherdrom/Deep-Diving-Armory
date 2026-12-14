"""Only the parent schedules processes. One immutable deployment, gate and receipt per PID."""
import sys,os,time,ctypes,threading,signal,subprocess,shutil,traceback,copy
from pathlib import Path
from xml.etree import ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from spec124 import *
from build124 import prior
from contextlib import contextmanager

def deps(t):
    global stage,sandbox,review,unit,mon,v,now,append,examine
    sys.path.insert(0,str(HERE.parent/'probe108'))
    import stage
    from run import policy as sandbox
    sys.path.insert(0,str(t/'evidence/source'))
    import inspect124 as review,unit124 as unit,supervise as mon,verify115 as v
    from watch import now,append
    examine=mon.inspector(t/'bin/observe.dylib')

def system(t):
    def number(name,kind):
        x=kind()
        n=ctypes.c_size_t(ctypes.sizeof(x))
        err=ctypes.CDLL(None,use_errno=True).sysctlbyname(name,ctypes.byref(x),ctypes.byref(n),None,0)
        need(err==0 and n.value==ctypes.sizeof(x),'unknown pressure/physical '+str(ctypes.get_errno()))
        return x.value
    return dict(physical=number(b'hw.memsize',ctypes.c_uint64),
                pressure=number(b'kern.memorystatus_vm_pressure_level',ctypes.c_int),
                disk=shutil.disk_usage(t).free)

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
             and key(review.cancellation(p))==pin(p/'dry/cancel.json'),'preflight')
    x='Flow' if test else 'Probe'
    slots=[]
    for i,k in enumerate(KEYS):
        sb=render(t,i,test)
        slots.append(dict(ordinal=i,job=key(plan['jobs'][i]),deployment=key([jobs[i]]),base=b['base'],
                   entry=pin(t/('bcl' if test else 'tree')/(x+'.dll')),exe=str(t/k/'game'/x),
                   sandbox=sha(sb.encode()),transport=sha(sb.replace(str(Path.home()),'$HOME').encode())))
        write(f/(k+'.sb'),sb.replace(str(Path.home()),'$HOME'))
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
    def __init__(self,t,f,z,ids,cut,negative):
        self.t,self.f,self.z,self.cut,self.negative=t,f,z,cut,negative
        self.lock=threading.RLock()
        self.decode=threading.Lock() # The inherited journal has one mutable map and roster.
        self.failed=threading.Event()
        self.ready=threading.Barrier(len(ids),timeout=60)
        self.rss={}
        self.owned={}
        self.ids=ids

    def fail(self,i,reason):
        with self.lock:
            if not self.failed.is_set():
                self.failed.set()
                self.ready.abort()
                append(self.f/'STOP.jsonl','first',dict(at=now(),ordinal=i,reason=str(reason)[:400].replace(str(Path.home()),'$HOME')))

    def check(self):
        need(not self.failed.is_set(),'peer cancellation')
        need(now()<self.cut-12,'batch reserve')
        review.resources(system(self.t))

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

    def check(self):self.wave.check()
    def fail(self,reason):self.wave.fail(self.i,reason)

    def prepare(self):
        self.check()
        begin=now()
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
        self.check()
        write(self.d/'prepared.json',dict(start=begin,ready=now(),slot=key(self.slot)))
        self.wave.ready.wait()

    def launch(self):
        with self.wave.lock:
            self.check()
            need(read(self.d/'spent.json')==individual(self.z,self.i) and self.i not in self.wave.owned,'unique launch')
            lock(self.d/'launch.json',dict(at=now(),slot=key(self.slot),owner=os.getpid()))
            if self.test:append(self.t/'children.jsonl','fixture',dict(game=self.game,negative=self.wave.negative))
    def spawned(self,pid):
        self.pid=pid
        with self.wave.lock:
            need(pid not in self.wave.owned.values(),'repeated PID')
            self.wave.owned[self.i]=pid

    def inspect(self,fn,pid):
        need(self.pid==pid==self.wave.owned[self.i],'wrong process')
        s=fn(pid)
        if self.wave.negative and self.i==2 and len(self.wave.owned)==2:
            need(self.test and s['code']==0 and s['parent']==os.getpid(),'injection precondition')
            write(self.d/'injection.json',s)
            return dict(s,parent=0)
        return s

    def measure(self,s):
        with self.wave.lock:
            self.wave.rss[self.i]=s['rss']
            s.update(system(self.t),rssAt=now(),combined=sum(self.wave.rss.values()))

    def account(self,s):
        review.resources(s)
        need(0<s['rss']<=LIMITS['one'] and s['combined']<=LIMITS['rss'],'RSS pressure')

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
            self.check()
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
        self.check()
        os.rename(tmp,cwd/'gate0.ack')
        self.approved=True

    def execute(self):
        self.prepare()
        self.check()
        w,d=self.w,self.d
        g=w/'game'
        cmd=['/usr/bin/sandbox-exec','-f',str(w/'policy.sb'),self.slot['exe'],'formal']
        home=str(w/'home')
        env=dict(HOME=home,TMPDIR=str(w/'tmp')+'/',DOTNET_EnableDiagnostics='0',DOTNET_CLI_TELEMETRY_OPTOUT='1',
            N8_RESEARCH_OUTPUT=str(w/'capture'),PATH='/usr/bin:/bin',LANG='en_US.UTF-8',CFFIXED_USER_HOME=home,
            DOTNET_CLI_HOME=home,XDG_DATA_HOME=home,XDG_CONFIG_HOME=home,XDG_CACHE_HOME=home,
            MONOMOD_HelperDropPath=str(w/'tmp'),BAROTRAUMA_GAME_DIR=str(g))
        if self.test:
            env['FOREIGN']=str(self.t/KEYS[5-self.i]/'sentinel') if self.i>=2 else str(self.t/'foreign')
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
            self.wave.rss.pop(self.i,None)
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
        self.check()
        at=now()
        with self.wave.decode:
            receipt,record=review.unit(self.p,self.test,self.i)
        write(d/'round1.json',record)
        write(d/'receipt.json',receipt)
        reread=now()
        result=subprocess.check_output([sys.executable,'-I','-B','source/inspect124.py',self.f.name,KEYS[self.i]],
                        cwd=self.p,timeout=min(24,self.wave.cut-now()-3,begin+595-now()))
        need(result==encode(receipt) and now()<begin+600,'independent receipt')
        self.check()
        write(d/'accepted.json',dict(receipt=sha(result),review=at,reread=reread,end=now()))
        print('verified',KEYS[self.i],self.pid,record['verdict']['ticks'],record['stats']['new'],flush=True)

    def run(self):
        try:self.execute()
        except BaseException as exc:
            self.fail(exc)
            append(self.wave.f/'STOP.jsonl','error',dict(at=now(),ordinal=self.i,detail=safe_trace()))
            if self.created and self.w.exists() and (self.pid is None or self.reaped):
                shutil.rmtree(self.w)
                append(self.wave.f/'STOP.jsonl','removed',dict(ordinal=self.i,deleted=not self.w.exists()))
            raise

def stage_base():return stage.n.baseline()
def safe_trace():return traceback.format_exc().replace(str(Path.home()),'$HOME')

def wave(t,f,z,ids,cut,negative=False):
    start=now()
    batch=Wave(t,f,z,ids,cut,negative)
    with ThreadPoolExecutor(max_workers=len(ids)) as pool:
        work=[pool.submit(Control(batch,i).run) for i in ids]
        try:
            for x in work:x.result(timeout=max(.1,min(595,cut-now()-5)))
        except BaseException as exc:
            batch.fail(-1,exc)
            raise
    need(not batch.failed.is_set() and all(not (t/KEYS[i]).exists() for i in ids),'wave cleanup')
    return dict(start=start,end=now(),jobs=ids)

def negative_checks(t,p,f,z,marker):
    checks={}
    def reject(label,fn):
        try:fn()
        except FileNotFoundError as e:
            need(label=='slot' and Path(e.filename)==f/'P2'/(units[2]['episodes'][0]['game']+'.registration'),'unexpected missing file')
            checks[label]='foreign registration absent'
        except (ValueError,FileExistsError,AssertionError,KeyError) as e:checks[label]=str(e).replace(str(Path.home()),'$HOME')[:160]
        else:raise ValueError('accepted mutation '+label)
    reject('batch-reentry',lambda:lock(marker,{}))
    reject('slot-reentry',lambda:lock(f/'S1/spent.json',{}))
    units=[read(f/k/'receipt.json') for k in KEYS]
    for label,fn in [('PID',lambda r:r[3].update(pid=r[2]['pid'])),
                     ('nonce',lambda r:r[2]['handoff'].update(challenge=r[3]['handoff']['challenge'])),
                     ('receipt',lambda r:r.__setitem__(1,r[0]))]:
        u=copy.deepcopy(units)
        fn(u)
        reject(label,lambda:review.distinct(u))
    d=f/'P2'
    s=read(d/'watch.json')
    for label,bad in [('owner',dict(parent=0)),('birth',dict(birth=1)),('peer-pid',dict(pid=units[2]['pid'])),
                      ('child',dict(children=1)),('ip',dict(ip=1))]:
        reject(label,lambda:v.live(dict(s['samples'][-1],**bad),s,z['slots'][3]['exe']))
    for label in ('events','runtime','missing-terminal','slot','wrong-deadline'):
        def altered(path):
            result=old(path)
            if label in ('events','runtime') and path.stem==label:return old(f/'P1'/path.name)
            if label=='missing-terminal' and path.stem=='events':
                next(x for x in result if x['kind']=='life_endpoint')['kind']='missing'
            if label=='wrong-deadline' and path.stem=='runtime':
                row=next(x for x in result if x['data'].get('reason')=='native_deadline')
                row['frame']+=1
            return result
        old=unit.rows
        try:
            unit.rows=altered
            reject(label,lambda:unit.tapes(p,d,True,s,z['slots'][2 if label=='slot' else 3],1,True))
        finally:unit.rows=old
    for label,bad in [('low-disk',dict(disk=0)),('pressure',dict(pressure=2))]:
        reject(label,lambda:review.resources(dict(system(t),**bad)))
    reject('peer-write',lambda:review.verify_profile((d/'policy.sb').read_text().replace('/P2")','/P1")'),z['slots'],3))
    write(f/'rejections.json',checks)
    return len(checks)

def run(t,test):
    p=t/'evidence'
    f=p/('dry' if test else 'native')
    deps(t)
    before=system(t)
    review.resources(before)
    need(not any((t/k).exists() for k in KEYS),'stale tree')
    if test:
        need(not (t/'children.jsonl').exists() or len(unit.rows(t/'children.jsonl'))<=6,'process budget')
        if not (t/'foreign').exists():write(t/'foreign',dict(inaccessible=True))
    mark=(t if test else t.parent)/('dda-p124-spent-'+('dry' if test else PERMIT))
    need(not mark.exists(),'spent')
    z=seal(t,test)
    start=now()
    lock(mark,consumption(z))
    lock(f/'spent.json',consumption(z))
    cut=start+900
    try:
        waves=[]
        def alarm(*_):raise TimeoutError('outer signing deadline')
        signal.signal(signal.SIGALRM,alarm)
        signal.setitimer(signal.ITIMER_REAL,cut-now()-1)
        for ids in WAVES:
            need(now()<cut-45 and review.frozen(p,test)==z and read(mark)==consumption(z),'remaining time or seal')
            waves.append(wave(t,f,z,ids,cut))
        after=system(t)
        review.resources(after)
        write(f/'window.json',dict(begin=start,end=now(),freeze=key(z),before=before,after=after,waves=waves))
        receipt=review.group(p,test)
        write(f/'receipt.json',receipt)
        if test:
            n=negative_checks(t,p,f,z,mark)
            bad=f/'negative'
            bad.mkdir()
            try:wave(t,bad,z,WAVES[-1],cut,True)
            except ValueError:pass
            else:raise ValueError('cancellation missing')
            fault=review.cancellation(p)
            write(f/'cancel.json',fault)
            need(read(t/'foreign')==dict(inaccessible=True),'unconfined write')
            children=unit.rows(t/'children.jsonl')
            # Account for the first four-unit development run reaching mutation 14.
            prior_mutations=14 if (p/'development2/STOP.jsonl').exists() else 0
            cases=len(children)+prior_mutations+n+5
            shutil.copyfile(t/'children.jsonl',p/'children.jsonl')
            need(cases<=48 and len(children)<=12,'test limits')
            write(p/'precheck.json',dict(passed=True,children=len(children),cases=cases,priorMutations=prior_mutations,
                dry=key(receipt),fault=key(fault),negative=pin(f/'rejections.json'),prelaunch=0,starts=0))
        actual=subprocess.check_output([sys.executable,'-I','-B','source/inspect124.py',f.name],cwd=p,timeout=min(24,cut-now()))
        need(actual==encode(receipt) and now()<cut,'batch verification')
        write(f/'signed.json',dict(hash=sha(actual),end=now(),elapsed=now()-start,claim=pin(mark)))
        print(f.name,receipt['status'],sha(actual),flush=True)
    except BaseException:
        append(f/'STOP.jsonl','stopped',dict(at=now(),detail=safe_trace(),trees=[k for k in KEYS if (t/k).exists()]))
        raise
    finally:signal.setitimer(signal.ITIMER_REAL,0)

if __name__=='__main__':
    need(sys.argv[2:] in (['dry'],['native']),'mode')
    run(root(sys.argv[1]),sys.argv[2]=='dry')
