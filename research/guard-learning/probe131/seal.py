"""Preseal only. No pressure poll, approval material, lock creation or dispatch."""
import os,sys,shutil
from pathlib import Path
T=Path(sys.argv[1])
HERE=Path(__file__).resolve().parent
D=T/'pending'
sys.path[:0]=[str(D/'source'),str(HERE)]
from evidence import *
import control,project,build,offline


def prepare(t,d):
    need(not (t/'spent.json').exists() and not (t/'output').exists() and not any(t.glob('unit-*'))
         and not (d/'request.json').exists(),'not an unused build')
    b,a,m=build.inputs(t)
    need(pin(b/'receipt.json')==PREV and pin(t/'tree/Probe')==read(a/'engine.json')['Probe'],'reference')
    code=d/'code'
    code.mkdir(exist_ok=True)
    for f in HERE.iterdir():
        need(f.is_file() and f.suffix in ('.md','.py','.cs','.sh') and f.read_bytes().rstrip()+b'\n'==f.read_bytes(),f.name)
        if f.suffix=='.py':compile(f.read_text(),f.name,'exec')
        shutil.copyfile(f,code/f.name)
    for name in ['README.md','verify.sh']:shutil.copyfile(HERE/name,d/name)
    for f in ('control.py','evidence.py','rules.py','offline.py'):
        need(pin(HERE/f)==pin(d/'source'/f),'controller '+f)
    projected={}
    copied={}
    change={'spec122.py':b/'code/native130.py','boundary.py':b/'code/boundary.py',
            'meter.py':m/'source/meter.py','supervise.py':m/'source/supervise.py'}
    change.update({x:b/'source'/x for x in ('Entry.cs','Cleanup.cs','Cycle.cs','Identity.cs','Paths.cs')})
    for name,f in change.items():
        build.copy(f,d/'origins'/name)
        need(project.sources(name,f.read_text()).encode()==(d/'source'/name).read_bytes(),name)
        projected[name]=dict(input=pin(f),source=str(f.relative_to(t)))
    for f in (d/'source').iterdir():
        if f.name in projected or f.name in ('watch.py','make.py','Trust.cs'):continue
        origin=next(x for x in (b/'source'/f.name,a/'source'/f.name,m/'source'/f.name,code/f.name)
                    if x.is_file() and pin(x)==pin(f))
        copied[f.name]=dict(input=pin(origin),source=str(origin.relative_to(t)))
    for ref,name in ((a/'source/watch.py','watch.py'),(b/'code/make.py','make.py')):
        build.copy(ref,d/'origins'/name)
    index=read(d/'build.json')
    need(pin(t/'bin/observe.dylib')==index['observer'] and control.baseline()==read(d/'source.json')['base']==read(m/'source.json')['base'],'fingerprints')
    inventory=control.check_tree(t/'tree',read(d/'engine.json'))
    for name,val in [('inventory',inventory),('projection',dict(projected=projected,copied=copied,
            source=pin(d/'source.json'),engine=pin(d/'engine.json'),host=read(a/'engine.json')['Probe'],
            base127=key(read(m/'source.json')['base']),preflightHost=pin(t/'bcl/Flow'),preflightEntry=pin(t/'bcl/Flow.dll'),
            initialErrors=['CS0103 after outside try, fixed before build','PE selection included three platforms, narrowed to Mac'],
            native=0,smallProcessReason='BCL request denied before launch by approval review, offline checks only'))]:
        (d/(name+'.json')).write_bytes(encode(val))
    for name in LABELS:
        sb=profile(t,name,False)
        f=d/'plans'/name
        (f/'transport.sb').write_text(sb)
        (f/'policy.json').write_bytes(encode(dict(transport=sha(sb.encode()),original=sha(sb.replace('$HOME',str(Path.home())).encode()))))
    (d/'offline.json').write_bytes(encode(offline.suite(d)))
    return bundles(d,t)


if __name__=='__main__':
    need(T==T.resolve() and T.parent==Path('/private/tmp') and T.name.startswith('dda-probe131.')
        and T.stat().st_uid==os.getuid() and not T.stat().st_mode&0o077,'private staging')
    z,q=prepare(T,D)
    if sys.argv[2]=='seal':
        for name in LABELS:write(D/'plans'/name/'freeze.json',z[name])
        write(D/'request.json',q)
        need(sealed(D)==q,'re-read')
        print('pending',key(q))
    else:print('preview only',len(z))
