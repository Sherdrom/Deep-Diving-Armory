"""Only two clean Roslyn builds. The only runnable type here is Fixture.dll."""
import os
import shutil
import subprocess
import sys
import time
sys.path.insert(0,str(__import__('pathlib').Path(__file__).resolve().parent))
from project134 import *


def env(t):
    return dict(HOME=str(t),PATH='/usr/bin:/bin',TMPDIR=str(t)+'/',DOTNET_PROCESSOR_COUNT='1',
        DOTNET_EnableDiagnostics='0',DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_NOLOGO='1',
        DOTNET_CLI_HOME=str(t),DOTNET_gcServer='0',DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1',
        DOTNET_GENERATE_ASPNET_CERTIFICATE='false')


def put(p,x):
    with p.open('xb') as f:
        f.write(enc(x))
        f.flush()
        os.fsync(f.fileno())


def build(t):
    d=t/'evidence'
    d.mkdir(mode=0o700)
    prod,unit,fields,plans,ref,decoder=project()
    original=json.loads(ref['build.json'])
    dotnet=Path(shutil.which('dotnet')).resolve()
    csc=sorted(dotnet.parent.glob('sdk/11.*/Roslyn/bincore/csc.dll'))[-1]
    refs=sorted((Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0').glob('*.dll'))
    compiler=sha(csc.read_bytes())
    framework=key({f.name:sha(f.read_bytes()) for f in refs})
    need(compiler==original['compiler'] and framework==original['reference'] and len(refs)>100,'compiler drift')
    game=Path.cwd().resolve().parents[1]
    copies=t/'refs'
    copies.mkdir()
    for k,r in original['metadata'].items():
        if k in ('Probe.dll',DDA):continue
        shutil.copyfile(game/k,copies/k)
        need(sha((copies/k).read_bytes())==r['sha'],'PE pin '+k)
    need(len(pins(copies))==5,'reference count')
    summary=dict(compiler=compiler,reference=framework,refs=pins(copies),registered={},metadata=original['metadata'],
                 host=original['host'],observer=original['observer'])
    for name,files in [('Probe',prod),('Fixture',unit)]:
        work=t/name
        work.mkdir(mode=0o700)
        for k,v in files.items():(work/k).write_bytes(v.encode())
        libraries=refs+(sorted(copies.glob('*.dll')) if name=='Probe' else [])
        argv=[dotnet,csc,'-nologo','-noconfig','-nostdlib+','-optimize+','-deterministic+','-langversion:latest',
              '-nullable:annotations','-target:exe','-parallel-','-out:'+name+'.dll','-pathmap:'+str(work)+'=/__134',
              *['-r:'+str(x) for x in libraries],*sorted(files)]
        put(d/(name+'.build'),dict(sources=pins(work),references=len(libraries),options=argv[2:11]))
        r=subprocess.run(argv,cwd=work,env=env(work),timeout=60,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        (t/(name+'.build.log')).write_bytes(r.stdout)
        need(r.returncode==0,name+' compilation')
        image=images((work/(name+'.dll')).read_bytes(),name,decoder)
        if name=='Probe':
            summary.update(registered={k:sha(v.encode()) for k,v in files.items()},entry=image['sha'])
            summary['metadata']['Probe.dll'].update({k:v for k,v in image.items() if k!='fields'})
        else:
            summary['fixture']=image
            put(work/'Fixture.runtimeconfig.json',dict(runtimeOptions=dict(tfm='net8.0',
                 framework=dict(name='Microsoft.NETCore.App',version='11.0.0'))))
    put(d/'build.json',summary)
    put(d/'coverage.json',fields)
    for k,x in plans.items():put(d/(k+'.json'),x)


MODES=['strong','shadow','stale','cut','empty']


def collect(t):
    d=t/'evidence'
    b=json.loads((d/'build.json').read_bytes())
    w=t/'Fixture'
    image=w/'Fixture.dll'
    need([k.name for k in w.glob('*.dll')]==['Fixture.dll'] and sha(image.read_bytes())==b['fixture']['sha'],'pure fixture')
    put(d/'trial.lock',dict(build=sha((d/'build.json').read_bytes()),order=MODES,
        cases=5,host=False,runs=0,limits=[150000,1000000,56,3,32],sources=pins(HERE)))
    for name in MODES:
        start=time.monotonic_ns()
        with (d/(name+'.jsonl')).open('xb') as out,(t/(name+'.err')).open('xb') as err:
            r=subprocess.run([Path(shutil.which('dotnet')).resolve(),image,name],env=env(w),cwd=w,
                             timeout=20,stdout=out,stderr=err)
        put(d/(name+'.lock'),dict(start=start,stop=time.monotonic_ns(),code=r.returncode,
            image=b['fixture']['sha'],stream=sha((d/(name+'.jsonl')).read_bytes())))
        need(not r.returncode,'fixture '+name)


if __name__=='__main__':
    t=Path(sys.argv[2]).resolve()
    need(t.parent==Path('/private/tmp') and t.name.startswith('dda-offline134.'),'private scratch')
    try:
        {'build':build,'collect':collect}[sys.argv[1]](t)
    except Exception as exc:
        if not (t/'first.json').exists():put(t/'first.json',dict(stage=sys.argv[1],error=type(exc).__name__,detail=str(exc)[:128]))
        raise
