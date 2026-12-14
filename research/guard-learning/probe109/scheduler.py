"""One private, no-network process per game. No resume or retry."""
import json, os, shutil, subprocess, sys, time
from xml.etree import ElementTree as ET
from prepare import HERE, OLD, SOURCES, BASE108, n, root, need, put, sha, prior, entry
from run import policy as sandbox
from boundary import verify_watch
from decisions import validate_policy
from supervise import supervise,absent,journal

def read(p):return json.loads(p.read_bytes())

def prereq(t):
    prior()
    out,g=t/'evidence',t/'tree'
    need(not (out/'STOP').exists() and not (out/'plan.json').exists(),'closed')
    need(n.baseline()==read(out/'source.json')['base'],'original drift')
    need((t/'Probe.cs').read_text()==entry() and
         read(t/'build.json')=={f.name:sha(f) for f in [HERE/'prepare.py',HERE/'Single.cs',HERE/'Policy.cs',t/'Probe.cs',g/'Probe.dll']},'rebuild')
    for rel,h in read(out/'engine.json').items():need(sha(g/rel)==h,rel)
    need(not (g/'DedicatedServer').exists() and not (g/'LocalMods/BarotraumaMCP').exists(),'service present')
    need(not any(f.is_symlink() for f in g.rglob('*')),'non-private tree')

def configure(t,policy):
    out=t/'evidence'
    need(policy.stat().st_size<=4096,'policy size')
    validate_policy(read(policy))
    if (out/'policy.json').exists():need(sha(out/'policy.json')==sha(policy),'policy drift')
    else:shutil.copyfile(policy,out/'policy.json')
    base=out/'base108'
    base.mkdir(exist_ok=True)
    for f in SOURCES:shutil.copyfile(OLD/f,base/f)

def snapshot(t):
    out=t/'evidence'
    src=out/'source'
    src.mkdir()
    for f in [*HERE.glob('*.py'),*HERE.glob('*.cs'),HERE/'CONTRACT.md']:
        shutil.copyfile(f,src/f.name)
    shutil.copyfile(t/'Probe.cs',src/'generated.cs')
    shutil.copyfile(t/'build.json',out/'build.json')
    return {str(p.relative_to(out)):sha(p) for p in sorted(out.rglob('*')) if p.is_file() and
            (p.relative_to(out).parts[0] in ('source','pinned','base108') or
             p.name in ('engine.json','reference.json','jobs.json','source.json','build.json') and p.parent==out)}

def bind(t,manifest,digest,policy):
    """A future single game may reuse this exact engineering build, never a stopped directory."""
    out=t/'evidence'
    prereq(t)
    need(not list(out.glob('dev-*')) and not (out/'freeze.json').exists(),'fresh output only')
    need(sha(manifest)==digest,'engineering release identity')
    configure(t,policy)
    files=snapshot(t)
    release=read(manifest)
    need(release==dict(schema='probe-one/1',files=files,entry=sha(t/'tree/Probe.dll'),
                       prior=BASE108,qualification='engineering-only'),'rebuild differs')
    shutil.copyfile(manifest,out/'release.json')
    files.update({'release.json':digest,'policy.json':sha(out/'policy.json')})
    put(out/'freeze.json',dict(files=files,entry=release['entry'],prior=BASE108,development=0,parent=digest))
    print(sha(out/'freeze.json'))

def freeze(t,policy):
    out=t/'evidence'
    prereq(t)
    need(not (out/'freeze.json').exists(),'already frozen')
    configure(t,policy)
    devs=sorted(out.glob('dev-*'))
    need(0<len(devs)<=4 and (devs[-1]/'receipt.json').exists() and (out/'fixtures.json').exists(),'development')
    snapshot(t)
    files={str(p.relative_to(out)):sha(p) for p in sorted(out.rglob('*')) if p.is_file()}
    manifest=dict(files=files,development=len(devs),entry=sha(t/'tree/Probe.dll'),prior=BASE108)
    put(out/'freeze.json',manifest)
    print(sha(out/'freeze.json'))

