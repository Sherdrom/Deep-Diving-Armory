"""Exclusive attempt. The child cannot start a second world until its own prefix has passed."""
import sys,shutil,subprocess,signal,traceback
from pathlib import Path
from xml.etree import ElementTree as ET
sys.path.insert(0,str(Path(__file__).resolve().parent))
from spec122 import *

def deps(t):
    global review,v,mon,stage,sandbox,now
    sys.path.insert(0,str(HERE.parent/'probe108'))
    import stage
    from run import policy as sandbox
    sys.path.insert(0,str(t/'evidence/source'))
    import audit122 as review,verify115 as v,monitor115 as mon
    from watch import now

def match(t,test,w):
    p=t/'evidence'
    g=w/'game'
    b=read(p/'build.json')
    plan,r,jobs=check(p,test)
    need(not any(k.is_symlink() for k in g.rglob('*')) and not (g/'DedicatedServer').exists() and
         not (g/'LocalMods/BarotraumaMCP').exists() and not (g/'guard.ready').exists(),'private')
    if not test:
        attr=ET.parse(g/'serversettings.xml').getroot().attrib
        for k in ('requireauthentication','ispublic','enableupnp','autorestart'):
            need([v.lower() for name,v in attr.items() if name.lower()==k]==['false'],k)
        need(not any((g/k).exists() for k in ('Flow','WorldTypes.cs','script.json','Flow.dll','policy.json')),'no fixture')
    need(not any((g/k).exists() for k in ('model.json','state.json','original.json')),'no learner')
    engine=b['bcl'] if test else read(p/'engine.json')
    if test:need(not any('Probe' in name or 'Barotrauma' in name or 'DedicatedServer' in name for name in engine),'BCL only')
    for k,h in {**engine,'jobs.json':key(jobs),'plan.json':key(plan),'permit.json':key(r)}.items():need(pin(g/k)==h,k)
    need(hashes(t/'bin')==b['bin'] and stage.n.baseline()==b['base'],'paths')

def lock(marker,value):
    with marker.open('xb') as stream:
        stream.write(encode(value))
        stream.flush()
        os.fsync(stream.fileno())

def prepare(t,test):
    p=t/'evidence'
    need(not (p/'native/freeze.json').exists(),'spent')
    if test:
        for k in FILES:
            b=(HERE/k).read_bytes()
            need(b==b.rstrip()+b'\n','newline '+k)
            target=p/'source'/k
            if k.endswith('.cs'):need(pin(target)==sha(b),'rebuild '+k)
            else:target.write_bytes(b)
    deps(t)
    for k in FILES:need(pin(HERE/k)==pin(p/'source'/k),'frozen source '+k)
    for k,h in ARCHIVES.items():need(pin(ARCH/(k+'.zip'))==h,k)
    plan,r,jobs=check(p,test)
    name='dry' if test else 'native'
    x='Flow' if test else 'Probe'
    w=t/('fixture' if test else 'match')
    f=p/name
    if test:
        if not (p/'deadline.json').exists():write(p/'deadline.json',review.historical(t))
        else:need(pin(p/'deadline.json')==pin(t/'preflight1/evidence/deadline.json') and
            pin(p/'source/journal.py')==pin(t/'preflight1/evidence/source/journal.py'),'unchanged deadline proof')
    else:
        need(read(p/'precheck.json')['passed'] and key(review.evidence(p,True)[0])==pin(p/'dry/receipt.json'),'fixture')
    g=w/'game'
    marker=(t if test else t.parent)/('dda-p122-spent-'+key(r))
    need(not marker.exists() and not (f/'freeze.json').exists(),'permit spent')
    w.mkdir(mode=0o700)
    for k in ['home/saves','tmp','capture']:(w/k).mkdir(parents=True)
    subprocess.run(['/bin/cp','-cR',t/('bcl' if test else 'tree'),g],check=True,timeout=90)
    for k in ('plan.json','permit.json','jobs.json'):shutil.copyfile(f/k,g/k)
    match(t,test,w)
    b=read(p/'build.json')
    sb=sandbox(w).replace('/game/Probe"','/game/'+x+'"')
    need(all(str(t/k) in sb for k in ('evidence','tree','compile','bcl')),'read restrictions')
    (w/'policy.sb').write_text(sb)
    z=dict(files=hashes(p),fixture=test,plan=key(plan),permit=key(r),deployment=key(jobs),build=key(b),
           base=b['base'],exe=str(g/x),entry=pin(g/(x+'.dll')),sandbox=sha(sb.encode()),
           transport=sha(sb.replace(str(Path.home()),'$HOME').encode()))
    write(f/'freeze.json',z)
    need(review.frozen(p,test)==z,'preseal')
    print(name,'freeze',key(z),flush=True)
    return w,f,z,marker

