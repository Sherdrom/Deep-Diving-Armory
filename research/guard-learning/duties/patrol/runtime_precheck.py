"""An offline dependency gate, never a game/process launcher. See studies/runtime-precheck.md."""
from hashlib import sha256
from pathlib import Path
import ast
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

DUTIES=Path(__file__).resolve().parents[1]
BASE=DUTIES.parents[4]
SDK=Path('/usr/local/share/dotnet')
CSC=SDK/'sdk/11.0.101/Roslyn/bincore/csc.dll'
R94=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives/native-link-20261214-FFEyBRNO.zip'
PRIOR=['6589283060c335a054308287332b7216a4765bf945ecc2bd9411788031ba72f9',
       '7e9ef6e3b88d8cd49bc68dd4b9fc53561d1fe669f44db6b937e464673fd92079',
       'ed8d46f0803c4ac3bdad3465de4cdb6fe64e920dc7d64a894c4437cde0b74aeb']
PACK='runtimepack.Microsoft.NETCore.App.Runtime.osx-x64/8.0.0'
RUNTIME='runtime 8.0.0 X64 0be83b41-d639-4b4f-a73b-e4242cc407a9'
STUBS=['System.'+n+'.dll' for n in ('Private.CoreLib','Runtime','Threading','Console','Runtime.InteropServices',
        'Collections','Memory','Threading.Thread','Text.Encoding.Extensions')]+['Microsoft.Win32.Primitives.dll']
NATIVE=['lib'+n+'.dylib' for n in ('clrjit','hostfxr','hostpolicy','System.Native','coreclr','clrgc')]
META=['MonoMod.Core.dll','MonoMod.Utils.dll','Lidgren.NetStandard.dll','System.Private.CoreLib.dll']
PINS={'DedicatedServer.runtimeconfig.json':'b55ba962f2641eb3e151848167e006e6cd99db53a86db5d144a22c17b083d131',
      'DedicatedServer.deps.json':'7c99eca4a32b3153b02ddd997bcca2d585075c30f1c16c2260b16752d54697fd',
      'System.Private.CoreLib.dll':'d2f039f6b057bb12d362068a2b693b9d8ad1916b8b1cb1eae96833cd0d000ece',
      'libcoreclr.dylib':'5ef008709fc89134b2dc026393b3fe4e1fb081c25432e164ef5a9c68befe39c6',
      'Lidgren.NetStandard.dll':'78a177a65f2f1d8390f9ba0aca05f352d2789f6d29be1c6c2944d2c6c8287bfa'}
IL='9e5e8f15d9f75c2195ff3b8789ecaab04b33207ab62c5c08799ab7ad6f23c49c'
GROUPS=['prior','platform','candidate']
SHARED=[Path('/private/tmp/.dotnet')/n/'global' for n in ('shm','lockfiles')]
BLOCKED='sandbox-exec: sandbox_apply: Operation not permitted'
SOURCE=['patrol/runtime_precheck.py','tests/test_runtime_precheck.py','tests/RuntimeMetadata.cs.in','tests/RuntimeProbe.cs.in','studies/runtime-precheck.md']


def need(ok,why):
    if not ok: raise ValueError(why)


def digest(b): return sha256(b).hexdigest()
def sha(f): return digest(f.read_bytes())
def read(f): return json.loads(f.read_bytes())


def save(f,value):
    with f.open('x') as stream:
        print(json.dumps(value,sort_keys=True,allow_nan=False,separators=(',',':')),file=stream)


def inventory(folder):
    return {str(p.relative_to(folder)):sha(p) for p in sorted(folder.rglob('*')) if p.is_file()}


