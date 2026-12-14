"""Fresh private roots. Each independent acceptance and recovery precedes the next spawn."""
import sys,os,traceback,shutil,subprocess,signal
from pathlib import Path
from xml.etree import ElementTree as ET
sys.path.insert(0,str(Path(__file__).resolve().parent))
from gate121 import *

def deps(t):
    global review,v,mon,stage,sandbox,now
    sys.path.insert(0,str(HERE.parent/'probe108'))
    import stage
    from run import policy as sandbox
    sys.path.insert(0,str(t/'evidence/source'))
    import review121 as review,verify115 as v,monitor115 as mon
    from watch import now

def sources(p):
    for name in FILES121:
        b=(HERE/name).read_bytes()
        need(b.rstrip()+b'\n'==b,'newline '+name)
        target=p/'source'/name
        if name in read(p/'build.json')['source']:need(target.read_bytes()==b,name)
        else:target.write_bytes(b)

def paths(t,test,a):
    name='dry' if test else 'native'
    return t/'evidence'/name,t/(name+'-'+a),'Flow' if test else 'Probe'

def match(t,test,a):
    p=t/'evidence'
    f,w,x=paths(t,test,a)
    g=w/'game'
    b=read(p/'build.json')
    plan,r=release(p,test)
    j=plan['jobs']['NL'.index(a)]
    check(read(f/'plan.json'),read(f/'permit.json'),(plan,r),test)
    need(not any(k.is_symlink() for k in g.rglob('*')) and not (g/'DedicatedServer').exists() and
         not (g/'LocalMods/BarotraumaMCP').exists() and not (g/'guard.ready').exists(),'private')
    if not test:
        attr=ET.parse(g/'serversettings.xml').getroot().attrib
        for k in ('requireauthentication','ispublic','enableupnp','autorestart'):
            need([v.lower() for name,v in attr.items() if name.lower()==k]==['false'],k)
        need(not any((g/k).exists() for k in ('Flow','WorldTypes.cs','script.json','Flow.dll','policy.json')),'no fixture')
    extra={'job.json':key(j),'jobs.json':key(deployed(plan,j,b['dda'])),'plan.json':key(plan),'permit.json':key(r)}
    if a=='L':extra.update({'model.json':MODEL,'original.json':OLD,'state.json':STATE})
    else:need(not any((g/k).exists() for k in ('model.json','state.json','original.json')),'no learner')
    engine=b['bcl'] if test else read(p/'engine.json')
    if test:need(not any('Probe' in name or 'Barotrauma' in name or 'DedicatedServer' in name for name in engine),'BCL only')
    for k,h in {**engine,**extra}.items():need(pin(g/k)==h,k)
    need(hashes(t/'bin')==b['bin'] and stage.n.baseline()==sentinel(p),'paths')
    return extra

def lock(root,grant,value):
    marker=root/('dda-p121-spent-'+grant)
    with marker.open('xb') as stream:
        stream.write(encode(value))
        stream.flush()
        os.fsync(stream.fileno())
    return marker

def anchor(t):
    import io
    p=t/'evidence'
    n=stage.n
    g=t/'tree'
    need(n.baseline()==sentinel(p),'preflight installation changed')
    # Compare every Data file by content. No mutable external input is staged again.
    def data(root):return {str(x.relative_to(root)):pin(x) for x in (root/'Data').rglob('*') if x.is_file()}
    snapshot=data(g)
    need(snapshot==data(n.BASE),'data bytes')
    changed=sorted(k for k in snapshot if (g/k).stat().st_mtime_ns!=(n.BASE/k).stat().st_mtime_ns)
    need(changed==['Data/bannedplayers.xml','Data/karmasettings.xml'],'metadata changes')
    # Reproduce 108's in-memory redaction, compare every retained field except the lobby selection.
    parsed=ET.parse(n.BASE/'serversettings.xml')
    cfg=parsed.getroot()
    for k in list(cfg.attrib):
        if k.lower() in ('servername','servermessagetext','ispublic','requireauthentication','enableupnp','autorestart',
                         'saveserverlogs','allowmoddownloads','allowfiletransfers','password','port','queryport'):
            del cfg.attrib[k]
    cfg.attrib.update(ServerName='Probe',ServerMessageText='',IsPublic='False',RequireAuthentication='False',
        enableupnp='false',AutoRestart='False',SaveServerLogs='False',AllowModDownloads='False',
        AllowFileTransfers='False',password='',port='0',queryport='0')
    new=io.BytesIO()
    parsed.write(new,encoding='utf-8')
    old=ET.parse(g/'serversettings.xml').getroot()
    need([k for k in set(old.attrib)|set(cfg.attrib) if old.get(k)!=cfg.get(k)]==['SelectedSubmarine'],'lobby only')
    cfg.set('SelectedSubmarine',old.attrib['SelectedSubmarine'])
    restored=io.BytesIO()
    parsed.write(restored,encoding='utf-8')
    need(restored.getvalue()==(g/'serversettings.xml').read_bytes() and
        pin(g/'serversettings.xml')==read(p/'history/engine.json')['serversettings.xml'],'unmodified private settings')
    return dict(build=read(p/'source.json')['base'],preflight=sentinel(p),metadataOnly=changed,content=key(snapshot),
                lobbyOnly='SelectedSubmarine',sanitized=sha(new.getvalue()),staged=pin(g/'serversettings.xml'))

