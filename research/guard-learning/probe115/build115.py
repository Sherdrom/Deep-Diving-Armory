"""Private offline build. Production game inputs are the unchanged 114 byte contract."""
from pathlib import Path
from zipfile import ZipFile
import os,re,sys,shutil,subprocess
HERE=Path(__file__).resolve().parent
OLD=HERE.parent/'probe114'
sys.path.insert(0,str(OLD))
import make114 as m
from make114 import read,put,sha,need,hashes,base,a,MODEL,STATE,RULE
A='probe114-stop-20261214-oggExltJ'
V='whole-audit-114V-C7g4GB8Y'
PACKS={A:'2ba88d3c034c16e5c275d28bf6f63486ccfcec4f2930a2f693b0df4f42f476b5',
       V:'9e882b1984653a091208c6de5d05036cd36342f984a92b083f9c9acb5b78f6b9'}
KEY='p115-27255-01'
TEST='fixture-only-115'
FILES='CONTRACT.md build115.py host115.c observe115.c monitor115.py verify115.py tests115.py run115.py'.split()

def root(path):
    t=Path(path)
    need(t==t.resolve() and t.parent==Path('/private/tmp') and re.fullmatch(r'dda-p115\.[A-Za-z0-9]{8}',t.name)
         and t.stat().st_uid==os.getuid() and not t.stat().st_mode&0o077,'private scratch')
    return t

def check(t):
    for k,h in PACKS.items():need(sha(base.ARCH/(k+'.zip'))==h,k)
    with ZipFile(base.ARCH/(A+'.zip')) as z:
        for k in m.FILES:need((OLD/k).read_bytes()==z.read(A+'/source/'+k),k)
    m.pinned(t)

def prepare(t):
    for name in (m.D,m.F):
        f=base.ARCH/(name+'.zip')
        need(sha(f)==m.ARCHIVES[name],'dependency')
        with ZipFile(f) as z:
            for k in z.namelist():
                if k.startswith((name+'/probe111/',name+'/source/',name+'/probe113/',name+'/policy113/',name+'/small/')) or \
                   k[len(name)+1:] in ('entry.cs','life/Entry.cs','life/ChoiceBridge.cs','life/bridge113.json','scope.json'):
                    z.extract(k,t)
    check(t)
    m.prepare(t)
    p=t/'evidence'
    (p/'probe114').mkdir()
    for k in m.FILES:shutil.copyfile(OLD/k,p/'probe114'/k)
    src=read(p/'source.json')
    with ZipFile(base.ARCH/(A+'.zip')) as z:
        import json
        old=json.loads(z.read(A+'/source.json'))
        need(all(src[k]==old[k] for k in ('tree','dda','adapter','reference','receipt','bridge')),'114 DDA drift')
        need(z.read(A+'/entry.cs').decode()==m.source(t),'entry drift')
    src.update(baseCommit='24d1545a8e0203e3566de185bb03d55b00d77f17',archives={**src['archives'],**PACKS})
    put(p/'source.json',src)
    job,=read(p/'jobs.json')
    put(p/'jobs.json',[dict(job,episode=KEY)])
    (p/'entry.cs').write_text(m.source(t))
    (p/'Fixture.cs').write_text(m.fixture_source(m.source(t)))
    engine=read(p/'engine.json')
    engine['Probe.dll']=m.compile_cs(t,False)
    need(engine['Probe.dll']=='4f3f5cdc1a2f994679a50668cb52c48ae15cf0f8ed83f1659dca040a15b250c8','managed entry')
    put(p/'engine.json',engine)
    # The fixture links only the BCL and the same policy, recorder and synthetic script.
    refs=sorted((Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0').glob('*.dll'))
    subprocess.run([base.b.old.DOTNET,base.b.old.CSC,'-nologo','-noconfig','-nostdlib+','-optimize+','-deterministic+',
        '-langversion:latest','-target:exe','-out:'+str(t/'bin/Flow.dll'),*['-r:'+str(f) for f in refs],
        *[p/k for k in ('probe109/Policy.cs','policy110/Residual.cs','probe111/Session.cs','probe113/Life.cs','Fixture.cs')]],cwd=t,check=True)
    print('entry',engine['Probe.dll'],sha(t/'bin/Flow.dll'))

def hosts(t):
    p=t/'evidence'
    need(not (p/'freeze.json').exists(),'sealed')
    for args in [['-arch','x86_64','-I',base.prev.OLD,HERE/'host115.c','-o',t/'tree/Probe'],
                 ['-arch','x86_64','-I',base.prev.OLD,'-DNEGATIVE',HERE/'host115.c','-o',t/'bin/Negative'],
                 ['-dynamiclib',HERE/'observe115.c','-o',t/'bin/observe.dylib']]:
        subprocess.run(['clang','-std=c11','-D_DARWIN_C_SOURCE','-O2','-Wall','-Werror',*args],check=True,cwd=t)
    put(p/'engine.json',dict(read(p/'engine.json'),Probe=sha(t/'tree/Probe')))
    put(t/'host.json',{k:sha(HERE/k) for k in ('host115.c','observe115.c')})
    print('host',sha(t/'tree/Probe'))

def pin(t):
    p=t/'evidence'
    need(not (p/'freeze.json').exists() and all(sha(HERE/k)==h for k,h in read(t/'host.json').items()),'build drift')
    (p/'source').mkdir(exist_ok=True)
    for k in FILES:shutil.copyfile(HERE/k,p/'source'/k)
    shutil.copyfile(HERE/'verify115.py',p/'source/audit.py')

if __name__=='__main__':
    need(sys.dont_write_bytecode and __debug__,'python3 -B')
    {'prepare':prepare,'hosts':hosts}[sys.argv[2]](root(sys.argv[1]))
