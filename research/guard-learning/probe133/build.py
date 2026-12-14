"""One clean BCL compilation, with no restore and no DLL edits."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from pins import *


def env(t):
    return dict(HOME=str(t),TMPDIR=str(t),PATH='/usr/bin:/bin',DOTNET_EnableDiagnostics='0',
        DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_NOLOGO='1',DOTNET_PROCESSOR_COUNT='1',
        DOTNET_CLI_HOME=str(t),DOTNET_gcServer='0',DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1',
        DOTNET_GENERATE_ASPNET_CERTIFICATE='false')


def build(t):
    t.mkdir(mode=0o700)
    files=source132(BASE.parent/'probe132')
    files['Pilot']=(BASE/'Pilot.cs').read_text()
    for k,v in files.items():
        (t/(k+'.cs')).write_bytes(v.encode())
    dotnet=Path(shutil.which('dotnet')).resolve()
    sdk=sorted(dotnet.parent.glob('sdk/11.*/Roslyn/bincore/csc.dll'))[-1]
    refs=sorted((Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0').glob('*.dll'))
    check(len(refs)>100,'BCL references')
    argv=[dotnet,sdk,'-noconfig','-nologo','-nostdlib+','-deterministic+','-parallel-','-optimize+',
        '-target:exe','-main:Pilot','-langversion:12','-out:Cases.dll','-pathmap:'+str(t)+'=/133',
        *['-r:'+str(f) for f in refs],*[k+'.cs' for k in sorted(files)]]
    subprocess.run(argv,cwd=t,env=env(t),check=True,timeout=60)
    config=encode(dict(runtimeOptions=dict(tfm='net8.0',framework=dict(name='Microsoft.NETCore.App',version='11.0.0'))))
    (t/'Cases.runtimeconfig.json').write_bytes(config)
    binary=(t/'Cases.dll').read_bytes()
    info=dict(sources={k+'.cs':sha(v.encode()) for k,v in files.items()},compiler=sha(sdk.read_bytes()),
        references=sha(encode({f.name:sha(f.read_bytes()) for f in refs})),runtime=sha(config),
        image=sha(binary),declarations=identity(binary))
    (t/'build.json').write_bytes(encode(info))
    print(encode(info['declarations']).decode())


if __name__=='__main__':
    build(Path(sys.argv[1]).resolve())
