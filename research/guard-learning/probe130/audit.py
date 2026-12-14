"""Recompute the offline receipt with no executable, private working tree or installed game."""
import sys
from pathlib import Path
from copy import deepcopy

HERE=Path(__file__).resolve().parent
D=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else HERE.parent
sys.path[:0]=[str(HERE),str(D/'source')]
from make import CASES,GUARD,plan
from contract import sha,key,pin,need,read,encode,WEIGHTS
import boundary as b
import audit122 as core
import verify115
import native130 as draft
from journal import rows,guard
from macos_pressure import PressureGuard

FAULTS={'leak-first':'retained','leak-last':'retained','delegate':'retained','unknown':'retained',
        'subscription':'subscriptions','stalled':'deadline'}


def compare_history():
    h=D/'history'
    need(pin(h/'122.json')=='f350cecd1e5cb46b61a47e7707e503995a2a470bb44fbec4e01371a0a137cbfa' and
         pin(h/'123.json')=='1f21e5ebf76a1d5d039d51e6ee641f7ba6e01bd749a2f78abdd4c5046a2e4b0d','original receipts')
    a,r=read(h/'122.json'),read(h/'123.json')
    e=a['episodes']
    old=[False]+[True]*5
    need(a['status']=='PARTIAL' and not a['collectible'] and a['isolated'] and
         [v['weak'] for v in e]==[old,old*2] and r['status']=='STOP' and
         r['after']['old']==old and r['confirmedPaths'] is None and 'Paths.Lookup' in r['fault']['stack'],'history')
    compat=dict(source=pin(h/'122.json'),status='PARTIAL',resigned=False,eligible=False,
        episodes=[dict(index=i,tick=x['tick'],new=x['stats']['new'],record=x['record'],
                       live=sum(x['weak']),random=x['timings']['random']) for i,x in enumerate(e)])
    need(key(compat)==pin(h/'compat.json'),'frozen native read')
    return dict(prior122=[sum(x['weak']) for x in e],heapGrowth=e[1]['after']['heap']-e[0]['after']['heap'],
                random=[v['timings']['random'] for v in e],prior123=r['fault']['detail'],nativeRoot=None)


def witnesses(ev,results):
    proof=ev[0]['data']['twins']['proof']
    v=proof['instances']
    need([a['name'] for a in v]==['Twin']*3 and [a['id'] for a in v]==[0,1,2] and
         [a['context'] for a in v]==[0,1,2] and [a['sameImage'] for a in v]==[2,1,2] and
         all(a['live'] and a['sameName']==3 for a in v) and v[0]['mvid']==v[2]['mvid']!=v[1]['mvid'] and
         v[2]['active']==['Twin.Cache'] and not v[0]['active'] and v[2]['proof']=='actual-cache','assembly anchors')
    slabs=[e['data'] for e in ev if e['kind']=='retention']
    need(len(slabs)==len(results),'trace count')
    for slab,r in zip(slabs,results):
        current=slab['proof']['instances']
        need(len(current)==3 and current[2]['live'] and all(all(x[k]==y[k] for k in
             ['id','context','proof','name','active','mvid']) for x,y in zip(v,current)),'image drift')
        for path in r['guard']['confirmed']:
            need(path['instance']==2==path['context'] and path['mvid']==v[2]['mvid'],'wrong owner')
        if slab['trace']:
            group,=slab['trace']['searches']
            need(group['group']=='owned' and group['weak']>=1 and group['rejected'] and not group['cutoff'] and
                 group['errors']==0 and group['reads']<=1000000 and group['nodes']<=150000,'trace coverage')
    return v[2]['mvid']


def owned(m,x):
    a=x['identity']
    need(x['pid']==a['pid']==m['pid'] and a['parent']==m['parent'] and
         a['code']==a['children']==a['ip']==0 and a['state'] in (2,3) and a['exe']==m['image']
         and a['birth']>0 and x['rss']>0,'ownership')
    return a['birth']


def resources(p,m,c,clock):
    sr=rows(p/'samples.jsonl')
    need(sr[0]['site']=='dispatch' and sr[0]['pid'] is sr[0]['rss'] is None and
         m['start']<=sr[0]['begin']<=sr[0]['at']<m['created']<=sr[1]['begin'],'dispatch')
    last=m['start']
    for x in sr:
        need(last<=x['begin']<=x['at']<=c['reaped'] and x['site'] in
             ('dispatch','host.before_sample','gate.send','host.before_release'),'sample clock')
        last=x['at']
        label,hits=b.resource(x,clock)
        need(x['decision']==label and hits==x['hits']==[],'pressure / quota')
    need(len({owned(m,s) for s in sr[1:]})==1 and c['peak']>=max(x['rss'] for x in sr[1:]),'PID changed or peak')
    return sr


