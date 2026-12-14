"""Single-read, fail-closed guards. Empty RSS inputs mean a host-only call, never a zero measurement."""
from spec125 import *
from watch import append,now
from journal import rows
import threading

FIELDS=('physical','pressure','disk')
SAMPLE=('host.account','peer.account')
PEAK='wait4.peak'

def read_value(name,path):
    if name=='disk':
        import shutil
        return shutil.disk_usage(path).free
    import ctypes
    kind,keyname={'physical':(ctypes.c_uint64,b'hw.memsize'),'pressure':(ctypes.c_int,b'kern.memorystatus_vm_pressure_level')}[name]
    x=kind()
    n=ctypes.c_size_t(ctypes.sizeof(x))
    lib=ctypes.CDLL(None,use_errno=True)
    code=lib.sysctlbyname(keyname,ctypes.byref(x),ctypes.byref(n),None,0)
    if code:raise OSError(ctypes.get_errno(),'sysctlbyname')
    if n.value!=ctypes.sizeof(x):raise ValueError('sysctl size')
    return x.value

def snapshot(path,read_one=read_value):
    raw,errors={},{}
    for k in FIELDS:
        try:
            x=read_one(k,path)
            if type(x) is not int or x<0:raise ValueError('unknown value')
            raw[k]=x
        except Exception as e:
            raw[k]=None
            errors[k]=dict(kind=type(e).__name__,errno=getattr(e,'errno',None),message=str(e)[:128].replace(str(Path.home()),'$HOME'))
    return raw,errors

def violations(raw,errors,site,rss,total):
    bad=[]
    for k in FIELDS:
        if k in errors or raw[k] is None or (raw[k]!=LIMITS[k] if k=='pressure' else raw[k]<LIMITS[k]):bad.append(k)
    if site in SAMPLE+(PEAK,):
        if type(rss) is not int or not 0<rss<=LIMITS['one']:bad.append('one')
        if type(total) is not int or not 0<total<=LIMITS['rss']:bad.append('rss')
    return bad

class Meter:
    def __init__(self,t,f,scope,jobs,fault):
        self.t,self.f,self.scope,self.jobs,self.fault=t,f,scope,jobs,fault
        self.seq=0
        self.service=0.0
        self.prev='0'*64
        self.latest={}
        self.peaks={}
        self.lock=threading.RLock()
        self.sink=append

    def take(self,site,i=None,pid=None,*,sample=None,peak=None,number=None,inject=None,phase='batch'):
        with self.lock:
            started=now()
            raw,errors=snapshot(self.t)
            simulated=None
            if inject:
                need(self.scope!='native','fixture only')
                # Never mask an actual resource violation with a simulated one.
                if not violations(raw,errors,site,None,None):
                    simulated=dict(field='pressure',actual=raw['pressure'])
                    raw['pressure']=2
            amount=total=None
            if site in SAMPLE:
                amount=sample['rss'] if sample['code']==0 else None
                if amount is None or amount<=0:
                    errors['one']=dict(kind='proc_pidinfo',code=sample['code'],errno=sample['procErrno'])
                self.latest[i]=dict(pid=pid,at=sample['at'],bytes=amount)
            if site==PEAK:
                amount=peak
                self.peaks[i]=dict(pid=pid,bytes=peak)
                self.latest.pop(i,None)
            basis=self.peaks if site==PEAK else self.latest
            if basis and all(type(m['bytes']) is int and m['bytes']>0 for m in basis.values()):
                total=sum(m['bytes'] for m in basis.values())
            bad=violations(raw,errors,site,amount,total)
            self.seq+=1
            row=dict(seq=self.seq,previous=self.prev,scope=self.scope,phase=phase,site=site,ordinal=i,
                     keys=[j['episode'] for j in self.jobs],game=self.jobs[i]['episode'] if i is not None else None,
                     pid=pid,number=number,begin=started,at=now(),raw=raw,errors=errors,thresholds=LIMITS,
                     one=amount,combined=total,basis={str(k):v for k,v in basis.items()},hit=bad,injected=simulated)
            why='resource '+site+' '+','.join(bad)+' #'+str(row['seq'])
            try:
                self.sink(self.f/'resources.jsonl','guard',row)
                self.prev=key(row)
            except Exception as e:
                # Keep both the first decision and the write failure even if the primary log is unavailable.
                failure=why if bad else 'guard storage '+site
                self.fault(i,failure)
                try:append(self.f/'storage.jsonl','first',dict(row=row,kind=type(e).__name__,errno=getattr(e,'errno',None)))
                except OSError:pass
                raise RuntimeError(failure) from e
            self.service+=now()-started
            if bad:
                self.fault(i,why)
                if site!='host.account':raise ValueError(why)
            return row

    def seal(self):
        with self.lock:
            write(self.f/'ledger.json',dict(count=self.seq,last=self.prev,digest=pin(self.f/'resources.jsonl'),service=self.service))

