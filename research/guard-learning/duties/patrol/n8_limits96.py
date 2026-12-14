"""Prepare one non-service, own-name check of the exact runtime capability template."""
import os, secrets, shutil, subprocess, sys, tempfile
from pathlib import Path
from patrol.n8_window import ROOT,PACK,PROFILE,PORT,TAG,environment,BASE,dep,check,sha,key,put,load,GATE

# No remote IP connection. Only the private loopback HTTP link is needed.
NETWORK=f'''(deny network-outbound (remote ip "*:*"))
(allow network-outbound (remote ip "localhost:{PORT+2}"))
(deny network-inbound (local ip "*:*"))
(allow network-inbound (local ip "localhost:{PORT+2}"))
'''


def prepare():
    tmp=ROOT/'capability'
    tmp.mkdir()
    blank=Path(tempfile.mkdtemp(prefix='dda-sentinel96.',dir='/private/tmp'))
    tag='n96-'+secrets.token_hex(16)
    check(key(PROFILE.read_text())==load(PACK/'source.json')['profile'],'frozen file policy')
    with PROFILE.open('a') as stream: stream.write(NETWORK)
    text=PROFILE.read_text()
    check(text.count(TAG)==2,'leaf pair')
    (tmp/'own.sb').write_text(text.replace(TAG,tag))
    scope=tmp/'scope'
    (scope/'host/fxr/8.0.0').mkdir(parents=True)
    for name in dep.STUBS+dep.NATIVE: shutil.copy2(BASE/name,scope/name)
    shutil.copy2(dep.SDK/'x64/dotnet',scope/'dotnet')
    shutil.copy2(scope/'libhostfxr.dylib',scope/'host/fxr/8.0.0/libhostfxr.dylib')
    shutil.copy2(BASE/'DedicatedServer.runtimeconfig.json',scope/'Check.runtimeconfig.json')
    pins=load(ROOT/'gate'/GATE/'plan.json')['files']
    check(all(pins[n]==h for n,h in dep.inventory(scope).items()),'x64 runtime')
    src=(ROOT/'gate'/GATE/'tests/RuntimeProbe.cs.in').read_text().replace('n95-','n96-')
    src=src.replace('root.StartsWith("/private/tmp/dda-n95.",StringComparison.Ordinal) && root.EndsWith("/scope")',
        f'root=="{scope}"').replace('root+"/tmp',f'"{ROOT}/tmp').replace(
        'Path.GetDirectoryName(root)+"/blank/',f'"{blank}/')
    check('n95' not in src and TAG not in src and str(blank) in src,'own identifiers')
    (PACK/'Capability.cs').write_text(src)
    dep.compile_cs(tmp,PACK/'Capability.cs',Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0',scope/'Check.dll')
    put(PACK/'capability.json',dict(tag=tag,tree=dep.inventory(tmp),blank=str(blank),
        real=sha(PROFILE),env=key(environment()),runtime=dep.RUNTIME))


def prove():
    tmp=ROOT/'capability'
    c=load(PACK/'capability.json')
    blank=Path(c['blank'])
    tag=c['tag']
    q=tmp/'scope'
    check(dep.inventory(tmp)==c['tree'] and key(environment())==c['env'] and c['real']==sha(PROFILE)
          and (tmp/'own.sb').read_text()==PROFILE.read_text().replace(TAG,tag)
          and tag.startswith('n96-') and not any(blank.iterdir()) and not any((ROOT/'tmp').iterdir())
          and all(not os.path.lexists(f/tag) and not f.is_symlink() for f in dep.SHARED),'capability guard')
    put(PACK/'cap-lock.json',dict(binding=key(c)))
    r=subprocess.run(['/usr/bin/sandbox-exec','-f',tmp/'own.sb',q/'dotnet',q/'Check.dll',tag,'candidate'],
                     cwd=q,env=environment(),timeout=25,capture_output=True)
    clean=not any(os.path.lexists(f/tag) for f in dep.SHARED) and not any(blank.iterdir()) and not any((ROOT/'tmp').iterdir())
    if not any(blank.iterdir()): blank.rmdir()
    result=dict(group='candidate',tag=tag,lines=r.stdout.decode().splitlines(),exit=r.returncode,clean=clean,
                error=r.stderr.decode(errors='replace').strip()[:360])
    put(PACK/'cap-observed.json',result)
    verdict=dep.parse(result,'candidate',tag)
    check(verdict['applied'] and verdict['mutex']['ok'] and verdict['temp']['ok'] and
          verdict['mutex']['observed']==['shm','lockfiles'],'candidate rejected')
    put(PACK/'cap-ok.json',verdict)
    print(verdict)


if __name__=='__main__':
    {'prepare':prepare,'prove':prove}[sys.argv[1]]()
