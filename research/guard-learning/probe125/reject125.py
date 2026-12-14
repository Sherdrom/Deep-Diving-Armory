"""Read-only verification of the single failed release. No execution or positive admission."""
import sys
from pathlib import Path
p=Path(__file__).resolve().parent
sys.path.insert(0,str(p/'source'))
from spec125 import *
from journal import guard,rows
import check125 as review,unit124,verify115
sys.addaudithook(guard)

f=p/'native'
z=review.frozen(p,False)
need(key(z)=='1ad873b626c584351944bcbe3bdb2d8ca9dd707866e071464d296db8f148a18e' and
     read(f/'spent.json')==consumption(z) and not any((f/k).exists() for k in ('receipt.json','signed.json','window.json')),
     'exclusive failed attempt')
plan,grant,jobs=check(p,False)
pre=read(p/'precheck.json')
need(pre['children']==len(rows(p/'children.jsonl'))==6 and pre['cases']==33 and
     pre['checks']==pin(p/'dry/checks.json') and len(read(p/'dry/checks.json'))==22 and
     pre['fault']==key(review.negatives(p)) and pre['dry']==pin(p/'dry/receipt.json'),'preflight')
trace=review.logs(f,'native',plan['jobs'])
schedule=review.launch(f,z,trace)
stop=rows(f/'STOP.jsonl')
need([r['kind'] for r in stop]==['first','error','error','stopped'] and
     stop[0]['data']['ordinal']==0 and stop[0]['data']['reason']=='resource host.before_sample pressure #541'
     and stop[-1]['data']['trees']==[] and sorted(r['data']['ordinal'] for r in stop[1:3])==[0,1],'first error')
first=stop[0]['data']['at']
last=stop[-1]['data']['at']
need(len(trace)==543 and trace[0]['site']=='batch.before' and
     not any(x['injected'] or x['errors'] for x in trace) and
     [x['seq'] for x in trace if x['hit']]==[541,542,543] and
     all(x['hit']==['pressure'] and x['raw']['pressure']==2 for x in trace[-3:]),'exact trigger')
trigger=trace[540]
need(trigger['number']==145 and trigger['phase']=='cold' and trigger['ordinal']==0 and
     trigger['site']=='host.before_sample' and trigger['at']<=first and
     trigger['raw']==dict(pressure=2,physical=17179869184,disk=23526354944)
     and all(x['site']=='wait4.peak' and first<x['begin'] for x in trace[-2:]),'pre-sample and cleanup')
