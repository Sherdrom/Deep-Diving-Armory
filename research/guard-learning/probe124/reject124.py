"""Exact negative transcript only. This never signs a parallel unit or changes a frozen judgment."""
import sys
from pathlib import Path
p=Path(__file__).resolve().parent
sys.path.insert(0,str(p/'source'))
from spec124 import *
from journal import guard,rows
import inspect124 as review
import unit124,verify115
sys.addaudithook(guard)

f=p/'native'
z=review.frozen(p,False)
need(key(z)=='9f368b003d2afa707ca97b41784b82d678522bcb8c11eee6527cb622c6f51a56' and
     read(f/'spent.json')==consumption(z) and not any((f/k).exists() for k in ('receipt.json','signed.json','window.json')),
     'spent negative scope')
plan,grant,jobs=check(p,False)
pre=read(p/'precheck.json')
need(pre['children']==len(rows(p/'children.jsonl'))==11 and pre['cases']==48 and
     pre['negative']==pin(p/'dry/rejections.json') and len(read(p/'dry/rejections.json'))==18 and
     pre['fault']==key(review.cancellation(p)) and pre['dry']==pin(p/'dry/receipt.json'),'preflight')
stop=rows(f/'STOP.jsonl')
need([x['kind'] for x in stop]==['first','error','error','stopped'] and stop[0]['data']['ordinal']==2 and
     stop[0]['data']['reason']=='ValueError: host pressure or disk' and stop[-1]['data']['trees']==[] and
     sorted(s['data']['ordinal'] for s in stop[1:3])==[2,3],'first error')
first=stop[0]['data']['at']
last=stop[-1]['data']['at']
engine=read(p/'engine.json')
units=[]
timeline=[]
ids=set()
nonces=set()
owners=set()
for ix,k in enumerate(KEYS):
    d=f/k
    slot=z['slots'][ix]
    i,w,finish,prep,launch=[read(d/(a+'.json')) for a in ('intent','watch','finish','prepared','launch')]
    pid=w['pid']
    ids.add(pid)
    nonces.add(w['nonce'])
    owners.add(w['owner'])
    sb=(d/'policy.sb').read_text()
    review.verify_profile(sb,z['slots'],ix)
    need(read(f/(k+'.sb'))==sb and sha(sb.encode())==slot['transport'] and
         sha(sb.replace('$HOME',str(Path.home())).encode())==slot['sandbox'] and
         all(s in sb for s in ('(deny network*)','(deny process-fork)','(deny process-exec)','(deny file-write*)',
         '(deny file-read*','/ResearchArchives','/evidence"','/tree"',f'(allow process-exec (literal "{slot["exe"]}"))'))
         and '(allow network' not in sb and '(allow process-fork' not in sb and sb.count('(allow process-exec ')==1,'sandbox')
    need(i==dict(job=plan['jobs'][ix],began=w['began'],entry=slot['entry'],deployment=slot['deployment'],
         profile=slot['sandbox'],fixture=False,freeze=key(z),exe=slot['exe']) and
         read(d/'spent.json')==individual(z,ix) and launch['slot']==prep['slot']==key(slot)
         and launch['owner']==w['owner']!=pid and prep['start']<=prep['ready']<=w['began']<=w['started']<=launch['at']
         and w['limit']<=565 and 0<w['cold']-w['started']<=177.000001 and w['cold']<w['hard']<w['began']+600,'identity')
    need(w['exit']==[0,0,125,-9][ix] and w['waitPid']==pid==finish['pid'] and
         w['started']+w['elapsed']<=w['reapedAt']<=w['dropped']<=w['removedAt']<=finish['end']<w['began']+600 and
         w['gone'] and w['after']['code']==finish['absent']['code']==1 and w['deleted'] and finish['deleted'] and
         finish['baseline']==z['base'] and w['trust']==z['base']['trust'] and
         read(d/'observed.json')=={k:v for k,v in w.items() if k not in ('deleted','removedAt')},'recovery')
    ev=rows(d/'events.jsonl')
    need(ev[0]['kind']=='boot' and all(x['pid']==pid for x in ev) and
         all(a['stamp']<=b['stamp'] for a,b in zip(ev,ev[1:])) and
         w['started']<=float(w['ready'][1])<=ev[0]['stamp']<ev[-1]['stamp']<w['started']+w['elapsed'],'boot clock')
    boot=unit124.one(ev,'boot')
    mods=unit124.one(ev,'content')
    need(boot['exe']==slot['exe'] and boot['engine']==str(Path(slot['exe']).with_name('DedicatedServer.dll'))
         and boot['sha']==engine['DedicatedServer.dll'] and boot['entry']==slot['entry'] and not mods['errors']
         and DDA in [m['sha'] for m in mods['mods']] and all(m['sha']==engine[str(Path(m['path']).relative_to(
         Path(slot['exe']).parent))] for m in mods['mods']),'runtime origin')
    ts=w['started']
    boundary=[dict(kind='spawn',data=dict(pid=pid,exe=slot['exe'],started=ts))]
    for sample in w['samples']:
        need(ts<sample['at']<=sample['rssAt']<w['dropped'] and sample['kind']=='live' and
             sample['exe'] in (slot['exe'],'/usr/bin/sandbox-exec') and 0<sample['rss']<=LIMITS['one'],'owned')
        verify115.live(sample,w,sample['exe'])
        review.resources(sample)
        ts=sample['at']
        timeline.append((sample['rssAt'],ix,sample['rss'],sample['combined']))
        boundary.append(dict(kind='sample',data={a:b for a,b in sample.items() if a!='kind'}))
    timeline.append((w['dropped'],ix,0,None))
    boundary.extend([dict(kind='wait',data=dict(pid=pid,exit=w['exit'],elapsed=w['elapsed'])),dict(kind='gone',data=dict(pid=pid,gone=True))])
    need(rows(d/'boundary.jsonl')==boundary and w['samples'][-1]['exe']==slot['exe'],'boundary')
    item=dict(job=k,game=i['job']['episode'],pid=pid,exit=w['exit'],began=prep['start'],prepare=prep['ready']-prep['start'],
          launch=w['started'],boot=ev[0]['stamp'],observedUntil=ev[-1]['stamp'],process=w['elapsed'],stageObserved=w['staged'],
          peakRSS=w['maxRSSBytes'],checks=len(w['samples']),samplesPeak=max(s['combined'] for s in w['samples']),
          minFree=min(s['disk'] for s in w['samples']),lastSample=w['samples'][-1],reaped=w['reapedAt'],
          clean=finish['end'],recovery=finish['end']-w['reapedAt'],baselineUnchanged=True,deleted=True,
          eventHash=pin(d/'events.jsonl'),boundary=pin(d/'boundary.jsonl'),accepted=ix<2)
    if ix<2:
        receipt,record=review.unit(p,False,ix)
        a=read(d/'accepted.json')
        need(pin(d/'receipt.json')==a['receipt']==key(receipt) and key(record)==pin(d/'round1.json') and
             finish['end']<=a['review']<=a['reread']<=a['end']<w['began']+600 and record['verdict']['ticks']==5400,
             'retained unit')
        item.update(end=a['end'],approval=a['receipt'],review=a['reread']-a['review'],reread=a['end']-a['reread'],
                    episode=receipt['episodes'][0],N=receipt['nError'],raw=pin(d/'runtime.jsonl'))
    else:
        need([e['kind'] for e in ev]==['boot','hook','hook','content'] and
             all(e['worlds']==e['tick']==0 and e['game']=='' for e in ev) and
             not any((d/k).exists() for k in ('receipt.json','accepted.json','round1.json','approvals.jsonl','gate0.ready',
                                               'runtime.jsonl')) and w['staged'] is None,'no staged world')
        need(rows(d/'handoff.jsonl')==[dict(kind='challenge',data=dict(game=i['job']['episode'],nonce=w['nonce'],
             owner=w['owner'],started=w['started'],exe=i['exe'],cold=w['cold'],hard=w['hard']))] and
             rows(d/'guard.jsonl')==[dict(kind='ready',data=w['ready']),dict(kind='tail',data=dict(pid=pid,wait=pid,
                                  gone=True,fault=w['fault']))],'no release')
        err,sig=rows(d/'errors.jsonl')
        need(err['kind']=='first' and sig['kind']=='signal' and sig['data']['signal']=='KILL' and
             err['data']['pid']==sig['data']['pid']==pid and err['data']['detail']==w['fault']==
             (stop[0]['data']['reason'] if ix==2 else 'ValueError: peer cancellation') and
             w['samples'][-1]['at']<first<=err['data']['time']<=sig['data']['time']<w['reapedAt'],'cancel')
        item.update(end=finish['end'],failure=w['fault'],errorTime=err['data']['time'],signalTime=sig['data']['time'],
                    ticks=None,decisions=None,receipt=None,handshake=False)
    units.append(item)
