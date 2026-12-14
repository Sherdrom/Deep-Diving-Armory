"""Offline only. One full private build, with a distinct, engine-free Flow116 binary."""
import json,shutil,sys,subprocess,os,re
from pathlib import Path
from zipfile import ZipFile
from plan116 import TESTS,bind,plan,digest,encode,need,sha as hashbytes
from adapt116 import generate,once
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'probe115'))
import build115 as prev
from build115 import m,base,put,read,sha,hashes
A='probe115-pass-20261214-JN9StBSI'
L='policy110-20261214-8FdRtjJx'
PACKS={A:'01ff56c8ddd7d17f8afac54f7c311026efbbe1daf4da46971f79e6b8bef1fa75',
       L:'0db9e89df6bbcd409c725f043dbf2bb243964b6686278937e2584d7c5e7c7996',m.F:m.ARCHIVES[m.F]}
FILES='plan116.py Session116.cs Checks116.cs adapt116.py build116.py flow116.py review116.py suite116.py CONTRACT.md'.split()
CASES=('eight','nine','clock','reload')

def root(s):
    t=Path(s)
    need(t.resolve()==t and t.parent==Path('/private/tmp') and re.fullmatch(r'dda-p116\.[A-Za-z0-9]{8}',t.name)
         and t.stat().st_uid==os.getuid() and not t.stat().st_mode&0o077,'private')
    return t

