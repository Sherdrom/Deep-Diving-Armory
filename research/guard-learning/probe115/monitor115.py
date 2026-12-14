"""One child, one release. No liveness queries after release until wait4 has returned."""
import ctypes,os,subprocess,signal,secrets,time
import verify115 as v
from watch import now,require,append,reap_until,live

def inspector(lib):
    inspect=ctypes.CDLL(str(lib)).inspect_child
    inspect.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.POINTER(ctypes.c_int64)]
    def sample(pid):
        buf=ctypes.create_string_buffer(4096)
        x=(ctypes.c_int64*12)()
        rc=inspect(pid,buf,x)
        return dict(at=now(),code=rc,exe=buf.value.decode(),pid=x[0],parent=x[1],state=x[2],
                    birth=x[3],children=x[4],fds=x[5],ip=x[6],otherSockets=x[7],procErrno=x[8],sysctlErrno=x[9],
                    tableBytes=x[10],expectedBytes=x[11])
    return sample

def supervise(cmd,env,cwd,d,inspect,stop_at,stage,*,test=None):
    intent=v.read(d/'intent.json')
    game=intent['job']['episode']
    fixture=intent['fixture']
    exe=cmd[3]
    require((game,fixture)==((v.TEST,True) if test else (v.KEY,False)) and intent['exe']==exe,'scope')
    require(all(not (cwd/k).exists() for k in ('guard.ready','exit.ready','exit.ack','guard.tmp','offer.tmp'))
            and not (d/'handoff.jsonl').exists(),'stale barrier')
    owner=os.getpid()
    nonce=secrets.token_hex(32)
    start=now()
    hard=stop_at-(1.5 if test else 12)
    cold=min(start+177,hard-.3)
    require(start<cold<hard<start+590,'budget')
    w=dict(started=start,cold=cold,hard=hard,limit=stop_at-start,owner=owner,nonce=nonce,
           samples=[],fault='',staged=None,gone=False)
    env=dict(env,COLD=str(cold),HARD=str(hard),GAME=game,CHALLENGE=nonce,OWNER=str(owner))
    def hand(k,obj):append(d/'handoff.jsonl',k,obj)
    def record(k,obj):append(d/'boundary.jsonl',k,obj)
    def fault(label,exc):
        message=type(exc).__name__+': '+str(exc)[:250]
        if not w['fault']:w['fault']=message
        try:append(d/'errors.jsonl',label,dict(pid=w['pid'],time=now(),detail=message))
        except OSError:w['storageFault']=True
    def collect():
        if child.returncode is not None:return True
        pid,status,usage=os.wait4(child.pid,os.WNOHANG)
        if not pid:return False
        child.returncode=os.waitstatus_to_exitcode(status)
        w.update(waitPid=pid,exit=child.returncode,elapsed=now()-start,maxRSSBytes=usage.ru_maxrss)
        record('wait',dict(pid=pid,exit=child.returncode,elapsed=w['elapsed']))
        return True
    def sample():
        s=inspect(child.pid)
        w['samples'].append(s)
        record('sample',s)
        w.setdefault('birth',s['birth'])
        live(s,child.pid,owner,exe,w['birth'])
        s['kind']='live'
        return s
    def fields(k):
        f=cwd/k
        require(f.is_file() and not f.is_symlink() and f.stat().st_nlink==1,'barrier file '+k)
        return f.read_text().split()
    hand('challenge',dict(game=game,nonce=nonce,owner=owner,started=start,exe=exe,cold=cold,hard=hard))
    with (cwd.parent/'private.log').open('xb') as log:
        child=subprocess.Popen(cmd,cwd=cwd,env=env,stdin=subprocess.PIPE,stdout=log,stderr=subprocess.STDOUT,
                               start_new_session=True,bufsize=0)
    w['pid']=child.pid
    try:
        record('spawn',dict(pid=child.pid,exe=exe,started=start))
        while True:
            time.sleep(.08 if test else .16)
            require(not collect(),'exit before release')
            require(now()<hard,'outer cutoff')
            sample()
            if 'ready' not in w:
                require(now()<cold,'cold cutoff')
                if not (cwd/'guard.ready').exists():continue
                f=fields('guard.ready')
                require(len(f)==4 and int(f[0])==child.pid and start<=float(f[1])<=now()
                        and abs(float(f[2])-cold)<1e-6 and abs(float(f[3])-hard)<1e-6,'guard identity')
                w['ready']=f
                append(d/'guard.jsonl','ready',f)
            if w['staged'] is None:
                require(now()<cold,'stage cutoff')
                if not stage():continue
                w['stageSend']=now()
                require(w['stageSend']<cold and child.stdin.write(b'S')==1,'stage ack')
                w['staged']=now()-start
                append(d/'guard.jsonl','staged',w['staged'])
            if not (cwd/'exit.ready').exists():continue
            offer=fields('exit.ready')
            hand('offer',offer)
            summary=v.tail(cwd.parent/'capture',game,child.pid,fixture)
            require(v.attest(offer,w,game,summary)<=now()<hard and summary['boot']==intent['entry']
                    and not (cwd/'exit.ack').exists(),'early or stale offer')
            hand('validated',dict(at=now(),summary=summary))
            s=sample()
            v.live(s,w,exe)
            hand('last',dict(index=len(w['samples']),sample=s))
            if test in ('pipe','withhold'):
                if test=='pipe':child.stdin.close()
                require(reap_until(collect,hard+.6),'negative deadline')
                raise ValueError('exit without permission')
            release=now()
            require(s['at']<=release<hard and not collect(),'lost before release')
            hand('release',dict(at=release,pid=child.pid,birth=w['birth'],nonce=nonce,index=len(w['samples'])))
            require(now()<hard and child.stdin.write(b'R')==1,'release pipe')
            require(reap_until(collect,min(hard,release+(1 if test=='hang' else 5))),'release wait expired')
            require(w['waitPid']==child.pid and w['exit']==0 and now()<hard,'exit status')
            ack=fields('exit.ack')
            hand('ack',ack)
            require(release<=v.attest(ack,w,game,summary)<=start+w['elapsed'],'ack timing')
            break
    except BaseException as exc:fault('first',exc)
    finally:
        if child.returncode is None:
            try:
                if not collect():
                    os.kill(child.pid,signal.SIGKILL)
                    append(d/'errors.jsonl','signal',dict(pid=child.pid,signal='KILL',time=now()))
            except BaseException as exc:fault('signal',exc)
        try:child.stdin.close()
        except OSError as exc:fault('pipe',exc)
        try:
            require(reap_until(collect,min(now()+4,stop_at)),'bounded reap expired')
            w['after']=inspect(child.pid)
            w['gone']=w['after']['code']==1
            w['reapedAt']=now()
            record('gone',dict(pid=child.pid,gone=w['gone']))
            require(w['gone'] and w['reapedAt']<stop_at,'missing independent exit')
        except BaseException as exc:fault('reap',exc)
        append(d/'guard.jsonl','tail',dict(pid=child.pid,wait=w.get('waitPid'),gone=w['gone'],fault=w['fault']))
    return w