def one(name,schedule,build,clock):
    p=D/'runs'/name
    m,c=read(p/'manifest.json'),read(p/'cleanup.json')
    item=schedule[name]
    keys=b.jobs(item['plan'])
    need(m['case']==name and m['entry']==build['binaries']['Flow.dll'] and m['exe']=='Flow.dll' and
         m['plan']==key(item['plan']) and len(keys)==CASES[name] and
         read(p/'spent.json')==dict(case=name,jobs=keys,plan=m['plan']) and
         pin(p/'source/route-v6.json')==WEIGHTS,'execution identity')
    for field,file in [('jobs','jobs'),('plan','plan'),('fixture','permit')]:
        need(pin(p/(file+'.json'))==key(item[field]),'substitution')
    need(item['fixture']['engineStarts']==0 and not item['fixture']['training'] and
         not item['plan']['native'] and item['plan']['scope']=='fixture-residency','not offline')
    sb=read(p/'profile.json')['sb']
    need(all(x in sb for x in ['(deny network*)','(deny process-fork)','(deny process-exec)',
         '(deny file-write*)','(subpath "$PRIVATE")']),'restrictions')
    need(c['pid']==m['pid'] and c['gone']['code']==1 and c['deleted'] and not c.get('error')
         and m['start']<m['created']<c['reaped']<=c['end'] and c['end']-m['start']<27 and
         0<c['peak']<=b.LIMITS['rss'],'reap')
    sr=resources(p,m,c,clock)
    fault=FAULTS.get(name)
    cause=None
    if fault:
        cause=read(p/'first.json')
        need(cause['reason']==fault and cause['pid']==m['pid'] and
             sr[-1]['at']<=cause['at']<=c['signalAt']<=c['reaped'] and
             c['exit']==-9 and not (p/'exit.json').exists(),'first fault / independent cleanup')
    else:
        ex=read(p/'exit.json')
        token=pin(p/'capture/events.jsonl')+m['nonce']
        need(not (p/'first.json').exists() and c['exit']==0 and 'signalAt' not in c and
             sr[-1]['site']=='host.before_release' and ex['sample']==key(sr[-1]) and
             sr[-1]['at']<=ex['at']<=c['reaped'] and ex['offer']==sha(token.encode()),'exit handoff')
    count=0 if name=='stalled' else 2 if name in ('warm','leak-last') else 1
    n=count if not fault else max(0,count-1)
    gates=[x for x in sr if x['site']=='gate.send']
    need(len(gates)==len(list(p.glob('release*.json')))==n and (not fault or cause['gates']==n)
         and len(list(p.glob('gate*.ready')))==len(list(p.glob('decision*.json')))==count,'gates')
    if count:
        results,ev=b.review(p,m,count,not fault)
        for i,row in enumerate(results):
            need(key(row)==pin(p/f'decision{i}.json') and row['worlds']==390*(i+1)
                 and row['guard']['fault']==(fault if fault and i==count-1 else ''),'decision')
            if i<n:
                release=read(p/f'release{i}.json')
                need(release['offer']==row['offer'] and release['record']==key(row) and
                     release['sample']==key(gates[i]) and gates[i]['at']<=release['at']<=c['reaped']
                     and 0<=release['at']-gates[i]['at']<8,'unproven admission')
        proof=results[-1]['guard']
        if name.startswith('leak-'):
            offset=(count-1)*6
            need(proof['liveCount']==proof['after']==5 and [x['target'] for x in proof['confirmed']]==
                list(range(offset+1,offset+6)) and all(x['edges']==['Root','<Slots>k__BackingField',f'[{k}]']
                for k,x in enumerate(proof['confirmed'])),'container chain')
        if name=='delegate':
            need(proof['liveCount']==2 and {x['target'] for x in proof['confirmed']}=={2,3} and
                 all(x['edges'][:3]==['Root','_target','target'] for x in proof['confirmed']),'delegate chain')
        if name=='unknown':
            need(proof['unresolved']==[1,2] and not proof['confirmed'],'unknown was signed')
        if name=='subscription':need(not proof['liveCount'],'subscription vs leak')
    else:
        ev=rows(p/'capture/events.jsonl')
        results=[]
        need(ev[-1]['kind']=='clear' and ev[0]['kind']=='boot' and all(e['pid']==m['pid'] for e in ev)
             and 3<=cause['at']-m['start']<4,'stalled')
    kinds=[e['kind'] for e in ev]
    need(kinds.count('round_end')==count and kinds.count('binding')==max(count,1) and
         kinds.count('ack')==n and kinds.count('done')==int(not fault) and kinds.count('boot')==1,'extra job')
    image=witnesses(ev,results)
    return dict(case=name,pid=m['pid'],start=m['start'],end=c['end'],wall=c['end']-m['start'],peak=c['peak'],
        pressure=sorted(set(x['level'] for x in sr)),samples=len(sr),released=n,stop=fault,
        reaped=True,removed=c['deleted'],exit=c['exit'],cleanup=c['end']-(cause or ex)['at'],
        records=results,instanceMvid=image,events=pin(p/'capture/events.jsonl'),runtime=pin(p/'capture/runtime.jsonl'))


