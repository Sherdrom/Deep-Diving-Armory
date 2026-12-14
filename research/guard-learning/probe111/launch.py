"""Private one-shot pre-registration and run, with no resume path."""
import os
import sys
import signal
import shutil
import subprocess
import json
from xml.etree import ElementTree as ET
from pathlib import Path
from build import root,read,put,need,sha,hashes,sandbox,n,HERE,entry,PACKS,ARCH
from proof import MODEL,STATE
from watch import now,append,inspector,supervise
from audit111 import preflight,watch

FILES='guard.c observe.c watch.py small.py Session.cs WireFixture.cs build.py preflight.py proof.py audit111.py launch.py CONTRACT.md'.split()
CHANNELS='actions closure events positions ranks route_inputs runtime senses starts switches'.split()


def check(t,w):
    p=t/'evidence'
    g=w/'game'
    for key in ('requireauthentication','ispublic','enableupnp','autorestart'):
        attr=ET.parse(g/'serversettings.xml').getroot().attrib
        need([v.lower() for k,v in attr.items() if k.lower()==key]==['false'],key)
    need(not any(f.is_symlink() for f in g.rglob('*')) and not (g/'DedicatedServer').exists() and
         not (g/'LocalMods/BarotraumaMCP').exists() and not (g/'guard.ready').exists(),'isolation')
    for rel,value in read(p/'engine.json').items():need(sha(g/rel)==value,rel)
    for k in ('policy','original','state','jobs'):
        need(sha(g/(k+'.json'))==sha(p/(k+'.json')),k)
    need(n.baseline()==read(p/'source.json')['base'],'original fingerprint')


def seal(t):
    p=t/'evidence'
    need(not (p/'freeze.json').exists() and not (p/'27255').exists(),'closed')
    for name,h in PACKS.items():need(sha(ARCH/(name+'.zip'))==h,'archive')
    need(entry()==(p/'entry.cs').read_text(),'entry drift')
    src=p/'source'
    src.mkdir()
    for name in FILES:shutil.copyfile(HERE/name,src/name)
    shutil.copytree(t/'small',p/'small')
    preflight(p)
    w=t/'match';g=w/'game'
    w.mkdir(mode=0o700)
    (w/'home/saves').mkdir(parents=True)
    (w/'tmp').mkdir()
    (w/'capture').mkdir()
    subprocess.run(['/bin/cp','-cR',t/'tree',g],check=True,timeout=90)
    for name in ['policy.json','original.json','state.json','jobs.json']:shutil.copyfile(p/name,g/name)
    check(t,w)
    (p/'sandbox.sb').write_text(sandbox(w))
    put(p/'freeze.json',dict(files=hashes(p),entry=sha(g/'Probe.dll'),exe=str(g/'Probe'),
        binaries=hashes(t/'bin'),sandbox=sha(p/'sandbox.sb'),model=MODEL,state=STATE,cursor=160,seed=27255,
        base=read(p/'source.json')['base']))
    print(sha(p/'freeze.json'))


def mirror(cap,d):
    for f in sorted(cap.glob('*.jsonl')):
        need(f.stem in CHANNELS and not f.is_symlink(),'unexpected capture')
        shutil.copyfile(f,d/f.name)
        need(sha(f)==sha(d/f.name),'missing bytes')


def formal(t,expected):
    w=t/'match';g=w/'game'
    p=t/'evidence'
    d=p/'27255'
    need(not d.exists() and not (p/'STOP').exists() and sha(p/'freeze.json')==expected,'locked')
    spec=read(p/'freeze.json')
    for name,value in spec['files'].items():need(sha(p/name)==value,name)
    for name in FILES:need(sha(HERE/name)==sha(p/'source'/name),'source '+name)
    need(hashes(t/'bin')==spec['binaries'],'monitor')
    check(t,w)
    inspect=inspector(t/'bin/observe.dylib')
    d.mkdir()
    began=now()
    home=str(w/'home')
    env=dict(HOME=home,TMPDIR=str(w/'tmp')+'/',DOTNET_EnableDiagnostics='0',DOTNET_CLI_TELEMETRY_OPTOUT='1',
        N8_RESEARCH_OUTPUT=str(w/'capture'),PATH='/usr/bin:/bin',LANG='en_US.UTF-8',POLICY_SHA256=MODEL,
        CFFIXED_USER_HOME=home,DOTNET_CLI_HOME=home,XDG_DATA_HOME=home,XDG_CONFIG_HOME=home,
        XDG_CACHE_HOME=home,MONOMOD_HelperDropPath=str(w/'tmp'),BAROTRAUMA_GAME_DIR=str(g))
    sb=d/'policy.sb'
    shutil.copyfile(p/'sandbox.sb',sb)
    cmd=['/usr/bin/sandbox-exec','-f',str(sb),str(g/'Probe'),'formal']
    put(d/'intent.json',dict(key=d.name,dev=False,job=read(p/'jobs.json')[0],exe=cmd[3],profile=sha(sb),
        policy=MODEL,entry=spec['entry'],freeze=expected,began=began))
    def stage():
        f=w/'capture/events.jsonl'
        return f.exists() and b'"kind":"stage",' in f.read_bytes()
    def timeout(*args):raise TimeoutError('batch deadline')
    signal.signal(signal.SIGALRM,timeout)
    signal.setitimer(signal.ITIMER_REAL,595)
    status=None
    try:
        status=supervise(cmd,env,g,d,inspect,began+565,stage)
        status['began']=began
        put(d/'watch.json',status)
        if status['fault']:append(p/'STOP','watch',dict(first=status['fault'],pid=status['pid']))
        mirror(w/'capture',d)
        status['trust']=sha(g/'Data/approvedassemblies.xml')
        status['worlds']=max([json.loads(s)['worlds'] for s in (d/'events.jsonl').read_bytes().splitlines()
                               if s.endswith(b'}')]+[0]) if (d/'events.jsonl').exists() else None
        need(status['gone'] and status.get('waitPid')==status['pid'],'unverified exit')
        shutil.rmtree(w)
        status.update(removedAt=now(),deleted=not w.exists())
        put(d/'watch.json',status)
        post=inspect(status['pid'])
        baseline=n.baseline()
        put(p/'finish.json',dict(pid=status['pid'],absent=post,end=now(),baseline=baseline,deleted=not w.exists()))
        need(post['code']==1 and baseline==spec['base'] and not w.exists(),'cleanup')
        watch(status,cmd[3])
        report=subprocess.check_output([sys.executable,'-I','-B',p/'source/audit111.py'],cwd=p,timeout=min(30,590-(now()-began)))
        (p/'receipt.json').write_bytes(report)
        print(json.loads(report)['status'],sha(p/'receipt.json'),flush=True)
    except BaseException as exc:
        append(p/'STOP','stop',dict(at=now(),type=type(exc).__name__,message=str(exc)[:400]))
        if (w/'capture').exists():
            mirror(w/'capture',d)
        raise
    finally:
        signal.setitimer(signal.ITIMER_REAL,0)


if __name__=='__main__':
    t=root(sys.argv[1])
    if sys.argv[2:] == ['seal']:seal(t)
    elif len(sys.argv)==4 and sys.argv[2]=='formal':formal(t,sys.argv[3])
    else:raise SystemExit('seal | formal HASH')
