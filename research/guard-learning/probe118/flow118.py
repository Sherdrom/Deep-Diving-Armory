"""Isolated Flow118 process only. The reserved R115 barrier stays active for failed loads."""
import sys,os,shutil,json,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from lineage import need,write,sha,get,encode,digest
import lineage

def run(t,top,tag,*,negative=None):
    p=top/tag
    out=top/negative if negative else p/'fixture'
    sys.path.insert(0,str(p/'source'))
    b=lineage.bind(p,True)
    import verify115 as v,monitor115 as mon
    from reader114 import read,rows
    spec=get(p/'freeze.json')
    build=get(top/'build.json')
    for k,h in spec['files'].items():need(v.sha(p/k)==h,k)
    need(not out.exists() and not any((t/'bin'/k).exists() for k in ('Probe','DedicatedServer','Probe.dll')),'only Flow118')
    need({x.name:v.sha(x) for x in (t/'bin').iterdir()}==build['binary'],'binaries')
    w=t/('work-'+tag)
    g=w/'game'
    cap=w/'capture'
    g.mkdir(parents=True)
    cap.mkdir()
    out.mkdir()
    for name in ('Flow118','Flow118.dll','Flow118.runtimeconfig.json'):shutil.copy2(t/'bin'/name,g/name)
    for name in ('jobs','script','authority','lineage','state','policy','parent','original','plan'):
        shutil.copyfile(p/(name+'.json'),g/(name+'.json'))
    for f in (p/'stimulus').glob('*.jsonl'):shutil.copyfile(f,cap/f.name)
    if negative=='bad-motion':
        obj=get(g/'lineage.json')
        obj['links'][1]['update']['oldVelocity']='a'*64
        (g/'lineage.json').write_bytes(encode(obj))
        (g/'plan.json').write_bytes(encode(dict(get(g/'plan.json'),lineage=digest(obj))))
    elif negative=='bad-policy':
        shutil.copyfile(top/'b10/policy.json',g/'policy.json')
    else:need(negative is None,'mode')
    sb=out/'policy.sb'
    shutil.copyfile(p/'sandbox.sb',sb)
    cmd=['/usr/bin/sandbox-exec','-f',str(sb),str(g/'Flow118'),'formal']
    need(cmd[3]==spec['exe'] and spec['sandbox']==v.sha(sb) and v.sha(g/'Flow118.dll')==spec['entry'],'program')
    env=dict(PATH='/usr/bin:/bin',HOME=str(w),CFFIXED_USER_HOME=str(w),TMPDIR=str(w)+'/',DOTNET_EnableDiagnostics='0',
             DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_NOLOGO='1',POLICY_SHA256=v.sha(g/'policy.json'),N8_RESEARCH_OUTPUT=str(cap))
    job,=get(p/'jobs.json')
    inspect=mon.inspector(t/'bin/observe.dylib')
    began=mon.now()
    write(out/'intent.json',dict(key=out.name,fixture=True,dev=False,job=job,exe=cmd[3],profile=v.sha(sb),behaviorPlan=b.pin,
        entry=spec['entry'],policy=env['POLICY_SHA256'],freeze=v.sha(p/'freeze.json'),began=began))
    def stage():
        f=cap/'events.jsonl'
        return f.exists() and b'"kind":"stage",' in f.read_bytes()
    wch=mon.supervise(cmd,env,g,out,inspect,began+35,stage,test='testflow')
    wch.update(fixture=True,began=began,trust=spec['base']['trust'])
    try:
        for f in cap.glob('*.jsonl'):shutil.copyfile(f,out/f.name)
        if negative:
            for name in ('plan','lineage','policy'):shutil.copyfile(g/(name+'.json'),out/(name+'.json'))
    finally:
        if wch['gone'] and wch['pid']==wch.get('waitPid'):
            shutil.rmtree(w)
            wch.update(removedAt=mon.now(),deleted=not w.exists())
        if not wch['fault']:wch['worlds']=rows(out/'events.jsonl')[-1]['worlds']
        write(out/'watch.json',wch)
    need(wch['gone'] and wch['deleted'] and inspect(wch['pid'])['code']==1,'cleanup')
    if negative:
        from review118 import verify_fault
        print(negative,verify_fault(top,negative),flush=True)
        return
    need(not wch['fault'],wch['fault'])
    write(p/'finish.json',dict(pid=wch['pid'],absent=inspect(wch['pid']),end=mon.now(),baseline=spec['base'],deleted=True))
    receipt=v.issue(p,True)
    from review118 import verify
    result=verify(p,v)
    write(p/'result.json',result)
    print(tag,result['step'],result['start'],result['choices'],flush=True)

if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,'-I -B')
    t,tag=Path(sys.argv[1]),sys.argv[2]
    need(tag in ('a10','a11','b10','reload'),'fixture scope')
    run(t,t/'evidence',tag,negative=sys.argv[3] if len(sys.argv)==4 else None)