def prior():
    # Hash and parse the evidence only. No imports from the older experiment.
    have=sha(R94)
    need(have==PRIOR[0],'prior ZIP')
    with ZipFile(R94) as z:
        for name in ('SHA256SUMS','sealed.sha256'):
            for entry in z.read(name).decode().splitlines():
                h,n=entry.split(maxsplit=1)
                need(digest(z.read(n))==h,'prior file '+n)
        def get(n):return json.loads(z.read(n+'.json'))
        receipt=get('receipt')
        need([have,digest(z.read('sealed.sha256')),digest(z.read('receipt.json'))]==PRIOR and
             get('locked')=={'seal':receipt['seal']} and receipt['seal']==PRIOR[1] and
             receipt['status']=='STOP' and receipt['attempts']==1 and receipt['dispatches']==0 and
             receipt['cleanup']==digest(z.read('cleanup.json')) and all(get('shutdown-verified').values()),
             'prior STOP')
        faults=get('startup-fault')
        need(faults['signatures']['70']==['MacOSNativeLibDrop.Mkstemp'] and
             'System.IO.IOException' in faults['signatures']['20'] and
             faults['signatures']['21']==['CreateMutexCore'],'sanitized evidence')
        deps=get('prebound')['deps']
        original=get('plan')['work']
        code=z.read('patrol/n8_copy.py').decode()
        tpl=ast.literal_eval("'''"+code.split("    policy='''",1)[1].split("'''.replace",1)[0]+"'''")
        profile=tpl.replace('ROOT',original).replace('GAME',str(BASE)).replace('REALDATA',
              str(Path.home()/'Library/Application Support/Daedalic Entertainment GmbH/Barotrauma'))
        need(digest(profile.encode())==deps['restrict.sb'] and profile.count(original)==1,'prior profile')
        src=z.read('patrol/n8_session.py').decode()
        env=src.split('def clean_env():',1)[1].split('def path(',1)[0]
        need("TMPDIR=str(ROOT/'tmp')+'/'" in env and "DOTNET_EnableDiagnostics='0'" in env and
             'MONOMOD_' not in env and "'/usr/bin/sandbox-exec'" in src,'prior clean environment')
        refs=get('build/assembly')['tables']['references']
        pinned={f:deps['game/'+f] for f in ('DedicatedServer','DedicatedServer.dll')}
        for n in META[:2]:
            pinned[n],=[v for k,v in refs.items() if k.endswith('/'+n)]
        need(all(sha(BASE/n)==h for n,h in {**pinned,**PINS}.items()),'runtime source identity')
        lid,=[h for k,h in refs.items() if k.endswith('/Lidgren.NetStandard.dll')]
        return dict(prior=PRIOR,stopped=True,prior_profile=deps['restrict.sb'],prior_root=original,
            environment=digest(env.encode()),runtime_pins=pinned,lidgren_reference=lid,
            fault_lines=[20,21,25,69,70,125,126,127],excluded=receipt['excluded']),profile


def tool_env(folder):
    return dict(PATH='/usr/bin:/bin',HOME=str(folder),TMPDIR=str(folder)+'/',DOTNET_CLI_HOME=str(folder),
        DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1',DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_EnableDiagnostics='0',
        DOTNET_NOLOGO='1',DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE='1')


def compile_cs(work,source,ref,target):
    # Raw Roslyn, no project, MSBuild, restore or package resolver.
    cmd=[SDK/'dotnet',CSC,'-nologo','-noconfig','-nostdlib+','-target:exe','-deterministic+',
         '-out:'+str(target),*['-r:'+str(p) for p in sorted(ref.glob('*.dll'))],source]
    subprocess.run(cmd,cwd=work,env=tool_env(work),check=True,timeout=40)


def x64(f):
    with f.open('rb') as stream: return stream.read(8)==bytes.fromhex('cffaedfe07000001')


