"""Negative receipt only. Replay the unmodified rejection, never advance or reclassify a game."""
import sys,math
from pathlib import Path
p=Path.cwd()
sys.path.insert(0,str(p/'source'))
from gate121 import *
import review121 as audit
from journal import guard,rows
import life,verify115
from collections import Counter

FREEZE='ea40272d85bf36f8256c72f12b46af9392ce2292320046374b3fd37d5d2c2e31'
STOP='700e91f34b58c6e0d8dbcac013d2ff0f678e5d8763f5a161994c967462813caf'
EVENTS='e7e316bb1471974bc02e255374c67345dc6ad89f3e273490f88ccd76d61ed633'
RAW='c06be3838d4d2661d8922a5a2b4fa70fde093c8a7519c5ab9c99af5e197cb717'

def count(raw,motion,seat,ident):
    # Denominators from raw rows, not a substitute for the ordered receiver.
    selected=[x for x in raw if x['data'].get('seat',x['data'].get('actor'))==seat]
    c=Counter(x['channel'] for x in selected)
    closures=[(x['ordinal'],x['data']) for x in selected if x['channel']=='actions']
    successors=[]
    for ln,a in closures:
        if a['issued'] is None:continue
        first=a['issued']-1
        before=motion[first][1].get(ident)
        for t in range(a['issued']+1,a['end']+1):
            after=motion[t][1].get(ident)
            if before and after and (math.hypot(after['x']-before['x'],after['y']-before['y'])>1 or
                                     (after['path'] or 0)>0 and a['openPath']>0):
                successors.append(dict(closure=ln,before=motion[first][0],after=motion[t][0]))
                break
    return dict(enter=c['enter'],returned=c['return'],rank=c['ranks'],withoutRanking=c['return']-c['ranks'],
        resumes=sum(a['legal'] is None for _,a in closures),executions=c['execution'],
        issued=sum(a['issued'] is not None for _,a in closures),callback=c['callback'],
        callbackReturn=c['callback_return'],seekReturn=c['seek_return'],closed=c['actions'],
        beforeWithPrevious=sum(x['channel']=='before' and x['data']['previous'] is not None for x in selected),
        observedSuccessors=successors,acceptedDecisions=None)

def diagnose():
    f,plan,r,freeze=audit.verify_gate(p,False)
    d=f/'N'
    need(pin(f/'freeze.json')==FREEZE and pin(f/'STOP.jsonl')==STOP and pin(d/'events.jsonl')==EVENTS
         and pin(d/'runtime.jsonl')==RAW and not any(x.exists() for x in
            (f/'L',f/'receipt.json',d/'receipt.json',d/'detail.json',d/'accepted.json')),'sealed stop')
    need(read(f/'spent.json')==dict(permit=PERMIT,plan=PLAN,freeze=FREEZE,jobs=r['jobDigests'],batch=1,retries=0),'spent')
    err,=rows(f/'STOP.jsonl')
    need(err['kind']=='pair' and err['data']['traceback'].endswith('ValueError: missing enter\n'),'first failure')
    try:audit.read_arm(p,False,0)
    except ValueError as exc:
        tb=exc.__traceback__
        while tb.tb_next:tb=tb.tb_next
        need(str(exc)=='missing enter' and tb.tb_frame.f_code.co_name=='need','different rejection')
    else:raise ValueError('unexpected acceptance')
    clean=read(p/'poststop.json')
    j=plan['jobs'][0]
    job,=deployed(plan,j,read(p/'build.json')['dda'])
    w,barrier,z,i=audit.process(p,d,j,job,False,freeze)
    need(clean['pid']==w['pid'] and clean['inspector']['code']==1 and clean['unchanged'] and
         clean['baseline']==z['baseline'] and clean['removedUnused'] and clean['emptyLCapture'] and
         clean['noLBarriers'] and clean['armNAbsent'] and clean['marker']==pin(f/'spent.json'),'cleanup')
    ev,raw=rows(d/'events.jsonl'),rows(d/'runtime.jsonl')
    first=next(k for k,x in enumerate(raw,1) if x['channel']=='before' and raw[k-2]['channel']!='enter')
    enter,expiry,before,route=raw[first-3:first+1]
    need(first==2238 and [x['channel'] for x in (enter,expiry,before,route)]==['enter','actions','before','route_inputs']
         and all(x['frame']==449 for x in (enter,expiry,before,route)) and enter['data']['seat']=='h1' and
         expiry['data']==before['data']['previous'] and expiry['data']['reason']=='native_deadline' and
         expiry['data']['seq']==2 and expiry['data']['start']==89,'first difference')
    stage=audit.one(ev,'stage')
    ids=stage['ids']
    need(audit.one(ev,'binding')==binding(j,r,[job]) and not any(x['data']['sample'] is not None
         for x in ev if x['kind']=='proposal') and audit.one(ev,'done')['cursor']==0,'N only')
    mode,checks=verify115.qualification(ev)
    proof=life.inspect(ev,j['episode'],w['pid'],ids,RULE)
    judge,motion=audit.endpoint(ev,job,proof)
    initial=raw[0]['data']['initial']
    times=audit.engine(p,ev,job,i['exe'],initial)
    wall={x['kind']:x['wall'] for x in ev}
    timing=dict(segments=dict(coldToReady=times['cold'],loadToLoaded=wall['loaded']-wall['load'],
        loadedToStage=wall['stage']-wall['loaded'],loadWithSetup=times['load'],advance=times['advance'],clear=times['clear'],
        reclaim=w['removedAt']-w['started']-w['elapsed'],postCleanupToRejection=err['data']['at']-z['end'],
        fullVerification=None),managedCumulative={k:wall[k] for k in ('boot','ready','load','loaded','stage','life_endpoint','clear','done')},
        externalCumulative=dict(stageObserved=w['staged'],process=w['elapsed'],cleanupAndFingerprint=z['end']-w['began'],
        rejection=err['data']['at']-w['began']))
    return dict(schema='evaluation-stop/121',status='STOP',batch=1,plan=PLAN,permit=PERMIT,freeze=FREEZE,
        receiptIssued=False,trainingEligible=False,trainable=False,authorized=False,updates=0,trainingDraws=0,
        attempted=['N'],engineStarts=1,retries=0,plannedPairs=1,completePairs=0,difference=None,
        failed=dict(trace=STOP,line=first,expectedPrevious='enter',actualPrevious='actions',frame=449,
        seat='h1',reason='native_deadline',error='missing enter'),events=EVENTS,runtime=RAW,
        recovery=dict(pid=w['pid'],wait=w['waitPid'],exit=w['exit'],absent=w['gone'],deleted=w['deleted'],
            samples=barrier['samples'],maxIP=max(x['ip'] for x in w['samples']),maxChildren=max(x['children'] for x in w['samples']),
            maxRSSBytes=w['maxRSSBytes'],poststop=pin(p/'poststop.json'),originalBaselineMatchesPreflight=clean['unchanged']),
        N=dict(accepted=False,mode=mode,checks=checks,ids=ids,spawn=initial,delta107=times['delta'],timing=timing,
            at90Only=judge,rawCountsOnly={seat:count(raw,motion,seat,ids[k]) for k,seat in enumerate(('h0','h1'))}),
        L=dict(started=False,timing=None,result=None),preflight=pin(p/'precheck.json'),model=MODEL,state=STATE)

if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,'-I -B')
    sys.addaudithook(guard)
    sys.stdout.buffer.write(encode(diagnose()))
