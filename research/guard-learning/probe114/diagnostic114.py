"""Post-stop forensics on one pinned stream only. Cannot produce a positive receipt or a grant."""
import sys
from types import FunctionType
from pathlib import Path
from collections import Counter

sys.path.insert(0,str(Path.cwd()/'source'))
import reader114 as reader
from reader114 import rows,read,sha,encode,digest,need,life,admission,compare_file,proof,RULE,KEY

PINS='0c2e342453dafadbc63679a2e6968b2a8b816ab1d1de58c0e1f86c336b7da093'

def refused(fn,reason):
    try:fn()
    except ValueError as e:
        need(str(e)==reason,'unexpected rejection '+str(e))
        return reason
    raise ValueError('unexpected acceptance')

def boundary(p,d):
    need(sha(p/'stop-pins.json')==PINS and not (p/'bindings.json').exists(),'only the original STOP')
    for k,v in read(p/'stop-pins.json').items():need(sha(p/k)==v,k)
    frozen=read(p/'freeze.json')
    for k,v in frozen['files'].items():need(sha(p/k)==v,k)
    w=read(d/'watch.json')
    end=read(p/'finish.json')
    intent=read(d/'intent.json')
    pid=w['pid']
    samples=w['samples']
    journal=rows(d/'boundary.jsonl')
    error=rows(d/'errors.jsonl')
    first=rows(p/'STOP')[0]
    need(journal[0]==dict(kind='spawn',data=dict(pid=pid,exe=intent['exe'],started=w['started'])) and
         journal[1:-2]==[dict(kind='sample',data={k:v for k,v in x.items() if k!='kind'}) for x in samples],'ordered samples')
    need(sha(d/'policy.sb')==frozen['sandbox']==intent['profile'] and intent['freeze']==sha(p/'freeze.json') and
         intent['exe']==frozen['exe'] and intent['entry']==frozen['entry'] and intent['job']==read(p/'jobs.json')[0],'intent')
    need(first==dict(kind='watch',data=dict(first=w['fault'],pid=pid)) and
         w['fault']==error[0]['data']['detail']=='ValueError: unknown process' and error[0]['kind']=='first'
         and error[1]['kind']=='signal' and error[1]['data']['signal']=='KILL','first fault')
    need(len(samples)==279 and samples[-1]['code']==-101 and not samples[-1]['birth'] and not samples[-1]['pid']
         and all(x['code']==0 and x['kind']=='live' and x['pid']==pid and x['birth']==w['birth'] and
             x['parent']==w['owner'] and x['exe']==intent['exe'] and x['state'] in (2,3) and x['fds']>0
             and not x['ip'] and not x['children'] for x in samples[:-1]),'identity gap')
    need(journal[-2:]==[dict(kind='wait',data=dict(pid=pid,exit=0,elapsed=w['elapsed'])),
         dict(kind='gone',data=dict(pid=pid,gone=True))] and w['waitPid']==pid==end['pid'] and
         w['gone'] and w['exit']==0 and end['absent']['code']==w['after']['code']==1 and w['deleted'] and end['deleted']
         and w['staged']<180 and w['reapedAt']<=w['removedAt']<=end['end']<=w['began']+600
         and end['baseline']==read(p/'source.json')['base']==frozen['base'] and w['trust']==frozen['base']['trust'],'recovery')
    failed=refused(lambda:reader.audit111.watch(w,intent['exe']),'release')
    blocked=refused(lambda:reader.check_inputs(p,False),'release identity')
    pre=read(p/'precheck.json')
    for k,h in zip(('testflow','testzero'),pre['receipts']):
        need(sha(p/k/'receipt.json')==h and reader.accept(p/k,True)['status']=='FIXTURE_ONLY','preflight')
    return w,dict(live=len(samples)-1,unknown=1,failedSample=len(samples)+1,code=samples[-1]['code'],
        first=first,watchRejected=failed,productionRejected=blocked,waitLine=len(journal)-1,goneLine=len(journal),
        waitPid=pid,exit=w['exit'],postAbsent=True,deleted=True,baselineEqual=True,identityComplete=False,
        observedIP=0,observedChildren=0,staged=w['staged'],total=end['end']-w['began'],maxRSSBytes=w['maxRSSBytes'],
        elapsed=w['elapsed'],reclaim=w['removedAt']-w['started']-w['elapsed'])

