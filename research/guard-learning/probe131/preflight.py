"""Separate BCL-only entry. The managed code has no game references and receives no real descriptor."""
import sys,os
from pathlib import Path
t=Path(sys.argv[1])
d=t/'pending'
b=t/'130/evidence'
sys.path[:0]=[str(d/'source')]
# Import the original 130 fixture-only policy *before* the shared prefix reader.
from importlib.util import spec_from_file_location,module_from_spec
m=spec_from_file_location('spec122',b/'source/spec122.py')
sys.modules['spec122']=spec=module_from_spec(m)
m.loader.exec_module(spec)
from control import *
need(t==t.resolve() and t.parent==Path('/private/tmp') and t.name.startswith('dda-probe131.') and
     not (d/'request.json').exists() and not (t/'spent.json').exists(),'preseal only')
name=sys.argv[2]
schedule=read(b/'schedule.json')
need(name in schedule and schedule[name]['fixture']['engineStarts']==0 and not hasattr(spec,'REVIEWED'),'BCL only')
out=t/'exercise'
out.mkdir(exist_ok=True)
p=out/name
p.mkdir()
s=p/'source'
s.mkdir()
shutil.copyfile(d/'source/route-v6.json',s/'route-v6.json')
item=schedule[name]
env={k:item['fixture' if k=='permit' else k] for k in ['plan','permit','jobs']}
for k,v in env.items():lock(p/(k+'.json'),v)
exe=str(t/('unit-'+name)/'game/Flow')
sb=profile(t,name,True)
need(pin(t/'bin/observe.dylib')==read(d/'build.json')['observer'] and not any((t/'bcl'/n).exists() for n in
     ['Probe','Probe.dll','DedicatedServer.dll','BarotraumaCore.dll']),'private BCL')
z=dict(test=True,entry=pin(t/'bcl/Flow.dll'),host=pin(t/'bcl/Flow'),exe=exe,image=sha(exe.encode()),
       base=read(d/'source.json')['base'],sandbox=dict(transport=sha(sb.encode()),
       original=sha(sb.replace('$HOME',str(Path.home())).encode())),**{k:key(v) for k,v in env.items()})
lock(p/'freeze.json',z)
resource.setrlimit(resource.RLIMIT_CORE,(0,0))
h=Host(t,p,name,True,None)
v=h.execute(macos_pressure.PressureGuard())
need(v['status']==('PASS' if name in LABELS else 'STOP'),'unplanned fixture outcome')
print(name,v['status'],v['pid'],v['exit'],len(v['decisions']),[len(y['confirmed']) for y in v['paths']])
