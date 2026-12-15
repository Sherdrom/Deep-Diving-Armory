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
    if any('mixed' in r for r in rows):
        # Synthetic reader fixtures only. Never modify the C# transcript. Its
        # methods have unit-test tokens, which the production reader must reject.
        from copy import deepcopy
        image='367c218b-7f67-4b55-b3bb-d522f824b6d7'
        engine=[dict(live=True,active=['Barotrauma.GameMain'],mvid=image)]
        transforms=[r for r in rows if 'husk' in r]
        assert [r['round'] for r in transforms]==[0,1]
        for row in transforms:
            sizes=dict(map=0,components=0,coroutines=7,characters=8,ai=0,managers=0)
            args=(row['round'],sizes,7,engine)
            deny(callbacks,row['husk'],*args,row['bindings'])
            r=deepcopy(row['husk'])
            links=deepcopy(row['bindings'])
            assert row['calls']==0 and len(links)==len(r['owners'])==7
            assert [(b['phase'],b['character'],b['transformed']) for b in links[:-1]]==[
                (5,5,7),(1,1,-1),(2,2,-1),(3,3,-1),(4,4,6),(0,0,-1)]
            for ticket,link,token in zip(r['owners'],links,[100686146]*6+[100682626]):
                for part in (ticket,ticket['binding'],link):
                    part.update(module=image,method=token)
            callbacks(r,*args,links)
            deny(callbacks,r,*args,links[:-1])
            for change in (dict(phase=1),dict(phase=6),dict(phase=True),dict(transformed=-1),
                           dict(transformed=4),dict(transformed=8),dict(character=-1),dict(item=0),
                           dict(method=100669477),dict(kind='character')):
                bad=deepcopy(r)
                altered=deepcopy(links)
                bad['owners'][4]['binding'].update(change)
                altered[4].update(change)
                for k in ('method','item'):
                    if k in change:bad['owners'][4][k]=change[k]
                deny(callbacks,bad,*args,altered)
            bad=deepcopy(r)
            bad['owners'][4]['binding']['character']=1
            deny(callbacks,bad,*args,links)
            bad=deepcopy(r)
            bad['owners'][4].pop('binding')
            bad['owners'][4].update(item=0,component=0)
            deny(callbacks,bad,row['round'],dict(sizes,map=1,components=1),7,engine,links[:4]+links[5:])
        edge=[r for r in rows if 'last' in r]
        assert [r['round'] for r in edge]==[0,1]
        for row in edge:
            sizes=dict(map=1,components=2,coroutines=4,characters=1,ai=1,managers=1)
            args=(row['round'],sizes,4,engine)
            deny(callbacks,row['last'],*args,row['bindings'])
            r=deepcopy(row['last'])
            links=deepcopy(row['bindings'])
            assert row['executed']==1 and len(links)==len(r['owners'])==4
            for ticket,link,token in zip(r['owners'],links,[100685716,100690508,100684498,100690947]):
                for part in (ticket,ticket['binding'],link):
                    part.update(module=image,method=token)
            callbacks(r,*args,links)
            deny(callbacks,r,*args,links[:1])
            for slot,change in [(0,dict(controller=-1)),(1,dict(component=2)),
                                (1,dict(method=100684498)),(2,dict(item=-1)),
                                (3,dict(character=-1)),(3,dict(method=100690508))]:
                bad=deepcopy(r)
                altered=deepcopy(links)
                bad['owners'][slot]['binding'].update(change)
                altered[slot].update(change)
                for key in ('method','component','item'):
                    if key in change:
                        bad['owners'][slot][key]=change[key]
                deny(callbacks,bad,*args,altered)
            for token in (100690497,100690832,100690875):
                links[1]['method']=r['owners'][1]['method']=r['owners'][1]['binding']['method']=token
                callbacks(r,*args,links)
        sizes=dict(map=2,components=1,coroutines=6,characters=1,ai=1,managers=1)
        for row in (r for r in rows if 'mixed' in r):
            args=(row['round'],sizes,6,engine)
            deny(callbacks,row['mixed'],*args,row['bindings'])
            r=deepcopy(row['mixed'])
            links=[]
            tokens=[100690716,100685716,100682626,100684483,100685716,100685716]
            for ticket,token in zip(r['owners'],tokens):
                ticket.update(module=image,method=token)
                if 'binding' in ticket:
                    ticket['binding'].update(module=image,method=token)
                    links.append(dict(ticket['binding']))
            callbacks(r,*args,links)
            deny(callbacks,r,*args,links[1:])
            deny(callbacks,r,*args,links+[links[0]])
            for change in (dict(character=1),dict(controller=-1),dict(manager=-1),
                           dict(method=100690716),dict(kind='character'),dict(module='other')):
                deny(callbacks,r,*args,[dict(links[0],**change)]+links[1:])
            bad=deepcopy(r)
            bad['owners'][-1]['binding']['handle']=1
            deny(callbacks,bad,*args,links)
            bad=deepcopy(r)
            bad['owners'][-1].pop('binding')
            bad['owners'][-1].update(item=0,component=0)
            deny(callbacks,bad,*args,links[:-1])
        return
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
        files=[root/'RoutineLease.cs',root/'ActorLeases.cs',root/'ItemRoutines.cs',
               root/'tests/NativeQueue.cs',scheduler]
    else:
        files=[root/'RoutineLease.cs',root/'tests/Routines.cs']
    subprocess.run([dotnet,sdk,'-nologo','-nostdlib','-deterministic','-optimize+','-target:exe','-define:SERVER',
        '-pathmap:'+str(root)+'=/lease','-out:Check.dll',*['-r:'+str(r) for r in refs],*files],
        check=True,env=env,cwd=t,timeout=40)
    print(json.dumps({f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in files},sort_keys=True),flush=True)
    data=subprocess.check_output([dotnet,'Check.dll'],env=env,cwd=t,timeout=15)
    verify([json.loads(line) for line in data.splitlines()[:-1]])
    sys.stdout.buffer.write(data)