s1,s2,p1,p2=units
need(len(ids)==len(nonces)==4 and len(owners)==1 and s1['end']<=s2['began'] and
     s2['end']<=min(p1['began'],p2['began']) and max(p1['end'],p2['end'])<=last and
     last-s1['began']<900 and p1['errorTime']<p2['errorTime'],'order')
active={}
for stamp,i,rss,expected in sorted(timeline):
    if rss:
        active[i]=rss
        need(sum(active.values())==expected<=LIMITS['rss'] and (len(active)==1 or set(active)=={2,3}),'aggregate')
    else:del active[i]
need(not active,'cleared')
duration=s2['end']-s1['began']
overlap=min(p1['observedUntil'],p2['observedUntil'])-max(p1['boot'],p2['boot'])
need(overlap>0 and max(s['peakRSS'] for s in units)<LIMITS['one'] and
     p1['peakRSS']+p2['peakRSS']<LIMITS['rss'],'observed startup')
result=dict(schema='process-throughput-stop/124',status='STOP',technicalPass=False,starts=4,boots=4,
    prelaunch=0,retries=0,accepted=2,authorized=False,updates=0,draws=0,trainable=False,reuseApproved=False,
    permit=PERMIT,plan=PLAN,freeze=key(z),preflight=pre,entry=z['slots'][0]['entry'],first=stop[0]['data'],
    triggerValues=None,triggerField=None,allReaped=True,units=units,comparison=None,recommendFurtherTest=False,
    serialObserved=dict(seconds=duration,frames=10800,accepted=2,gamesHour=7200/duration,framesSecond=10800/duration),
    parallelObserved=dict(seconds=max(p1['end'],p2['end'])-min(p1['began'],p2['began']),startupOverlap=overlap,
            accepted=0,engineTaskOverlap=None,combinedSample=max(p1['samplesPeak'],p2['samplesPeak']),
            waitPeakUpper=p1['peakRSS']+p2['peakRSS'],peerCancelLag=p2['errorTime']-first),
    observedSpan=last-s1['began'],groupWindow=None,buildSeconds=read(p/'stageCost.json')['seconds']+read(p/'buildCost.json')['seconds'])
sys.stdout.buffer.write(encode(result))
