"""Offline build. No entry here invokes a native host."""
import hashlib,json,os,shutil,sys,subprocess,time
from pathlib import Path
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
ARCH=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
PACKS={'130':('probe130-offline-20261215-kPeVX1lx','d53fd7f1598ad599a62cb6624cdaace836a98e4b034e310ded3d4bebcce85cd7'),
 '122':('probe122-partial-20261214-X4obQemM','b74b41947fc56cfdcfc7c596178222274d44c657a4dbaae46eaf75735962da43'),
 '127':('probe127-pass-20261214-STuXVHZe','8d361a062e0473775ff3c467cf17fbbbd6a0f42abec0fec49218c6bd2c4b1331')}
def need(ok,why):
    if not ok:raise ValueError(why)
def encode(x):return (json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def pin(p):return sha(p.read_bytes())
def key(x):return sha(encode(x))
def read(p):return json.loads(p.read_bytes())
def write(p,x):
    with p.open('xb') as f:f.write(encode(x))
def copy(a,b):
    b.parent.mkdir(exist_ok=True,parents=True)
    shutil.copyfile(a,b)
def inputs(t):
    for k,(name,h) in PACKS.items():
        z=ARCH/(name+'.zip')
        need(pin(z)==h,k+' archive')
        with ZipFile(z) as f:
            for member in f.namelist():
                if member.startswith(('evidence/source/','evidence/code/','evidence/history/')) or member in (
                    'evidence/receipt.json','evidence/deployment.json','evidence/proposed.json','evidence/native/jobs.json',
                    'evidence/source.json','evidence/engine.json','evidence/build.json'):
                    if not member.endswith('/'):need((t/k/member).read_bytes()==f.read(member),member)
    return [t/k/'evidence' for k in PACKS]

def stage(t):
    b,a,_=inputs(t)
    sys.path.insert(0,str(HERE.parent/'probe109'))
    import prepare as old
    old.prior()
    lib=old.stage
    def adapter(src):
        old.bridge(t,src)
        return (a/'source/ChoiceBridge.cs').read_text()
    lib.adapter=adapter
    args=lib.b.arguments
    lib.b.arguments=lambda src:[*args(src),f'-p:PathMap={src}=/__DDAProbe109/compile']
    start=time.monotonic()
    lib.prepare(t)
    p=t/'evidence'
    g=t/'tree'
    info=read(p/'source.json')
    prev=read(a/'source.json')
    need(all(info[k]==prev[k] for k in ('dda','tree','adapter','reference','receipt')),'107/122 drift')
    need(info['base']==lib.n.baseline(),'source changed')
    job,=[v for v in read(p/'jobs.json') if v['seed']==27255]
    template=read(b/'deployment.json')['processes'][0]['deploy'][0]
    need(dict(job,episode=template['episode'],lifeRule='n8-single-life/1')==template,'template')
    for d in (g,p):(d/'jobs.json').unlink()
    e=read(p/'engine.json')
    del e['jobs.json']
    prior=read(a/'engine.json')
    diff=sorted(k for k in set(prior)|set(e) if prior.get(k)!=e.get(k))
    need(set(diff)<={'Probe','Probe.dll','serversettings.xml'},'private differences '+str(diff))
    write(t/'staged.json',dict(diff=diff,seconds=time.monotonic()-start,engine=e,source=info))
    print('staged',info['dda'],diff)


def stage_sources(t):
    from project import sources
    b,a,m=inputs(t)
    d=t/'pending'
    s=d/'source'
    s.mkdir(parents=True,exist_ok=True)
    def put(name,raw):
        data=sources(name,raw)
        if name.endswith('.py'):compile(data,name,'exec')
        (s/name).write_text(data)
    for k in ('history/reference.json','history/plan.json','history/jobs.json','proposed.json','deployment.json'):
        copy(b/k,d/k)
    for k in ('contract.py','journal.py','life.py','judge107.py','verify115.py','audit122.py','decode.py',
              'route-v6.json','Resident.cs','Life.cs','Binding.cs','NativeCatalog.cs','Identity.cs'):
        if k!='Identity.cs':copy(b/'source'/k,s/k)
    for k in ('Cycle.cs','Paths.cs','Cleanup.cs','Entry.cs','Identity.cs'):put(k,(b/'source'/k).read_text())
    put('boundary.py',(b/'code/boundary.py').read_text())
    put('spec122.py',(b/'code/native130.py').read_text())
    # Only the pure plan function is needed for recomputing the native template.
    code=(b/'code/make.py').read_text()
    put('make.py','from contract import key,read,need,sha\n'+code[code.index('def plan('):code.index('def build(')])
    for k in ('host.c','host115.c'):copy(a/'source'/k,s/k)
    for k in ('observer.c','macos_pressure.py'):copy(m/'source'/k,s/k)
    for k in ('meter.py','supervise.py'):put(k,(m/'source'/k).read_text())
    text=(a/'source/watch.py').read_text()
    put('watch.py',text[:text.index('def inspector(')]+text[text.index('def live('):text.index('def supervise(')])
    copy(HERE/'rules.py',s/'rules.py')
    sys.path.insert(0,str(s))
    import rules
    items=rules.descriptors(d)
    (s/'Trust.cs').write_text(rules.trust(items))
    for k,v in items.items():
        f=d/'plans'/k
        f.mkdir(parents=True,exist_ok=True)
        for a1,x in v.items():(f/(a1+'.json')).write_bytes(encode(x))
    return b,a,m


def compile_all(t):
    b,a,m=stage_sources(t)
    d=t/'pending'
    s=d/'source'
    g=t/'tree'
    test=t/'test-source'
    test.mkdir(exist_ok=True)
    out=t/'bcl'
    out.mkdir(exist_ok=True)
    (t/'bin').mkdir(exist_ok=True)
    dotnet=Path(shutil.which('dotnet')).resolve()
    sdk=sorted(dotnet.parent.glob('sdk/11.*/Roslyn/bincore/csc.dll'))[-1]
    refs=sorted((Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0').glob('*.dll'))
    need(len(refs)>100,'references')
    env=dict(HOME=str(test),PATH='/usr/bin:/bin',DOTNET_EnableDiagnostics='0',DOTNET_PROCESSOR_COUNT='1',
             DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_CLI_HOME=str(test),TMPDIR=str(test)+'/')
    def cs(target,files,extra=(),kind='exe'):
        subprocess.run([dotnet,sdk,'-nologo','-noconfig','-nostdlib+','-optimize+','-deterministic+',
          '-langversion:latest','-nullable:annotations','-target:'+kind,'-out:'+str(target),'-parallel-',
          '-pathmap:'+str(t)+'=/__131',*['-r:'+str(f) for f in refs],*extra,*files],cwd=t,timeout=60,env=env,check=True)
    original=read(t/'staged.json')
    e=original['engine']
    common=[s/(x+'.cs') for x in ('Resident','Life','Binding','Identity','Cycle','Paths')]
    prod=common+[s/(x+'.cs') for x in ('Entry','Cleanup','NativeCatalog','Trust')]
    libraries=['DedicatedServer','BarotraumaCore','Farseer.NetStandard','XNATypes','Lidgren.NetStandard']
    cs(g/'Probe.dll',prod,['-r:'+str(g/(x+'.dll')) for x in libraries])
    def clang(*args):
        subprocess.run(['clang','-std=c11','-D_DARWIN_C_SOURCE','-O2','-Wall','-Werror',*args],
            check=True,cwd=t,timeout=40)
    clang('-arch','x86_64','-I',s,s/'host115.c','-o',g/'Probe')
    clang('-dynamiclib',s/'observer.c','-o',t/'bin/observe.dylib')
    e.update({'Probe':pin(g/'Probe'),'Probe.dll':pin(g/'Probe.dll')})
    need(e['Probe']==read(a/'engine.json')['Probe'],'host drift')
    cs(test/'Index.dll',[HERE/'Index.cs'])
    write_config=dict(runtimeOptions=dict(tfm='net11.0',framework=dict(name='Microsoft.NETCore.App',version='11.0.0')))
    (test/'Index.runtimeconfig.json').write_bytes(encode(write_config))
    images=['Probe.dll']+[x+'.dll' for x in libraries]+[x for x in e if x.endswith('/Mac/Server/Deep-Diving-ArmoryServer.dll')]
    rows=subprocess.check_output([dotnet,test/'Index.dll',*[g/x for x in images]],env=env,cwd=t,timeout=15).splitlines()
    need(len(rows)==7,'PE set')
    catalog={x:dict(json.loads(v),sha=e[x]) for x,v in zip(images,rows)}
    (d/'engine.json').write_bytes(encode(e))
    (d/'source.json').write_bytes(encode(original['source']))
    (d/'build.json').write_bytes(encode(dict(archives=PACKS,metadata=catalog,host=e['Probe'],entry=e['Probe.dll'],
        registered={p.name:pin(p) for p in prod},engine=key(e),observer=pin(t/'bin/observe.dylib'),
        compiler=pin(sdk),reference=key({p.name:pin(p) for p in refs}),stageSeconds=original['seconds'])))
    # Separate BCL directory and minimal self-contained runtime. No library from the game is referenced.
    seam=read(a/'build.json')['inherited']
    for k in ['Exercise.cs','WorldTypes.cs','ChoiceBridge.cs','Trust.cs','Twin.cs',*seam]:
        copy(b/'source'/k,test/k)
    flow=(b/'source/Flow.cs').read_text()
    flow=flow[:flow.index('        var nonce=Environment.GetEnvironmentVariable("CHALLENGE");')]+'    }\n}\n'
    (test/'Flow.cs').write_text(flow)
    for label in ('a','b'):
        (out/label).mkdir(exist_ok=True)
        cs(out/label/'Twin.dll',[test/'Twin.cs'],['-define:OTHER_BUILD'] if label=='b' else [],'library')
    cs(out/'Flow.dll',common+[test/k for k in ['Exercise.cs','WorldTypes.cs','ChoiceBridge.cs','Trust.cs','Flow.cs',*seam]],
        ['-resource:'+str(s/'route-v6.json')+',DDA.HunterPatrolWeights'])
    (test/'host.c').write_text((s/'host.c').read_text().replace('./Probe','./Flow'))
    copy(s/'host115.c',test/'host115.c')
    clang('-arch','x86_64','-I',test,test/'host115.c','-o',out/'Flow')
    deps=read(g/'Probe.deps.json')
    target=deps['runtimeTarget']['name']
    packs=deps['targets'][target]
    k,=[x for x in packs if x.startswith('runtimepack.Microsoft.NETCore.App.Runtime.osx-x64/')]
    for group in ('runtime','native'):
        for name in packs[k][group]:
            if name=='createdump':continue
            need(Path(name).name==name and name.endswith(('.dll','.dylib')),'runtime')
            copy(g/name,out/name)
    (out/'Flow.deps.json').write_bytes(encode(dict(runtimeTarget=deps['runtimeTarget'],compilationOptions={},
        targets={target:{k:packs[k],'Flow/1.0.0':dict(runtime={'Flow.dll':{}})}},
        libraries={k:deps['libraries'][k],'Flow/1.0.0':deps['libraries']['Probe/1.0.0']})))
    copy(g/'Probe.runtimeconfig.json',out/'Flow.runtimeconfig.json')
    print('entry',e['Probe.dll'],'host',e['Probe'],'bcl',pin(out/'Flow.dll'))


if __name__=='__main__':
    t=Path(sys.argv[1])
    need(t==t.resolve() and t.parent==Path('/private/tmp') and t.name.startswith('dda-probe131.') and
        t.stat().st_uid==os.getuid() and t.stat().st_mode&0o077==0 and not (t/'pending/request.json').exists(),'scratch')
    if sys.argv[2]=='stage':stage(t)
    elif sys.argv[2]=='compile':compile_all(t)
    else:raise ValueError('offline build only')
