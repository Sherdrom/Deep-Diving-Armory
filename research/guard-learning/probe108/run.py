"""One bounded process per invocation. An empty roster alone does not establish isolation."""
import json, os, resource, signal, subprocess, sys, time
from pathlib import Path
from xml.etree import ElementTree as ET
from stage import root, need, put, sha, HERE, n

def policy(w):
    blocked=' '.join(f'(subpath "{p}")' for p in sorted(w.parent.iterdir()) if p!=w)
    return f'''(version 1)
(allow default)
(deny network*)
(deny process-fork)
(deny process-exec)
(allow process-exec (literal "{w}/game/Probe"))
(deny file-write*)
(allow file-write* (subpath "{w}") (literal "/dev/null") (literal "/dev/tty") (subpath "/dev/fd"))
(deny file-read* (subpath "{n.BASE}") (subpath "{Path.home()}/Library/Application Support/Daedalic Entertainment GmbH/Barotrauma"))
(deny file-read* (subpath "{Path.home()}/Library/Application Support/Deep-Diving-Armory/ResearchArchives") {blocked})
'''

def identity(t):
    g=t/'tree'
    return dict(source={p.name:sha(p) for p in sorted(HERE.iterdir()) if p.suffix in ('.cs','.py','.c') or p.name=='CONTRACT.md'},
                entry=sha(g/'Probe.dll'),engine=sha(t/'evidence/engine.json'),jobs=sha(g/'jobs.json'),
                pinned={str(p.relative_to(t/'evidence')):sha(p) for p in sorted((t/'evidence/pinned').rglob('*.py'))},
                reference=sha(t/'evidence/reference.json'))

def read(p): return json.loads(p.read_bytes())