def challenge():
    """Mutate in memory. First prove the unmodified branch with the same reader."""
    rejected={}
    def no(name,func,*args):
        try:func(*args)
        except ValueError as exc:rejected[name]=str(exc)
        else:raise ValueError('unexpected acceptance '+name)
    p=D/'runs/warm'
    m=read(p/'manifest.json')
    o=read(p/'plan.json')
    keys=b.jobs(o)
    a,z=o['jobs']
    for name,v in [('zero',[]),('third',[a,z,dict(z,ordinal=2,episode='extra')]),
                   ('duplicate',[a,dict(z,episode=keys[0])]),('model',[dict(a,model='model')]),
                   ('slot',[z]),('stream',[dict(a,stream=0)])]:
        no(name,b.jobs,dict(o,jobs=v))
    no('fixture as native',draft.check,p,True)
    no('native as fixture',core.check,p,False)
    no('third request',b.review,p,m,3,False)
    no('stale nonce',b.review,p,dict(m,nonce='wrong'),2,True)
    no('truncated',b.review,p,m,1,True)
    no('hidden second game',b.review,p,m,1,False)
    records,ev=core.tapes(p,p/'capture',True,m,m,2,True)
    rec=records[1][0]
    start=rec['offset']['events']
    part=ev[start:next(i for i in range(start,len(ev)) if ev[i]['kind']=='round_end')+1]
    b.entry(part,1,keys[1],390)
    for name,field,v in [('carried clock','tick',390),('carried key','game',keys[0]),('reversed worlds','worlds',0)]:
        no(name,b.entry,[dict(part[0],**{field:v})]+part[1:],1,keys[1],390)
    for k in ('n','handles','bindings','counters','labels'):
        altered=deepcopy(part)
        next(e for e in altered if e['kind']=='clear_check')['data']['table'][k][0]=1
        no('dirty '+k,b.entry,altered,1,keys[1],390)
    for name,data in [('previous delivery',dict(previous={'seq':1})),('old ticket',dict(ticket={'game':keys[0]})),
                      ('old sequence',dict(seq=3))]:
        no(name,b.feedback,dict(rec,requests=[dict(rec['requests'][0],**data)]),keys[1])
    raw=rows(p/'capture/runtime.jsonl')[rec['offset']['runtime']:]
    def again(tape):
        core.inspect_round(p,part,tape,ev[:1],1,True,m)
    again(raw)
    for name,idx,field,value in [('cached call',21,'call',1),('bad expiry',35,'previous',None),
                                 ('wrong recipient',35,'seat','h1'),('wrong entry call',1,'call',4)]:
        bad=deepcopy(raw)
        bad[idx]['data'][field]=value
        no(name,again,bad)
    no('torn sidecar',again,raw[:-1])
    altered=deepcopy(raw)
    altered[0]['episode']=keys[0]
    no('prior journal',again,altered)
    leak=D/'runs/leak-first'
    results,events=b.review(leak,read(leak/'manifest.json'),1,False)
    for field,value in [('mvid','other'),('context',0),('live',False)]:
        changed=deepcopy(events)
        changed[-2]['data']['proof']['instances'][2][field]=value
        no('wrong '+field,witnesses,changed,results)
    changed=deepcopy(results)
    changed[0]['guard']['confirmed'][0]['instance']=0
    no('same MVID wrong copy',witnesses,events,changed)
    sample=rows(p/'samples.jsonl')[1]
    no('alien pid',owned,dict(m,pid=m['pid']+1),sample)
    bad=dict(sample,identity=dict(sample['identity'],ip=1))
    no('socket',owned,m,bad)
    bad=dict(sample,identity=dict(sample['identity'],children=1))
    no('child',owned,m,bad)
    for name,row,first in [('heap growth',dict(heap=b.LIMITS['growth']+2,rss=1),1),
                           ('heap limit',dict(heap=b.LIMITS['heap']+1,rss=1),None),
                           ('rss limit',dict(heap=1,rss=b.LIMITS['rss']+1),None)]:
        no(name,b.memory,row,first)
    pressure=PressureGuard()
    cases=[('gate.send',2,1,'warning'),('gate.send',4,2,'critical-stop'),
           ('host.before_sample',1,3,'normal'),('host.before_sample',4,4,'critical-grace'),
           ('host.before_sample',4,9,'critical-stop'),('gate.send',0,10,'invalid')]
    for site,level,at,label in cases:
        actual,hits=b.resource(dict(sample,site=site,level=level,at=at),pressure)
        need(actual==label and hits==(['pressure'] if label in ('critical-stop','invalid') else []),'pressure fixture')
    return rejected


