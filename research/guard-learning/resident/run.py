"""Execute one user-requested isolated experiment by its externally supplied freeze digest."""
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

HERE=Path(__file__).resolve().parent
T=HERE.parent.parent


def schedule(mode):
    if mode=='diagnose':return [['d']],1
    if mode=='warm':return [['w']],2
    if mode=='duo':return [['a','b']],1
    if mode=='pair':return [['a','b']],2
    if mode=='bench':
        return [['s1a'],['s1b'],['p1a','p1b'],['p2a','p2b'],['s2a'],['s2b'],['s3a'],['s3b'],['p3a','p3b']],2
    raise ValueError('unknown mode')


def validate(t,pin):
    d=t/'pending'
    def demand(value,why):
        if not value:raise ValueError(why)
    uid=os.getuid()
    demand(t==t.resolve() and t.parent.parent==Path('/private/tmp') and
           re.fullmatch(r'dda-resident\.[A-Za-z0-9]{8}',t.parent.name) and
           re.fullmatch('[a-z][a-z0-9]{1,15}',t.name) and
           all(x.stat().st_uid==uid and not x.stat().st_mode&0o077 for x in (t,t.parent)), 'workspace')
    def sha(f):
        demand(f.is_file() and not f.is_symlink() and f.stat().st_nlink==1,'private file')
        return hashlib.sha256(f.read_bytes()).hexdigest()
    def files(root):
        result={}
        for f in root.rglob('*'):
            demand(not f.is_symlink(),'link')
            if not f.is_dir():result[f.relative_to(root).as_posix()]=sha(f)
        return result
    r=d/'request.json'
    demand(sha(r)==pin and not any(os.path.lexists(t/n) for n in ('spent.json','revoked','failed.json','summary.json')),'request or reuse')
    v=json.loads(r.read_bytes())
    demand(v['schema']=='local-engineering/1' and v['root']==str(t) and not v['training'] and v['updates']==0
           and v['model'] is None and v['cap'] in (1,2) and v['delay']==4,'scope')
    demand((v['groups'],v['cap'])==schedule(v['mode']),'unapproved topology')
    keys=[j for z in v['table'].values() for j in z['keys']]
    demand(len(keys)==len(set(keys))==len(v['table'])*v['cap'] and all(
           z['keys']==[f"res-{t.parent.name.split('.')[-1]}-{t.name}-{n}-{i}-N" for i in range(v['cap'])]
           for n,z in v['table'].items()),'episode alias')
    labels=[k for wave in v['groups'] for k in wave]
    demand(all(1<=len(wave)<=2 for wave in v['groups']) and len(set(labels))==len(labels) and
           set(labels)==set(v['table']) and all(s.isalnum() for s in labels),'worker identity')
    demand(files(d)==dict(v['files'],**{'request.json':pin}) and files(t/'output')==v['expected'] and
           sha(t/'bin/observe.dylib')==v['helper'],'release bytes')
    return v


def guarded(c):
    class Host(c.Host):
        def snapshot_failure(self):
            # Keep coarse hosting errors without copying paths, engine logs or user text.
            if self.first and (self.w/'private.log').is_file():
                with (self.w/'private.log').open('rb') as fp:
                    raw=fp.read(32768).lower()
                patterns=['hostfxr','hostpolicy','realpath','permission denied','operation not permitted',
                          'failed to resolve','failed to load','not found','invalid argument','coreclr',
                          'unhandled exception','unauthorizedaccess','system.io.','typeload','assembly']
                c.lock(self.p/'hosting.json',dict(markers=[s for s in patterns if s.encode() in raw],
                         bytes=(self.w/'private.log').stat().st_size))
            super().snapshot_failure()

        def check(self,site):
            c.need(not (self.t/'revoked').exists(),'revoked')
            return super().check(site)
        def verify(self,status,sample,complete):
            if not complete:
                index=len(self.admitted)
                p=self.p
                f=p/'capture/events.jsonl'
                c.lock(p/f'prefix{index}.json',dict(events=c.pin(f),runtime=c.pin(p/'capture/runtime.jsonl'),
                    index=index,offer=c.pin(p/f'gate{index}.ready'),pid=self.pid,freeze=c.key(self.z),
                    total=len(c.rows(f)),beforeAck=True))
            result=super().verify(status,sample,complete)
            if not complete:
                c.need(not (self.t/'revoked').exists() and c.pin(f)==c.read(p/f'prefix{index}.json')['events'],
                       'revoked or prefix changed')
            return result
    return Host


def main(digest):
    os.umask(0o077)
    v=validate(T,digest)
    sys.path.insert(0,str(HERE))
    import control as c
    import audit
    t=T
    c.need(c.key(c.inventory(t/'tree'))==v['tree'],'deploy drift')
    if len(v['table'])>1:
        import waves
        waves.launch(t,v,digest,guarded(c))
        return
    label,=v['table']
    p=t/'output'/label
    c.spec122.check(p,False,prelaunch=True)
    z=c.read(p/'freeze.json')
    c.need(c.baseline()==z['base'] and z['observer']==v['helper'] and z['host']==c.pin(t/'tree/Probe'),'preflight')
    c.lock(t/'spent.json',dict(request=digest,at=c.now(),keys=v['table'],training=False))
    c.lock(p/'claim.json',dict(request=digest,freeze=c.key(z),label=label,at=c.now()))
    try:
        h=guarded(c)(t,p,label,False,None)
        result=h.execute(c.macos_pressure.PressureGuard())
        c.need(result['status']=='PASS','release gate')
        summary=audit.worker(p,t/'pending')
        c.lock(t/'summary.json',summary)
        print(summary['status'],summary['jobs'],flush=True)
    except BaseException as exc:
        c.lock(t/'failed.json',dict(first=c.read(p/'first.json') if (p/'first.json').is_file() else None,
            type=type(exc).__name__,error=str(exc)[:250].replace(str(Path.home()),'$HOME'),
            at=c.now(),request=digest,admitted=False))
        raise


if __name__=='__main__':
    if len(sys.argv)!=2:raise ValueError('expected frozen request SHA256')
    main(sys.argv[1])
