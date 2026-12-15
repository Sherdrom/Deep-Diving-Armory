"""No engine. Check a prepared reader against one completed two-episode stream and in-memory faults."""
import sys
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import patch
import threading

READER=Path(sys.argv[1]).resolve()
OLD=Path(sys.argv[2]).resolve()
sys.path[:0]=[str(READER/'pending/source'),str(Path(__file__).resolve().parent)]
import audit,boundary,control,meter,protocol,run,waves,wavecheck
from contract import *
from journal import guard,rows
from rules import LIMITS
sys.addaudithook(guard)
checks=[]


def passed(name,ok):
    need(ok,name)
    checks.append(name)


def deny(name,fn,exc=ValueError):
    try:fn()
    except exc:checks.append(name)
    else:raise ValueError('false acceptance '+name)


req=read(READER/'pending/request.json')
passed('frozen topology',run.schedule(req['mode'])==(req['groups'],req['cap']))
deny('bad request',lambda:run.validate(READER,'0'*64))
deny('spent',lambda:run.validate(OLD,pin(OLD/'pending/request.json')))
p=OLD/'output/w'
m=read(p/'manifest.json')
w=read(p/'observed.json')
o=read(p/'plan.json')
q=read(p/'jobs.json')
passed('two games',boundary.jobs(o)==[j['episode'] for j in q])
deny('third job',lambda:boundary.jobs(dict(o,cap=3,jobs=o['jobs']+[dict(o['jobs'][0],ordinal=2,episode='extra')])))
deny('duplicate job',lambda:boundary.jobs(dict(o,jobs=o['jobs'][:1]*2)))
deny('model',lambda:boundary.jobs(dict(o,model='forbidden')))
deny('missing prefix',lambda:boundary.review(p,m,1,True,False))
deny('wrong owner',lambda:boundary.review(p,dict(m,pid=2),2,True,False))
records=[read(p/f'decision{i}.json') for i in (0,1)]
ev=rows(p/'capture/events.jsonl')
passed('sealed prior prefix',records==read(p/'result.json')['decisions'])
deny('older version lacks queue proof',lambda:boundary.review(p,m,2,True,False),
     ValueError if hasattr(protocol,'check_callbacks') else KeyError)
lo=next(i for i,e in enumerate(ev) if e['kind']=='binding' and e['data']['index']==1)
hi=next(i for i,e in enumerate(ev) if i>lo and e['kind']=='round_end')
part=ev[lo:hi+1]
def change(k,**kw):
    return [dict(e,data=dict(e['data'],**kw)) if e['kind']==k else e for e in part]
def inspect(stream):
    rec=dict(guard=dict(fault=''))
    protocol.inspect_round(stream,1,rec)
    need(not rec['guard']['fault'],'blocked cohort')
def entry(stream):
    boundary.entry(stream,1,q[1]['episode'],records[0]['worlds'])
# In-memory reader fixture only. Old observations/receipts stay immutable.
def queued(n,**fields):
    x=dict(round=1,before=n,slots=list(range(n)),removed=n,after=0)
    x.update(fields)
    return [dict(e,data=dict(e['data'],**{'Item.itemsWithPendingConditionUpdates':n}))
            if e['kind']=='scratch' else e for e in change('unloaded',conditions=x)]
def selected(kind):
    value,=[e['data'] for e in part if e['kind']==kind]
    return value
if hasattr(protocol,'check_callbacks'):
    # Synthetic extension only. The historical fixture is never re-signed.
    co=selected('cohorts')['rows']
    rows_=[]
    for i in (0,1):
        rows_.extend(x for x in co if x['round']==i)
        rows_.append(dict(round=i,kind='coroutines',total=0,alive=0))
    part=change('cohorts',rows=rows_)
    pos=next(i for i,e in enumerate(part) if e['kind']=='native_end')
    empty={'round':1,'before':0,'pending':0,'pass':0,'owners':[],'stopped':0,'after':0,'refusal':''}
    part.insert(pos+1,dict(part[pos],kind='retired_callbacks',data=empty))
    ins=selected('retention')['proof']['instances']
    image,=[m['mvid'] for m in ins if m['live'] and 'Barotrauma.GameMain' in m['active']]
    owned=[dict(handle=i,component=4,item=2,module=image,method=0x06000209) for i in range(6)]
    sizes={'components':100,'map':100,'coroutines':6}
    def six(owners=owned,**kwargs):
        report=dict(empty,before=6,pending=6,owners=owners,stopped=6)
        report.update(kwargs)
        protocol.check_callbacks(report,1,sizes,6,ins)
    six()
    checks.append('six delayed callbacks')
    deny('retiring other round',lambda:six(round=0))
    deny('refusal cannot sign',lambda:six(refusal='unknown'))
    deny('stop mismatch',lambda:six(stopped=5))
    deny('stale handle',lambda:six(owned[:-1]+[owned[0]]))
    for k,bad in [('module','foreign'),('component',100),('item',-1),('method',0)]:
        deny('callback '+k,lambda:six(owned[:-1]+[dict(owned[-1],**{k:bad})]))
