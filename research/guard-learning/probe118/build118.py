"""One pure CLR build. Only vetted synthetic entrypoints and the system runtime are linked."""
import sys,os,shutil,subprocess,re,json,hashlib
from pathlib import Path
from types import SimpleNamespace
from assets118 import *
import lineage as l
HERE=Path(__file__).resolve().parent
DOT=Path('/usr/local/share/dotnet')
def root(name):
    t=Path(name)
    need(t.resolve()==t and t.parent==Path('/private/tmp') and re.fullmatch(r'dda-p118\.[A-Za-z0-9]{8}',t.name)
         and t.stat().st_uid==os.getuid() and not t.stat().st_mode&0o077,'scratch')
    return t
def pin(f):return sha(f.read_bytes())
def hashes(p):return {str(x.relative_to(p)):pin(x) for x in sorted(p.rglob('*')) if x.is_file()}
def cp(src,dst):
    dst.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(src,dst)
def once(s,a,b):
    need(s.count(a)==1,a)
    return s.replace(a,b)
def build(t):
    p=t/'template'
    f=t/F
    for name,h in ARCH.items():
        need(pin(Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'/(name+'.zip'))==h,'archive')
    auth,_,_=evidence(t)
    need(digest(auth)==(HERE/'authority.sha256').read_text().strip(),'authority precommit')
    p.mkdir()
    for k in ('pinned','small','policy110','policy113'):
        shutil.copytree(f/k,p/k)
    for k in ('probe109/Policy.cs probe109/policy.json probe109/receipt.py probe109/decisions.py probe109/boundary.py '
              'probe111/proof.py probe111/watch.py probe111/audit111.py probe112/audit.py probe113/life.py probe113/Life.cs '
              'probe114/reader114.py source/monitor115.py source/host115.c source/observe115.c ChoiceBridge.cs '
              'initial.json original.json reference.json source.json engine.json').split():
        cp(f/k,p/k)
    for k in ('lineage.py','authority.sha256','Session118.cs'):cp(HERE/k,p/'source'/k)
    (p/'source/plan116.py').write_text('from lineage import B,bind,check\n')
    s=(f/'source/verify115.py').read_text()
    s=once(s,'    import release117\n    release117.identity(p,fixture)',"    need(fixture and B.scope=='fixture','offline only')")
    (p/'source/verify115.py').write_text(s)
    src=(f/'Fixture.cs').read_text().replace('class Probe {','class Flow118 {').replace('Session116','Session118')
    src=once(src,'            Checks116.Run(job,Script);\n','')
    (p/'Flow118.cs').write_text(src)
    trust='static class Trust118 {\n'+''.join(f'    internal const string {k}="{h}";\n'
            for k,h in dict(Authority=digest(auth),Root=ROOT,Known=KNOWN,Job=JOB).items())+'}\n'
    (p/'source/Trust118.cs').write_text(trust)
    host=(f/'probe108/host.c').read_text().replace('./Probe','./Flow118').replace('getcwd(NULL, 0)','"/usr/local/share/dotnet"')
    host=once(host,'./libhostfxr.dylib','/usr/local/share/dotnet/host/fxr/11.0.1/libhostfxr.dylib')
    (p/'source/host.c').write_text('// Pure .NET 11 fixture. No game entry.\n'+host.split('\n',1)[1])
    bin=t/'bin'
    bin.mkdir()
    inputs=['probe109/Policy.cs','policy110/Residual.cs','probe113/Life.cs','source/Session118.cs','source/Trust118.cs','Flow118.cs']
    refs=sorted((DOT/'packs/Microsoft.NETCore.App.Ref/11.0.1/ref/net11.0').glob('*.dll'))
    need(len(refs)>100 and not (t/'compiled').exists(),'single build')
    (t/'compiled').touch(exist_ok=False)
    env=dict(HOME=str(t),TMPDIR=str(t)+'/',DOTNET_CLI_HOME=str(t),DOTNET_CLI_TELEMETRY_OPTOUT='1',
             DOTNET_EnableDiagnostics='0',DOTNET_NOLOGO='1',PATH='/usr/bin:/bin')
    subprocess.run([DOT/'dotnet',DOT/'sdk/11.0.101/Roslyn/bincore/csc.dll','-nologo','-noconfig','-nostdlib+',
        '-optimize+','-langversion:latest','-deterministic+','-target:exe','-out:'+str(bin/'Flow118.dll'),
        *['-r:'+str(k) for k in refs],*[p/k for k in inputs]],env=env,cwd=t,timeout=60,check=True)
    write(bin/'Flow118.runtimeconfig.json',dict(runtimeOptions=dict(tfm='net11.0',framework=dict(name='Microsoft.NETCore.App',version='11.0.1'))))
    for args in [[p/'source/host115.c','-o',bin/'Flow118'],['-dynamiclib',p/'source/observe115.c','-o',bin/'observe.dylib']]:
        subprocess.run(['/usr/bin/clang','-std=c11','-D_DARWIN_C_SOURCE','-O2','-Wall','-Werror',*args],check=True,cwd=t)
    write(t/'build.json',dict(source={k:pin(p/k) for k in inputs},template=hashes(p),binary=hashes(bin),
                             runtime='Microsoft.NETCore.App/11.0.1',builds=1,native=0))
    print(hashes(bin))

def prepare_tape(t,p,exe,game):
    # Frozen four-request script built without evaluating any old episode.
    code=(HERE.parent/'probe116/suite116.py').read_text()
    need(sha(code.encode())=='133dd27b62bafb4c63f674128b84fec2948119115b222cf2682340dbc23363d3','script')
    env=dict(vars(sys.modules[__name__]),read=get,put=write,head=l.head)
    exec(compile(code[code.index('def script('):code.index('def seal(')],'suite116-script','exec'),env)
    env['script'](t,p,game,exe)

def sandbox(t,work):
    blocked=' '.join(f'(subpath "{x}")' for x in sorted(t.iterdir()) if x!=work)
    return f'''(version 1)
(allow default)
(deny network*)
(deny process-fork)
(deny process-exec)
(allow process-exec (literal "{work}/game/Flow118"))
(deny file-write*)
(allow file-write* (subpath "{work}") (literal "/dev/null") (literal "/dev/tty") (subpath "/dev/fd"))
(deny file-read* (subpath "{Path.home()}/Library/Application Support/Steam") (subpath "{Path.home()}/Library/Application Support/Deep-Diving-Armory/ResearchArchives") {blocked})
'''

if __name__=='__main__':
    need(sys.dont_write_bytecode and __debug__,'-B')
    build(root(sys.argv[1]))