def prepare(t):
    for k,h in PACKS.items():need(sha(base.ARCH/(k+'.zip'))==h,k)
    for name in (m.D,m.F):
        with ZipFile(base.ARCH/(name+'.zip')) as z:
            for k in z.namelist():
                if k.startswith((name+'/probe111/',name+'/source/',name+'/probe113/',name+'/policy113/',name+'/small/')) or \
                   k[len(name)+1:] in ('entry.cs','life/Entry.cs','life/ChoiceBridge.cs','life/bridge113.json','scope.json'):
                    z.extract(k,t)
    # The public archive names and source files are verified before any native compilation.
    m.pinned(t)
    with ZipFile(base.ARCH/(A+'.zip')) as z:
        for k in prev.FILES:need(z.read(A+'/source/'+k)==(prev.HERE/k).read_bytes(),k)
    m.prepare(t)
    p=t/'evidence'
    old=t/A
    with ZipFile(base.ARCH/(A+'.zip')) as z:
        for f in ('entry.cs','Fixture.cs','source/verify115.py','source/monitor115.py','source/host115.c','source/observe115.c',
                  'probe111/proof.py','probe112/audit.py','probe112/fixture.py','probe112/batch.py','probe114/reader114.py'):
            need((old/f).read_bytes()==z.read(A+'/'+f),f)
    src=read(p/'source.json')
    need(src['dda']==read(old/'source.json')['dda'] and src['tree']==read(old/'source.json')['tree'],'frozen DDA')
    put(p/'source.json',dict(src,baseCommit='c8ff08d1b3e9fe2e7dde5999d25bc1bb660293be',archives={**src['archives'],**PACKS}))
    (p/'probe114').mkdir()
    generate(p,old)
    # The 115 host is built once. Flow116 only uses the system runtime and does not load Probe or any game library.
    g=t/'tree'
    cs=[p/k for k in ('probe109/Policy.cs','policy110/Residual.cs','source/Session116.cs','source/Trust116.cs','probe113/Life.cs')]
    refs=sorted((Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0').glob('*.dll'))
    engine=[g/(k+'.dll') for k in ('DedicatedServer','BarotraumaCore','Farseer.NetStandard','XNATypes','Lidgren.NetStandard')]
    def compile_cs(output,inputs,extra):
        subprocess.run([base.b.old.DOTNET,base.b.old.CSC,'-nologo','-noconfig','-nostdlib+','-optimize+',
            '-langversion:latest','-deterministic+','-target:exe','-out:'+str(output),
            *['-r:'+str(f) for f in refs],*extra,*cs,*inputs],cwd=t,check=True)
    compile_cs(g/'Probe.dll',[p/'entry.cs'],['-r:'+str(f) for f in engine])
    compile_cs(t/'bin/Flow116.dll',[p/'Fixture.cs',p/'source/Checks116.cs'],['-define:OFFLINE116'])
    inc=t/'bcl'
    inc.mkdir()
    (inc/'host.c').write_text((p/'probe108/host.c').read_text().replace('./Probe','./Flow116'))
    for args in [['-arch','x86_64','-I',p/'probe108',p/'source/host115.c','-o',g/'Probe'],
                 ['-arch','x86_64','-I',inc,p/'source/host115.c','-o',t/'bin/Flow116'],
                 ['-dynamiclib',p/'source/observe115.c','-o',t/'bin/observe.dylib']]:
        subprocess.run(['clang','-std=c11','-D_DARWIN_C_SOURCE','-O2','-Wall','-Werror',*args],cwd=t,check=True)
    files=read(p/'engine.json')
    files.update({'Probe':sha(g/'Probe'),'Probe.dll':sha(g/'Probe.dll')})
    need(files['Probe']==read(old/'engine.json')['Probe'],'115 host drift')
    put(p/'engine.json',files)
    # Produce an independent BCL-only directory for the actual .NET test child.
    deps=read(g/'Probe.deps.json')
    target=deps['runtimeTarget']['name']
    packages=deps['targets'][target]
    key,=[k for k in packages if k.startswith('runtimepack.Microsoft.NETCore.App.Runtime.osx-x64/')]
    core=packages[key]
    for group in ('runtime','native'):
        for name in core[group]:
            if name=='createdump':continue
            need(Path(name).name==name and name.endswith(('.dll','.dylib')),'runtime filename')
            shutil.copyfile(g/name,inc/name)
    put(inc/'Flow116.deps.json',dict(runtimeTarget=deps['runtimeTarget'],compilationOptions={},
        targets={target:{key:core,'Flow116/1.0.0':dict(runtime={'Flow116.dll':{}})}},
        libraries={key:deps['libraries'][key],'Flow116/1.0.0':deps['libraries']['Probe/1.0.0']}))
    shutil.copyfile(g/'Probe.runtimeconfig.json',inc/'Flow116.runtimeconfig.json')
    for k in ('Flow116','Flow116.dll'):shutil.copy2(t/'bin'/k,inc/k)
    put(t/'integration.json',dict(packs=PACKS,privateEntries=1,engineRuns=0,entry=files['Probe.dll'],
        host=files['Probe'],dda=src['dda'],bin=hashes(t/'bin'),bcl=hashes(inc),template=hashes(p),
        sources={k:sha(HERE/k) for k in ['Session116.cs','Checks116.cs','adapt116.py','plan116.py','build116.py']}))
    print('compiled',files['Probe.dll'],files['Probe'],sha(inc/'Flow116.dll'))

def inputs(t,p,key):
    tag='clock' if key=='reload' else key
    source={'eight':'110/finish.final','nine':'113/synthetic-primary','clock':'116/synthetic-clock'}[tag]
    eight=read(t/L/'primary/state-8.json')
    need(digest(eight)==read(t/L/'finish.json')['final'],'final')
    cp=eight if tag=='eight' else read(t/m.F/'primary/state.json')
    if tag=='clock':cp=dict(cp,cursor=204)
    jobs=[dict(read(p/'jobs.json')[0],episode='fixture-116-'+tag)]
    r=plan('fixture',source,jobs,cp)
    need(digest(r)==TESTS[tag],'external fixture plan')
    model=(t/L/'primary/model-8.json' if tag=='eight' else t/m.F/'primary/model.json')
    need(model.read_bytes()==encode(cp['model']),'model bytes')
    for k,obj in [('plan',r),('state',cp),('policy',cp['model']),('parent',eight),('jobs',jobs)]:
        put(p/(k+'.json'),obj)
    return r

if __name__=='__main__':
    t=root(sys.argv[1])
    need(not (t/'integration.lock').exists() and sys.dont_write_bytecode,'one integration')
    (t/'integration.lock').touch(exist_ok=False)
    prepare(t)
