"""Pure checks over sealed observations and literal small data. No process, pressure read or approval."""
from copy import deepcopy
from evidence import *
import verify115, spec122


def sample(build):
    # Deliberately artificial diagnostic, no game, event tape, PID or permit.
    owner='Barotrauma.GameMain'
    anchored=[('DedicatedServer.dll',[owner]),(DDAFILE,['DDA.EnemyAI.GuardSystem','DDA.EnemyAI.PatrolBridge']),
              ('Probe.dll',['Probe'])]
    instances=[]
    for i,(file,owners) in enumerate(anchored):
        pe=build['metadata'][file]
        instances.append(dict(id=i,context=i,name=pe['name'],mvid=pe['mvid'],active=owners,source=pe['sha'],live=True))
    root=dict(instance=0,group='handwritten',assembly='DedicatedServer',owner=owner,field='example')
    alive=[False,True,False,False,False,False]
    a=dict(index=0,alive=alive,subscribers=0)
    path=dict(confirmed=True,target=1,root=root,edges=[dict(owner=owner,field='example',boxed=False),
              dict(owner='[]',field=None,index=0,boxed=False)],reason='same-object',replay=['same-reference']*2)
    g=dict(roots=1,accepted=[0],rejected=[],group='handwritten',cutoff='',depthLimit=0,errors=0)
    trace=dict(before=alive,after=alive,proofs=[path],searches=[dict(stats=g,roots=[root])])
    data=dict(a,seconds=.01,after=alive,mem=dict(heap=500,rss=500),
              proof=dict(instances=instances,unbound=[]),trace=trace)
    return [dict(kind='retention_start',data=a),dict(kind='retention',data=data)]


