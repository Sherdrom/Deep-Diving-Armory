"""R96. One consumed receipt, one supervised driver, no recovery launch."""
from pathlib import Path
import os, signal, subprocess, sys, time, shutil
from harness.experience import check,key
from harness.n8_intake import load
from patrol.n8_receipt import snapshot,sealed
from patrol.n8_session import fail,servers,path
from patrol.n8_live96 import owned,free
from patrol.n8_window import (ROOT,GAME,WD,SDK,EXE,PACK,CAP,DLL,MOD,MCP,PROFILE,HOSTDLL,
    sha,put,environment,baseline,dep,jobs,isolate_driver,PORT,BASE,TAG)
from patrol.n8_limits96 import NETWORK

SETTINGS=GAME/'serversettings.xml'
TEMPLATE=ROOT/'server-template.xml'
CODE=['patrol/n8_window.py','patrol/n8_limits96.py','patrol/n8_live96.py','patrol/n8_supervise.py',
      'harness/n8_recheck.py','tests/test_n8_window.py']


def inputs():
    files=[EXE,HOSTDLL,GAME/MCP,GAME/'DedicatedServer.dll',GAME/'config_player.xml',TEMPLATE,
        GAME/'Data/approvedassemblies.xml',MOD/DLL,MOD/'PluginInfo.xml',PROFILE,
        *(GAME/n for n in load(PACK/'source.json')['pins']),*(ROOT/'test').rglob('*.py'),
        *WD.parent.rglob('*.py'),*WD.rglob('*.json'),*WD.rglob('*.b64')]
    check(all(f.resolve()==f and f.is_file() for f in files),'symlink or missing')
    return {str(f.relative_to(ROOT)):sha(f) for f in sorted(files)}


def candidate():
    profile=PROFILE.read_text()
    proof=load(PACK/'capability.json')
    v=dep.parse(load(PACK/'cap-observed.json'),'candidate',proof['tag'])
    check(v==load(PACK/'cap-ok.json') and v['applied'] and v['checks']==v['sentinels']==2 and
          v['temp']['ok'] and v['mutex']['ok'] and key(environment())==proof['env'] and
          profile.endswith(NETWORK) and key(profile[:-len(NETWORK)])==load(PACK/'source.json')['profile']
          and proof['real']==sha(PROFILE) and
          (ROOT/'capability/own.sb').read_text()==profile.replace(TAG,proof['tag']),'actual sandbox')
    check(all(d.resolve()==d and d.parent.is_dir() and not os.path.lexists(d/TAG) for d in dep.SHARED),
          'shared object conflict')
    check(not any(CAP.iterdir()) and not SETTINGS.exists() and not any((ROOT/'tmp').iterdir())
          and ROOT.is_dir() and ROOT.resolve()==ROOT and ROOT.stat().st_uid==os.getuid() and
          not ROOT.stat().st_mode&0o077,'empty private copy')
    check(sha(GAME/'Data/approvedassemblies.xml')==load(PACK/'origin.json')['trust'] and
          baseline()==load(PACK/'origin.json') and sha(MOD/DLL)==load(PACK/'plan.json')['build'],'identity')


def preflight():
    check(sys.flags.optimize==0 and not (PACK/'locked.json').exists(),'preflight')
    isolate_driver(ROOT)
    candidate()
    subprocess.run([sys.executable,'-B','-m','patrol.n8_live96','driver-check'],cwd=WD,
                   env=environment(),timeout=25,check=True)
    result=subprocess.check_output([sys.executable,'-B','-m','tests.test_n8_window'],timeout=35)
    import json
    print(json.loads(result))
    return json.loads(result)


def seal():
    pre=preflight()
    check(jobs()==load(PACK/'plan.json')['jobs'],'original N8 jobs')
    check(not any(f.is_symlink() for f in GAME.rglob('*')),'copy isolation')
    check(not (GAME/'Barotrauma').exists() and not (PACK/'launch.json').exists(),'dedicated only')
    put(PACK/'preflight.json',pre)
    put(PACK/'prebound.json',inputs())
    with dep.ZipFile(dep.R94) as z:
        import json
        readers=json.loads(z.read('reader.json'))
    for n in ['harness/n8_intake.py','harness/n8_recheck.py','patrol/n8_receipt.py']:
        readers[n]=sha(Path(n))
    check(all(sha(Path(n))==h for n,h in readers.items()),'offline readers')
    put(PACK/'readers.json',readers)
    for rel in CODE:
        dest=PACK/rel
        dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(rel,dest)
    shutil.copyfile(PROFILE,PACK/'profile.sb')
    # Only the new output hash goes into the bundle, never executable bytes or build logs.
    for name in ['intermediate.pe','compile.log']:
        (PACK/'build'/name).rename(ROOT/'compile'/name)
    with (PACK/'sealed.sha256').open('x') as f:
        for name,h in snapshot(PACK).items():
            if name!='sealed.sha256': f.write(h+'  '+name+'\n')
    print(sealed(PACK))


