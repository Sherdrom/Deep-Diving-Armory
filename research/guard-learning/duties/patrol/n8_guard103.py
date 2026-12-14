"""One gated invocation. The supervisor exists before driver and sandboxed host."""
from patrol.n8_103 import (ROOT, WORK, GAME, HOST, EXE, READY, OUT, PROFILE, CAP, BLANK, SETTINGS, CONFIG, WD,
    CODE, SHARED, os, sys, subprocess, Path, time, socket, signal, shutil, json, key, sha, need, save, read,
    copy, listeners, ch, servers, inventory, evaluate)
from patrol.n8_native_edge import failure

TMP=WORK/'tmp'
PROBED=ROOT/'probed'


def gone(group):
    try:os.killpg(group,0)
    except ProcessLookupError:return True
    return False


def drain(child):
    # Only leaders returned by our Popen(start_new_session=True). No global stop.
    for sig in (signal.SIGTERM,signal.SIGKILL):
        child.poll()
        if gone(child.pid):break
        if child.returncode is None:need(ch.owned(child.pid,child.pid),'monitor identity')
        try:os.killpg(child.pid,sig)
        except ProcessLookupError:break
        for _ in range(40):
            child.poll()
            if gone(child.pid):break
            time.sleep(.1)
    child.wait(timeout=3)
    need(gone(child.pid),'monitor group not reaped')


def scope(token):
    return all(f.resolve()==f and f.parent.is_dir() and not os.path.lexists(f/token) for f in SHARED)


