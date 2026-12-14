"""Each invocation consumes exactly one no-engine child. Never receives a game path."""
import json
import os
from pathlib import Path
import shutil
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from watch import inspector, now, require, supervise

def small(t,mode):
    require(mode in ('normal','zombie','denied','cutoff'),'case')
    f=t/'small'
    f.mkdir(exist_ok=True)
    require(len(list(f.iterdir()))<7,'fixture budget')
    d=f/str(1+len(list(f.iterdir())))
    d.mkdir()
    w=t/('tiny-'+d.name)
    g=w/'game'
    g.mkdir(parents=True)
    exe=g/'Tiny'
    shutil.copy2(t/'bin/Tiny',exe)
    sb=d/'isolation.sb'
    sb.write_text(f'''(version 1)
(allow default)(deny network*)(deny process-fork)(deny process-exec)
(allow process-exec (literal "{exe}"))
(deny file-write*)(allow file-write* (subpath "{w}") (literal "/dev/null") (subpath "/dev/fd"))
(deny file-read* (subpath "{f}"))
''')
    cmd=['/usr/bin/sandbox-exec','-f',str(sb),str(exe),'quit' if mode in ('normal','zombie') else 'block']
    watch=supervise(cmd,{},g,d,inspector(t/'bin/observe.dylib'),now()+8,lambda:True,test=mode)
    watch['mode']=mode
    if watch['gone']:
        shutil.rmtree(w)
    watch['deleted']=not w.exists()
    (d/'watch.json').write_text(json.dumps(watch,sort_keys=True)+'\n')
    print(d,mode,watch.get('exit'),watch.get('gone'),watch['fault'],watch['samples'][:1],flush=True)
    require(watch['gone'] and watch['deleted'] and watch['waitPid']==watch['pid'] and watch.get('ready') and
            watch['exit']==dict(denied=125,cutoff=124,normal=0,zombie=0)[mode] and
            watch['fault']==('RuntimeError: fixture first error' if mode=='denied' else ''),'small exit')
if __name__=='__main__':
    for mode in sys.argv[2:]:
        small(Path(sys.argv[1]),mode)
