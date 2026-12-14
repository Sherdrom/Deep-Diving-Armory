"""Post-stop verification only. Accepts exactly the failed receipt pattern, never a finished run."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'source'))
import audit123 as audit
import decode,life,journal,verify115,judge107
from spec123 import *
from journal import rows
from decode import one
sys.addaudithook(journal.guard)
p=Path(__file__).resolve().parent
f=p/'native'
d=f/'batch'
z=audit.frozen(p,False)
need(key(z)=='457bee3fc3ae02f39eab4b1460f32851aa79f3a313e9857dbee36fde5560097c','exact attempt')
plan,grant,jobs=check(p,False)
j=plan['jobs'][0]
job,=jobs
need(read(f/'spent.json')==dict(freeze=key(z),plan=PLAN,permit=PERMIT,deployment=key(jobs)),'spent')
need(not any((d/k).exists() for k in ('gate0.ready','approvals.jsonl','round1.json')) and
    not (f/'accepted.json').exists() and not (f/'receipt.json').exists(),'unauthorized signature')
w,i,end=[read(d/(k+'.json')) for k in ('watch','intent','finish')]
pid=w['pid']
exe=z['exe']
profile=(d/'policy.sb').read_text()
need(i==dict(entry=z['entry'],job=j,fixture=False,exe=exe,profile=z['sandbox'],freeze=key(z),began=w['began'],
     deployment=key(jobs)) and pin(d/'policy.sb')==z['transport'] and
     sha(profile.replace('$HOME',str(Path.home())).encode())==z['sandbox'] and
     all(k in profile for k in ('(deny network*)','(deny process-fork)','(deny process-exec)','(deny file-write*)',
     '(deny file-read*','/ResearchArchives','/evidence"','/tree"',f'(allow process-exec (literal "{exe}"))'))
     and profile.count('(allow process-exec ')==1 and '(allow network' not in profile and '(allow process-fork' not in profile,'isolation')
need(read(d/'observed.json')=={k:v for k,v in w.items() if k not in ('removedAt','deleted')},'independent record')
need(w['owner']!=pid==w['waitPid']==end['pid'] and w['exit']==1 and w['gone'] and w['deleted'] and
     end['deleted'] and w['after']['code']==end['absent']['code']==1 and
     w['fault']=='ValueError: exit before release' and
     w['began']<=w['started']<w['stageSend']<=w['started']+w['staged']<w['cold']<w['hard']<w['began']+600 and
     w['staged']<177 and w['limit']<=565 and w['started']+w['elapsed']<=w['reapedAt']<=w['removedAt']<=end['end']<w['began']+600 and
     end['baseline']==z['base'] and w['trust']==z['base']['trust'],'bounded failed release')
t=w['started']
boundary=[dict(kind='spawn',data=dict(pid=pid,exe=exe,started=t))]
for sample in w['samples']:
    need(t<sample['at']<w['reapedAt'] and sample['kind']=='live' and sample['exe'] in (exe,'/usr/bin/sandbox-exec'),'sample')
    verify115.live(sample,w,sample['exe'])
    t=sample['at']
    boundary.append(dict(kind='sample',data={k:v for k,v in sample.items() if k!='kind'}))
boundary.extend([dict(kind='wait',data=dict(pid=pid,exit=1,elapsed=w['elapsed'])),dict(kind='gone',data=dict(pid=pid,gone=True))])
need(rows(d/'boundary.jsonl')==boundary and w['samples'][-1]['exe']==exe and rows(d/'guard.jsonl')==[
    dict(kind='ready',data=w['ready']),dict(kind='staged',data=w['staged']),
    dict(kind='tail',data=dict(pid=pid,wait=pid,gone=True,fault=w['fault']))],'boundary')
need(rows(d/'handoff.jsonl')==[dict(kind='challenge',data=dict(game=GAME,nonce=w['nonce'],owner=w['owner'],
    exe=exe,started=w['started'],cold=w['cold'],hard=w['hard']))],'no offer')
err,=rows(d/'errors.jsonl')
stop=rows(f/'STOP.jsonl')
need(err['kind']=='first' and err['data']['detail']==w['fault'] and err['data']['pid']==pid and
     [s['kind'] for s in stop]==['watch','capture','stop'] and stop[0]['data']==dict(pid=pid,first=w['fault']),'outer error')
ev=rows(d/'events.jsonl')
raw=rows(d/'runtime.jsonl')
kinds=[e['kind'] for e in ev]
need(kinds[:6]==['boot','hook','hook','content','ready','binding'] and
     kinds[-4:]==['isolated','clear_check','clear','fault'] and kinds.count('boot')==kinds.count('binding')==kinds.count('fault')==1
     and not set(kinds).intersection(('round_end','retention','rescan_check','final','done','ack')) and
     all(e['pid']==pid and e['game']==('' if n<5 else GAME) for n,e in enumerate(ev)) and
     all(all(a[k]<=b[k] for k in ('worlds','wall','tick')) for a,b in zip(ev,ev[1:])),'failed chronology')
fault=one(ev,'fault')
need(fault['error']=='InvalidOperationException' and fault['detail']=='Sequence contains more than one matching element' and
     all(k in fault['stack'] for k in ('Enumerable.SingleOrDefault','Paths.Lookup','Paths.Find','Paths.Trace','Probe.RunBatch')),
     'managed first difference')
need(one(ev,'boot')['entry']==z['entry'] and one(ev,'binding')==dict(index=0,episode=GAME,job=key(j),deployment=key(job),
    permit=PERMIT,plan=PLAN,baseline=WEIGHTS,cursor=0,source='native-route-v6',authorized=False),'pinned behavior')
for k in ('isolated','clear_check'):audit.empty(one(ev,k),False)
clear=one(ev,'clear')
need(clear['old']==[False,True,True,True,True,True] and
     clear['mem']['gen2']>=one(ev,'before_clear')['mem']['gen2']+2,'pre-diagnostic witnesses')
# The terminal fault is mandatory above. Only the raw prefix ending in clear is a single-life input.
prefix=ev[:-1]
mode,checks=verify115.qualification(prefix)
ids=one(prefix,'stage')['ids']
proof=life.inspect(prefix,GAME,pid,ids,RULE)
end107,_=decode.endpoint(prefix,job,proof)
times=decode.engine(p,prefix,job,exe,raw[0]['data']['initial'])
need(mode and proof['verdict']['ticks']==5400 and checks==5401 and end107['samples']==181,'clock diagnostic')
domain,evaluate=decode.score_check(one(prefix,'graph'),ids,read(p/'source/route-v6.json'))
journal.IDS=ids
journal.domain=domain
calls,_,stats=journal.runtime(j,raw,prefix,proof,None)
need(stats['draws']==0 and len(calls)==one(prefix,'life_endpoint')['decisions'],'diagnostic transcript')
for k in judge107.CHANNELS:
    path=d/(k+'.jsonl')
    need(encode([x['data'] for x in raw if x['channel']==k])==encode(rows(path) if path.exists() else []),'sidecar')
receipt=dict(schema='retention-rejection/123',status='STOP',freeze=key(z),plan=PLAN,permit=PERMIT,entry=z['entry'],pid=pid,
    accepted=False,diagnosticHit=None,rootIdentity=None,confirmedPaths=None,actualCoverage=None,releaseAttempted=False,
    reuseApproved=False,trainable=False,authorized=False,updates=0,starts=1,boot=1,prelaunch=0,retries=0,
    game=GAME,clearLine=len(ev)-1,faultLine=len(ev),fault=fault,outer=w['fault'],exit=w['exit'],releaseHandshake=False,
    raw={'events':pin(d/'events.jsonl'),'runtime':pin(d/'runtime.jsonl')},boundary=pin(d/'boundary.jsonl'),
    before=one(prefix,'before_clear')['mem'],after=clear,postScan=None,plannedRoots=len(read(f/'roots.json')),
    failureAfterClear=ev[-1]['wall']-ev[-2]['wall'],maxRSS=w['maxRSSBytes'],samples=len(w['samples']),
    wait=w['elapsed'],stageObserved=w['staged'],fullWindow=end['end']-w['began'],pidGone=True,deleted=True,baselineUnchanged=True,
    prefixDiagnosticOnly=dict(checks=checks,samples=end107['samples'],ticks=proof['verdict']['ticks'],
       endpointLine=kinds.index('life_endpoint')+1,stats=stats,nError=max(map(evaluate,calls),default=0),times=times),
    fixtureReceipt=pin(p/'dry/receipt.json'),preflight=read(p/'precheck.json'))
sys.stdout.buffer.write(encode(receipt))