def private_group(pid,leader):
    # All three are direct descendants of this invocation, in a fresh session.
    try: return os.getpgid(pid)==leader and os.getsid(pid)==leader
    except ProcessLookupError: return False


def sweep(proc):
    killed=[]
    if proc is None: return killed
    if proc.poll() is None:
        proc.kill()
        proc.wait(timeout=6)
    # Stop the per-run stdio host first so that it can never issue a late launch.
    for sig in [signal.SIGTERM,signal.SIGKILL]:
        if (PACK/'stdio.json').exists():
            pid=load(PACK/'stdio.json')['pid']
            if private_group(pid,proc.pid) and path(pid) in (Path(SDK+'/dotnet').resolve(),Path('/usr/bin/sandbox-exec')):
                try: os.kill(pid,sig); killed.append([pid,int(sig)])
                except ProcessLookupError: pass
        if (PACK/'launch.json').is_file():
            for pid in owned():
                if path(pid)==EXE and private_group(pid,proc.pid):
                    try: os.kill(pid,sig); killed.append([pid,int(sig)])
                    except ProcessLookupError: pass
        for _ in range(25):
            if not owned() and host_gone(): break
            time.sleep(.2)
    return killed


def host_gone():
    if not (PACK/'stdio.json').exists(): return True
    doc=load(PACK/'stdio.json')
    return not private_group(doc['pid'],doc['driver'])


def checks():
    return dict(owned_absent=not owned(),host_absent=host_gone(),ports_free=free(),
                unchanged=baseline()==load(PACK/'origin.json'),credential_absent=not os.path.lexists(SETTINGS),
                locks_absent=all(not os.path.lexists(d/TAG) for d in dep.SHARED))


def independent():
    result=checks()
    put(PACK/'shutdown-verified.json',result)
    check(all(result.values()),'independent shutdown')
    print('Independent shutdown check',result,flush=True)


def supervise(token):
    os.umask(0o077)
    check(sys.flags.optimize==0 and token==sealed(PACK) and not (PACK/'locked.json').exists(),'seal')
    check(all(sha(Path(n))==sha(PACK/n) for n in CODE) and
          inputs()==load(PACK/'prebound.json'),'bound program')
    start=time.monotonic()
    put(PACK/'locked.json',dict(seal=token))
    put(PACK/'watch.json',dict(supervisor=os.getpid(),start=start,deadline=start+780))
    proc=None
    ok=False
    try:
        for sig in (signal.SIGTERM,signal.SIGHUP): signal.signal(sig,lambda *_:sys.exit(2))
        candidate()
        check(not servers() and free() and path(os.getpid()) is not None,'conflict or visibility')
        put(PACK/'reserved.json',dict(available=[PORT,PORT+1,PORT+2],foreign=0,clock=time.monotonic()))
        proc=subprocess.Popen([sys.executable,'-B','-m','patrol.n8_live96','collect'],cwd=WD,
             env=environment(),start_new_session=True,stderr=subprocess.DEVNULL)
        ok=proc.wait(timeout=max(1,start+780-time.monotonic()))==0
    except BaseException as ex:
        fail(PACK/'monitor-failure.json',ex,'supervisor')
    finally:
        for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP): signal.signal(sig,signal.SIG_IGN)
        try: killed=sweep(proc)
        finally:
            # The only file containing the generated password is private to the scratch server.
            if SETTINGS.is_file() and not SETTINGS.is_symlink(): SETTINGS.unlink()
        ports=False
        for _ in range(25):
            try: ports=free(); break
            except OSError: time.sleep(.25)
        closed=not owned() and host_gone() and ports and not SETTINGS.exists()
        unchanged=baseline()==load(PACK/'origin.json')
        report=dict(seconds=round(time.monotonic()-start,3),worker_ok=ok,closed=closed,
                    fallback=killed,unchanged=unchanged,ports=ports)
        put(PACK/'cleanup.json',report)
        print('Supervised shutdown',report,flush=True)
        subprocess.run([sys.executable,'-B','-m','patrol.n8_supervise','closed'],check=True,timeout=22)
    check(ok and closed and unchanged and report['seconds']<900,'STOP')


if __name__=='__main__':
    if sys.argv[1:]==['closed']: independent()
    elif sys.argv[1:]==['seal']: seal()
    elif sys.argv[1:]==['preflight']: preflight()
    elif len(sys.argv)==3 and sys.argv[1]=='window': supervise(sys.argv[2])
    else: raise ValueError('mode')
