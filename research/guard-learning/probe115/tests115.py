"""No-engine integration. The child directory contains only the .NET runtime and a synthetic program."""
import shutil,sys,os,copy,traceback
from types import FunctionType
from pathlib import Path
from build115 import root,check,pin,base,put,read,sha,hashes,need,TEST,MODEL,STATE
import verify115 as v
import monitor115 as mon
import fixture,package,head

MODES=('testflow','testzero','early','pipe','withhold','hang')

def runtime_only(t,g,mode):
    tree=t/'tree'
    deps=read(tree/'Probe.deps.json')
    target=deps['runtimeTarget']['name']
    entries=deps['targets'][target]
    k,=[k for k in entries if k.startswith('runtimepack.Microsoft.NETCore.App.Runtime.osx-x64/')]
    runtime=entries[k]
    for key in ('runtime','native'):
        for name in runtime[key]:
            if name=='createdump':continue
            need(Path(name).name==name and name.endswith(('.dll','.dylib')),'runtime paths')
            shutil.copyfile(tree/name,g/name)
    put(g/'Probe.deps.json',dict(runtimeTarget=deps['runtimeTarget'],compilationOptions={},
        targets={target:{k:runtime,'Probe/1.0.0':dict(runtime={'Probe.dll':{}})}},
        libraries={i:deps['libraries'][i] for i in [k,'Probe/1.0.0']}))
    shutil.copyfile(tree/'Probe.runtimeconfig.json',g/'Probe.runtimeconfig.json')
    shutil.copyfile(t/'bin/Flow.dll',g/'Probe.dll')
    shutil.copy2(t/'bin/Negative' if mode in ('early','hang') else tree/'Probe',g/'Probe')
    need(not any((g/f).exists() for f in ('DedicatedServer.dll','BarotraumaCore.dll','LocalMods','Content')),'engine excluded')

def script(p,g,cap,job,empty):
    def bind(fn):
        return FunctionType(fn.__code__,dict(vars(fixture),TEST=TEST,EXE=str(g/'Probe')))
    obj=bind(fixture.script)(p,job)
    obj['boot']['entry']=sha(g/'Probe.dll')
    obj['frames']=[f for f in obj['frames'] if f['kind']!='endpoint' and not(empty and f['kind']=='request')]
    guesses=[]
    for f in obj['frames']:
        if f['kind']=='content':
            for row in f['data']['mods']:row['path']=str(g/Path(row['path']).relative_to('/fixture-only-112/game'))
        if f['kind'] in ('motion','sample'):f['data']={}
        if f['kind']=='request':
            # Construct a synthetic callback tape independently before the C# receipt exists.
            data=f['data']
            legal=data['context']['legal']
            vals=[x['values'] for x in data['packet']['rows']]
            _,pr,best,_=head.forward(read(p/'policy.json'),vals,[True]*len(vals))
            idx,_=head.pick(pr,best,head.unit('sample',160+len(guesses)))
            guesses.append(dict(kind='neural',data=dict(target=legal[idx] if legal else 0)))
    put(p/'script.json',obj)
    shutil.copyfile(p/'script.json',g/'script.json')
    if empty:
        def row(i,t,k,**data):return dict(episode=TEST,ordinal=i,frame=t,channel=k,data=dict(episode=TEST,**data))
        raw=[row(1,0,'starts',ids=fixture.IDS[:2],initial=read(p/'reference.json')[0]['initial']),
             row(2,30,'closure',end=30,sampled=30,counts=dict(h0=0,h1=0),lost=False,fallbacks=0),
             row(3,30,'senses'),row(4,30,'positions')]
    else:raw=bind(fixture.runtime)(p,guesses)
    fixture.journal(cap/'runtime.jsonl',raw)
    for k in 'starts route_inputs ranks actions switches closure senses positions'.split():
        fixture.journal(cap/(k+'.jsonl'),[x['data'] for x in raw if x['channel']==k])

