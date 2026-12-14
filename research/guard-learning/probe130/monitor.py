"""Own one short-lived BCL process at a time. Never loads a game binary or accepts a native grant."""
import ctypes as C
import os
import shutil
import signal
import subprocess
import sys
import time
import resource
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from make import CASES,GUARD,enc,key,need,read,sha
from boundary import resource as classify, jobs, review

clock=time.monotonic
EXPECTED={'leak-first':'retained','leak-last':'retained','delegate':'retained','unknown':'retained',
          'subscription':'subscriptions','stalled':'deadline'}


def persist(path,data):
    with path.open('xb') as f:
        f.write(enc(data))
        f.flush()
        os.fsync(f.fileno())


def append(path,row):
    with path.open('ab') as f:
        f.write(enc(row))
        f.flush()
        os.fsync(f.fileno())


def system(field,typ):
    value=typ()
    size=C.c_size_t(C.sizeof(value))
    rc=lib.sysctlbyname(field,C.byref(value),C.byref(size),None,0)
    need(rc==0 and size.value==C.sizeof(value),'sysctl '+field.decode()+' '+str(C.get_errno()))
    return value.value


def identity(pid):
    out=C.create_string_buffer(4096)
    v=(C.c_int64*12)()
    code=own(pid,out,v)
    return dict(code=code,pid=v[0],parent=v[1],state=v[2],birth=v[3],children=v[4],ip=v[6],
                exe=sha(out.value),errno=list(v[8:]))


def sample(p,site,child=None):
    row=dict(begin=clock(),site=site,pid=None,rss=None)
    try:
        row['physical']=system(b'hw.memsize',C.c_uint64)
        row['disk']=shutil.disk_usage(p).free
        row['level']=system(b'kern.memorystatus_vm_pressure_level',C.c_int)
        if child:
            pid=child.pid
            row['pid']=pid
            who=identity(pid)
            row['identity']=who
            need(who['code']==0 and who['pid']==pid and who['parent']==os.getpid() and
                 who['birth']>0 and not who['ip'] and not who['children'] and
                 who['exe']==sha(os.fsencode(dotnet)),'owned child')
            if not hasattr(child,'birth'):child.birth=who['birth']
            need(who['birth']==child.birth,'pid reuse')
            buf=(C.c_uint64*32)()
            n=lib.proc_pidinfo(pid,4,0,buf,C.sizeof(buf))
            need(n>=16,'task RSS')
            row['rss']=buf[1]
        row['at']=clock()
        row['decision'],row['hits']=classify(row,pressure)
    except BaseException as exc:
        row['error']=str(exc)[:160]
        raise
    finally:
        append(p/'samples.jsonl',row)
    need(not row['hits'],'resource '+','.join(row['hits']))
    return row


def wait(child,until):
    while clock()<until:
        pid,status,r=os.wait4(child.pid,os.WNOHANG)
        if pid:
            need(pid==child.pid,'wrong wait')
            child.returncode=os.waitstatus_to_exitcode(status)
            return dict(pid=pid,exit=child.returncode,peak=r.ru_maxrss,reaped=clock(),gone=identity(pid))
        time.sleep(.01)
    raise TimeoutError('wait deadline')


def profile(w):
    return f'''(version 1)
(allow default)
(deny network*)
(deny process-fork)
(deny process-exec)
(allow process-exec (literal "{dotnet}"))
(deny file-write*)
(allow file-write* (subpath "{w}") (literal "/dev/null") (subpath "/dev/fd"))
'''


