"""Private native launch only. No draft generation, fixture option or fallback to another batch."""
import sys,stat
from pathlib import Path
D=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(D/'source'))
from control import *


def external(t,q,digest):
    path=t.parent/('dda-review131.'+t.name.split('.')[-1]+'.json')
    need(path.parent==t.parent and not path.is_symlink(),'approval location')
    with path.open('rb') as stream:
        s=os.fstat(stream.fileno())
        need(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and s.st_uid==os.getuid() and s.st_mode&0o077==0
             and 0<s.st_size<8192,'private approval')
        raw=stream.read(8192)
    need(sha(raw)==digest,'reviewer digest')
    obj=json.loads(raw,object_pairs_hook=strict)
    need(encode(obj)==raw,'noncanonical review')
    return authority(q,obj,digest)


def stage_case(d,p,name,q):
    p.mkdir()
    (p/'source').mkdir()
    plan=d/'plans'/name
    for file in ('jobs.json','permit.json','plan.json','freeze.json'):shutil.copyfile(plan/file,p/file)
    for file in ('engine.json','proposed.json','deployment.json','source/route-v6.json'):shutil.copyfile(d/file,p/file)
    shutil.copytree(d/'history',p/'history')
    z=read(p/'freeze.json')
    need(key(z)==q['tuples'][LABELS.index(name)][4],'freeze projection')
    spec122.check(p,False,prelaunch=True)
    return z


def run(request_digest,grant_digest):
    t=D.parent
    need(t==t.resolve() and t.parent==Path('/private/tmp') and t.name.startswith('dda-probe131.')
         and t.stat().st_uid==os.getuid() and not t.stat().st_mode&0o077 and D==t/'pending','private root')
    need(pin(D/'request.json')==request_digest,'independent request pin')
    q=sealed(D)
    need(str(t)==q['root'] and not spec122.REVIEWED and not (t/'spent.json').exists()
         and not (t/'output').exists() and not any(t.glob('unit-*')),'spent or stale')
    trust=external(t,q,grant_digest)
    need(len(trust)==3 and pin(t/'bin/observe.dylib')==q['observer'],'external trust')
    need(check_tree(t/'tree',read(D/'engine.json'))==read(D/'inventory.json') and
         baseline()==read(D/'source.json')['base'],'deployment drift')
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    out=t/'output'
    # The only assignment is the previously validated external record, never the request.
    spec122.REVIEWED=trust
    start=now()
    lock(t/'spent.json',dict(request=request_digest,approval=grant_digest,at=start))
    out.mkdir()
    pressure=macos_pressure.PressureGuard()
    receipts=[]
    host=None
    try:
        for i,name in enumerate(LABELS):
            need(now()-start<885 and i==len(receipts) and all(x['status']=='PASS' for x in receipts),'prior incomplete')
            need(sealed(D)==q and external(t,q,grant_digest)==trust,'review changed')
            p=out/name
            z=stage_case(D,p,name,q)
            lock(p/'claim.json',dict(request=key(q),freeze=key(z),index=i,prior=list(map(key,receipts))))
            host=Host(t,p,name,False,host.meter if host else None)
            host.cut=start+900
            result=host.execute(pressure)
            need(result['pid'] not in [x['pid'] for x in receipts],'PID repeated')
            receipts.append(result)
            if result['status']!='PASS':break
        need(now()-start<=900,'batch deadline')
        state='PASS' if len(receipts)==3 and all(x['status']=='PASS' for x in receipts) else 'STOP'
        lock(out/'terminal.json',dict(status=state,attempts=len(receipts),end=now(),receipts=list(map(key,receipts)),
            authorized=False,updates=0,compare=state=='PASS'))
        print(state)
        return int(state!='PASS')
    except BaseException as exc:
        lock(out/'abort.json',dict(status='STOP',at=now(),completed=list(map(key,receipts)),kind=type(exc).__name__,
            detail=str(exc).replace(str(Path.home()),'$HOME')[:300],authorized=False,updates=0,compare=False))
        raise


if __name__=='__main__':
    need(len(sys.argv)==3,'requires external request and review digests')
    raise SystemExit(run(*sys.argv[1:]))