def trace(p,d,w):
    # Replay data checks only. Leave the failed process receipt and the release reader intact.
    job,=read(p/'jobs.json')
    ref,=read(p/'reference.json')
    ev,end,raw,calls=reader.prepare(p,d,w,job)
    import receipt as r, decisions as legacy
    from harness import n8_intake as n,route_events
    from harness.experience import key
    ids=r.one(ev,'stage')['ids']
    boot=r.one(ev,'boot')
    ready=r.one(ev,'ready')
    clear=r.one(ev,'clear')
    content=r.one(ev,'content')
    need(boot['entry']==read(p/'freeze.json')['entry'] and boot['sha']==read(p/'engine.json')['DedicatedServer.dll']
         and job['build']==read(p/'source.json')['dda'] and job['build'] in [x['sha'] for x in content['mods']]
         and not content['errors'] and not any(ready[k] for k in ['clients','peer','steam','started','errors'])
         and not any(clear[k] for k in 'entities items characters subs level bodies coroutines events seats errors started peer clients'.split()),'engine evidence')
    need(dict({k:v for k,v in job.items() if k!='lifeRule'},episode=ref['job']['episode'],build=ref['job']['build'])==ref['job']
         and job['episode']==KEY and job['lifeRule']==RULE and r.one(ev,'loaded')['level']==job['opening'] and
         raw[0]['data']['ids']==ids[:2] and [v[3] for v in raw[0]['data']['initial']]==job['rooms'] and
         max(abs(a[i]-b[i]) for a,b in zip(raw[0]['data']['initial'],ref['initial']) for i in [1,2])<=2,'opening')
    for channel in n.CHANNELS:
        f=d/(channel+'.jsonl')
        need([x['data'] for x in raw if x['channel']==channel]==(rows(f) if f.exists() else []),channel)
    reg=dict(version=n.SOURCE,source='native-development',pid=w['pid'],game=KEY,opening=job['opening'],
        geometry=job['geometry'],job=key(job),hunters=ids[:2],entrant=ids[2])
    states,polls,motion=reader.clock(ev,ids,job,False)
    judge=dict(episode=KEY,hunters=ids[:2],entrant=ids[2],at90=dict(ticks=states['ticks'],win=states['win'],final=polls[-1]['states']))
    # 'verified' belongs only to this independent clock check in the 107 API.
    clock_input=dict(registration=key(reg),source=n.JUDGE,judge=judge,pid=w['pid'],profile=job['profile'],mode=job['mode'],
        build=job['build'],fixture=job['fixture'],seed=job['seed'],verified=True,actors=ids[:2],episode=KEY,
        frames=states['ticks'],polls=key(polls))
    final=n.judge(reg,job,clock_input,polls)
    indices=iter(q['index'] for q in calls)
    actions=FunctionType(legacy.actions.__code__,dict(vars(legacy),select=lambda *_:next(indices)))
    links=actions(raw,ev,motion,None,proof.MODEL,reg,final)
    need(len(calls)==len(links['rows']) and next(indices,None) is None,'all requests')
    for q,a in zip(calls,links['rows']):
        need(q['input']==a['input'] and q['choice']==a['choice'] and not a['receivedAt'],'diagnostic scope')
        cb=[j for j,v in enumerate(raw,1) if v['channel']=='callback' and v['data']['seat']==q['seat'] and v['data']['seq']==q['seq']]
        q.update(action=a,previous=raw[q['before']-1]['data']['previous'],callbacks=cb,
                 closure=raw[a['close']-1]['data'],returnLine=a['execution']+1,feedbackChain=False)
    hashes={f.name:sha(f) for f in d.iterdir()}
    record=life.assemble(ev,game=KEY,pid=w['pid'],actors=ids,rule=RULE,requests=calls,model=proof.MODEL,
        checkpoint=proof.STATE,cursor=160,columns=list(route_events.COLUMNS),source='native-development',
        evidence={k:hashes[k] for k in ('events.jsonl','runtime.jsonl','boundary.jsonl')})
    mode,count=reader.qualification(ev)
    info=dict(pid=w['pid'],ids=ids,states=states,mode=mode,checks=count,counts=links['counts'],
              endpoint=end,load=ev[end-1]['data']['load'],advance=ev[end-1]['data']['sim'],clear=clear['seconds'],
              ready=ready['elapsed'],cache=sum(x['channel']=='enter' for x in raw)-len(calls),
              maxError={k:max(q['errors'][k] for q in calls) for k in ('scores','probabilities')})
    neg=dict(status='STOP',scope='post-stop-diagnostic-only',episode=KEY,trainingEligible=False,authorized=False,
             updates=0,record=digest(record),raw=hashes,result=info,freeze=sha(p/'freeze.json'),pins=PINS)
    decoded,_,value,_=admission.decode(d,record,neg,read(p/'policy.json'),160,RULE)
    need(not record['trainable'] and not admission.AUTHORIZED and value==life.settle(record,ev,RULE),'no consent')
    neg.update(decoded=decoded,verdict=digest(record['verdict']),admissionRejected=refused(
        lambda:admission.admit(record,neg),'ineligible native'))
    return record,neg

def main():
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__ and sys.argv[1:] in ([],['--report']),'offline')
    sys.addaudithook(reader.audit111.guard)
    p=reader.Evidence.cwd()
    d=p/'27255'
    w,report=boundary(p,d)
    record,negative=trace(p,d,w)
    negative['boundary']=report
    if sys.argv[1:]:
        sys.stdout.buffer.write(encode(dict(assembled=record,negative=negative)))
    else:
        for name,obj in [('assembled.json',record),('episode.json',record),('receipt.json',negative)]:
            compare_file(p/name,obj)
        sys.stdout.buffer.write(encode(negative))

if __name__=='__main__':main()