def audit(f,scope,jobs):
    """Reconstruct every threshold, including errors. Never consult live host values."""
    digest='0'*64
    out=[]
    latest={}
    peaks={}
    end=0
    for seq,line in enumerate(rows(f/'resources.jsonl'),1):
        x=line['data']
        i=x['ordinal']
        site=x['site']
        need(line['kind']=='guard' and x['seq']==seq and x['previous']==digest and x['thresholds']==LIMITS
             and x['scope']==scope and x['keys']==[j['episode'] for j in jobs] and
             x['game']==(jobs[i]['episode'] if i is not None else None) and x['phase'] and site
             and end<=x['begin']<=x['at'] and set(x['raw'])==set(FIELDS),'resource sequence')
        need(all((x['raw'][k] is None)==(k in x['errors']) for k in FIELDS) and
             (not x['injected'] or scope in ('pre','early')),'unknown or injection')
        if site in SAMPLE:
            info=x['basis'][str(i)]
            need(info['pid']==x['pid'] and info['at']<=x['at'] and info['bytes']==x['one'],'sample source')
            latest[str(i)]=info
        if site==PEAK:
            peaks[str(i)]=dict(pid=x['pid'],bytes=x['one'])
            latest.pop(str(i),None)
        basis=peaks if site==PEAK else latest
        total=sum(y['bytes'] for y in basis.values()) if basis and all(y['bytes'] for y in basis.values()) else None
        need(basis==x['basis'] and total==x['combined'] and
             violations(x['raw'],x['errors'],site,x['one'],total)==x['hit'],'resource evidence')
        out.append(x)
        digest,end=key(x),x['at']
    ledger=read(f/'ledger.json')
    need(out and ledger['service']>=sum(x['at']-x['begin'] for x in out) and
         ledger==dict(count=len(out),last=digest,digest=pin(f/'resources.jsonl'),service=ledger['service']),'resource completeness')
    return out

def confirm(rows_,w,i):
    """Bind pre-sample checks and accounting to the exact samples from the watchdog."""
    pid=w['pid']
    q=[x for x in rows_ if x['ordinal']==i and x['site']=='host.account']
    need(len(q)==len(w['samples']),'missing account')
    for n,(x,s) in enumerate(zip(q,w['samples']),1):
        need(x['number']==n and x['pid']==pid and x['seq']==s['guard'] and x['at']==s['rssAt']
             and x['one']==s['rss'] and x['combined']==s['combined'] and x['basis'][str(i)]['at']==s['at']
             and x['raw']=={k:s[k] for k in FIELDS},'sample binding')
    early=[x for x in rows_ if x['ordinal']==i and x['site']=='host.before_sample']
    for n,x in enumerate(early):
        need(x['pid']==pid and x['number']==n+1 and (n==0 or early[n-1]['at']<x['begin']),'poll count')
        if x['hit']:need(not any(y['begin']>x['at'] for y in q),'polled past rejection')
    if not w['fault']:
        polls=[(s,x) for s,x in zip(w['samples'],q) if s['poll'] is not None]
        need(len(q)==len(early)+2 and len(polls)==len(early) and
             all(a['seq']==s['poll'] and a['at']<=s['at']<=b['begin'] for a,(s,b) in zip(early,polls)),
             'missing pre-sample guard')
    peaks=[x for x in rows_ if x['ordinal']==i and x['site']==PEAK]
    need(len(peaks)==1 and peaks[0]['one']==w['maxRSSBytes'] and peaks[0]['pid']==pid,'wait4 high water')