def check_freeze(t,expected):
    out=t/'evidence'
    need(expected==sha(out/'freeze.json'),'freeze hash')
    f=read(out/'freeze.json')
    for name,h in f['files'].items():
        need(sha(out/name)==h,name)
        if name.startswith('source/') and name!='source/generated.cs':need(sha(HERE/name[7:])==h,'source '+name)
    need(f['entry']==sha(t/'tree/Probe.dll'),'binary')

def check_private(g,job,p):
    for a in ['requireauthentication','ispublic','enableupnp','autorestart']:
        attrs=ET.parse(g/'serversettings.xml').getroot().attrib
        need([v.lower() for k,v in attrs.items() if k.lower()==a]==['false'],a)
    need(sha(g/'policy.json')==sha(p/'policy.json') and read(g/'jobs.json')==[job],'inputs')
    need(sha(g/'Data/approvedassemblies.xml')==read(p/'source.json')['base']['trust'],'trust')

def receipt(out,key=None):
    cmd=[sys.executable,'-I','-B',str(HERE/'receipt.py')]+([key] if key else [])
    return subprocess.check_output(cmd,cwd=out,timeout=30)

def launch(t,seed,dev,deadline=None):
    began=time.monotonic()
    out=t/'evidence'
    job,=[j for j in read(out/'jobs.json') if j['seed']==seed]
    key='dev-'+str(1+len(list(out.glob('dev-*')))) if dev else str(seed)
    d=out/key; d.mkdir()
    w=t/key; w.mkdir(mode=0o700)
    g=w/'game'; cap=w/'capture'
    watch=None
    entered=False
    try:
        (w/'home/saves').mkdir(parents=True)
        (w/'tmp').mkdir()
        cap.mkdir()
        subprocess.run(['/bin/cp','-cR',t/'tree',g],check=True,timeout=60)
        put(g/'jobs.json',[job])
        shutil.copyfile(out/'policy.json',g/'policy.json')
        check_private(g,job,out)
        sb=d/'policy.sb';sb.write_text(sandbox(w))
        exe=str(g/'Probe')
        env=dict(HOME=str(w/'home'),TMPDIR=str(w/'tmp')+'/',DOTNET_EnableDiagnostics='0',DOTNET_CLI_TELEMETRY_OPTOUT='1',
            N8_RESEARCH_OUTPUT=str(cap),PATH='/usr/bin:/bin',LANG='en_US.UTF-8',POLICY_SHA256=sha(g/'policy.json'))
        env.update(CFFIXED_USER_HOME=env['HOME'],DOTNET_CLI_HOME=env['HOME'],XDG_DATA_HOME=env['HOME'],XDG_CONFIG_HOME=env['HOME'],
                   XDG_CACHE_HOME=env['HOME'],MONOMOD_HelperDropPath=str(w/'tmp'),BAROTRAUMA_GAME_DIR=str(g))
        cmd=['/usr/bin/sandbox-exec','-f',str(sb),exe,'dev' if dev else 'formal']
        intent=dict(dev=dev,key=key,exe=exe,profile=sha(sb),policy=sha(g/'policy.json'),job=job,
                    entry=sha(g/'Probe.dll'),freeze=None if dev else sha(out/'freeze.json'))
        put(d/'intent.json',intent)
        staged=None
        def progress(age):
            nonlocal staged
            if staged is not None:return
            need(age<179,'cold load timeout')
            f=cap/'events.jsonl'
            if f.exists() and b'"kind":"stage",' in f.read_bytes():staged=age
        limit=180 if dev else deadline-time.monotonic()-5
        need(limit>1,'time budget')
        with (w/'private.log').open('xb') as log:
            entered=True
            watch=supervise(cmd,exe,g,env,log,limit,progress,record=journal(d/'boundary.jsonl'))
        watch.update(began=began,staged=staged,trust=sha(g/'Data/approvedassemblies.xml'))
        for f in sorted(cap.glob('*.jsonl')):
            need(f.stem in 'actions closure events positions ranks route_inputs runtime senses starts switches'.split(),'channel')
            shutil.copyfile(f,d/f.name)
        events=cap/'events.jsonl'
        logs=[json.loads(s) for s in events.read_bytes().splitlines() if s.endswith(b'}')] if events.exists() else []
        watch['worlds']=max([x['worlds'] for x in logs]+[0])
        watch['fatal']=next((r['data'] for r in logs if r['kind']=='fault'),None)
        if watch['exit']!=0:
            print('exit',watch['exit'],watch['fault'],watch['fatal'],flush=True)
        need(watch['gone'] and not watch['fault'] and watch['elapsed']<=limit and
             watch['trust']==read(out/'source.json')['base']['trust'] and (not dev or watch['worlds']<=300),'isolation or resource limit')
        need(not watch['fatal'] or watch['fatal']['detail'] not in ('deadline','world gate','isolation','roster identity'),'engine guard')
    finally:
        # Preserve the first-error journal and captured prefix even if supervision fails.
        for f in (cap/'events.jsonl',cap/'runtime.jsonl'):
            if f.is_file() and not (d/f.name).exists():shutil.copyfile(f,d/f.name)
        if not entered or watch and watch.get('gone') and watch['waitPid']==watch['pid']:
            shutil.rmtree(w)
        if watch is not None:
            watch.update(removedAt=time.monotonic(),deleted=not w.exists())
            put(d/'watch.json',watch)
    need(watch['deleted'] and absent(watch['pid']),'reclaim')
    if dev and watch['exit']!=0:
        print('development stop',key)
        return
    verify_watch(watch,exe)
    result=receipt(out,key)
    (d/'receipt.json').write_bytes(result)
    summary=json.loads(result)
    print(key,watch['pid'],watch['worlds'],summary['states']['quality'],summary['choices']['counts'],flush=True)
    return watch['pid']