def proof_inputs(t,test):
    p=t/'evidence'
    for k,h in ARCHIVES.items():need(pin(HOME/(k+'.zip'))==h,'archive')
    for k in FILES121:need(pin(HERE/k)==pin(p/'source'/k),k)
    spec=read(p/'build.json')
    for k,h in spec['source'].items():need(pin(p/'source'/k)==h,k)
    need(pin(p/'source/monitor115.py')==pin(t/A/'source/monitor115.py') and
         pin(p/'source/PairPort.cs')==pin(t/B/'source/PairPort.cs') and
         pin(p/'source/Residual.cs')==pin(t/B/'source/Residual.cs'),'adapter drift')
    if not test:
        need(read(p/'precheck.json')['passed'] and key(review.pair(p,True))==pin(p/'dry/receipt.json')
            and pin(p/'dry/receipt.json')==read(p/'precheck.json')['pair'],'preflight')

def seal(t,test):
    p=t/'evidence'
    sources(p)
    deps(t)
    checkpath=p/'preflight-origin.json'
    evidence=anchor(t)
    if not checkpath.exists() and test:write(checkpath,evidence)
    need(read(checkpath)==evidence,'immutable origin')
    proof_inputs(t,test)
    plan,r=release(p,test)
    f,_,x=paths(t,test,'N')
    need(not (f/'freeze.json').exists() and not (t.parent/('dda-p121-spent-'+PERMIT)).exists(),'spent')
    b=read(p/'build.json')
    arms={}
    for j in plan['jobs']:
        a=j['arm']
        _,w,_=paths(t,test,a)
        w.mkdir(mode=0o700)
        for k in ['home/saves','tmp','capture']:(w/k).mkdir(parents=True)
        g=w/'game'
        subprocess.run(['/bin/cp','-cR',t/('bcl' if test else 'tree'),g],check=True,timeout=90)
        for k in ('plan.json','permit.json'):shutil.copyfile(f/k,g/k)
        write(g/'job.json',j)
        write(g/'jobs.json',deployed(plan,j,b['dda']))
        if a=='L':
            for k in ('model','state'):shutil.copyfile(p/'history'/(k+'.json'),g/(k+'.json'))
            shutil.copyfile(p/'probe109/policy.json',g/'original.json')
    for a in 'NL':
        _,w,_=paths(t,test,a)
        extra=match(t,test,a)
        sb=sandbox(w).replace('/game/Probe"','/game/'+x+'"')
        need(str(t/'evidence') in sb and str(t/'tree') in sb and str(t/('dry' if test else 'native'))+'-' in sb,'sandbox paths')
        (w/'policy.sb').write_text(sb)
        arms[a]=dict(exe=str(w/'game'/x),sandbox=sha(sb.encode()),inputs=extra)
    inventory=hashes(p)
    write(f/'freeze.json',dict(files=inventory,fixture=test,arms=arms,plan=key(plan),permit=key(r),
         build=pin(p/'build.json'),entry=b['entry'],dda=b['dda'],host=b['host'],engine=b['engine'],base=sentinel(p)))
    review.verify_gate(p,test)
    print('sealed',pin(f/'freeze.json'),flush=True)

def reload_only(p,test,a=None):
    name='dry' if test else 'native'
    d=p/name/a if a else p/name
    raw=subprocess.check_output([sys.executable,'-I','-B','source/review121.py',name,*([a] if a else [])],cwd=p,timeout=45)
    need(raw==(d/'receipt.json').read_bytes(),'independent '+str(a))
    return sha(raw)