def process(t,mode):
    need(mode in MODES and not (t/'evidence/freeze.json').exists(),'test only')
    p=t/('case-'+mode)
    shutil.copytree(t/'evidence',p)
    w=t/('work-'+mode)
    g=w/'game'
    cap=w/'capture'
    g.mkdir(parents=True)
    cap.mkdir()
    runtime_only(t,g,mode)
    put(p/'engine.json',{**read(p/'engine.json'),'Probe.dll':sha(g/'Probe.dll'),'Probe':sha(g/'Probe')})
    job=dict(read(p/'jobs.json')[0],episode=TEST)
    put(p/'jobs.json',[job])
    for k in ('policy.json','original.json','state.json','jobs.json'):shutil.copyfile(p/k,g/k)
    script(p,g,cap,job,mode!='testflow')
    sb=p/'sandbox.sb'
    sb.write_text(base.sandbox(w))
    baseline=read(p/'source.json')['base']
    put(p/'freeze.json',dict(files=hashes(p),fixture=True,exe=str(g/'Probe'),entry=sha(g/'Probe.dll'),seed=27255,
        model=MODEL,state=STATE,cursor=160,sandbox=sha(sb),base=baseline))
    d=p/'fixture'
    d.mkdir()
    shutil.copyfile(sb,d/'policy.sb')
    env=dict(PATH='/usr/bin:/bin',HOME=str(w),CFFIXED_USER_HOME=str(w),TMPDIR=str(w)+'/',DOTNET_EnableDiagnostics='0',
        DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_NOLOGO='1',POLICY_SHA256=MODEL,N8_RESEARCH_OUTPUT=str(cap))
    if mode in ('early','hang'):env[mode.upper()]='1'
    inspect=mon.inspector(t/'bin/observe.dylib')
    cmd=['/usr/bin/sandbox-exec','-f',str(d/'policy.sb'),str(g/'Probe'),'formal']
    began=mon.now()
    put(d/'intent.json',dict(key=d.name,fixture=True,dev=False,job=job,exe=str(g/'Probe'),profile=sha(sb),
        entry=sha(g/'Probe.dll'),policy=MODEL,freeze=sha(p/'freeze.json'),began=began))
    def stage():
        f=cap/'events.jsonl'
        return f.exists() and b'"kind":"stage",' in f.read_bytes()
    status=mon.supervise(cmd,env,g,d,inspect,began+(6 if mode=='withhold' else 16),stage,test=mode)
    status.update(fixture=True,began=began,trust=baseline['trust'])
    for f in cap.glob('*.jsonl'):shutil.copyfile(f,d/f.name)
    if status['gone'] and status.get('waitPid')==status['pid']:
        shutil.rmtree(w)
        status.update(removedAt=mon.now(),deleted=not w.exists())
    put(d/'watch.json',status)
    need(status['gone'] and status['deleted'],'fixture cleanup')
    put(p/'finish.json',dict(pid=status['pid'],absent=inspect(status['pid']),end=mon.now(),baseline=baseline,deleted=True))
    print(mode,status.get('exit'),status['fault'],len(status['samples']),flush=True)
    if mode not in MODES[:2]:return v.failed(d,mode)
    need(not status['fault'],'positive handoff')
    status['worlds']=v.rows(d/'events.jsonl')[-1]['worlds']
    put(d/'watch.json',status)
    report=v.issue(p,True)
    need(report==v.accept(p,True) and report['status']=='FIXTURE_ONLY' and report['authorized'] is False and
         report['decoded']['draws']==(10 if mode=='testflow' else 0) and report['result']['states']['removed'][0]['delay']==7,
         'full fixture release')
    return sha(p/'receipt.json')

def mutate(p):
    d=p/'fixture'
    w=read(d/'watch.json')
    exe=read(d/'intent.json')['exe']
    summary=v.tail(d,TEST,w['pid'],True)
    original=v.rows(d/'handoff.jsonl')
    result={}
    def reject(k,change):
        tape=copy.deepcopy(original)
        watch=copy.deepcopy(w)
        change(tape,watch)
        try:v.handoff(watch,exe,TEST,summary,tape)
        except ValueError as e:result[k]=str(e)
        else:raise ValueError('admitted '+k)
    for j,key in enumerate(['pid','ppid','game','nonce','time','cold','hard','events','runtime','return']):
        reject(key,lambda a,b:a[1]['data'].__setitem__(j,'-1'))
    for k,value in [('code',-101),('birth',1),('ip',1),('children',1),('exe','foreign')]:
        def change(a,b):
            a[3]['data']['sample'][k]=value
            b['samples'][-1][k]=value
        reject('last '+k,change)
    reject('missing release',lambda a,b:a.pop(4))
    reject('duplicate',lambda a,b:a.insert(1,a[1]))
    reject('order',lambda a,b:a.insert(1,a.pop(4)))
    reject('late',lambda a,b:a[4]['data'].update(at=b['hard']))
    reject('wrong wait',lambda a,b:b.update(waitPid=0))
    reject('early ack',lambda a,b:a[5]['data'].__setitem__(4,a[1]['data'][4]))
    reject('bad tail',lambda a,b:a[2]['data']['summary'].update(done=0))
    return result

def run(t):
    p=t/'evidence'
    check(t)
    need(not any((p/k).exists() for k in ('freeze.json','precheck.json','27255')) and not (t/'case-testflow').exists(),'fresh tests')
    pin(t)
    source=hashes(p)
    outcomes=[process(t,k) for k in MODES]
    negative=mutate(t/'case-testflow')
    packs=[]
    for k in MODES[:2]:
        f=t/('case-'+k)
        out=t/(k+'.zip')
        package.pack(f,out,fixture=True)
        seconds=package.check(out,t/('detached-'+k),fixture=True)
        packs.append(dict(archive=sha(out),seconds=seconds))
        shutil.copytree(f,p/k)
    for k in MODES[2:]:shutil.copytree(t/('case-'+k)/'fixture',p/'faults'/k)
    report=dict(source=source,entry=sha(t/'tree/Probe.dll'),host=sha(t/'tree/Probe'),binaries=hashes(t/'bin'),
        fixtureAssembly=sha(t/'bin/Flow.dll'),verified=True,receipts=outcomes[:2],faults=outcomes[2:],negative=negative,
        packages=packs,groups=10+1+len(negative)+4+2,children=len(MODES)+2,priorSafety='112 only rechecked',native=0)
    need(report['groups']<=40 and report['children']<=10,'test budget')
    put(p/'precheck.json',report)
    print(report['groups'],report['children'],outcomes,flush=True)

if __name__=='__main__':
    t=root(sys.argv[1])
    try:run(t)
    except BaseException:
        (t/'precheck-failure.txt').write_text(traceback.format_exc())
        raise