def case(t,p,name,item,binary):
    started=clock()
    p.mkdir()
    (p/'source').mkdir()
    shutil.copyfile(t/'evidence/source/route-v6.json',p/'source/route-v6.json')
    keys=jobs(item['plan'])
    need(len(keys)==CASES[name] and item['fixture']['engineStarts']==0,'plan')
    w=t/('sandbox-'+name)
    w.mkdir(mode=0o700)
    (w/'capture').mkdir()
    for file,h in binary.items():
        if file=='own.dylib':continue
        dest=w/file
        dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(t/'bin'/file,dest)
        need(sha(dest.read_bytes())==h,'BCL hash')
    for keyname,member in [('jobs','jobs'),('plan','plan'),('fixture','permit')]:
        for root in (p,w):persist(root/(member+'.json'),item[keyname])
    persist(p/'spent.json',dict(plan=key(item['plan']),case=name,jobs=keys))
    sb=w/'private.sb'
    sb.write_text(profile(w))
    persist(p/'profile.json',dict(sb=profile(w).replace(str(w),'$PRIVATE').replace(str(dotnet),'$DOTNET'),
                                  original=sha(sb.read_bytes())))
    nonce=os.urandom(32).hex()
    env=dict(HOME=str(w),TMPDIR=str(w)+'/',DOTNET_EnableDiagnostics='0',DOTNET_PROCESSOR_COUNT='1',
             DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_gcServer='0',N8_RESEARCH_OUTPUT=str(w/'capture'),
             CASE=name,CHALLENGE=nonce,GAME=keys[0])
    child=None
    fault=None
    cleanup={}
    deadline=started+(3 if name=='stalled' else 24)
    releases=[]
    def timeout(*_):raise TimeoutError('deadline')
    def fail(exc):
        nonlocal fault
        if fault is None:
            fault=dict(at=clock(),kind=type(exc).__name__,reason=str(exc).replace(str(w),'$PRIVATE')[:200],
                       gates=len(releases),pid=child.pid if child else None)
            try:persist(p/'first.json',fault)
            except OSError as err:
                cleanup['first']=fault
                cleanup['journalError']=err.errno
    signal.signal(signal.SIGALRM,timeout)
    signal.setitimer(signal.ITIMER_REAL,max(.01,deadline-clock()))
    try:
        sample(p,'dispatch')
        with (w/'stderr').open('xb') as err:
            child=subprocess.Popen(['/usr/bin/sandbox-exec','-f',sb,dotnet,'Flow.dll'],cwd=w,env=env,
                        start_new_session=True,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=err)
        meta=dict(pid=child.pid,nonce=nonce,plan=key(item['plan']),entry=binary['Flow.dll'],exe='Flow.dll',
                  parent=os.getpid(),image=sha(os.fsencode(dotnet)),start=started,created=clock(),case=name)
        persist(p/'manifest.json',meta)
        # The BCL child cannot proceed from a boundary before the parent binds the exact prefix.
        while True:
            if clock()>=deadline:raise TimeoutError('deadline')
            logfile=w/'capture/events.jsonl'
            if not logfile.is_file():
                if identity(child.pid)['code'] in (1,2):raise ValueError('exited before boot')
                time.sleep(.015)
                continue
            sample(p,'host.before_sample',child)
            i=len(releases)
            if i<len(keys):
                gate='gate'+str(i)
                if (w/(gate+'.ready')).exists():
                    begin=clock()
                    offer=w/(gate+'.ready')
                    need(not offer.is_symlink() and offer.stat().st_nlink==1 and not (w/(gate+'.ack')).exists(),'stale offer')
                    shutil.copyfile(offer,p/offer.name)
                    mirror(w,p)
                    records,ev=review(p,meta,i+1,False)
                    need(records[:i]==releases,'changed prefix')
                    r=records[-1]
                    persist(p/('decision'+str(i)+'.json'),r)
                    need(not r['guard']['fault'],r['guard']['fault'])
                    row=sample(p,'gate.send',child)
                    need(row['at']-begin<8 and clock()<deadline and sha(offer.read_bytes())==r['offer'],'gate deadline')
                    persist(p/('release'+str(i)+'.json'),dict(at=clock(),record=key(r),sample=key(row),offer=r['offer']))
                    ack(w,gate,r['offer'])
                    releases.append(r)
            elif (w/'exit.ready').exists():
                mirror(w,p)
                records,ev=review(p,meta,i,True)
                need(records==releases and not (w/f'gate{i}.ready').exists(),'unexpected third or stale tail')
                target=sha(logfile.read_bytes())+nonce
                need((w/'exit.ready').read_text()==target,'exit token')
                row=sample(p,'host.before_release',child)
                persist(p/'exit.json',dict(sample=key(row),at=clock(),offer=sha(target.encode())))
                ack(w,'exit',sha(target.encode()))
                break
            time.sleep(.025)
    except BaseException as exc:
        fail(exc)
    finally:
        signal.setitimer(signal.ITIMER_REAL,0)
        if child is not None:
            try:
                if fault is not None:
                    cleanup['signalAt']=clock()
                    try:os.kill(child.pid,signal.SIGKILL)
                    except ProcessLookupError:cleanup['alreadyExited']=True
                cleanup.update(wait(child,clock()+3))
            except BaseException as exc:
                cleanup['error']=type(exc).__name__
                if child.returncode is None:
                    try:
                        os.kill(child.pid,signal.SIGKILL)
                        cleanup.update(wait(child,clock()+2))
                    except BaseException as secondary:cleanup['secondary']=type(secondary).__name__
                fail(exc)
            if cleanup.get('gone',{}).get('code')==1:
                mirror(w,p)
                shutil.rmtree(w)
        else:
            shutil.rmtree(w)
        cleanup.update(deleted=not w.exists(),end=clock())
        persist(p/'cleanup.json',cleanup)
    need(cleanup['deleted'] and not cleanup.get('error') and cleanup['peak']<=1536*2**20,'cleanup')
    if (fault or {}).get('reason')!=EXPECTED.get(name):
        raise ValueError('unexpected fixture result '+name+' '+str(fault))
    if fault is None:need(cleanup['exit']==0 and len(releases)==len(keys),'incomplete')
    print(name,cleanup['pid'],len(releases),cleanup['exit'],(fault or {}).get('reason'),flush=True)


