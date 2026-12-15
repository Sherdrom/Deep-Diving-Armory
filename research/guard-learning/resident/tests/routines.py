"""Compile just the production queue owner checker and an isolated BCL unit. No game references."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

root=Path(__file__).resolve().parents[1]
dotnet=Path(shutil.which('dotnet')).resolve()
sdk=sorted(dotnet.parent.glob('sdk/11.*/Roslyn/bincore/csc.dll'))[-1]
refs=sorted((Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0').glob('*.dll'))
with tempfile.TemporaryDirectory(prefix='lease-bcl-',dir='/private/tmp') as directory:
    t=Path(directory)
    env=dict(HOME=directory,TMPDIR=directory,DOTNET_CLI_HOME=directory,DOTNET_PROCESSOR_COUNT='1',
             DOTNET_EnableDiagnostics='0',DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_NOLOGO='1',
             DOTNET_gcServer='0',DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1',
             DOTNET_GENERATE_ASPNET_CERTIFICATE='false',PATH='/usr/bin:/bin')
    (t/'Check.runtimeconfig.json').write_text(json.dumps(dict(runtimeOptions=dict(tfm='net11.0',
        framework=dict(name='Microsoft.NETCore.App',version='11.0.0')))))
    if sys.argv[1:]:
        scheduler=Path(sys.argv[1]).resolve()
        if len(sys.argv)!=2 or hashlib.sha256(scheduler.read_bytes()).hexdigest()!=(
                'b3ca17eebd7b4dd4c548245a68acdbc07375b145b77f6cd86240934306416d6e'):
            raise ValueError('scheduler source mismatch')
        files=[root/'RoutineLease.cs',root/'tests/NativeQueue.cs',scheduler]
    else:
        files=[root/'RoutineLease.cs',root/'tests/Routines.cs']
    subprocess.run([dotnet,sdk,'-nologo','-nostdlib','-deterministic','-optimize+','-target:exe','-define:SERVER',
        '-pathmap:'+str(root)+'=/lease','-out:Check.dll',*['-r:'+str(r) for r in refs],*files],
        check=True,env=env,cwd=t,timeout=40)
    print(json.dumps({f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in files},sort_keys=True),flush=True)
    subprocess.run([dotnet,'Check.dll'],check=True,env=env,cwd=t,timeout=15)