engine=read(p/'engine.json')
records=[]
for i,k in enumerate(KEYS):
    d=f/k
    slot=z['slots'][i]
    intent,w,finish,prep,created=[read(d/(a+'.json')) for a in ('intent','watch','finish','prepared','created')]
    pid=w['pid']
    sb=(d/'policy.sb').read_text()
    review.verify_profile(sb,z['slots'],i)
    need(read(f/(k+'.sb'))==sb and sha(sb.encode())==slot['transport'] and
         sha(sb.replace('$HOME',str(Path.home())).encode())==slot['sandbox'] and
         all(s in sb for s in ('(deny network*)','(deny process-fork)','(deny process-exec)','(deny file-write*)',
         '(deny file-read*','/ResearchArchives','/evidence"','/tree"',f'(allow process-exec (literal "{slot["exe"]}"))'))
         and '(allow network' not in sb and '(allow process-fork' not in sb and sb.count('(allow process-exec ')==1,'sandbox')
    need(intent==dict(job=plan['jobs'][i],began=w['began'],entry=slot['entry'],deployment=slot['deployment'],
         profile=slot['sandbox'],fixture=False,freeze=key(z),exe=slot['exe']) and
         read(d/'spent.json')==individual(z,i) and prep['slot']==key(slot) and pid!=w['owner'] and
         prep['start']<=prep['ready']<=w['began']<=w['started'] and w['limit']<=565 and
         0<w['cold']-w['started']<=177.000001 and w['cold']<w['hard']<w['began']+600,'identity')
    need(w['exit']==-9 and w['waitPid']==pid==finish['pid'] and
         w['started']+w['elapsed']<=w['reapedAt']<=w['dropped']<=w['removedAt']<=finish['end']<w['cold'] and
         w['gone'] and w['after']['code']==finish['absent']['code']==1 and w['deleted'] and finish['deleted'] and
         finish['baseline']==z['base'] and w['trust']==z['base']['trust'] and
         read(d/'observed.json')=={a:b for a,b in w.items() if a not in ('deleted','removedAt')},'recovery')
    ev=rows(d/'events.jsonl')
    need([x['kind'] for x in ev]==['boot','hook','hook','content'] and
         all(e['pid']==pid and e['worlds']==e['tick']==0 and e['game']=='' for e in ev) and
         all(a['stamp']<=b['stamp'] for a,b in zip(ev,ev[1:])) and
         w['started']<=float(w['ready'][1])<=ev[0]['stamp']<ev[-1]['stamp']<trigger['begin'] and
         not any((d/k).exists() for k in ('receipt.json','accepted.json','round1.json','approvals.jsonl','gate0.ready',
                                         'runtime.jsonl')) and w['staged'] is None,'no task')
    boot=unit124.one(ev,'boot')
    mods=unit124.one(ev,'content')
    need(boot['exe']==slot['exe'] and boot['engine']==str(Path(slot['exe']).with_name('DedicatedServer.dll'))
         and boot['sha']==engine['DedicatedServer.dll'] and boot['entry']==slot['entry'] and not mods['errors']
         and DDA in [m['sha'] for m in mods['mods']] and all(m['sha']==engine[str(Path(m['path']).relative_to(
         Path(slot['exe']).parent))] for m in mods['mods']),'runtime origin')
    ts=w['started']
    boundary=[dict(kind='spawn',data=dict(pid=pid,exe=slot['exe'],started=ts))]
    dedicated=[x for x in trace if x['ordinal']==i]
    loops=[x for x in dedicated if x['site']=='host.before_sample']
    need([x['site'] for x in dedicated if x['site'] not in ('host.before_sample','host.account','peer.account')]==
         ['private.start','private.ready','intent','host.before_open','dispatch','wait4.peak'] and
         len(loops)==len(w['samples'])+(i==0) and
         (i or trigger==loops[-1]),'guard coverage')
    for n,s in enumerate(w['samples']):
        poll=loops[n]
        need(ts<poll['at']<=s['at']<=s['rssAt']<trigger['begin'] and s['kind']=='live' and
             s['exe'] in (slot['exe'],'/usr/bin/sandbox-exec') and
             s['poll']==poll['seq'] and s['guard']>s['poll'] and 0<s['rss']<=LIMITS['one'],'owned')
        verify115.live(s,w,s['exe'])
        ts=s['rssAt']
        boundary.append(dict(kind='sample',data={a:b for a,b in s.items() if a!='kind'}))
    boundary.extend([dict(kind='wait',data=dict(pid=pid,exit=w['exit'],elapsed=w['elapsed'])),dict(kind='gone',data=dict(pid=pid,gone=True))])
    fields=w['ready']
    need(int(fields[0])==pid and abs(float(fields[2])-w['cold'])<1e-6 and abs(float(fields[3])-w['hard'])<1e-6
         and rows(d/'boundary.jsonl')==boundary and w['samples'][-1]['exe']==slot['exe'],'boundary')
    need(rows(d/'handoff.jsonl')==[dict(kind='challenge',data=dict(game=intent['job']['episode'],nonce=w['nonce'],
         owner=w['owner'],started=w['started'],exe=intent['exe'],cold=w['cold'],hard=w['hard']))] and
         rows(d/'guard.jsonl')==[dict(kind='ready',data=w['ready']),dict(kind='tail',data=dict(pid=pid,wait=pid,
                                gone=True,fault=w['fault']))],'no normal release')
    err,sig=rows(d/'errors.jsonl')
    need(err['kind']=='first' and sig['kind']=='signal' and sig['data']['signal']=='KILL' and
         err['data']['pid']==sig['data']['pid']==pid and err['data']['detail']==w['fault']==
         ('ValueError: '+stop[0]['data']['reason'] if i==0 else 'ValueError: peer cancellation') and
         first<=err['data']['time']<=sig['data']['time']<w['reapedAt'],'cancel')
    records.append(dict(key=k,game=intent['job']['episode'],pid=pid,exit=w['exit'],began=prep['start'],
          prepare=prep['ready']-prep['start'],preparedToCreate=created['at']-prep['ready'],created=created['at'],
          boot=ev[0]['stamp'],content=ev[-1]['stamp'],process=w['elapsed'],stage=None,advance=None,terminal=None,
          peakRSS=w['maxRSSBytes'],samples=len(w['samples']),reaped=w['reapedAt'],clean=finish['end'],
          recovery=finish['end']-w['reapedAt'],baselineUnchanged=True,deleted=True,accepted=False,
          events=pin(d/'events.jsonl'),boundary=pin(d/'boundary.jsonl'),failure=w['fault'],
          errorTime=err['data']['time'],signalTime=sig['data']['time'],handshake=False))
a,b=records
need(a['errorTime']<b['errorTime'] and max(x['clean'] for x in records)<=last<trace[0]['begin']+900,'batch recovery')
values=review.stats(trace)
values.update(withJournal=read(f/'ledger.json')['service'],digest=pin(f/'resources.jsonl'))
result=dict(schema='staggered-stop/125',status='STOP',technicalPass=False,starts=2,boots=2,accepted=0,
    prelaunch=0,retries=0,authorized=False,updates=0,draws=0,trainable=False,reuseApproved=False,
    permit=PERMIT,plan=PLAN,freeze=key(z),preflight=pre,entry=z['slots'][0]['entry'],first=stop[0]['data'],
    schedule=schedule,trigger=trigger,followup=[x['seq'] for x in trace[541:]],meters=values,
    allReaped=True,units=records,advanceOverlap=None,throughput=None,
    observedStartupOverlap=min(x['content'] for x in records)-max(x['boot'] for x in records),
    cancelDelay=b['errorTime']-first,observedSpan=last-min(x['began'] for x in records),
    buildSeconds=read(p/'stageCost.json')['seconds']+read(p/'buildCost.json')['seconds'])
sys.stdout.buffer.write(encode(result))
