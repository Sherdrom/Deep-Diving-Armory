"""One approved process only. No default entry, grant writer, retries or fixture switches."""
import sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import seal135 as seal
from seal135 import BASE,EPISODE,LABEL,need,key,pin,read,put,exists
import os
import resource
import shutil


def admit(d,request,review):
    t,z,q=seal.sealed(d,request)
    need(d==t/'pending' and d==d.resolve(),'wrong private path')
    seal.unused(t)
    trust=seal.external(t,q,review)
    seal.deployment(d,t,z)
    need(seal.external(t,q,review)==trust and len(trust)==1,'approval replaced')
    return t,z,q,trust


def prefix(p,meta,game,build,test=False):
    """This function cannot ACK. Preserve the diagnosis before the old empty-table gates."""
    import evidence
    offer=read(p/'gate0.ready')
    cap=p/'capture'
    ev=evidence.rows(cap/'events.jsonl')
    proof=dict(index=0,episode=game,pid=meta['pid'],nonce=meta['nonce'],
               events=pin(cap/'events.jsonl'),runtime=pin(cap/'runtime.jsonl'))
    need(seal.encode(offer)==seal.encode(proof) and ev and all(e['pid']==meta['pid'] for e in ev)
         and ev[-1]['kind']=='round_end' and ev[-1]['game']==game and ev[-1]['data']['episode']==game
         and not any(e['kind'] in ('ack','done','fault') for e in ev),'unbound or premature prefix')
    saved=dict(offer=pin(p/'gate0.ready'),events=proof['events'],runtime=proof['runtime'],
               owner=key(meta),length=len(ev),episode=game,ack=False,
               activity=[dict(line=i,kind=e['kind'],state=e['data']) for i,e in enumerate(ev,1)
                         if e['kind'] in ('isolated','clear_check')])
    try:
        record,=evidence.classify(ev,build,test)
        saved['diagnosis']=record
        diag=record['diagnostic134']
        need(not diag['canReuse'] and not diag['authorized'],'unexpected release')
    except Exception as exc:
        saved['failure']=dict(kind=type(exc).__name__,detail=str(exc)[:100])
        raise
    finally:put(p/'diagnosis-before-review.json',saved)
    return saved


def before_review(p,meta,game,build,original,test=False):
    saved=prefix(p,meta,game,build,test)
    result=original()
    need(not saved['diagnosis']['diagnostic134']['blocked'],'retention or incomplete')
    need([a['kind'] for a in saved['activity']]==['isolated','clear_check'],'activity order')
    import boundary
    for a in saved['activity']:boundary.table(a['state'])
    need(pin(p/'gate0.ready')==saved['offer'] and pin(p/'capture/events.jsonl')==saved['events'] and
         pin(p/'capture/runtime.jsonl')==saved['runtime'],'prefix changed')
    return result


def guarded(c,still):
    class Cold(c.Host):
        def check(self,site):
            row=super().check(site)
            still()
            return row

        def verify(self,status,sample,complete):
            original=super().verify
            if complete:return original(status,sample,True)
            need(not self.test and self.game==EPISODE and not self.admitted,'single barrier')
            result=before_review(self.p,self.meta,self.game,read(self.d/'build.json'),
                                 lambda:original(status,sample,False))
            still()
            return result

        def closing(self):
            super().closing()
            still()
    return Cold


def recovery(p,z):
    """Never turn a stopped trial into a pass. Validate cleanup even if the old reader failed."""
    w=read(p/'observed.json')
    m=read(p/'manifest.json')
    f=read(p/'finish.json')
    pid=m['pid']
    need(pid>0 and pid==w['pid']==w['waitPid']==f['pid'] and m['birth']==w['birth']>0 and
         m['parent']==w['owner'] and m['image']==z['image'] and m['entry']==z['entry'] and
         m['exe']==z['exe'] and w['gone'] and w['after']['code']==f['absent']['code']==1
         and f['deleted'] and f['base']==z['base'] and f['trust']==z['base']['trust']
         and w['began']<w['reapedAt']<=f['at']<w['began']+600,'unverified disappearance or cleanup')
    import evidence
    tail=evidence.rows(p/'boundary.jsonl')
    wait,=[a['data'] for a in tail if a['kind']=='wait']
    need(wait['pid']==pid and wait['exit']==w['exit'] and
         tail[-1]==dict(kind='gone',data=dict(pid=pid,gone=True)),'wait4 journal')
    return dict(waitPid=pid,gone=True,deleted=True,exit=w['exit'],basis=key(f['base']),completed=f['at'])


