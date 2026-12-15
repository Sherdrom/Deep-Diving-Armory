"""Compile the queue owner checker and an isolated BCL unit. No game references."""
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

root=Path(__file__).resolve().parents[1]


def verify(rows):
    # Only the production predicates. The staged reader imports native batch
    # dependencies, which are deliberately absent from these standalone tests.
    def need(ok,message):
        if not ok:
            raise ValueError(message)
    def deny(fn,*args):
        try:
            fn(*args)
        except ValueError:
            return
        raise AssertionError('invalid evidence passed')
    module=ast.parse((root/'protocol.py').read_text())
    module.body=[f for f in module.body if isinstance(f,ast.FunctionDef) and
                 f.name in ('check_tracking','check_callbacks')]
    ctx={'need':need}
    exec(compile(module,'protocol.py','exec'),ctx)
    tracking,callbacks=ctx['check_tracking'],ctx['check_callbacks']
    by_name={row['name']:row for row in rows}
    for name,row in by_name.items():
        d=row['tracking']
        r=row['result']
        sizes=dict(map=d['items']+1,components=d['components'],coroutines=r['before'])
        sizes['map']=tracking(d,1,sizes,700,702,1)
        engine=[dict(live=True,active=['Barotrauma.GameMain'],
                     mvid=by_name['six']['result']['owners'][0]['module'])]
        args=(1,sizes,r['pending'],engine)
        if r['refusal']:
            deny(callbacks,r,*args)
        else:
            callbacks(r,*args)
        if name=='six':
            for change in (dict(round=0),dict(start=701),dict(pumps=1),dict(births=2),
                           dict(items=0),dict(components=0)):
                deny(tracking,dict(d,**change),1,sizes,700,702,1)
            for change in (dict(item=0),dict(item=d['items']),dict(handle=0),dict(module='other')):
                owners=r['owners'][:-1]+[dict(r['owners'][-1],**change)]
                deny(callbacks,dict(r,owners=owners),*args)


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
    data=subprocess.check_output([dotnet,'Check.dll'],env=env,cwd=t,timeout=15)
    if not sys.argv[1:]:
        verify([json.loads(line) for line in data.splitlines()[:-1]])
    sys.stdout.buffer.write(data)