def main(t,command,args):
    out=t/'evidence'
    if command=='bind':
        need(len(args)==3,'bind RELEASE SHA256 POLICY')
        return bind(t,HERE/args[0],args[1],HERE/args[2])
    if command=='freeze':return freeze(t,HERE/'policy.json' if not args else HERE/args[0])
    prereq(t)
    if command=='dev':
        need(not (out/'freeze.json').exists() and len(list(out.glob('dev-*')))<4,'development closed')
        configure(t,HERE/'policy.json' if len(args)==1 else HERE/args[1])
        return launch(t,int(args[0]),True)
    need(command in ('batch','one') and len(args)==(1 if command=='batch' else 2),'batch HASH | one HASH SEED')
    check_freeze(t,args[0])
    if 'parent' in read(out/'freeze.json'):need(command=='one','single invocation only')
    seeds=[27255,27262] if command=='batch' else [int(args[1])]
    need(all(k in (27255,27262) for k in seeds),'fixture')
    start=time.monotonic()
    with (out/'plan.json').open('x') as f:json.dump(dict(seeds=seeds,start=start,freeze=args[0]),f)
    pids=[]
    for seed in seeds:
        check_freeze(t,args[0])
        need(all(absent(pid) for pid in pids) and all(not (t/str(x)).exists() for x in seeds),'prior game')
        pids.append(launch(t,seed,False,start+900))
    need(all(absent(pid) for pid in pids) and len(set(pids))==len(pids),'end pids')
    baseline=n.baseline()
    put(out/'finish.json',dict(end=time.monotonic(),gone=sorted(pids),baseline=baseline))
    result=receipt(out)
    (out/'receipt.json').write_bytes(result)
    print(json.loads(result)['status'],sha(out/'receipt.json'))

if __name__=='__main__':
    t=root(sys.argv[1])
    try:main(t,sys.argv[2],sys.argv[3:])
    except BaseException as e:
        out=t/'evidence'
        if out.exists() and not (out/'STOP').exists() and not (out/'receipt.json').exists():
            put(out/'STOP',dict(command=sys.argv[2],error=type(e).__name__,reason=str(e)[:350]))
        raise