def run():
    sys.addaudithook(guard)
    old=compare_history()
    release=draft.draft(D)
    need(not draft.REVIEWED and key(release)==pin(D/'deployment.json'),'draft only')
    s=read(D/'sealed.json')
    build=read(D/'build.json')
    schedule=read(D/'schedule.json')
    need(s['native']==0 and not s['training'] and s['build']==key(build) and
         s['order']==list(CASES) and s['schedule']==key(schedule) and
         s['source']['macos_pressure.py']==GUARD and len(build['metadataOnly'])==5 and
         set(build['binaries'])=={'a/Twin.dll','b/Twin.dll','Flow.dll','Flow.runtimeconfig.json','own.dylib'},
         'offline build')
    for k,h in s['source'].items():need(pin(D/'source'/k)==h,'frozen source '+k)
    for k,h in s['code'].items():need(pin(HERE/k)==h,'frozen controller '+k)
    for name,count in CASES.items():
        generated=plan(read(D/'history/plan.json'),name,count,True)
        need(schedule[name]['plan']==generated and schedule[name]['jobs']==[
            dict(read(D/'history/jobs.json')[0],episode=x['episode']) for x in generated['jobs']],'matched opening')
    dev=D/'dev/runs/coldA'
    ca=read(dev/'cleanup.json')
    f=read(dev/'first.json')
    need(f['kind']=='FileNotFoundError' and 'route-v6.json' in f['reason'] and f['gates']==0 and
         f['pid']==ca['pid'] and ca['deleted'] and ca['exit']==-9 and ca['gone']['code']==1 and
         f['at']<=ca['signalAt']<=ca['reaped'],'initial development stop')
    clock=PressureGuard()
    results=[one(name,schedule,build,clock) for name in CASES]
    need(len({x['pid'] for x in results}|{ca['pid']})==10 and
         all(x['end']<y['start'] for x,y in zip(results,results[1:])),'overlap/reuse')
    need(len({x['instanceMvid'] for x in results})==1,'wrong twin image')
    rejected=challenge()
    need(len(rejected)+10+6+1<=64,'case budget')
    return dict(schema='bounded-offline/130',status='OFFLINE_PASS',nativeStarts=0,authorized=False,
        trainable=False,draws=0,updates=0,hardwareParallel=1,history=old,seal=pin(D/'sealed.json'),
        schedule=key(schedule),proposal=draft.PROPOSAL,deployment=key(release),
        build=key(build),exercised=results,mutations=rejected,pressureCases=6,
        budget=dict(children=10,drivers=2,groups=10+len(rejected)+6+1,developmentStops=1,historyCompatibility=1),
        development=dict(failure=f['kind'],cleanup=key(ca),source=pin(D/'dev/sealed.json')),
        comparison=dict(coldWall=sum(x['wall'] for x in results[:2]),warmWall=results[2]['wall'],
                        simulatedTicksEach=780,speedup=None,nativeReuse=None))


if __name__=='__main__':sys.stdout.buffer.write(encode(run()))