def stop(f,label):
    detail=traceback.format_exc().replace(str(Path.home()),'$HOME')
    mon.append(f/'STOP.jsonl',label,dict(at=now(),traceback=detail))

def execute(t,test,w,f,z,marker):
    p=t/'evidence'
    plan,r,jobs=check(p,test)
    d=f/'batch'
    g=w/'game'
    j=plan['jobs'][0]
    sb=w/'policy.sb'
    need(review.frozen(p,test)==z and pin(sb)==z['sandbox'],'gate')
    match(t,test,w)
    claim=dict(freeze=key(z),plan=key(plan),permit=key(r),deployment=key(jobs))
    lock(marker,claim)
    write(f/'spent.json',claim)
    d.mkdir()
    (d/'policy.sb').write_text(sb.read_text().replace(str(Path.home()),'$HOME'))
    cmd=['/usr/bin/sandbox-exec','-f',str(sb),z['exe'],'formal']
    home=str(w/'home')
    env=dict(HOME=home,TMPDIR=str(w/'tmp')+'/',DOTNET_EnableDiagnostics='0',DOTNET_CLI_TELEMETRY_OPTOUT='1',
        N8_RESEARCH_OUTPUT=str(w/'capture'),PATH='/usr/bin:/bin',LANG='en_US.UTF-8',CFFIXED_USER_HOME=home,
        DOTNET_CLI_HOME=home,XDG_DATA_HOME=home,XDG_CONFIG_HOME=home,XDG_CACHE_HOME=home,
        MONOMOD_HelperDropPath=str(w/'tmp'),BAROTRAUMA_GAME_DIR=str(g))
    begin=now()
    write(d/'intent.json',dict(began=begin,job=j,exe=cmd[3],profile=pin(sb),entry=z['entry'],deployment=pin(g/'jobs.json'),
          freeze=key(z),fixture=test))
    def stage_count():
        log=w/'capture/events.jsonl'
        return log.read_bytes().count(b'"kind":"stage"') if log.exists() else 0
    approvals=[]
    def checkpoint(cwd,d,status,fixture,sample):
        ix=len(approvals)
        if ix and not test and 'secondStaged' not in status:
            need(now()-approvals[0]['sent']<177,'second load')
            if stage_count()==2:status['secondStaged']=now()
        if ix==2:return
        request=cwd/f'gate{ix}.ready'
        if not request.exists():return
        start=now()
        need(not request.is_symlink() and request.stat().st_nlink==1 and not (cwd/f'gate{ix}.ack').exists(),'stale approval')
        shutil.copyfile(request,d/request.name)
        incoming=read(d/request.name)
        need(incoming['nonce']==status['nonce'] and incoming['pid']==status['pid'] and incoming['index']==ix,'wrong offer')
        results,ev=review.tapes(p,w/'capture',test,status,z,ix+1,False)
        for n,(rec,offer) in enumerate(results):
            need(offer==read(d/f'gate{n}.ready') and (n==ix or key(rec)==approvals[n]['record']),'round commitment')
        digest=pin(d/request.name)
        need(not ix or review.one(ev,'ack')['offer']==approvals[0]['digest'],'first release')
        live=sample()
        v.live(live,status,z['exe'])
        need(pin(request)==digest and now()<status['hard'] and now()-start<24,'approval cutoff')
        row=dict(begin=start,live=live['at'],sample=len(status['samples']),sent=now(),digest=digest,offer=incoming,record=key(rec))
        mon.append(d/'approvals.jsonl','verified',row)
        approvals.append(row)
        tmp=cwd/f'gate{ix}.tmp'
        with tmp.open('x') as out:out.write(digest)
        os.rename(tmp,cwd/f'gate{ix}.ack')
        print('gate',ix,rec['verdict']['ticks'],rec['cleared']['old'],flush=True)
    v.checkpoint=checkpoint
    def timeout(*_):raise TimeoutError('window')
    inspect=mon.inspector(t/'bin/observe.dylib')
    v.TEST=j['episode'] if test else None
    v.KEY=None if test else j['episode']
    signal.signal(signal.SIGALRM,timeout)
    signal.setitimer(signal.ITIMER_REAL,595)
    status=None
    try:
        try:
            if test:mon.append(t/'children.jsonl','fixture',dict(game=j['episode'],entry=z['entry']))
            status=mon.supervise(cmd,env,g,d,inspect,begin+(32 if test else 565),lambda:stage_count()>=1,test='normal' if test else None)
            status.update(began=begin,trust=None if test else pin(g/'Data/approvedassemblies.xml'))
            write(d/'observed.json',status)
            if status['fault']:mon.append(f/'STOP.jsonl','watch',dict(first=status['fault'],pid=status['pid']))
            for k in (w/'capture').iterdir():
                need(k.is_file() and not k.is_symlink() and (k.name in [job['episode']+'.registration' for job in jobs] or
                    k.suffix=='.jsonl' and k.stem in review.judge107.CHANNELS+['runtime','events']),'capture')
                shutil.copyfile(k,d/k.name)
                need(pin(k)==pin(d/k.name),'preserve')
            if test and status['fault']:
                print((w/'private.log').read_text(errors='replace')[-1000:])
            need(not status['fault'] and status['gone'] and status['waitPid']==status['pid'],'watch')
        except BaseException:
            stop(f,'capture')
            raise
        finally:
            if status and status['gone'] and status.get('waitPid')==status['pid']:
                shutil.rmtree(w)
                status.update(removedAt=now(),deleted=not w.exists())
                write(d/'watch.json',status)
                post=inspect(status['pid'])
                base=stage.n.baseline()
                write(d/'finish.json',dict(pid=status['pid'],absent=post,baseline=base,deleted=not w.exists(),end=now()))
                need(post['code']==1 and base==z['base'] and not w.exists(),'cleanup')
        at=now()
        receipt,games=review.evidence(p,test)
        for ix,(record,_) in enumerate(games):write(d/f'round{ix+1}.json',record)
        write(f/'receipt.json',receipt)
        reload_at=now()
        raw=subprocess.check_output([sys.executable,'-I','-B','source/audit122.py',f.name],cwd=p,timeout=25)
        need(raw==encode(receipt),'independent receipt')
        write(f/'accepted.json',dict(receipt=sha(raw),review=reload_at-at,independent=now()-reload_at,end=now()))
        print(receipt['status'],sha(raw),flush=True)
    finally:signal.setitimer(signal.ITIMER_REAL,0)

