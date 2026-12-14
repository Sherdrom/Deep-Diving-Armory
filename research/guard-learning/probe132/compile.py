"""One local Roslyn compilation. No restore, engine references, native host or test execution."""
import os
import shutil
import subprocess
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from project import *


def env(t):
    return dict(HOME=str(t), TMPDIR=str(t), PATH='/usr/bin:/bin',
                DOTNET_EnableDiagnostics='0', DOTNET_CLI_TELEMETRY_OPTOUT='1',
                DOTNET_NOLOGO='1', DOTNET_PROCESSOR_COUNT='1', DOTNET_CLI_HOME=str(t),
                DOTNET_gcServer='0', DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1',
                DOTNET_GENERATE_ASPNET_CERTIFICATE='false')


if __name__ == '__main__':
    t = Path(sys.argv[1]).resolve()
    t.mkdir(mode=0o700)
    src = history(ARCHIVE)[0]
    files = unit_sources(src, project(src))
    for name, body in files.items():
        (t/(name+'.cs')).write_bytes(body.encode())
    dotnet = Path(shutil.which('dotnet')).resolve()
    csc = sorted(dotnet.parent.glob('sdk/11.*/Roslyn/bincore/csc.dll'))[-1]
    ref = Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0'
    refs = sorted(ref.glob('*.dll'))
    need(len(refs)>100, 'NET 8 BCL')
    cmd = [dotnet,csc,'-noconfig','-nologo','-nostdlib+','-deterministic+','-parallel-',
           '-optimize+','-target:exe','-langversion:12','-out:Cases.dll','-pathmap:'+str(t)+'=/132',
           *['-r:'+str(x) for x in refs],*[k+'.cs' for k in sorted(files)]]
    run = subprocess.run(cmd, cwd=t, env=env(t), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
    msg = run.stdout.decode().replace(str(t),'$BUILD').replace(str(Path.home()),'$HOME')
    (t/'compiler.txt').write_text(msg)
    if run.returncode:
        sys.exit(msg)
    (t/'Cases.runtimeconfig.json').write_bytes(encode(dict(runtimeOptions=dict(tfm='net8.0',
        framework=dict(name='Microsoft.NETCore.App',version='11.0.0')))))
    pin = lambda f: digest(f.read_bytes())
    manifest = dict(inputs=project_hashes(files), compiler=pin(csc), net8=digest(encode({x.name:pin(x) for x in refs})),
                    output=pin(t/'Cases.dll'), runtime=pin(t/'Cases.runtimeconfig.json'), warnings=msg)
    (t/'compile.json').write_bytes(encode(manifest))
    print(manifest['output'], msg)
