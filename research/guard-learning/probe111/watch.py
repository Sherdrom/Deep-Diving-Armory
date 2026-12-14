"""Single-owner, bounded wait4 with a second, in-child absolute deadline."""
import ctypes
import json
import os
import signal
import subprocess
import time
from pathlib import Path


def now():
    return time.clock_gettime(time.CLOCK_MONOTONIC)


def require(ok,why):
    if not ok:
        raise ValueError(why)


def append(path,kind,data):
    with path.open('ab') as f:
        f.write((json.dumps(dict(kind=kind,data=data),sort_keys=True,allow_nan=False)+'\n').encode())
        f.flush()
        os.fsync(f.fileno())


def inspector(lib):
    inspect=ctypes.CDLL(str(lib)).inspect_child
    inspect.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.POINTER(ctypes.c_int64)]
    def sample(pid):
        buf=ctypes.create_string_buffer(4096)
        v=(ctypes.c_int64*8)()
        rc=inspect(pid,buf,v)
        return dict(at=now(),code=rc,exe=buf.value.decode(),pid=v[0],parent=v[1],state=v[2],
                    birth=v[3],children=v[4],fds=v[5],ip=v[6],otherSockets=v[7])
    return sample


def live(s,pid,owner,exe,birth):
    require(s['code']==0 and s['pid']==pid and s['parent']==owner and s['birth']==birth and birth>0,'unknown process')
    require(s['exe'] in ('/usr/bin/sandbox-exec',exe) and s['state'] in (2,3),'unexpected executable or state')
    require(s['children']==s['ip']==0 and s['fds']>0,'child or IP')


def reap_until(collect,until,clock=now,sleep=time.sleep):
    while clock()<until:
        if collect():
            return True
        sleep(.01)
    return collect()


def supervise(cmd,env,cwd,d,inspect,stop_at,stage,*,test=None):
    """All child waits are WNOHANG. Denial of kill still closes the keepalive pipe."""
    exe=cmd[3]
    owner=os.getpid()
    start=now()
    cold=min(start+(2.4 if test=='cutoff' else 177),stop_at-1)
    hard=stop_at-.7 if test else stop_at-12
    cold=min(cold,hard-.1)
    require(hard>start and cold>start,'no time')
    env=dict(env,COLD=str(cold),HARD=str(hard))
    w=dict(started=start,cold=cold,hard=hard,limit=stop_at-start,owner=owner,
           samples=[],fault='',staged=None,gone=False)
    def record(kind,data):
        append(d/'boundary.jsonl',kind,data)
    def fault(label,exc):
        message=type(exc).__name__+': '+str(exc)[:250]
        if not w['fault']:
            w['fault']=message
        try:
            append(d/'errors.jsonl',label,dict(pid=w['pid'],time=now(),detail=message))
        except OSError:
            w['storageFault']=True
    def collect():
        if child.returncode is not None:
            return True
        pid,status,usage=os.wait4(child.pid,os.WNOHANG)
        if not pid:
            return False
        child.returncode=os.waitstatus_to_exitcode(status)
        w.update(waitPid=pid,exit=child.returncode,elapsed=now()-start,maxRSSBytes=usage.ru_maxrss)
        record('wait',dict(pid=pid,exit=child.returncode,elapsed=w['elapsed']))
        return True
    with (cwd.parent/'private.log').open('xb') as log:
        child=subprocess.Popen(cmd,cwd=cwd,env=env,stdin=subprocess.PIPE,stdout=log,stderr=subprocess.STDOUT,
                               start_new_session=True,bufsize=0)
    w['pid']=child.pid
    try:
        record('spawn',dict(pid=child.pid,exe=exe,started=start))
        while True:
            time.sleep(.08 if test else .16)
            if collect():
                break
            require(now()<hard,'outer cutoff')
            s=inspect(child.pid)
            w['samples'].append(s)
            record('sample',s)
            if s['code']==2:
                require(s['pid']==child.pid and s['parent']==owner and s['state']==5 and
                        s['birth']==w['birth'] and reap_until(collect,min(now()+.3,stop_at)),'unconfirmed zombie')
                s['kind']='reaped'
                break
            w.setdefault('birth',s['birth'])
            live(s,child.pid,owner,exe,w['birth'])
            s['kind']='live'
            if 'ready' not in w:
                f=cwd/'guard.ready'
                if not f.exists():
                    require(now()<cold,'guard unavailable')
                    continue
                fields=f.read_text().split()
                require(len(fields)==4 and int(fields[0])==child.pid and start<=float(fields[1])<=now()
                        and abs(float(fields[2])-cold)<1e-6 and abs(float(fields[3])-hard)<1e-6,'guard identity')
                w['ready']=fields
                append(d/'guard.jsonl','ready',fields)
            if test=='zombie':
                time.sleep(.36)
                z=inspect(child.pid)
                append(d/'edge.jsonl','unreaped',z)
                require(z['code']==2 and z['state']==5 and z['birth']==w['birth'] and collect(),'zombie fixture')
                break
            if test=='denied':
                raise RuntimeError('fixture first error')
            if w['staged'] is None and test!='cutoff':
                require(now()<cold,'cold cutoff')
                if stage():
                    require(child.stdin.write(b'S')==1,'stage ack')
                    w['staged']=now()-start
                    append(d/'guard.jsonl','staged',w['staged'])
        require(w['exit']==(124 if test=='cutoff' else 0),'child exit '+str(w['exit']))
    except BaseException as e:
        fault('first',e)
    finally:
        if child.returncode is None:
            try:
                if not collect():
                    if test=='denied':
                        raise PermissionError('injected denial')
                    os.kill(child.pid,signal.SIGKILL)
                    append(d/'errors.jsonl','signal',dict(pid=child.pid,signal='KILL',time=now()))
            except BaseException as e:
                fault('signal',e)
        try:
            child.stdin.close()
        except OSError as e:
            fault('pipe',e)
        try:
            require(reap_until(collect,min(now()+4,stop_at)),'bounded reap expired')
            w['after']=inspect(child.pid)
            w['gone']=w['after']['code']==1
            w['reapedAt']=now()
            record('gone',dict(pid=child.pid,gone=w['gone']))
            require(w['gone'] and w['reapedAt']<stop_at,'missing independent exit')
        except BaseException as e:
            fault('reap',e)
        append(d/'guard.jsonl','tail',dict(pid=child.pid,wait=w.get('waitPid'),gone=w['gone'],fault=w['fault']))
    return w