def prepare(work,p):
    q=work/'scope'
    for f in (p,q,q/'tmp',q/'home',q/'host/fxr/8.0.0',work/'blank',work/'meta'): f.mkdir(parents=True)
    origin,profile=prior()
    for n in SOURCE:
        dest=p/n
        dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(DUTIES/n,dest)
    need(Path('/tmp').resolve()==work.parent==Path('/private/tmp') and
         all(f.parent.is_dir() and f.parent.resolve()==f.parent for f in SHARED),'temporary namespaces')
    target=read(BASE/'DedicatedServer.deps.json')
    rid=target['runtimeTarget']['name']
    need(rid=='.NETCoreApp,Version=v8.0/osx-x64','runtime target')
    packages=target['targets'][rid]
    cfg=read(BASE/'DedicatedServer.runtimeconfig.json')['runtimeOptions']
    need(cfg['includedFrameworks']==[dict(name='Microsoft.NETCore.App',version='8.0.0')] and
         not any(k.startswith('MonoMod.') for k in cfg['configProperties']),'configuration')
    need(all(x64(f) for f in (BASE/'DedicatedServer',BASE/'libcoreclr.dylib',SDK/'x64/dotnet')),'architecture')
    for group,files in [('runtime',STUBS),('native',NATIVE)]:
        for n in files:
            need(n in packages[PACK][group] and not (BASE/n).is_symlink(),'framework allowlist')
            shutil.copy2(BASE/n,q/n)
    shutil.copy2(SDK/'x64/dotnet',q/'dotnet')
    shutil.copy2(q/'libhostfxr.dylib',q/'host/fxr/8.0.0/libhostfxr.dylib')
    shutil.copyfile(BASE/'DedicatedServer.runtimeconfig.json',q/'Check.runtimeconfig.json')
    meta=work/'meta/Inspect.dll'
    compile_cs(work/'meta',p/'tests/RuntimeMetadata.cs.in',SDK/'packs/Microsoft.NETCore.App.Ref/11.0.1/ref/net11.0',meta)
    save(meta.with_suffix('.runtimeconfig.json'),dict(runtimeOptions=dict(tfm='net11.0',
                       framework=dict(name='Microsoft.NETCore.App',version='11.0.1'))))
    result=subprocess.run([SDK/'dotnet',meta,*[BASE/n for n in META]],cwd=work/'meta',
                          env=tool_env(work/'meta'),capture_output=True,timeout=25,check=True)
    need(digest(result.stdout)==IL,'IL drift')
    (p/'metadata.txt').write_bytes(result.stdout)
    compile_cs(work/'meta',p/'tests/RuntimeProbe.cs.in',
               Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0',q/'Check.dll')
    filenames=inventory(q)
    allowed=STUBS+NATIVE+['Check.dll','Check.runtimeconfig.json','dotnet','host/fxr/8.0.0/libhostfxr.dylib']
    need(set(filenames)==set(allowed) and all(filenames[n]==sha(BASE/n) for n in STUBS+NATIVE),'probe dependencies')
    tags={g:'n95-'+secrets.token_hex(16) for g in GROUPS}
    before=profile.replace(origin['prior_root'],str(q))
    (p/'prior.sb').write_text(before)
    # Only our own random leaf paths and their exact namespace entries. No subpath grant outside q.
    exact=[f'(literal "{name}")' for root in SHARED for name in (root,root/tags['candidate'])]
    (p/'candidate.sb').write_text(before+'(allow file-write* '+' '.join(exact)+')\n')
    save(p/'plan.json',dict(version='N8-dependency-check/1',group_order=GROUPS,tags=tags,scope=str(q),
         rounds=1,hard_cap=6,identity=origin,files=filenames,host='x64 dotnet muxer; self-contained framework only',
         source={n:sha(BASE/n) for n in sorted(set(META+list(PINS.keys())))},compiler=sha(CSC),
         x64host=sha(SDK/'x64/dotnet'),tool='arm64 SDK 11.0.101, metadata/compile only',runtime=RUNTIME))
    save(p/'design.json',inventory(p))
    return sha(p/'design.json')


def verify_design(p):
    design=read(p/'design.json')
    need(set(SOURCE+['metadata.txt','prior.sb','candidate.sb','plan.json'])==set(design)
         and all(sha(p/n)==v for n,v in design.items()),'design drift')
    plan=read(p/'plan.json')
    q=Path(plan['scope'])
    need(plan['identity']['prior']==PRIOR and plan['runtime']==RUNTIME and plan['group_order']==GROUPS
         and sha(p/'metadata.txt')==IL and plan['rounds']==1 and plan['hard_cap']==6
         and all(plan['source'][n]==h for n,h in PINS.items())
         and plan['files']['System.Private.CoreLib.dll']==PINS['System.Private.CoreLib.dll']
         and plan['files']['libcoreclr.dylib']==PINS['libcoreclr.dylib']
         and len(set(plan['tags'].values()))==3 and all(re.fullmatch('n95-[0-9a-f]{32}',t)
             for t in plan['tags'].values()),'plan')
    orig=(p/'prior.sb').read_text().replace(str(q),plan['identity']['prior_root'])
    names=[f'(literal "{name}")' for f in SHARED for name in (f,f/plan['tags']['candidate'])]
    extra='(allow file-write* '+' '.join(names)+')\n'
    need(digest(orig.encode())==plan['identity']['prior_profile']=='daca2d966a2d8c04e0c0862f831f87239b0ef525ba6f5f15d397f510e6addadf'
         and (p/'candidate.sb').read_text()==(p/'prior.sb').read_text()+extra,'profile match')
    return plan


def parse(evidence,group,tag):
    out=evidence['lines']
    need(evidence['clean'] and evidence['group']==group and evidence['tag']==tag,'cleanup or identity')
    if evidence['exit'] in (1,71) and evidence['error']==BLOCKED and not out and group!='platform':
        return dict(applied=False,issue='outer platform refused additional sandbox before process entry',
                    temp=None,mutex=None,checks=0,sentinels=0)
    need(evidence['exit']==0 and not evidence['error'] and out[:3]==[RUNTIME,'group '+group+' '+tag,
         'sentinel allow cleaned'] and out[-1]=='done','probe incomplete or wrong identity')
    need(out[3]=='sentinel allow cleaned' if group=='platform' else
         re.fullmatch('sentinel deny System.UnauthorizedAccessException [A-F0-9]{8}',out[3]),'isolation')
    ok=re.fullmatch(r'temp created (\d+) unlink=0 close=0 mm-exhelper\.dylib\.'+tag+r'\.[A-Za-z0-9]{6}',out[4])
    err=re.fullmatch(r'temp denied -1 (\d+)',out[4])
    need(ok or err,'mkstemp result')
    mutex=out[5:-1]
    if len(mutex)==1:
        failure=re.fullmatch(r'mutex denied (System\.(?:IO\.IOException|UnauthorizedAccessException|PlatformNotSupportedException)) ([0-9A-F]{8})',mutex[0])
        need(failure,'unclassified mutex result')
        sync=dict(ok=False,exception=failure[1],hresult=failure[2],errno=None)
    else:
        need(len(mutex)==2 and re.fullmatch('mutex owned( shm)?( lockfiles)?',mutex[0]) and
             mutex[1]=='mutex created released reopened released absent','release and reopen')
        sync=dict(ok=True,observed=mutex[0].split()[2:])
    return dict(applied=True,temp=dict(ok=bool(ok),errno=int(err[1]) if err else None),
                mutex=sync,checks=2,sentinels=2)


def run_condition(work,p,plan,group):
    q=work/'scope'
    tag=plan['tags'][group]
    need(inventory(q)==plan['files'] and not any((work/'blank').iterdir()),'unchanged isolated tree')
    need(not any(os.path.lexists(f/tag) for f in SHARED) and not any(f.is_symlink() for f in SHARED),
         'fresh names')
    previous=[os.path.lexists(f) for f in SHARED]
    env=tool_env(q/'tmp')
    home=str(q/'home')
    env.update(HOME=home,CFFIXED_USER_HOME=home,DOTNET_CLI_HOME=home,XDG_DATA_HOME=home,
               XDG_CONFIG_HOME=home,XDG_CACHE_HOME=home,DOTNET_ROOT=str(q),LANG='en_US.UTF-8')
    if group=='candidate':env['MONOMOD_HelperDropPath']=str(q/'tmp')
    cmd=[q/'dotnet',q/'Check.dll',tag,group]
    if group!='platform':
        cmd=['/usr/bin/sandbox-exec','-f',p/(group+'.sb'),*cmd]
    # One attempt only. A blocked extra profile never falls back to another launch of that group.
    proc=subprocess.run(cmd,env=env,cwd=q,timeout=25,capture_output=True)
    out=proc.stdout.decode().splitlines()
    err=proc.stderr.decode(errors='replace').strip()
    cleared=[]
    for f,existed in zip(SHARED,previous):
        # Never remove a pre-existing shared directory or any foreign entry.
        if not existed and os.path.lexists(f) and not f.is_symlink() and f.stat().st_uid==os.getuid() and any(
                x.startswith('mutex owned ') and f.parent.name in x.split()[2:] for x in out):
            f.rmdir()  # succeeds only for an empty directory
            cleared.append(f.parent.name)
    clean=(previous==[os.path.lexists(f) for f in SHARED] and
           not any(os.path.lexists(f/tag) for f in SHARED) and
           not any((work/'blank').iterdir()) and inventory(q)==plan['files'])
    for ln in out:
        if ln.startswith('temp created '):
            name=ln.split()[-1]
            clean=clean and bool(re.fullmatch(r'mm-exhelper\.dylib\.'+tag+r'\.[A-Za-z0-9]{6}',name)) and not (
                   os.path.lexists((q/'tmp' if group=='candidate' else Path('/private/tmp'))/name))
    report=dict(group=group,tag=tag,exit=proc.returncode,lines=out,clean=clean,
                removed_new_empty_namespaces=cleared,error=err if err in ('',BLOCKED) else 'unexpected:'+digest(proc.stderr))
    save(p/(group+'.json'),report)
    return parse(report,group,tag)


def eligible(old,control):
    return (old['applied'] and old['temp']['errno'] in (1,13) and
            old['mutex'].get('exception')=='System.IO.IOException' and
            control['applied'] and control['temp']['ok'] and control['mutex']['ok'] and
            'shm' in control['mutex']['observed'])


def verdict(p):
    plan=verify_design(p)
    results={}
    for g in GROUPS:
        if g=='candidate' and not eligible(results['prior'],results['platform']):
            need(not (p/'candidate.json').exists(),'unjustified candidate')
            continue
        results[g]=parse(read(p/(g+'.json')),g,plan['tags'][g])
    old=results['prior']
    candidate=results.get('candidate',{})
    resolved=bool(candidate.get('applied') and candidate['temp']['ok'] and candidate['mutex']['ok'])
    return dict(status='DEPENDENCIES_ONLY' if resolved else 'BLOCKED',start_authorized=False,
        seal=sha(p/'design.json'),runtime=plan['runtime'],tests=sum(x['checks'] for x in results.values()),
        sentinels=sum(x['sentinels'] for x in results.values()),groups=results,
        prior_mkstemp_denied=(old['temp']['errno'] in (1,13)) if old['applied'] else None,
        prior_mutex_io=(old['mutex'].get('exception')=='System.IO.IOException') if old['applied'] else None,
        candidate_resolved=resolved,receipts={g:sha(p/(g+'.json')) for g in results},
        skipped=[g for g in GROUPS if g not in results],original=PRIOR[2])


def offline(event,args):
    if (event=='open' and args[2]&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC)) or event.startswith(
            ('subprocess.','os.exec','os.spawn','socket.','ctypes.dlopen','os.system','os.remove','os.mkdir','os.rename')):
        raise PermissionError('files only')