def stop(p,label):
    detail=traceback.format_exc().replace(str(Path.home()),'$HOME')
    mon.append(p/'STOP.jsonl',label,dict(at=now(),traceback=detail))

def runarm(t,test,index):
    p=t/'evidence'
    f,plan,r,freeze=review.verify_gate(p,test)
    j=plan['jobs'][index]
    a=j['arm']
    _,w,x=paths(t,test,a)
    d=f/a
    g=w/'game'
    prior=None
    if index:
        prev=read(f/'N/accepted.json')
        prior=key(review.reread(p,test,0)[1])
        need(prior==prev['digest'] and not paths(t,test,'N')[1].exists() and prev['end']<=now(),'first arm acceptance')
    need(not (f/'STOP.jsonl').exists() and not d.exists() and match(t,test,a)==freeze['arms'][a]['inputs'],'fresh')
    d.mkdir()
    sb=w/'policy.sb'
    need(pin(sb)==freeze['arms'][a]['sandbox'],'profile')
    (d/'policy.sb').write_text(sb.read_text().replace(str(Path.home()),'$HOME'))
    cmd=['/usr/bin/sandbox-exec','-f',str(sb),str(g/x),'formal']
    home=str(w/'home')
    env=dict(HOME=home,TMPDIR=str(w/'tmp')+'/',DOTNET_EnableDiagnostics='0',DOTNET_CLI_TELEMETRY_OPTOUT='1',
        N8_RESEARCH_OUTPUT=str(w/'capture'),PATH='/usr/bin:/bin',LANG='en_US.UTF-8',CFFIXED_USER_HOME=home,
        DOTNET_CLI_HOME=home,XDG_DATA_HOME=home,XDG_CONFIG_HOME=home,XDG_CACHE_HOME=home,
        MONOMOD_HelperDropPath=str(w/'tmp'),BAROTRAUMA_GAME_DIR=str(g))
    begin=now()
    write(d/'intent.json',dict(began=begin,job=j,exe=cmd[3],profile=pin(sb),entry=pin(g/(x+'.dll')),deployment=pin(g/'jobs.json'),
          freeze=key(freeze),fixture=test,prior=prior))
    def staged():
        log=w/'capture/events.jsonl'
        return log.exists() and b'"kind":"stage"' in log.read_bytes()
    def timeout(*_):raise TimeoutError('window')
    inspect=mon.inspector(t/'bin/observe.dylib')
    v.TEST=j['episode'] if test else None
    v.KEY=None if test else j['episode']
    signal.signal(signal.SIGALRM,timeout)
    signal.setitimer(signal.ITIMER_REAL,595)
    status=None
    try:
        try:
            if test:mon.append(t/'children.jsonl','fixture',dict(game=j['episode'],entry=pin(g/'Flow.dll')))
            status=mon.supervise(cmd,env,g,d,inspect,begin+(24 if test else 565),staged,test='normal' if test else None)
            status.update(began=begin,trust=None if test else pin(g/'Data/approvedassemblies.xml'))
            write(d/'observed.json',status)
            if status['fault']:mon.append(f/'STOP.jsonl','watch',dict(first=status['fault'],pid=status['pid']))
            for k in (w/'capture').iterdir():
                need(k.is_file() and not k.is_symlink() and (k.name==j['episode']+'.registration' or
                    k.suffix=='.jsonl' and k.stem in review.judge107.CHANNELS+['runtime','events']),'capture')
                shutil.copyfile(k,d/k.name)
                need(pin(k)==pin(d/k.name),'preserve')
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
                need(post['code']==1 and base==freeze['base'] and not w.exists(),'cleanup')
        at=now()
        record,receipt=review.read_arm(p,test,index)
        write(d/'detail.json',record)
        write(d/'receipt.json',receipt)
        accepted=now()
        digest=reload_only(p,test,a)
        write(d/'accepted.json',dict(digest=digest,first=accepted-at,reload=now()-accepted,end=now()))
        print('accepted',a,receipt['pid'],receipt['tick'],record['stats'],flush=True)
    finally:signal.setitimer(signal.ITIMER_REAL,0)

def run(t,test,external,sealhash):
    p=t/'evidence'
    deps(t)
    proof_inputs(t,test)
    f,plan,r,freeze=review.verify_gate(p,test)
    need(key(r)==external and key(freeze)==sealhash and not (f/'STOP.jsonl').exists(),'external pins')
    proof=dict(permit=external,plan=key(plan),freeze=sealhash,jobs=r['jobDigests'],batch=1,retries=0)
    marker=lock(f if test else t.parent,external,proof)
    write(f/'spent.json',proof)
    try:
        for i in range(2):runarm(t,test,i)
        start=now()
        result=review.pair(p,test)
        write(f/'receipt.json',result)
        h=reload_only(p,test)
        write(f/'accepted.json',dict(receipt=h,seconds=now()-start))
        print('pair',result['status'],h,flush=True)
    except BaseException:
        stop(f,'pair')
        raise

