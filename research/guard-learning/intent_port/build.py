"""Offline Roslyn build against .NET 8 reference assemblies. No project restore."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DOT = Path('/usr/local/share/dotnet/dotnet')
CSC = DOT.parent/'sdk/11.0.101/Roslyn/bincore/csc.dll'
REF = Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0'


def env(w):
    return dict(HOME=str(w),TMPDIR=str(w)+'/',PATH='/usr/bin:/bin',DOTNET_CLI_HOME=str(w),
                DOTNET_EnableDiagnostics='0',DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_NOLOGO='1',
                DOTNET_PROCESSOR_COUNT='1',DOTNET_gcServer='0',DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1',
                DOTNET_GENERATE_ASPNET_CERTIFICATE='false')


def compile_bcl(dest, files, extra=()):
    refs = sorted(REF.glob('*.dll'))
    if len(refs)<100:
        raise ValueError('missing .NET 8 reference pack')
    opts = [DOT,CSC,'-nologo','-noconfig','-nostdlib+','-optimize+','-parallel-',
            '-langversion:12','-deterministic+','-nullable:annotations','-target:exe',
            '-out:'+str(dest),*('-r:'+str(r) for r in refs),*extra,*files]
    subprocess.run(opts,cwd=dest.parent,env=env(dest.parent),timeout=60,check=True)
    runtime = dict(tfm='net8.0',rollForward='LatestMajor',
                   framework=dict(name='Microsoft.NETCore.App',version='8.0.0'))
    dest.with_suffix('.runtimeconfig.json').write_text(json.dumps(dict(runtimeOptions=runtime))+'\n')


def driver(w):
    dst = w/'Intent.dll'
    compile_bcl(dst,[HERE/'Intent.cs',HERE/'Driver.cs',HERE/'OfflineChoice.cs'],['-warnaserror+'])
    return dst


if __name__ == '__main__':
    os.umask(0o077)
    binary = driver(Path(tempfile.mkdtemp(prefix='intent-cli-',dir='/private/tmp')))
    print(binary,hashlib.sha256(binary.read_bytes()).hexdigest())