inspect(queued(1))
checks.append('owned removed item')
deny('foreign slot',lambda:inspect(queued(1,slots=[999999])))
deny('previous queue',lambda:inspect(queued(1,round=0)))
deny('condition residue',lambda:inspect(queued(1,after=1)))
deny('duplicate slot',lambda:inspect(queued(2,slots=[1,1])))
deny('missing ownership',lambda:inspect(queued(1,removed=0)))
part=queued(0)
inspect(part)
entry(part)
deny('wrong round',lambda:inspect(change('binding',index=0)))
deny('old owner',lambda:inspect(change('script_open',index=0)))
deny('old script',lambda:inspect(change('script_unloaded',detached=False)))
deny('foreign timer',lambda:inspect(change('script_unloaded',owned=-1)))
deny('timer residue',lambda:inspect(change('script_unloaded',after=1)))
deny('wrong context',lambda:inspect(change('script_open',context=-1)))
deny('missing callback',lambda:inspect(change('script_open',hooks=dict(post=[],ends=[],patches=0,subscribers=0))))
deny('cross-game key',lambda:entry(change('binding',episode=q[0]['episode'])))
deny('stale clock',lambda:entry(change('loaded',round=.5)))
deny('active bridge',lambda:entry(change('isolated',counts={'bridge':1})))
deny('stale receipt',lambda:boundary.feedback(dict(episode='k',stats={'draws':0},verdict={'complete':True},
    requests=[dict(seat='h0',ticket={'game':'k'},seq=1,previous={'old':1},sample=None)]),'k'))
for i,group in enumerate(protocol.GROUPS):
    co=deepcopy(selected('cohorts')['rows'])
    co[i]['total']=max(1,co[i]['total'])
    co[i]['alive']=1
    deny('retained '+group,lambda:inspect(change('cohorts',rows=co)))
deny('late disappearance',lambda:inspect(part[:1]+[dict(part[0],kind='initial_residual')]+part[1:]))
deny('heap ceiling',lambda:boundary.memory(dict(rss=1,heap=LIMITS['heap']+1),None))
deny('heap growth',lambda:boundary.memory(dict(rss=1,heap=LIMITS['growth']+2),1))
log=meter.audit(p,'w',q)
meter.confirm(log,w,0)
passed('poll and RSS ledger',len(log)>len(w['samples'])>1)
deny('sample loss',lambda:meter.confirm(log,dict(w,samples=w['samples'][:-1]),0))
deny('wait peak',lambda:meter.confirm(log,dict(w,maxRSSBytes=1),0))
limits={k:LIMITS[k] for k in ('physical','disk')}
def hits(pressure,site,one=1,total=1):
    tag=mg.observe(pressure,at[0],site)
    return meter.violations(dict(limits,pressure=pressure),{},site,one,total,tag)
mg=meter.PressureGuard()
at=[1]
passed('warning admission',not hits(2,'dispatch'))
passed('critical dispatch',hits(4,'dispatch')==['pressure'])
at[0]=5
passed('critical grace',not hits(4,'host.account'))
at[0]=6
passed('critical stop',hits(4,'host.account')==['pressure'])
passed('reset',not hits(1,'host.account'))
passed('critical peer',hits(4,'peer.account')==['pressure'])
passed('missing pressure',hits(None,'host.account')==['pressure'])
passed('single and pair limits',hits(1,'host.account',LIMITS['one']+1,LIMITS['rss']+1)==['one','rss'])
passed('peak limit',hits(1,'wait4.peak',1,LIMITS['rss']+1)==['rss'])
passed('exact caps',not hits(2,'host.account',LIMITS['one'],LIMITS['rss']))
passed('overlap excludes idle',wavecheck.cross([(0,2),(6,8)],[(1,3),(5,7)])==2)
passed('no overlap',wavecheck.cross([(0,2)],[(2,8)])==0)
# No process creation. Inject liveness/identity samples at the coordinator boundary.
g=object.__new__(waves.Wave)
g.spawns={0:dict(pid=m['pid'],at=2,freeze=key(read(p/'freeze.json')))}
g.owners={0:Obj(pid=m['pid'],birth=m['birth'],w=OLD/'absent',p=p,first=None,ended=False,
                game=q[0]['episode'],z=read(p/'freeze.json'),status=w,exe=m['exe'])}
h=Obj(w=OLD/'separate',game='other')
with patch.object(waves,'now',return_value=5.999):
    deny('early peer',lambda:g.peer(h))
with patch.object(waves,'now',return_value=6):
    deny('already finished',lambda:g.peer(h))
    g.owners[0].pid+=1
    deny('PID replacement',lambda:g.peer(h))
g.cancel=threading.Event()
g.t=OLD
g.stop=waves.now()+90
g.condition=threading.Condition(threading.RLock())
g.first=None
g.barrier=threading.Barrier(2)
g.folder=OLD
with patch.object(control,'lock') as write:
    g.fail(1,'pressure')
    g.fail(0,'second')
    passed('cancel once',write.call_count==1 and g.cancel.is_set() and g.first['reason']=='pressure' and g.barrier.broken)
    deny('peer cancellation',lambda:g.active())
    deny('barrier cancellation',lambda:g.wait_turn(1),threading.BrokenBarrierError)
print(encode(dict(status='PASS',checks=checks,count=len(checks),engines=0,source=key(req),reference=pin(p/'result.json'))).decode(),end='')