def stage(d,p,z):
    p.mkdir()
    for k in ('plan.json','jobs.json','permit.json','freeze.json','engine.json','history/reference.json','source/route-v6.json'):
        (p/k).parent.mkdir(exist_ok=True)
        shutil.copyfile(d/k,p/k)
        need(pin(p/k)==pin(d/k),'stage '+k)
    need(key(z)==pin(p/'freeze.json'),'freeze binding')


def run(d,req,review):
    t,z,q,trust=admit(d,req,review)
    import control as c
    need(not c.spec122.REVIEWED and not exists(t/'output'),'pre-authorized or stale')
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    token=dict(request=req,approval=review,freeze=key(z),episode=EPISODE,at=c.now())
    seal.unused(t)
    put(t/'exclusive',token)
    put(seal.claim(t),token)
    put(t/'spent.json',token)
    out=t/'output'
    out.mkdir()
    p=out/LABEL
    def still():
        need(seal.external(t,q,review)==trust and pin(d/'request.json')==req
             and all(read(x)==token for x in (seal.claim(t),t/'exclusive',t/'spent.json')),'revoked or changed')
    try:
        still()
        need(seal.sealed(d,req)==(t,z,q),'seal changed')
        c.spec122.REVIEWED=trust
        stage(d,p,z)
        put(p/'claim.json',dict(request=req,freeze=key(z),index=0,prior=[]))
        host=guarded(c,still)(t,p,LABEL,False,None)
        result=host.execute(c.macos_pressure.PressureGuard())
        audit=recovery(p,z)
        need(result['status'] in ('PASS','STOP') and not host.w.exists() and c.now()-token['at']<900,'terminal')
        info=dict(status=result['status'],result=key(result),recovery=audit)
    except BaseException as exc:
        info=dict(status='STOP',error=type(exc).__name__,reason=str(exc).replace(str(Path.home()),'$HOME')[:180])
        try:info['recovery']=recovery(p,z)
        except Exception as err:info['recoveryUnknown']=type(err).__name__
    info.update(request=req,authorized=False,updates=0,reuse=0)
    for name in ('first.json','observed.json','finish.json','stopped-prefix.json','diagnosis-before-review.json'):
        if (p/name).is_file():info[name]=pin(p/name)
    put(out/'terminal.json',info)
    print(info['status'])
    return int(info['status']!='PASS')


def expire(d,req):
    t,z,q=seal.sealed(d,req)
    need(d==t/'pending' and d==d.resolve(),'not installed')
    seal.unused(t)
    need(not exists(seal.approval(t)),'withdraw external approval before expiration')
    put(t/'exclusive',dict(expire=req))
    need(not exists(seal.approval(t)) and not exists(t/'spent.json') and not exists(t/'output'),'changed')
    put(t/'expired',dict(request=req))
    for k in ('tree','bin'):
        need((t/k).is_dir() and not (t/k).is_symlink(),'wrong directory')
        shutil.rmtree(t/k)
    print('EXPIRED',req)


if __name__=='__main__':
    os.umask(0o077)
    if len(sys.argv)==3 and sys.argv[1]=='expire':expire(BASE,sys.argv[2])
    elif len(sys.argv)==4 and sys.argv[1]=='run':raise SystemExit(run(BASE,*sys.argv[2:]))
    else:raise SystemExit('requires explicit run REQUEST_SHA EXTERNAL_SHA or expire REQUEST_SHA')