def probe(d):
    token=d['tag']
    need(sha(HOST)==d['host'] and d['tree']==inventory(GAME) and not any(f.is_symlink() for f in WORK.rglob('*'))
         and not any(TMP.iterdir()) and not any(BLANK.iterdir()) and BLANK.resolve()==BLANK,'probe copy')
    need(PROFILE.read_text().endswith(ch.POLICY) and
         (OUT/'probe.sb').read_text()==PROFILE.read_text().replace(ch.TAG,token) and scope(token) and scope(ch.TAG),'scope')
    r=dict(before={},error=None,marker=False,held=False,ownership=False,request_count=0)
    proc=None
    try:
        r['before']=ch.free()
        need(all(r['before'].values()) and not servers() and copy.baseline()==read(OUT/'origin.json'),'conflict or drift')
        args=['/usr/bin/sandbox-exec','-f',OUT/'probe.sb',HOST,'exec','--runtimeconfig',GAME/CONFIG,
              (GAME/CONFIG).parent/'Parent.dll']
        proc=subprocess.Popen(args,cwd=GAME,env=dict(d['env'],N100_MARK=token,N100_BLANK=str(BLANK)),
                 start_new_session=True,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        r.update(parent=proc.pid,request_count=1)
        def wait(name,timeout=16):
            until=time.monotonic()+timeout
            while not (TMP/name).is_file():
                need(time.monotonic()<until and proc.poll() is None and not any(TMP.glob('fault-*')),'missing '+name)
                time.sleep(.02)
        wait('parent')
        wait('listener')
        parent,child=map(int,(TMP/'parent').read_text().splitlines()[1].split())
        need(parent==proc.pid and child!=parent and ch.owned(child,parent) and ch.path(parent)==HOST.resolve()
             and ch.path(child)==GAME/'dotnet' and (TMP/'peer').read_text().splitlines()==[d['runtime']['Peer'],str(child)]
             and (TMP/'parent').read_text().splitlines()[0]==d['runtime']['Parent'],'probe identity')
        r.update(child=child,ownership=True)
        listeners.check(OUT,'bound',child,GAME/'dotnet',parent,HOST,parent)
        need(not ch.owners('UDP:39905') and not ch.owners('UDP:39907') and
             (TMP/'game').read_text().startswith('bound ') and (TMP/'listener').read_text()==listeners.LOCAL,'overlap')
        r.update(held=True,udp_owner=True,tcp_owner=True)
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as marker:
            need(ch.owned(child,parent) and ch.path(child)==GAME/'dotnet' and
                 marker.sendto(token.encode('ascii'),('127.0.0.1',39904))==len(token),'local witness')
        r['marker']=True
        (TMP/'checked').touch(exist_ok=False)
        wait('connection',15)
        remote,local=(TMP/'connection').read_text().split()
        need(local==listeners.LOCAL and remote.startswith('127.0.0.1:') and ch.owned(child,parent),'HTTP address')
        observed=listeners.check(OUT,'control',child,GAME/'dotnet',parent,HOST,parent,remote)
        r['tcp_endpoints']=[[x['pid'],x['n']] for x in observed['tcp']['rows']]
        (TMP/'observed').touch(exist_ok=False)
        proc.wait(timeout=18)
    except Exception as err:
        r['error']=failure(err)
    finally:
        if proc is not None:
            drain(proc)
            _,err=proc.communicate(timeout=3)
            r.update(exit=proc.returncode,group_gone=gone(proc.pid),
                     sandbox_error=None if not err else ('sandbox_apply' if b'sandbox_apply' in err else 'stderr digest '+copy.digest(err)))
        r['proof']={n:(TMP/n).read_text() for n in ch.CHANNELS if (TMP/n).is_file()}
        r.update(files_clean=not any(BLANK.iterdir()) and scope(token),released=ch.free(),
                 unchanged=copy.baseline()==read(OUT/'origin.json'))
        save(OUT/'observations.json',r)
        decision=evaluate(d,r)
        save(OUT/'decision.json',decision)
    need(decision['passed'],'isolation')


def staged(d):
    need(not PROBED.exists() and not SETTINGS.exists() and not any(CAP.iterdir()),'handover')
    WORK.rename(PROBED)
    READY.rename(WORK)
    need(inventory(WD.parent)==read(OUT/'driver.json') and
         sha(WORK/'server-template.xml')==read(OUT/'design.json')['settings'] and
         all(sha(GAME/n)==h for n,h in read(OUT/'pinned.json').items()) and
         sha(GAME/CONFIG)==sha(OUT/'host.runtimeconfig.json') and sha(HOST)==d['host']
         and sha(GAME/copy.DDA/copy.DLL)==read(OUT/'plan.json')['build'] and
         not any(p.is_symlink() for p in WORK.rglob('*')) and not SETTINGS.exists()
         and not any(CAP.iterdir()) and not any(TMP.iterdir()) and scope(ch.TAG),'private staging')


def cleanup_check():
    pid_check={}
    for name in ('driver-pid','stdio','bound-server'):
        if (OUT/(name+'.json')).exists():
            pid=read(OUT/(name+'.json'))['pid']
            try:os.kill(pid,0)
            except ProcessLookupError:pid_check[name]=True
            else:pid_check[name]=False
    result=dict(gone=pid_check,ports=ch.free(),unchanged=copy.baseline()==read(OUT/'origin.json'),
                game=not any(ch.path(p)==EXE for p in servers()),secret=not SETTINGS.exists(),
                dependency=scope(ch.TAG) and scope(read(OUT/'probe.json')['tag']),
                private_removed=all(not p.exists() for p in (READY,WORK,PROBED,ROOT/'compile',ROOT/'build',ROOT/'compiler')))
    print(json.dumps(result))


def once(stamp):
    os.umask(0o077)
    spec=read(OUT/'design.json')
    need(__debug__ and sha(OUT/'design.json')==stamp and ROOT.resolve()==ROOT and ROOT.stat().st_uid==os.getuid()
         and not ROOT.stat().st_mode&0o077 and inventory(OUT)==dict(spec['materials'],**{'design.json':stamp})
         and spec['code']=={n:sha(Path(n)) for n in CODE},'sealed inputs')
    save(OUT/'lock.json',dict(seal=stamp,plan=key(read(OUT/'plan.json'))))
    child=None
    start=time.monotonic()
    phase='probe'
    def cancel(*a):raise InterruptedError('stop')
    for sig in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP):signal.signal(sig,cancel)
    try:
        d=read(OUT/'probe.json')
        from patrol import n8_ready
        need(all(sha(copy.BASE/k)==v for k,v in read(OUT/'host-source.json').items()),'source drift')
        need(sha(READY/'server-template.xml')==spec['settings'],'template')
        n8_ready.settings((READY/'server-template.xml').read_bytes())
        probe(d)
        phase='handover'
        staged(d)
        phase='supervisor'
        save(OUT/'supervisor.json',dict(pid=os.getpid(),seal=stamp,maximum=780))
        deadline=time.monotonic()+780
        child=subprocess.Popen([sys.executable,'-B','-m','patrol.n8_native_edge',stamp],cwd=WD,
            env=d['env'],start_new_session=True,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        save(OUT/'driver-pid.json',dict(pid=child.pid))
        phase='controller'
        _,err=child.communicate(timeout=max(1,deadline-time.monotonic()))
        save(OUT/'return.json',dict(code=child.returncode,elapsed=round(780+time.monotonic()-deadline,3),
             stderr=None if not err else copy.digest(err)))
        need(child.returncode==0 and (OUT/'completed.json').exists(),'controller')
    except Exception as exc:
        save(OUT/'stopped.json',dict(phase=phase,**failure(exc)))
    finally:
        for sig in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP):signal.signal(sig,signal.SIG_IGN)
        if child is not None:drain(child)
        for folder in (WORK,READY,PROBED,ROOT/'compile',ROOT/'build',ROOT/'compiler'):
            if folder.exists():
                need(folder.parent==ROOT and not folder.is_symlink(),'cleanup root')
                shutil.rmtree(folder)
        output=subprocess.check_output([sys.executable,'-B','-m','patrol.n8_guard103','check'],timeout=32)
        checks=json.loads(output)
        checks.update(independent=True,wall_seconds=round(time.monotonic()-start,3))
        save(OUT/'cleanup.json',checks)
        print(checks)
    print('stopped' if (OUT/'stopped.json').exists() else 'complete')


if __name__=='__main__':
    if sys.argv[1:]==['check']:cleanup_check()
    elif len(sys.argv)==3 and sys.argv[1]=='once':once(sys.argv[2])
    else:raise SystemExit('single sealed invocation required')