def mirror(w,p):
    d=p/'capture'
    d.mkdir(exist_ok=True)
    for src in (w/'capture').iterdir():
        need(src.is_file() and not src.is_symlink() and src.suffix in ('.jsonl','.registration'),'unexpected log')
        shutil.copyfile(src,d/src.name)


def ack(w,gate,digest):
    tmp=w/(gate+'.release')
    with tmp.open('x') as stream:
        stream.write(digest)
        stream.flush()
        os.fsync(stream.fileno())
    os.link(tmp,w/(gate+'.ack'))
    tmp.unlink()


def main(t):
    global dotnet,lib,own,pressure
    need(t==t.resolve() and t.parent==Path('/private/tmp') and t.name.startswith('dda-probe130.')
         and t.stat().st_uid==os.getuid() and t.stat().st_mode&0o077==0,'root')
    dotnet=Path(shutil.which('dotnet')).resolve()
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    d=t/'evidence'
    s=d/'source'
    sys.path.insert(0,str(s))
    need(sha((s/'macos_pressure.py').read_bytes())==GUARD,'guard')
    import macos_pressure
    pressure=macos_pressure.PressureGuard()
    lib=C.CDLL(None,use_errno=True)
    own=C.CDLL(str(t/'bin/own.dylib')).inspect_child
    binary=read(d/'build.json')['binaries']
    need(sha((t/'bin/own.dylib').read_bytes())==binary['own.dylib'],'observer')
    schedule=read(d/'schedule.json')
    runs=d/'runs'
    runs.mkdir()
    persist(d/'sealed.json',dict(code={p.name:sha(p.read_bytes()) for p in HERE.iterdir() if p.suffix in ('.py','.cs')},
          source={p.name:sha(p.read_bytes()) for p in s.iterdir()},schedule=key(schedule),build=key(read(d/'build.json')),
          order=list(CASES),training=False,native=0))
    for name in CASES:
        case(t,runs/name,name,schedule[name],binary)


if __name__=='__main__':main(Path(sys.argv[1]))
