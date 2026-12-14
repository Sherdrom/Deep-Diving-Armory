"""Compile pure sources offline. No apphost, engine, editor, NuGet or game directory."""
import os
import subprocess
import json
from pathlib import Path
from head import BASE, ROOT, OLD, encode, sha, write, need, digest

DOTNET = '/usr/local/share/dotnet/dotnet'
SDK = Path('/usr/local/share/dotnet/sdk/11.0.101')
LEGACY_CS = '41eb77f590f64b5afefb477ac914832c691697b853cac40add6e45a78ecbeeb1'


def environment(work):
    return dict(HOME=str(work), TMPDIR=str(work), PATH='/usr/bin:/bin', DOTNET_EnableDiagnostics='0',
                DOTNET_CLI_TELEMETRY_OPTOUT='1', DOTNET_NOLOGO='1', DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1')


def build(work):
    work.mkdir(exist_ok=True)
    need(sha((BASE/'Policy.cs').read_bytes())==LEGACY_CS and sha((BASE/'policy.json').read_bytes())==OLD, 'legacy')
    for version,refs in [('net8',Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0'),
                         ('net11',Path('/usr/local/share/dotnet/packs/Microsoft.NETCore.App.Ref/11.0.1/ref/net11.0'))]:
        exe = version=='net11'
        cmd=[DOTNET, SDK/'Roslyn/bincore/csc.dll','-nologo','-noconfig','-nostdlib+','-optimize+','-deterministic+',
             '-langversion:latest','-target:exe' if exe else '-target:library','-out:'+version+'.dll',
             *['-r:'+str(f) for f in sorted(refs.glob('*.dll'))], BASE/'Policy.cs', ROOT/'Residual.cs']
        if exe:
            cmd.append(ROOT/'Fixture.cs')
        subprocess.run(cmd,check=True,cwd=work,env=environment(work),timeout=30)
    config=dict(runtimeOptions=dict(tfm='net11.0',framework=dict(name='Microsoft.NETCore.App',version='11.0.0')))
    (work/'net11.runtimeconfig.json').write_bytes(encode(config))
    return {f.name:sha(f.read_bytes()) for f in sorted(work.glob('net*'))}


def invoke(work, path, requests, expected=None, reject=False):
    cmd=[DOTNET,work/'net11.dll',path,expected or sha(path.read_bytes()),BASE/'policy.json']
    result=subprocess.run(cmd,cwd=work,env=environment(work),input=b''.join(map(encode,requests)),
                          capture_output=True,timeout=15)
    if reject:
        need(result.returncode==2 and not result.stdout and result.stderr, 'C# false acceptance')
        return result.stderr.decode().strip()[:160]
    need(result.returncode==0 and not result.stderr,'C# error '+result.stderr.decode()[:250])
    responses=list(map(json.loads,result.stdout.splitlines()))
    need(len(responses)==len(requests),'C# response missing')
    return responses