def launch(t,mode):
    out=t/'evidence'
    need(mode in ['dev1','dev2','formal','repeat'],'mode')
    dev=mode.startswith('dev')
    seq=len(list(out.glob('dev-*')))+1
    key=f'dev-{seq}' if dev else mode
    need(not (out/'STOP').exists() and not (out/key).exists(),'closed')
    if dev:
        need(seq<=8 and not (out/'freeze.json').exists(),'development closed')
    else:
        need(read(out/'freeze.json')==identity(t),'freeze mismatch')
        need(n.baseline()==read(out/'source.json')['base'],'source drift')
        if mode=='repeat': need(read(out/'formal/watch.json')['success'],'formal failed')
    g=t/'tree'
    for rel,h in read(out/'engine.json').items():need(sha(g/rel)==h,rel)
    need(not (g/'DedicatedServer').exists() and not (g/'LocalMods/BarotraumaMCP').exists(),'service present')
    attrs=ET.parse(g/'serversettings.xml').getroot().attrib
    for x in ['requireauthentication','ispublic','enableupnp','autorestart']:
        need([v.lower() for k,v in attrs.items() if k.lower()==x]==['false'],x)
    w=t/key
    w.mkdir(mode=0o700)
    (w/'home/saves').mkdir(parents=True)
    (w/'tmp').mkdir()
    cap=w/'capture'
    cap.mkdir()
    subprocess.run(['/bin/cp','-cR',g,w/'game'],check=True)
    dst=out/key
    dst.mkdir()
    sb=dst/'policy.sb'
    sb.write_text(policy(w))
    env=dict(HOME=str(w/'home'),TMPDIR=str(w/'tmp')+'/',DOTNET_EnableDiagnostics='0',DOTNET_CLI_TELEMETRY_OPTOUT='1',
             N8_RESEARCH_OUTPUT=str(cap),PATH='/usr/bin:/bin',LANG='en_US.UTF-8')
    home=str(w/'home')
    env.update(CFFIXED_USER_HOME=home,DOTNET_CLI_HOME=home,XDG_DATA_HOME=home,XDG_CONFIG_HOME=home,
               XDG_CACHE_HOME=home,MONOMOD_HelperDropPath=str(w/'tmp'),BAROTRAUMA_GAME_DIR=str(w/'game'))
    cmd=['/usr/bin/sandbox-exec','-f',str(sb),str(w/'game/Probe'),mode]
    info=dict(mode=mode,key=key,binding=identity(t),cmd=cmd,profile=sha(sb),limit=180 if dev else 900)
    put(dst/'intent.json',info)
    start=time.monotonic()
    load_started=0
    samples=[]
    success=False
    fault=''
    hard=False
    def deadline(sig,frame):
        raise TimeoutError('wall watchdog')
    signal.signal(signal.SIGALRM,deadline)
    with (w/'private.log').open('xb') as f:
        p=subprocess.Popen(cmd,env=env,cwd=w/'game',stdout=f,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,start_new_session=True)
        try:
            signal.setitimer(signal.ITIMER_REAL,info['limit']-.25)
            while p.poll() is None:
                age=time.monotonic()-start
                if age>info['limit']-.6: raise TimeoutError('process limit')
                if not dev:
                    # Outer wall guard also covers a stalled managed callback during loading.
                    stream=cap/'events.jsonl'
                    if stream.exists():
                        phase=[json.loads(s) for s in stream.read_bytes().splitlines() if s.endswith(b'}') and
                            (b'"kind":"load"' in s or b'"kind":"stage"' in s or b'"kind":"endpoint"' in s)]
                        if not phase and age>179: raise TimeoutError('boot')
                        if phase and phase[-1]['kind']=='load':
                            if len(phase)==1 and age>179: raise TimeoutError('first load')
                            if len(phase)>1 and age-load_started>179: raise TimeoutError('second load')
                        else: load_started=age
                    else:
                        load_started=age
                        if age>179: raise TimeoutError('entry')
                rows=subprocess.check_output(['/bin/ps','-axo','pid=,ppid=,rss=,comm='],text=True,timeout=2).splitlines()
                procs=[s.split(None,3) for s in rows]
                mine=[s for s in procs if s[0]==str(p.pid)]
                children=[s[0] for s in procs if s[1]==str(p.pid)]
                need(not children,'child process')
                if not mine:break
                path=mine[0][-1]
                need(path in (cmd[0],cmd[3],'sandbox-exec','Probe') or p.poll()!=None,'unexpected executable '+path)
                sockets=subprocess.run(['/usr/sbin/lsof','-nP','-a','-p',str(p.pid),'-i','-Fptn'],capture_output=True,timeout=3)
                need(sockets.returncode==1 and not sockets.stdout and not sockets.stderr,'socket or missing observation')
                samples.append(dict(t=round(age,5),exe=path,rssKiB=int(mine[0][2]),ip=0,children=children))
                if p.poll() is None:time.sleep(.25)
            p.wait(timeout=1)
        except BaseException as e:
            signal.setitimer(signal.ITIMER_REAL,0)
            hard=True
            fault=str(e)
            if p.poll() is None:os.killpg(p.pid,signal.SIGKILL)
            p.wait()
        finally:
            signal.setitimer(signal.ITIMER_REAL,0)
    elapsed=time.monotonic()-start
    for src in sorted(cap.glob('*.jsonl')):
        need(src.stem in 'actions closure events positions ranks route_inputs runtime senses starts switches'.split(),'channel')
        (dst/src.name).write_bytes(src.read_bytes())
    ev=dst/'events.jsonl'
    events=[json.loads(s) for s in ev.read_bytes().splitlines() if s.endswith(b'}')] if ev.exists() else []
    worlds=max([x['worlds'] for x in events]+[0])
    hard=hard or elapsed>info['limit'] or (dev and worlds>300) or any(
        r['kind']=='fault' and r['data']['detail'] in ('isolation','deadline','world gate') for r in events)
    success=bool(not hard and p.returncode==0 and samples and events and events[-1]['kind']=='done')
    if hard or (not dev and not success): (out/'STOP').write_text(key+'\n')
    status=dict(childrenMaxRSSBytes=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,pid=p.pid,exit=p.returncode,elapsed=elapsed,worlds=worlds,success=success,hard=hard,reason=fault,
                samples=samples,peakKiB=max([s['rssKiB'] for s in samples]+[0]),
                trust=sha(w/'game/Data/approvedassemblies.xml'),waited=p.poll()!=None)
    put(dst/'watch.json',status)
    print(key,mode,p.pid,p.returncode,round(elapsed,3),worlds,len(samples),success,fault)
    for e in events:
        if e['kind'] in ['boot','content','loaded','stage','endpoint','clear','done','fault']:
            print(e['kind'],str(e['data'])[:420])
    if not success:
        print('Private error tail for diagnosis only:')
        print((w/'private.log').read_text(errors='replace')[-1450:])
        raise SystemExit(1)

if __name__=='__main__':
    t=root()
    if sys.argv[2]=='freeze':
        d=t/'evidence'
        need(not (d/'freeze.json').exists() and not (d/'STOP').exists() and (HERE/'CONTRACT.md').exists(),'freeze')
        need(any(read(p)['success'] for p in d.glob('dev-*/watch.json')),'no successful probe')
        frozen=identity(t)
        (d/'source').mkdir()
        for name in frozen['source']:(d/'source'/name).write_bytes((HERE/name).read_bytes())
        put(d/'freeze.json',frozen)
        print(sha(d/'freeze.json'))
    else: launch(t,sys.argv[2])
