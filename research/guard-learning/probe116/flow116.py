"""Run only the .NET BCL fixture, using the unchanged 115 monitor, never the game tree."""
import sys,os,json,shutil,hashlib
from pathlib import Path
from types import SimpleNamespace

def run(t,p,tag):
    sys.path.insert(0,str(p/'source'))
    import plan116 as plan,port116
    b=plan.bind(p,True)
    import verify115 as v,monitor115 as mon
    from reader114 import need,sha,read,encode,rows
    def put(path,obj):
        with path.open('xb') as f:f.write(encode(obj))
    gate=read(t/'report/freeze.json')
    for k,h in gate['cases'][tag].items():need(sha(p/k)==h,k)
    need(not (p/'fixture').exists() and sha(t/'bin/observe.dylib')==gate['observer'],'fresh')
    w=t/('work-'+tag)
    g=w/'game'
    cap=w/'capture'
    shutil.copytree(t/'bcl',g)
    cap.mkdir()
    need({f.name:sha(f) for f in g.iterdir()}==gate['bcl'] and
         not any((g/k).exists() for k in ('Probe','Probe.dll','DedicatedServer.dll','BarotraumaCore.dll','LocalMods','Content')),'fixture directory')
    staging=w/'incoming'
    staging.mkdir()
    for name in ('jobs.json','source.json'):shutil.copyfile(t/'evidence'/name,staging/name)
    port116.stage(t/'report/inputs'/tag,staging,gate['cases'][tag]['plan.json'],fixture=True)
    for name in port116.INPUTS:
        need(sha(staging/name)==sha(p/name),'staged '+name)
        shutil.copyfile(staging/name,g/name)
    shutil.rmtree(staging)
    for name in ('original.json','script.json'):shutil.copyfile(p/name,g/name)
    for f in (p/'stimulus').glob('*.jsonl'):shutil.copyfile(f,cap/f.name)
    d=p/'fixture'
    d.mkdir()
    sb=d/'policy.sb'
    shutil.copyfile(p/'sandbox.sb',sb)
    cmd=['/usr/bin/sandbox-exec','-f',str(sb),str(g/'Flow116'),'formal']
    env=dict(PATH='/usr/bin:/bin',HOME=str(w),CFFIXED_USER_HOME=str(w),TMPDIR=str(w)+'/',DOTNET_EnableDiagnostics='0',
        DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_NOLOGO='1',POLICY_SHA256=b.model,
        N8_RESEARCH_OUTPUT=str(cap),CHECK116='1' if tag=='clock' else '0')
    job,=read(p/'jobs.json')
    frozen=read(p/'freeze.json')
    inspect=mon.inspector(t/'bin/observe.dylib')
    began=mon.now()
    put(d/'intent.json',dict(key=d.name,fixture=True,dev=False,job=job,exe=cmd[3],profile=sha(sb),behaviorPlan=b.pin,
        entry=sha(g/'Flow116.dll'),policy=b.model,freeze=sha(p/'freeze.json'),began=began))
    def stage():
        f=cap/'events.jsonl'
        return f.exists() and b'"kind":"stage",' in f.read_bytes()
    status=mon.supervise(cmd,env,g,d,inspect,began+30,stage,test='testflow')
    status.update(fixture=True,began=began,trust=frozen['base']['trust'])
    try:
        for f in cap.glob('*.jsonl'):shutil.copyfile(f,d/f.name)
        if (g/'checks.json').exists():shutil.copyfile(g/'checks.json',d/'checks.json')
    finally:
        if status['gone'] and status.get('waitPid')==status['pid']:
            shutil.rmtree(w)
            status.update(removedAt=mon.now(),deleted=not w.exists())
        if not status['fault']:status['worlds']=rows(d/'events.jsonl')[-1]['worlds']
        put(d/'watch.json',status)
    need(status['gone'] and status['deleted'] and not status['fault'],'fixture '+status['fault'])
    put(p/'finish.json',dict(pid=status['pid'],absent=inspect(status['pid']),end=mon.now(),baseline=frozen['base'],deleted=True))
    receipt=v.issue(p,True)
    need(receipt==v.accept(p,True) and receipt['status']=='FIXTURE_ONLY','release')
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from review116 import rejects,verify
    if tag=='clock':
        put(p/'rejections.json',rejects(p,v,b,plan,read(p/'episode.json'),rows(d/'events.jsonl')))
    verify(p,tag,v,plan)
    print(tag,b.step,b.cursor,receipt['decoded'],flush=True)

if __name__=='__main__':
    need_path=Path(sys.argv[1])
    if not sys.flags.isolated or not sys.dont_write_bytecode or not __debug__ or sys.argv[2] not in ('eight','nine','clock','reload'):
        raise SystemExit('offline only')
    run(need_path,need_path/'report'/sys.argv[2],sys.argv[2])
