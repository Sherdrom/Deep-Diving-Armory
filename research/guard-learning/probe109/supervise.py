"""A single child, owned until wait4. No delayed grace for abnormal live samples."""
import json, os, signal, subprocess, time
from boundary import require, classify, verify_watch

def table():
    ps=subprocess.run(['/bin/ps','-axo','pid=,ppid=,rss=,stat=,comm='],capture_output=True,text=True,timeout=3,check=True)
    rows=[s.split(None,4) for s in ps.stdout.splitlines()]
    require(not ps.stderr and any(s[0]==str(os.getpid()) for s in rows),'ps unavailable')
    return rows

def absent(pid):
    return not any(str(pid) in row[:2] for row in table())

def measure(pid,start):
    t=time.monotonic()-start
    rows=table()
    mine=[s for s in rows if s[0]==str(pid)]
    children=[int(s[0]) for s in rows if s[1]==str(pid)]
    require(len(mine)<=1 and (not mine or mine[0][1]==str(os.getpid())),'ownership')
    s=mine[0] if mine else [None,None,0,'absent',None]
    net=subprocess.run(['/usr/sbin/lsof','-nP','-a','-p',str(pid),'-i','-Fptn'],capture_output=True,timeout=3)
    result=[net.returncode,len(net.stdout),len(net.stderr)]
    return dict(pid=pid,t=t,exe=s[4],state=s[3],rssKiB=int(s[2]),children=children,probe=result,
                ip=0 if result==[1,0,0] else None)

def journal(path):
    """The supervised child has no read or write access here."""
    def append(kind,data):
        line=json.dumps(dict(kind=kind,data=data),sort_keys=True,allow_nan=False)+'\n'
        with path.open('a') as f:
            f.write(line)
            f.flush()
            os.fsync(f.fileno())
    return append

def supervise(cmd,exe,cwd,env,log,limit,progress,interval=.20,record=lambda *_:None):
    w=dict(samples=[],limit=limit,fault='',gone=False)
    def closing(kind,data):
        try:record(kind,data)
        except OSError as exc:
            w.setdefault('journalError',str(exc))
            w['fault']=w['fault'] or 'journal unavailable'
    def alarm(*_): raise TimeoutError('watchdog')
    def collect(block=False):
        pid,status,usage=os.wait4(p.pid,0 if block else os.WNOHANG)
        if pid==0:return False
        p.returncode=os.waitstatus_to_exitcode(status)
        w.update(waitPid=pid,exit=p.returncode,maxRSSBytes=usage.ru_maxrss,elapsed=time.monotonic()-start)
        return True
    start=time.monotonic()
    p=subprocess.Popen(cmd,cwd=cwd,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
    w.update(pid=p.pid,started=start)
    prev=signal.signal(signal.SIGALRM,alarm)
    try:
        record('spawn',dict(pid=p.pid,exe=exe,started=start))
        signal.setitimer(signal.ITIMER_REAL,max(.01,limit-.3))
        while not collect():
            progress(time.monotonic()-start)
            s=measure(p.pid,start)
            w['samples'].append(s)
            record('sample',s)
            exited=collect()
            s['kind']=classify(s,exe,exited)
            if exited:break
            time.sleep(interval)
    except BaseException as e:
        w['fault']=type(e).__name__+': '+str(e)
    finally:
        signal.setitimer(signal.ITIMER_REAL,0)
        signal.signal(signal.SIGALRM,prev)
        if w['fault']:closing('first',dict(pid=p.pid,fault=w['fault']))
        if p.returncode is None and not collect():
            # Only the owned child can run. A signal error cannot replace the first fault.
            try:os.kill(p.pid,signal.SIGKILL)
            except OSError as e:
                w['signalError']=str(e)
                closing('signalError',dict(pid=p.pid,error=str(e)))
            collect(True)
        closing('wait',dict(pid=w['waitPid'],exit=w['exit'],elapsed=w['elapsed']))
        w['gone']=absent(p.pid)
        w['reapedAt']=time.monotonic()
        closing('gone',dict(pid=p.pid,gone=w['gone']))
    return w
