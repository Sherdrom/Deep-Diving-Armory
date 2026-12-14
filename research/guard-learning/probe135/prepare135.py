"""Single-use offline builder. Only compilers, file copies and static checks, never dispatch."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
LIB=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
ARCHIVES={
    'probe134-offline-20261215-aFx8tonJ.zip':'07c1cc6a10fbb42a9f48e7f0793f484bdc0dcb51b041813ed8ad2e3a761892c3',
    'probe131-stop-20261215-5sfTKl9N.zip':'df07da167370305746772aa7f1d70f7787396b93ee5aaf354fab31423800e106',
    'probe122-partial-20261214-X4obQemM.zip':'b74b41947fc56cfdcfc7c596178222274d44c657a4dbaae46eaf75735962da43'}
BASIS='77becf73f2d9d59d3b0c6c3e31bbef5d814114d002efa11aef4afb82eddbddd3'


def require(x,msg):
    if not x:raise ValueError(msg)


def pin(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write(p,x):
    with p.open('xb') as f:
        f.write((json.dumps(x,sort_keys=True,separators=(',',':'))+'\n').encode())
        f.flush()
        os.fsync(f.fileno())


def archive(i):
    name=list(ARCHIVES)[i]
    p=LIB/name
    require(pin(p)==ARCHIVES[name],name)
    return ZipFile(p)


def seed(t):
    d=t/'pending'
    d.mkdir(mode=0o700)
    with archive(0) as z:
        for n in z.namelist():
            if not n.startswith('evidence/'):continue
            k=n[9:]
            if k.startswith(('source/','projected/')) or k in (
                'engine.json','build.json','Probe.build','proposed.json','deployment.json',
                'permit.json','jobs.json','plan.json','request.json','receipt.json','freeze.json'):
                target=d/('content' if k in ('request.json','receipt.json','freeze.json') else '')/k
                target.parent.mkdir(exist_ok=True,parents=True)
                target.write_bytes(z.read(n))
    with archive(1) as z:
        for k in ('source.json','inventory.json','history/reference.json'):
            (d/k).parent.mkdir(exist_ok=True)
            (d/k).write_bytes(z.read('evidence/pending/'+k))
        oldroot=json.loads(z.read('evidence/pending/request.json'))['root']
    with archive(2) as z:
        bridge=z.read('evidence/source/ChoiceBridge.cs').decode()
    return d,bridge,oldroot


def assemble(t):
    d,bridge,oldroot=seed(t)
    sys.path[:0]=[str(d/'source'),str(HERE.parent/'probe109')]
    import control as c
    original=c.read(d/'source.json')
    require(c.key(original['base'])==BASIS and original['base']==c.baseline(),'original fingerprint')
    require(shutil.disk_usage(t).free>c.LIMITS['disk'],'space')
    import prepare as recipe
    recipe.prior()
    stage=recipe.stage
    def adapter(text):
        recipe.bridge(t,text)
        return bridge
    stage.adapter=adapter
    # Prune research, .git and the index before descending, like the original supervisor.
    stage.n.baseline=c.baseline
    args=stage.b.arguments
    stage.b.arguments=lambda tmp:[*args(tmp),f'-p:PathMap={tmp}=/__DDAProbe109/compile']
    # Omit the superseded 108 host. Compile just the pinned 131 handoff host below.
    raw=(recipe.OLD/'stage.py').read_text()
    start=raw.index('def prepare(t):')
    end=raw.index("    subprocess.run(['clang'",start)
    op=raw[start:end]
    ns=vars(stage).copy()
    exec(compile(op,'stage108-source-only','exec'),ns)
    write(t/'construction.lock',dict(source=hashlib.sha256(op.encode()).hexdigest(),jobs=1,boot=0))
    ns['prepare'](t)
    base=t/'evidence'
    g=t/'tree'
    new=c.read(base/'source.json')
    require(new==original,'private source, fingerprint or DDA mismatch')
    job,=[j for j in c.read(g/'jobs.json') if j['seed']==27255]
    target,=c.read(d/'jobs.json')
    require(dict(job,episode=target['episode'],lifeRule='n8-single-life/1')==target,'opening')
    (g/'jobs.json').unlink()
    bundle=c.read(d/'build.json')
    for k,h in bundle['refs'].items():require(pin(g/k)==h,'reference '+k)
    work=t/'compile'/'managed134'
    work.mkdir()
    for k,h in bundle['registered'].items():
        require(pin(d/'projected'/k)==h,'input '+k)
        shutil.copyfile(d/'projected'/k,work/k)
    dotnet=Path(shutil.which('dotnet')).resolve()
    csc=sorted(dotnet.parent.glob('sdk/11.*/Roslyn/bincore/csc.dll'))[-1]
    refs=sorted((Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0').glob('*.dll'))
    require(pin(csc)==bundle['compiler'] and c.key({x.name:pin(x) for x in refs})==bundle['reference'],'toolchain')
    flags=c.read(d/'Probe.build')
    libs=refs+sorted(g/k for k in bundle['refs'])
    require(flags['references']==len(libs) and flags['sources']==bundle['registered'],'native set')
    env=dict(HOME=str(work),PATH='/usr/bin:/bin',TMPDIR=str(work)+'/',DOTNET_PROCESSOR_COUNT='1',
        DOTNET_EnableDiagnostics='0',DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_NOLOGO='1',
        DOTNET_CLI_HOME=str(work),DOTNET_gcServer='0',DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1',
        DOTNET_GENERATE_ASPNET_CERTIFICATE='false')
    write(t/'production.lock',dict(entry=bundle['entry'],compilers=['csc','clang','clang']))
    def compile_only(argv):
        with (t/'compiler.log').open('ab') as f:
            subprocess.run(argv,env=env,cwd=work,timeout=60,check=True,stdout=f,stderr=subprocess.STDOUT)
    compile_only([dotnet,csc,*flags['options'],'-out:Probe.dll','-pathmap:'+str(work)+'=/__134',
                  *['-r:'+str(x) for x in libs],*sorted(flags['sources'])])
    require(pin(work/'Probe.dll')==bundle['entry'],'134 PE drift')
    shutil.copyfile(work/'Probe.dll',g/'Probe.dll')
    s=d/'source'
    out=t/'bin'
    out.mkdir()
    clang=['/usr/bin/clang','-std=c11','-D_DARWIN_C_SOURCE','-O2','-Wall','-Werror']
    compile_only([*clang,'-arch','x86_64','-I',s,s/'host115.c','-o',g/'Probe'])
    # Preserve the pinned Mach-O LC_ID_DYLIB string. No old pathname is read or written.
    # The parent uses an explicit absolute path to this deployment's new file only.
    install_id=oldroot+'/bin/observe.dylib'
    compile_only([*clang,'-dynamiclib','-install_name',install_id,s/'observer.c','-o',out/'observe.dylib'])
    digests=dict(host=pin(g/'Probe'),observer=pin(out/'observe.dylib'),entry=pin(g/'Probe.dll'))
    write(t/'actual.json',digests)
    require(all(bundle[k]==h for k,h in digests.items()),'production binaries differ')
    registered=c.read(d/'engine.json')
    require(len(registered)==587,'engine count')
    inv=c.check_tree(g,registered)
    require(inv==c.read(d/'inventory.json') and inv['files']==4391,'normalized inventory')
    require(c.baseline()==original['base'],'source changed')
    current=c.inventory(g)
    write(d/'built.json',dict(**digests,full=c.key(current),normalized=inv,engine=c.key(registered),
        checked=len(registered),installID=install_id,archives=ARCHIVES,basis=BASIS,
        construction=c.read(t/'construction.lock'),production=c.read(t/'production.lock')))
    print('production files verified',len(current),len(registered),digests,flush=True)


if __name__=='__main__':
    t=Path(sys.argv[1])
    require(t==t.resolve() and t.parent==Path('/private/tmp') and re.fullmatch('dda-probe135[.][a-zA-Z0-9]{8}',t.name)
            and t.stat().st_uid==os.getuid() and not t.stat().st_mode&0o077,'private directory')
    require(not any((t/k).exists() for k in ('pending','construction.lock','tree','first.json','spent.json')),'already used')
    try:assemble(t)
    except BaseException as e:
        write(t/'first.json',dict(kind=type(e).__name__,reason=str(e).replace(str(Path.home()),'$HOME')[:350],
                                  deployed=False,boot=0))
        raise