def perturb(t,f,z):
    # Test the same ordered decoder without rewriting any retained transcript.
    import copy
    p=t/'evidence'
    d=f/'batch'
    ev=review.rows(d/'events.jsonl')
    raw=review.rows(d/'runtime.jsonl')
    w=read(d/'watch.json')
    out={}
    for label in ('first-game-ticket','foreign-feedback','active-cache','old-ack','no-terminal','no-clear'):
        x=copy.deepcopy(ev)
        start=next(i for i,a in enumerate(x) if a['kind']=='binding')
        second=next(i for i,a in enumerate(x) if i>start and a['kind']=='binding')
        def event(kind):return next(a for a in x[second:] if a['kind']==kind)
        if label=='first-game-ticket':event('proposal')['data']['ticket']['game']=x[start]['game']
        if label=='foreign-feedback':event('life_request')['data']['slot']=1
        if label=='active-cache':event('clear_check')['data']['table']['counters'][5]=1
        if label=='old-ack':x[second-1]['game']=x[second]['game']
        if label=='no-terminal':event('life_endpoint')['data']['terminal']=False
        if label=='no-clear':event('clear')['kind']='missing'
        original=review.rows
        try:
            review.rows=lambda path:x if path.name=='events.jsonl' else original(path)
            review.tapes(p,d,True,w,z,2,True)
        except (ValueError,KeyError,AssertionError) as e:out[label]=str(e)
        else:raise ValueError('accepted '+label)
        finally:review.rows=original
    return out

def main():
    t=root(sys.argv[1])
    need(sys.argv[2:] in (['dry'],['native']),'mode')
    test=sys.argv[2]=='dry'
    w,f,z,marker=prepare(t,test)
    try:
        execute(t,test,w,f,z,marker)
        if test:
            try:lock(marker,{})
            except FileExistsError:pass
            else:raise ValueError('reentry')
            negatives=perturb(t,f,z)
            count=len(review.rows(t/'children.jsonl'))
            need(count<=11,'process budget')
            write(t/'evidence/precheck.json',dict(passed=True,dry=pin(f/'receipt.json'),reentry='denied',children=count,metadata=4,mutations=negatives,
                deadline=pin(t/'evidence/deadline.json'),training=False,prelaunch=0))
    except BaseException:
        stop(f,'stop')
        raise
if __name__=='__main__':main()