def main():
    if len(sys.argv)==3 and sys.argv[1]=='verify':
        sys.addaudithook(offline)
        p=Path(sys.argv[2]).resolve()
        data=verdict(p)
        need(read(p/'receipt.json')==data,'receipt mismatch')
        print('Evidence verified; no execution permission.',json.dumps(data,sort_keys=True))
        return 0
    if sys.argv[1:]!=['probe']:
        raise SystemExit('Use probe for isolated dependencies only, or verify FOLDER for read-only verification.')
    work=Path(tempfile.mkdtemp(prefix='dda-n95.',dir='/private/tmp'))
    p=work/'pack'
    print('standalone scratch',work,flush=True)
    try:
        seal=prepare(work,p)
        plan=verify_design(p)
        print('sealed',seal,flush=True)
        results={}
        for g in GROUPS:
            if g=='candidate' and not eligible(results['prior'],results['platform']): break
            need(sha(p/'design.json')==seal and verify_design(p)==plan,'changed plan')
            results[g]=run_condition(work,p,plan,g)
            print(g,results[g],flush=True)
        result=verdict(p)
        save(p/'receipt.json',result)
        print(result['status'],sha(p/'receipt.json'))
        return 0 if result['candidate_resolved'] else 3
    except BaseException as ex:
        if p.is_dir(): save(p/'STOP.json',dict(reason=type(ex).__name__,stage=str(ex)[:145],permit=False))
        raise


if __name__=='__main__': sys.exit(main())
