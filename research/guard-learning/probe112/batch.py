"""Single-use, production-only scheduler. Status remains provisional until detached acceptance."""
import os, sys, signal, shutil, subprocess, traceback, json
from pathlib import Path
from assemble import (FILES, HERE, REUSE, OLD, EPISODE, MODEL, STATE, base, read, put, sha, hashes,
                      need, root, entry, inspector, now, append, supervise, check, mirror)
import audit, package


def gate(t):
    p=t/'evidence'
    pre=read(p/'precheck.json')
    need(pre['verified'] and pre['entry']==sha(t/'tree/Probe.dll') and
         pre['fixtureAssembly']==sha(t/'bin/Flow.dll') and pre['fixtureReceipt']==sha(p/'testflow/receipt.json')
         and len(pre['negative'])==16 and pre['groups']<=40 and pre['children']<=10,'precheck')
    for rel,h in pre['source'].items():need(sha(p/rel)==h,rel)
    for name in FILES:need(sha(HERE/name)==sha(p/'source'/name),name)
    for name in REUSE:need(sha(OLD/name)==sha(p/'probe111'/name),name)
    need(entry()==(p/'entry.cs').read_text() and read(p/'jobs.json')[0]['episode']==EPISODE,'source')
    audit.edges(p)
    return p


def seal(t):
    p=gate(t)
    need(not any((p/f).exists() for f in ('freeze.json','STOP','27255')),'closed')
    for name,h in base.PACKS.items():need(sha(base.ARCH/(name+'.zip'))==h,'archive')
    w=t/'match'
    g=w/'game'
    w.mkdir(mode=0o700)
    for k in ['home/saves','tmp','capture']:(w/k).mkdir(parents=True)
    subprocess.run(['/bin/cp','-cR',t/'tree',g],check=True,timeout=90)
    for f in ['policy.json','original.json','state.json','jobs.json']:shutil.copyfile(p/f,g/f)
    check(t,w)
    (p/'sandbox.sb').write_text(base.sandbox(w))
    put(p/'freeze.json',dict(fixture=False,files=hashes(p),entry=sha(g/'Probe.dll'),exe=str(g/'Probe'),
        binaries=hashes(t/'bin'),sandbox=sha(p/'sandbox.sb'),model=MODEL,state=STATE,cursor=160,seed=27255,
        base=read(p/'source.json')['base']))
    print(sha(p/'freeze.json'))


def save_error(p,label):
    text=traceback.format_exc().replace(str(Path.home()),'$HOME')
    append(p/'STOP',label,dict(at=now(),traceback=text))


def formal(t,expected):
    p=gate(t)
    w=t/'match'
    g=w/'game'
    d=p/'27255'
    need(not d.exists() and not (p/'STOP').exists() and sha(p/'freeze.json')==expected,'one shot')
    spec=read(p/'freeze.json')
    for name,h in spec['files'].items():need(sha(p/name)==h,name)
    need(hashes(t/'bin')==spec['binaries'] and (p/'sandbox.sb').read_text()==base.sandbox(w),'boundary')
    check(t,w)
    inspect=inspector(t/'bin/observe.dylib')
    home=str(w/'home')
    env=dict(HOME=home,TMPDIR=str(w/'tmp')+'/',DOTNET_EnableDiagnostics='0',DOTNET_CLI_TELEMETRY_OPTOUT='1',
        N8_RESEARCH_OUTPUT=str(w/'capture'),PATH='/usr/bin:/bin',LANG='en_US.UTF-8',POLICY_SHA256=MODEL,
        CFFIXED_USER_HOME=home,DOTNET_CLI_HOME=home,XDG_DATA_HOME=home,XDG_CONFIG_HOME=home,
        XDG_CACHE_HOME=home,MONOMOD_HelperDropPath=str(w/'tmp'),BAROTRAUMA_GAME_DIR=str(g))
    d.mkdir()
    began=now()
    sb=d/'policy.sb'
    shutil.copyfile(p/'sandbox.sb',sb)
    cmd=['/usr/bin/sandbox-exec','-f',str(sb),str(g/'Probe'),'formal']
    job,=read(p/'jobs.json')
    put(d/'intent.json',dict(key=d.name,fixture=False,dev=False,job=job,exe=cmd[3],profile=sha(sb),
        policy=MODEL,entry=spec['entry'],freeze=expected,began=began))
    def stage():
        f=w/'capture/events.jsonl'
        return f.exists() and b'"kind":"stage",' in f.read_bytes()
    def timeout(*args):raise TimeoutError('window')
    signal.signal(signal.SIGALRM,timeout)
    signal.setitimer(signal.ITIMER_REAL,595)
    status=None
    try:
        try:
            status=supervise(cmd,env,g,d,inspect,began+565,stage)
            status.update(began=began)
            put(d/'watch.json',status)
            if status['fault']:append(p/'STOP','watch',dict(first=status['fault'],pid=status['pid']))
            mirror(w/'capture',d)
            status['trust']=sha(g/'Data/approvedassemblies.xml')
            need(not status['fault'] and status['gone'] and status.get('waitPid')==status['pid'],'watch exit')
            events,_,_,_=audit.prepare(p,d,status,job)
            status['worlds']=max(e['worlds'] for e in events)
        except BaseException:
            save_error(p,'capture')
            raise
        finally:
            if status and status['gone'] and status.get('waitPid')==status['pid']:
                if (p/'STOP').exists():
                    # Preserve every available channel even if a line was incomplete.
                    for k in (w/'capture').glob('*.jsonl'):
                        if k.is_file() and not k.is_symlink() and not (d/k.name).exists():shutil.copyfile(k,d/k.name)
                shutil.rmtree(w)
                status.update(removedAt=now(),deleted=not w.exists())
                put(d/'watch.json',status)
                post=inspect(status['pid'])
                baseline=base.n.baseline()
                put(p/'finish.json',dict(pid=status['pid'],absent=post,end=now(),baseline=baseline,deleted=not w.exists()))
                need(post['code']==1 and baseline==spec['base'] and not w.exists(),'cleanup')
        start=now()
        receipt=audit.issue(p,False)
        audit.accept(p,False)
        same=now()-start
        target=t/'independent.zip'
        package.pack(p,target)
        external=package.check(target,t/'detached')
        timing=dict(issueAndReread=same,independent=external,archive=sha(target),wall=now()-began)
        put(p/'verification.json',timing)
        print(receipt['status'],receipt['stats'],timing,flush=True)
    except BaseException:
        save_error(p,'stop')
        raise
    finally:signal.setitimer(signal.ITIMER_REAL,0)


if __name__=='__main__':
    t=root(sys.argv[1])
    if sys.argv[2:]==['seal']:seal(t)
    elif len(sys.argv)==4 and sys.argv[2]=='formal':formal(t,sys.argv[3])
    else:raise ValueError('phase')