def suite(d):
    good=[]
    negatives={}
    def yes(k,v):
        need(v,k)
        good.append(k)
    def no(k,fn,*args):
        try:fn(*args)
        except (ValueError,KeyError,IndexError) as e:negatives[k]=str(e)[:90]
        else:raise ValueError('accepted '+k)
    h=d/'history'
    build=read(d/'build.json')
    yes('three original plans',spec122.draft(d)==read(d/'deployment.json') and not spec122.REVIEWED)
    for k,x in descriptors(d).items():
        keys=boundary.jobs(x['plan'])
        yes(k,keys==[j['episode'] for j in x['jobs']] and x['permit']['maxGames']==len(keys))
    o=x['plan']
    a,b=o['jobs']
    for k,q in [('empty',[]),('third',[a,b,dict(b,ordinal=2,episode='third')]),
                ('duplicate',[a,dict(b,episode=a['episode'])]),('model',[dict(a,model='m')]),
                ('wrong source',[dict(a,source='other')]),('stream',[dict(a,stream=42)])]:
        no(k,boundary.jobs,dict(o,jobs=q))
    no('not a grant',authority,{},o,key(o))
    no('training flag',boundary.jobs,dict(o,training=[1]))
    no('cross-generation',boundary.memory,dict(heap=LIMITS['growth']+2,rss=1),1)
    no('rss',boundary.memory,dict(heap=20,rss=LIMITS['one']+1),1)
    no('heap',boundary.memory,dict(heap=LIMITS['heap']+1,rss=2),None)
    no('stale ticket',boundary.feedback,dict(episode='x',stats=dict(draws=0),verdict=dict(complete=True),
       requests=[dict(seat='h1',ticket=dict(game='other'),sample=None)]),'x')
    no('inherited receipt',boundary.feedback,dict(episode='x',stats=dict(draws=0),verdict=dict(complete=True),
       requests=[dict(seat='h0',ticket=dict(game='x'),seq=1,sample=None,previous={'seq':3})]),'x')
    for i,name in enumerate(('n','handles','bindings','counters','labels')):
        tab={k:[0]*w for k,w in zip(('n','handles','bindings','counters','labels'),(3,4,3,9,5))}
        tab[name][0]=1
        no('dirty '+name,boundary.table,dict(table=tab,counts=dict(actors=0)))
    fixture=sample(build)
    yes('example strong chain',classify(fixture,build,False)[0]['targets'][1]['state']=='confirmed')
    for attr,val in [('context',-1),('source','bad'),('mvid','bad'),('live',False)]:
        v=deepcopy(fixture)
        v[-1]['data']['proof']['instances'][0][attr]=val
        no('bad '+attr,classify,v,build,False)
    for attr,val in [('target',3),('reason','changed'),('replay',['same-reference'])]:
        v=deepcopy(fixture)
        v[-1]['data']['trace']['proofs'][0][attr]=val
        no('bad '+attr,classify,v,build,False)
    v=deepcopy(fixture)
    v[-1]['data']['trace']['proofs']=[]
    for k,attr,val in [('not-found-in-scope','errors',0),('bounded','cutoff','time'),('scan-error','errors',1)]:
        v[-1]['data']['trace']['searches'][0]['stats'][attr]=val
        yes(k,classify(v,build,False)[0]['targets'][1]['state']==k)
    yes('trace interrupted',classify(v[:1],build,False)[0]['status']=='scan-incomplete')
    yes('trace error',classify(v[:1]+[dict(kind='retention_failure',data=dict(v[0]['data'],kind='test'))],
                               build,False)[0]['status']=='scan-failed')
    prior=[]
    for k in ['122','127']:
        f=h/k
        w=read(f/'observed.json')
        tape=rows(f/'handoff.jsonl')
        ch=tape[0]['data']
        args=(w,ch['exe'],ch['game'],tape[2]['data']['summary'])
        proof=verify115.handoff(*args,tape)
        yes('original handshake '+k,w['gone'] and w['exit']==0 and w['pid']==w['waitPid'])
        prior.append(dict(source=k,handoff=key(proof),samples=len(w['samples'])))
        no('stale release '+k,verify115.handoff,*args,tape[:-1])
        no('wrong PID '+k,verify115.live,dict(w['samples'][-1],pid=0),w,ch['exe'])
    trail=rows(h/'127/resources.jsonl')
    guard=macos_pressure.PressureGuard()
    prev='0'*64
    for i,row in enumerate(trail,1):
        u=row['data']
        tag=guard.observe(u['raw']['pressure'],u['at'],u['site'])
        need(u['seq']==i and u['previous']==prev and u['decision']==tag and
             u['hit']==meter.violations(u['raw'],u['errors'],u['site'],u['one'],u['combined'],tag)
             and all(LIMITS[n]==v for n,v in u['thresholds'].items()),'original pressure')
        prev=key(u)
    ledger=read(h/'127/ledger.json')
    yes('127 ledger',ledger['last']==prev and ledger['count']==len(trail) and ledger['digest']==pin(h/'127/resources.jsonl'))
    meter.confirm([r['data'] for r in trail],w,0)
    yes('before-sample coverage',True)
    guard=macos_pressure.PressureGuard()
    for at,k,site,expected in [(0,2,'dispatch','warning'),(1,4,'gate.send','critical-stop'),
        (2,1,'host.account','normal'),(3,4,'host.account','critical-grace'),(8,4,'host.account','critical-stop'),
        (9,None,'gate.send','invalid')]:
        yes(site+str(at),guard.observe(k,at,site)==expected)
    raw=dict(physical=LIMITS['physical'],pressure=1,disk=LIMITS['disk'])
    yes('at resource limits',not meter.violations(raw,{},'host.account',LIMITS['one'],LIMITS['rss'],'normal'))
    yes('multiple violations',set(meter.violations(dict(raw,disk=0,physical=0),{},'host.account',0,0,'critical-stop'))==
        {'physical','disk','pressure','one','rss'})
    need(len(good)+len(negatives)<=58,'preflight budget')
    return dict(positive=good,rejected=negatives,prior=prior,pressureRows=len(trail),count=len(good)+len(negatives),
                childStarts=0,nativeStarts=0,freshHandoff=False,pressureRead=False,approvalsWritten=0)
