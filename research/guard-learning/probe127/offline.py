"""Standalone, synthetic-only cases against the assembled meter and actual reader."""
import sys,tempfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
from spec127 import *
import meter,check127
from macos_pressure import PressureGuard,ADMISSION
from journal import rows

def main():
    p=HERE.parent
    need(pin(HERE/'macos_pressure.py')==GUARD,'rule bytes')
    jobs=check(p,True)[0]['jobs']
    evidence={}
    def record(name,value):
        need(name not in evidence,'duplicate case')
        evidence[name]=value
    raw=read(p/'history/line541.json')['data']
    need(raw['seq']==541 and raw['hit']==['pressure'] and raw['raw']['pressure']==2
         and raw['site']=='host.before_sample' and not raw['errors'],'old sample')
    d=PressureGuard().observe(raw['raw']['pressure'],raw['at'],raw['site'])
    need(d=='warning' and not meter.violations(raw['raw'],{},raw['site'],None,None,d),'warning')
    check127.resources(dict(raw['raw'],decision=d))
    record('125-line-541',dict(old=raw['hit'],decision=d,at=raw['at'],hit=[]))
    for site in sorted(ADMISSION):
        mon=PressureGuard()
        got=[mon.observe(level,at,site) for at,level in enumerate([1,2,4])]
        need(got==['normal','warning','critical-stop'],site)
        record(site,got)
    def run(root,name,inputs):
        f=root/name
        f.mkdir()
        faults=[]
        def fault(i,e):faults.append([i,e])
        prior=None
        host=dict(physical=LIMITS['physical'],disk=LIMITS['disk'],pressure=2)
        for n,(at,site,level,want,hits) in enumerate(inputs):
            if site in ('preseal','batch.before'):
                dst=f/'before' if site=='preseal' else f
                dst.mkdir(exist_ok=True)
                current=meter.Meter(root,dst,'fixture',jobs,fault,prior)
                if prior:need(current.monitor is prior.monitor and current.lock is prior.lock,'shared monitor')
                prior=current
            sample=dict(rss=64,code=0,at=at)
            def read_one(k,_):
                if k=='pressure' and level is None:raise OSError(5,'test missing')
                return level if k=='pressure' else host[k]
            real=meter.snapshot
            with patch.object(meter,'now',return_value=at),patch.object(meter,'snapshot',lambda path:real(path,read_one)):
                try:current.take(site,n%2,pid=n%2+100,sample=sample,number=n,peak=64)
                except ValueError:
                    if not hits:raise
            row=rows(dst/'resources.jsonl')[-1]['data']
            need(row['decision']==want and row['hit']==hits and row['at']==at,name+' actual')
            if site=='preseal':current.seal()
        current.seal()
        trace=meter.audit(f,'fixture',jobs)
        need(bool(faults)==any(t['hit'] for t in trace),'first fault')
        record(name,dict(sites=[x['site'] for x in trace],decisions=[x['decision'] for x in trace],faults=faults))
        return f,trace
    base=[(0,'preseal',2,'warning',[]),(1,'batch.before',2,'warning',[])]
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        run(root,'5s-cross-process',base+[(2,'host.account',4,'critical-grace',[]),
            (6.999,'host.before_sample',4,'critical-grace',[]),(7,'host.account',4,'critical-stop',['pressure'])])
        run(root,'admission-during-grace',base+[(2,'host.account',4,'critical-grace',[]),
            (2.1,'peer.account',4,'critical-stop',['pressure'])])
        for level,status in ((1,'normal'),(2,'warning')):
            run(root,'recovery-'+status,base+[(2,'host.before_sample',4,'critical-grace',[]),
                (6,'host.account',level,status,[]),(7,'host.before_sample',4,'critical-grace',[]),
                (11.99,'wait4.peak',4,'critical-grace',[]),(12,'sign.primary',2,'warning',[])])
        for level in (None,0,3,True):
            run(root,'invalid-'+str(level),base+[(2,'host.before_sample',level,'invalid',['pressure'])])
        f,trace=run(root,'full-warning',base+[(i+2,k,2,'warning',[]) for i,k in enumerate(
            ['private.start','private.ready','intent','host.before_open','dispatch','peer.account',
             'host.before_sample','host.account','gate.decode','gate.send','host.before_release','wait4.peak',
             'sign.primary','sign.reread','batch.after'])])
        for row in trace:check127.resources(dict(row['raw'],decision=row['decision']))
        # Recompute the entire outer chain, leaving only a dishonest classification.
        trace[7]['decision']='normal'
        (f/'resources.jsonl').unlink()
        (f/'ledger.json').unlink()
        prev='0'*64
        for x in trace:
            x['previous']=prev
            meter.append(f/'resources.jsonl','guard',x)
            prev=key(x)
        write(f/'ledger.json',dict(count=len(trace),last=prev,digest=pin(f/'resources.jsonl'),service=0))
        try:meter.audit(f,'fixture',jobs)
        except ValueError as e:
            need(str(e)=='pressure decision','wrong reject')
            record('resealed-decision',str(e))
        else:raise ValueError('accepted edited decision')
    mon=PressureGuard()
    mon.observe(4,12,'host.account')
    try:mon.observe(4,11,'host.account')
    except ValueError as e:record('backward',str(e))
    else:raise ValueError('bad clock')
    for k in ['physical','disk']:
        vals=dict(physical=LIMITS['physical'],disk=LIMITS['disk'],pressure=2)
        vals[k]-=1
        bad=meter.violations(vals,{},'host.account',LIMITS['one']+1,LIMITS['rss']+1,'warning')
        need(bad==[k,'one','rss'],'hard limit')
        record('warning-hard-'+k,bad)
    return dict(code=key(hashes(HERE)),guard=GUARD,passed=True,cases=len(evidence),groupCount=len(evidence),
                checks=evidence,starts=0,liveReadings=0)

if __name__=='__main__':
    sys.stdout.buffer.write(encode(main()))