def precheck(t):
    import copy
    p=t/'evidence'
    deps(t)
    f,plan,r,freeze=review.verify_gate(p,True)
    expected=release(p,True)
    native=release(p)
    verify=review.pair(p,True)
    need(key(verify)==reload_only(p,True),'pair reload')
    rejects={}
    def reject(label,call):
        try:call()
        except (KeyError,IndexError,ValueError,RuntimeError,FileExistsError,TypeError) as ex:
            rejects[label]=str(ex)[:120]
        else:raise ValueError(label+' accepted')
    reject('exclusive claim',lambda:lock(f,key(r),read(f/'spent.json')))
    reject('re-entry',lambda:run(t,True,key(r),key(freeze)))
    reject('wrong grant',lambda:check(plan,native[1],expected,True))
    reject('fixture mix',lambda:check(plan,r,native,False))
    reject('stale',lambda:check(read(p/'history/spent119.json'),r,native,False))
    for label,idx,k,value in [('arm',0,'arm','L'),('job',1,'episode',PAIR+'-N'),('model',1,'model',STATE),
        ('training cursor',1,'stream',dict(domain='sample',seed=110,start=212)),('auth',1,'authorized',True),
        ('opening',0,'opening','unapproved')]:
        variant=copy.deepcopy(native[0])
        variant['jobs'][idx][k]=value
        reject(label,lambda:check(variant,dict(native[1],plan=key(variant)),native,False))
    ev,raw=[review.rows(f/'L'/k) for k in ('events.jsonl','runtime.jsonl')]
    j=plan['jobs'][1]
    job,=deployed(plan,j,read(p/'build.json')['dda'])
    def mutate(label,events,k,field,val):
        a,b=copy.deepcopy((ev,raw))
        x=next(x for x in (a if events else b) if x['kind' if events else 'channel']==k)['data']
        x[field]=val
        reject(label,lambda:review.analyze(p,a,b,plan,j,job,r,True,''))
    mutate('role',True,'binding','arm','N')
    mutate('outcome',True,'life_endpoint','win',not review.one(ev,'life_endpoint')['win'])
    mutate('dead',True,'life_end','same',False)
    mutate('shadow',False,'execution','goal',0)
    mutate('mask',True,'proposal','mask',[])
    mutate('ticket',True,'choice','ticket',{})
    mutate('missing rank',False,'ranks','scores',[])
    mutate('registration',False,'starts','ids',[1,2])
    mutate('callback return',False,'callback_return','seq',-1)
    mutate('stop',False,'closure','end',2)
    reject('truncation',lambda:review.analyze(p,ev[:-3],raw,plan,j,job,r,True,''))
    w=read(f/'N/watch.json')
    for k,val in [('waitPid',-1),('gone',False),('fault','failure')]:
        reject('exit '+k,lambda:v.validate(f/'N',dict(w,**{k:val}),plan['jobs'][0]['episode'],True))
    num=len(review.rows(t/'children.jsonl'))
    need(2<=num<=12 and 25==len(rejects) and num+len(rejects)+3<=40,'preflight budget')
    need(not any(paths(t,True,a)[1].exists() for a in 'NL') and anchor(t)==read(p/'preflight-origin.json'),'clean')
    write(p/'precheck.json',dict(passed=True,children=num,negative=rejects,groups=num+len(rejects)+3,
          pair=key(verify),archive=read(p/'development.json'),native=0,training=0))
    print('preflight',len(rejects),num,flush=True)

def main():
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,'-I -B')
    t=root(sys.argv[1])
    verb=sys.argv[2]
    if verb=='dry':
        seal(t,True)
        run(t,True,key(release(t/'evidence',True)[1]),pin(t/'evidence/dry/freeze.json'))
    elif verb=='seal':
        need(sys.argv[3:]==[PERMIT],'release')
        seal(t,False)
    elif verb=='formal':
        need(len(sys.argv)==5 and sys.argv[3]==PERMIT,'permit')
        run(t,False,*sys.argv[3:])
    elif verb=='precheck':precheck(t)
    else:raise ValueError('phase')

if __name__=='__main__':main()
