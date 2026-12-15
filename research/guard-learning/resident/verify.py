"""Reconstruct frozen decisions from plain files. This reader never imports a launcher as __main__."""
import ctypes  # preload the stdlib only, before the read-only audit hook
import hashlib
import json
import os
from pathlib import Path
import sys
from collections import Counter

BASE=list(sys.path)
BUDGET=dict(diagnosis=8,continuation=4,comparison=12,independent=12)


def readonly(event,args):
    if (event.startswith(('subprocess.','ctypes.','socket.','os.spawn','os.exec','os.posix_spawn'))
        or event in ('os.system','os.kill','os.fork','os.mkdir','os.remove','os.rename','os.rmdir',
                     'os.link','os.symlink','os.chmod','os.truncate','os.utime')
        or event=='open' and args[2] & (os.O_CREAT|os.O_TRUNC|os.O_APPEND|3)):
        raise PermissionError('offline verification only')


def check(ok,why):
    if not ok:raise ValueError(why)


def encode(o):
    return (json.dumps(o,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def digest(p):
    return sha(p.read_bytes())


def key(o):
    return sha(encode(o))


def read(p):
    def unique(pairs):
        d=dict(pairs)
        check(len(d)==len(pairs),'duplicate field')
        return d
    return json.loads(p.read_bytes(),object_pairs_hook=unique)


def scope(t):
    v=read(t/'pending/request.json')
    pending=t/'pending'
    spent=read(t/'spent.json')
    check(digest(pending/'request.json')==key(v) and spent==dict(at=spent['at'],request=key(v),
          training=False,keys=v['table']) and not v['training'] and v['updates']==0 and v['model'] is None,'claim')
    check(v['schema']=='local-engineering/1' and v['delay']==4 and v['cap'] in (1,2)
          and all(0<len(g)<=2 for g in v['groups']) and
          sorted(n for g in v['groups'] for n in g)==sorted(v['table']),'process envelope')
    check(digest(t.parent/'template.json')==v['template'] and
          {p.relative_to(pending).as_posix():digest(p) for p in pending.rglob('*') if p.is_file()}==
          dict(v['files'],**{'request.json':key(v)}) and
          all(digest(t/'output'/k)==a for k,a in v['expected'].items()),'offline freeze')
    build=read(pending/'build.json')
    check({p.name:digest(p) for p in (pending/'projected').iterdir()}==build['registered']
          and build['entry']==read(pending/'engine.json')['Probe.dll'] and
          build['observer']==v['helper'],'image')
    # Readers differ by revision. Do not import the latest version over an older STOP.
    syms={f.stem for f in (pending/'source').glob('*.py')}
    for name in syms:
        sys.modules.pop(name,None)
    sys.path[:]=[str(pending/'source'),*BASE]
    import audit,protocol
    for name,binding in v['table'].items():
        p=t/'output'/name
        z=read(p/'freeze.json')
        o,permit,jobs=protocol.check(p,False,prelaunch=True)
        check(key(z)==binding['freeze'] and z['keys']==binding['keys']==[j['episode'] for j in jobs]
              and len(jobs)==v['cap']==o['cap'] and permit['model'] is None and not permit['authorized']
              and not permit['training'] and permit['retries']==0 and z['inventory']['files']==4391
              and z['entry']==build['entry'] and z['host']==build['host'] and z['observer']==build['observer']
              and z['engine']==digest(pending/'engine.json') and len(read(p/'engine.json'))==587
              and z['image']==sha(z['exe'].encode()) and z['exe']==v['root']+'/unit-'+name+'/game/Probe'
              and digest(p/'transport.sb')==z['sandbox']['transport'] and protocol.profile(Path(v['root']),name,False)
              ==(p/'transport.sb').read_text(),'slot binding')
    return v,audit


def process(p,v):
    from journal import rows
    from watch import live
    from meter import audit
    z=read(p/'freeze.json')
    a=read(p/'claim.json')
    w=read(p/'observed.json')
    m=read(p/'manifest.json')
    intent=read(p/'intent.json')
    done=read(p/'finish.json')
    t=p.parent.parent
    spent=read(t/'spent.json')
    check(a==dict(at=a['at'],freeze=key(z),label=p.name,request=key(v)) and
          spent['at']<=a['at']<=w['began']==intent['began'] and not intent['fixture'] and
          intent['profile']==z['sandbox']['original'] and intent['freeze']==key(z) and
          intent['job']==read(p/'plan.json')['jobs'][0] and
          m['pid']==w['pid']==w['waitPid']==done['pid'] and m['birth']==w['birth'] and
          m['parent']==w['owner'] and m['nonce']==w['nonce'] and m['exe']==z['exe'] and
          w['after']['code']==done['absent']['code']==1 and w['gone'] and done['deleted'] and
          w['began']<=w['started']<=w['reapedAt']<=done['at']<=w['began']+600 and
          done['base']==z['base'] and done['trust']==z['base']['trust'],'reap and original fingerprint')
    spawn,*samples,wait,gone=rows(p/'boundary.jsonl')
    check(spawn['kind']=='spawn' and spawn['data']['pid']==w['pid'] and
          wait==dict(kind='wait',data=dict(pid=w['pid'],exit=w['exit'],elapsed=w['elapsed'])) and
          gone==dict(kind='gone',data=dict(pid=w['pid'],gone=True)) and len(samples)==len(w['samples'])>0,
          'boundary')
    for row,s in zip(samples,w['samples']):
        check(row['kind']=='sample' and dict(row['data'],kind='live')==s,'monitor record')
        live(s,w['pid'],w['owner'],z['exe'],w['birth'])
    if len(v['table'])==1:
        log=audit(p,p.name,read(p/'jobs.json'))
        accounting(log,w,0)
        check(not any(x['errors'] or x['hit'] or x['injected'] for x in log),'resources')
    event=p/'capture/events.jsonl'
    pulses=rows(event) if event.exists() else []
    check(sum(x['kind']=='boot' for x in pulses)<=1 and sum(x['kind']=='binding' for x in pulses)<=v['cap'],
          'boot/slot limit')
    releases=len(list(p.glob('release*.json')))
    check(releases==sum(x['kind']=='ack' for x in pulses),'gate count')
    if w['fault']:
        f=read(p/'first.json')
        faults=rows(p/'errors.jsonl')
        check(f==done['first'] and f['reason']==w['fault']==faults[0]['data']['detail'] and
              f['at']<=w['reapedAt'] and f['admitted']==releases and w['exit'] in (-9,129)
              and (w['exit']==129 or any(e['kind']=='signal' and e['data']['pid']==w['pid']
              and e['data']['time']>=f['at'] for e in faults)),'stopped process')
        if event.exists():
            frozen=read(p/'stopped-prefix.json')
            check(frozen['whole']==digest(event) and frozen['completeLines']==len(pulses),'stop prefix')
    else:
        check(w['exit']==0 and releases==v['cap'] and done['first'] is None,'missing release')
    return dict(pid=w['pid'],exit=w['exit'],gone=True,deleted=True,peak=w['maxRSSBytes'],
                samples=len(samples),fault=w['fault'],acceptedGates=releases,
                endpoints=[x['tick'] for x in pulses if x['kind']=='life_endpoint'])


def accounting(log,w,i):
    # The original two extra samples were for a non-resident host. Here there is
    # one fresh sample per completed gate, a tail verification and a final release.
    mine=[x for x in log if x['ordinal']==i]
    polls=[x for x in mine if x['site']=='host.before_sample']
    checked=[x for x in mine if x['site']=='host.account']
    latest=[x for x in mine if x['site']=='wait4.peak']
    check(len(checked)==len(w['samples']) and len(latest)==1 and latest[0]['pid']==w['waitPid']
          and latest[0]['one']==w['maxRSSBytes'],'RSS count')
    refs=[]
    for n,(a,s) in enumerate(zip(checked,w['samples']),1):
        check((a['number'],a['seq'],a['pid'],a['at'],a['one'],a['combined'],a['decision'])==
              (n,s['guard'],w['pid'],s['rssAt'],s['rss'],s['combined'],s['decision']) and
              a['raw']=={k:s[k] for k in a['raw']} and a['basis'][str(i)]['at']==s['at'],'account sample')
        if s['poll'] is not None:refs.append((s['poll'],s['at']))
    check(len(refs)==len(polls) and all(a['number']==n and a['seq']==q and a['at']<=at and
          a['pid']==w['pid'] for n,(a,(q,at)) in enumerate(zip(polls,refs),1)),'poll coverage')
    if not w['fault']:
        check(len(checked)==len(polls)+1+sum(x['site']=='gate.send' for x in mine),'release samples')


def paths(t):
    """Check the two original negative runs, not just labels in the new successes."""
    from journal import rows
    lua=t.name=='verifyd'
    p=t/'output'/('d' if lua else 'b')
    ev=rows(p/'capture/events.jsonl')
    def one(kind):
        item,=[(i,e['data']) for i,e in enumerate(ev,1) if e['kind']==kind]
        return item
    line,a=one('script_paths' if lua else 'root_report')
    gc,d=one('retention')
    old=d['alive']
    check(old==[False,True,True,True,True,True]==d['after'] and
          one('clear')[1]['old']==old and not (p/'release0.json').exists(),'no residual ACK')
    groups={'0/'+x['kind']:x for x in one('cohorts')[1]['rows']}
    if lua:
        c=a['costs']
        check(c['state']=='Running' and c['root']['field']=='_luaCsSetup' and c['timers']>0
              and c['source']=='8fb9ee08850a52a4ab007669833a7f351f940ec84e881276f9f4cc0a6f70eabd'
              and c['nodes']==150000 and c['limit']=='nodes' and c['reads']<=1000000 and c['seconds']<3
              and line<one('script_unloaded')[0]<gc and a['old']==old and
              a['confirmed']==len(a['proofs'])==64,'native plugin diagnostic')
    else:
        c,=[r for r in a['counts'] if r['status']=='candidate']
        check(c['nodes']==c['reads']==3 and len(a['proofs'])==1 and
              c['root']['field']=='itemsWithPendingConditionUpdates' and
              one('scratch')[1]['Item.itemsWithPendingConditionUpdates']==1 and
              one('initial_residual')[1]['primary']==old and groups['0/scripts']['alive']==0,
              'independent item queue')
    root=c['root']
    mod=d['proof']['instances'][root['instance']]
    check(mod['live'] and mod['proof'] and mod['name']==root['assembly'] and mod['mvid']==c['module']
          and mod['id']==root['instance'] and c['token']>0,'runtime owner')
    if lua:
        check(c['context']==mod['context'] and c['source']==mod['source'],'plugin context')
    else:
        check(mod['source']==read(p/'engine.json')['DedicatedServer.dll'] and
              any(y['token']==c['token'] and y['witness'] and y['witness']['site']=='DropScratch'
                  and y['root']['field']==root['field'] and y['module']==c['module']
                  for y in d['ledger']['fields']),'engine anchor')
    seen=set()
    breakdown=Counter()
    actors={}
    for j,q in enumerate(a['proofs']):
        edges=q['edges']
        kind=q['population']
        n=q['ordinal']
        check(q['confirmed'] and q['reason']=='same-object' and edges[0]['field']==root['field'] and
              edges[0]['owner']==root['owner'] and q['replay']==[
                  'value-step' if e['boxed'] else 'same-reference' for e in edges]
              and not edges[-1]['boxed'] and len(edges)<=57 and (kind,n) not in seen,'identity replay')
        seen.add((kind,n))
        if kind=='primary':check(old[n] and edges[-1]['type']=='Barotrauma.AICharacter','actor target')
        else:check(groups[kind]['alive'] and 0<=n<groups[kind]['total'],'cohort target')
        fields=[e['field'] for e in edges]
        if lua:
            branch,=[f for f in ('timedActions','registeredPatches','_subscribers') if f in fields]
            check('<ClosureContext>k__BackingField' in fields and
                  fields[-1]=='<Object>k__BackingField','script closure')
            if kind=='primary':actors[str(n)]=dict(branch=branch,path=j,length=len(edges))
        else:
            branch=root['field']
            check(q['root']==root and q['context']==mod['context'] and q['mvid']==mod['mvid'] and
                  q['token']==c['token'] and fields==[root['field'],'_items',None] and
                  edges[-1]['index']==0 and edges[-1]['type']=='Barotrauma.Item' and
                  kind=='0/map' and n==7017,'item path')
        breakdown[branch]+=1
    if lua:check(set(actors)=={'3','4','5'},'three actor targets')
    return dict(stream=str((p/'capture/events.jsonl').relative_to(t.parent)),line=line,retention=gc,
                module=c['module'],instance=root['instance'],field=root['field'],paths=dict(breakdown),
                actors=actors,primary=old,stopped=True)


def interrupted(t,v,owners,reader):
    """An incomplete block never borrows work from another wave or run."""
    import meter,wavecheck,boundary
    from journal import rows
    fail=read(t/'failed.json')
    accepted=fail['admitted']
    old=[]
    monitor=meter.PressureGuard()
    fault=None
    for i,names in enumerate(v['groups']):
        f=t/('wave-'+'-'.join(names))
        if i>accepted:
            check(not f.exists() and all(not (t/'output'/k/'claim.json').exists() for k in names),'launched after stop')
            continue
        log=meter.audit(f,f.name,wavecheck.slots(t,names),monitor=monitor)
        for j,n in enumerate(names):
            p=t/'output'/n
            if n in owners:accounting(log,read(p/'observed.json'),j)
        if i==accepted:
            fault=read(f/'first.json')
            check(not (f/'signed.json').exists() and fault['at']<=fail['at'],'unsigned wave')
            continue
        members=[reader.worker(t/'output'/name,t/'pending') for name in names]
        exact=wavecheck.review(t,names,members)
        saved=read(f/'signed.json')
        check(dict(exact,begin=saved['begin'],end=saved['end'])==saved and
              saved['begin']<=log[0]['begin']<=log[-1]['at']<=saved['end'] and
              saved['end']-saved['begin']<=600,'changed pre-stop wave')
        old.append(saved)
    check(len(old)==accepted and fault is not None,'stop location')
    result=dict(completedWaves=accepted,completedGames=sum(w['jobs'] for g in old for w in g['members']),
                committed=[key(r) for r in old],fault=fault,batchRate=None)
    if t.name!='bench':return result
    p=t/'output/s3b'
    ev=rows(p/'capture/events.jsonl')
    game=read(p/'jobs.json')[1]['episode']
    def at(k):
        item,=[(i,e['data']) for i,e in enumerate(ev,1) if e['kind']==k and e['game']==game]
        return item
    check(accepted==7 and len(owners)==10 and result['completedGames']==18 and
          owners['s3b']['acceptedGates']==1 and owners['s3b']['fault']==fault['reason']=='ValueError: active tables'
          and not (p/'release1.json').exists() and ev[-1]['kind']=='round_end' and ev[-1]['game']==game
          and ev[-1]['tick']==2130 and at('life_endpoint')[1]['terminal'],'original STOP')
    prefix=read(p/'prefix1.json')
    gate=read(p/'gate1.ready')
    check(prefix['beforeAck'] and prefix['offer']==digest(p/'gate1.ready') and
          prefix['events']==gate['events']==digest(p/'capture/events.jsonl') and
          prefix['runtime']==gate['runtime']==digest(p/'capture/runtime.jsonl'),'unreleased streams')
    try:boundary.review(p,read(p/'manifest.json'),2,False,False)
    except ValueError as ex:check(str(ex)=='active tables','first difference')
    else:raise ValueError('STOP was silently promoted')
    for k in ['isolated','clear_check']:
        check({k:v for k,v in at(k)[1]['counts'].items() if v}=={'coroutines':6},'active queue')
    check(at('native_end')[1]['pending']['coroutines']==at('before_clear')[1]['counts']['coroutines']==6,
          'queue provenance')
    live=[False]*7+[True]*5
    d=at('retention')[1]
    check(at('initial_residual')[1]['primary']==at('clear')[1]['old']==d['alive']==d['after']==live,
          'previous cohort')
    line,diag=at('root_report')
    q,=diag['proofs']
    h=q['root']
    z=d['proof']['instances'][h['instance']]
    witness,=[r for r in d['ledger']['fields'] if r['root']['field']=='Coroutines']
    check(h['owner']=='Barotrauma.CoroutineManager' and h['field']=='Coroutines' and h['assembly']==z['name']
          and z['live'] and z['source']==read(p/'engine.json')['DedicatedServer.dll'] and
          q['mvid']==z['mvid']==witness['module'] and q['context']==z['context']==witness['context']
          and q['token']==witness['token'] and witness['witness']['round']==1 and
          witness['witness']['instance']==h['instance'] and q['confirmed'] and q['reason']=='same-object'
          and q['replay']==['same-reference']*7 and [e['field'] for e in q['edges']]==
          ['Coroutines','_items',None,'Coroutine','action','_target','<>4__this'] and
          q['edges'][2]['index']==0 and q['population']=='1/components' and q['ordinal']==4102,
          'coroutine path')
    part,=[x for x in at('cohorts')[1]['rows'] if x['kind']=='components' and x['round']==1]
    check(any(x['status']=='candidate' and x['root']==h and x['token']==q['token'] for x in diag['counts'])
          and part['alive'] and part['total']>q['ordinal'] and
          all(not x['alive'] for x in at('cohorts')[1]['rows'] if x['round']==0),'component target')
    result['pathProof']=dict(episode=game,line=line,stopped=at('clear_check')[0],queue=6,confirmed=1,
                             module=q['mvid'],instance=h['instance'],token=q['token'],target=q['ordinal'],length=7)
    return result


def stopped(t,v,owners,reader):
    """Verify the cause and cancellation independently of any later revision."""
    from journal import rows
    fail=read(t/'failed.json')
    check(fail['request']==key(v) and not (t/'summary.json').exists(),'stop provenance')
    p=t/'output/d'
    result={}
    if t.name in ('verifya','verifyb','verifyc','verifyd'):
        reason={'verifya':'exit before release','verifyb':'completed read',
                'verifyc':'retention or incomplete','verifyd':'retention or incomplete'}[t.name]
        check(reason in owners['d']['fault'] and not owners['d']['acceptedGates'],'negative verdict')
        if t.name=='verifya':
            check(owners['d']['exit']==129 and not (p/'capture/events.jsonl').exists(),'before Boot')
        if t.name=='verifyb':
            a=read(p/'stopped-prefix.json')
            check(a['diagnosticError']=='ValueError' and a['detail']==reason,'frozen reader stop')
            try:reader.evidence.classify(rows(p/'capture/events.jsonl'),read(t/'pending/build.json'),False)
            except ValueError as e:check(str(e)==reason,'first difference')
            else:raise ValueError('old failure silently promoted')
        if t.name in ('verifyc','verifyd'):
            r=reader.evidence.outcome(p,read(t/'pending/build.json'),False,reader.macos_pressure.PressureGuard())
            check(r==read(p/'result.json') and r['status']=='STOP' and r['decisions'][0]['retained']>0,
                  'diagnostic STOP')
        if t.name=='verifyd':result['pathProof']=paths(t)
    elif t.name=='leaseb':
        import meter,wavecheck,boundary
        names=['a','b']
        f=t/'wave-a-b'
        fault=read(f/'first.json')
        check(fault['slot']==1 and fault['reason']==owners['b']['fault'] and
              'retention' in fault['reason'] and 'cancelled' in owners['a']['fault'] and
              owners['b']['acceptedGates']==0 and owners['a']['acceptedGates']==1 and
              fault['at']<=read(t/'output/a/first.json')['at'],'partner cancellation')
        log=meter.audit(f,f.name,wavecheck.slots(t,names))
        spans=[]
        for i,n in enumerate(names):
            x=t/'output'/n
            w=read(x/'observed.json')
            accounting(log,w,i)
            check(owners[n]['exit']==-9 and read(x/'created.json')['pid']==w['pid'],'stopped owner')
            d=read(x/'decision0.json')
            spans.append([d['interval']])
            if i:
                recovered,_=boundary.review(x,read(x/'manifest.json'),1,False,False)
                check(recovered==[d] and d['guard']['fault']=='retained' and d['retained']>0,'blocked reuse')
        result.update(pathProof=paths(t),overlap=wavecheck.cross(*spans),
                      cancelled='a',failed='b',latency=read(t/'output/a/first.json')['at']-fault['at'])
    else:
        # No incomplete wave or cancelled peer is included in a throughput denominator.
        result.update(interrupted(t,v,owners,reader))
    return result


def report(root,names):
    attempts={}
    keys=set()
    pids=set()
    costs=Counter()
    origins={'verify':'diagnosis','lease':'continuation','bench':'comparison'}
    for name in names:
        t=root/name
        v,reader=scope(t)
        for spec in v['table'].values():
            check(not keys.intersection(spec['keys']),'republished job')
            keys.update(spec['keys'])
        owners={n:process(t/'output'/n,v) for n in v['table'] if (t/'output'/n/'observed.json').exists()}
        category,=[k for k in origins if name.startswith(k)]
        costs['independent' if name=='bench2' else origins[category]]+=len(owners)
        for a in owners.values():
            check(a['pid'] not in pids,'process collision')
            pids.add(a['pid'])
        if (t/'failed.json').exists():
            detail=stopped(t,v,owners,reader)
            status='STOP'
        else:
            check(len(owners)==len(v['table']),'missing child')
            if len(owners)==1:
                label,=owners
                detail=reader.worker(t/'output'/label,t/'pending')
            else:
                from wavecheck import replay
                detail=replay(t)
            check(detail==read(t/'summary.json'),'signed result')
            status='PASS'
        attempts[name]=dict(status=status,request=key(v),build=key(read(t/'pending/build.json')),
                            owners=owners,detail=detail)
    check(all(costs[k]<=n for k,n in BUDGET.items()),'start budget')
    return dict(schema='resident-evidence/1',budgets=BUDGET,starts=dict(costs),trackedPids=len(pids),
                attempts=attempts,updates=0,training=False)


def measurements(t):
    """Independently derive rates, wall times and reference counts from individual checkpoints."""
    from statistics import mean,median,stdev
    from journal import rows
    groups=read(t/'pending/request.json')['groups']
    status=read(t/'summary.json')
    check(status['status']=='PASS' and len(groups)==9,'comparison coverage')
    data={}
    workers=[]
    epochs=[]
    reads=Counter()
    queue=[]
    retirements=[]
    spans={}
    for group in groups:
        f=t/('wave-'+'-'.join(group))
        signed=read(f/'signed.json')
        label=group[0][:2]
        aggregate=data.setdefault(label,dict(start=signed['begin'],frames=0,games=0,cpu=0,peak=0,overlap=0,
                         warning=0,grace=0,rss=0,samples=0,early=0,checks=0,gateSeconds=0))
        aggregate['end']=signed['end']
        raw=[e['data'] for e in rows(f/'resources.jsonl')]
        aggregate['checks']+=len(raw)
        aggregate['warning']+=sum(e['raw']['pressure']==2 for e in raw)
        aggregate['grace']+=sum(e['raw']['pressure']==4 for e in raw)
        aggregate['rss']=max(aggregate['rss'],max(e['combined'] for e in raw if e['site']=='host.account'))
        aggregate['gateSeconds']+=read(f/'ledger.json')['service']
        current=[]
        for j,name in enumerate(group):
            p=t/'output'/name
            w=read(p/'observed.json')
            accounting(raw,w,j)
            current.append(w['maxRSSBytes'])
            aggregate['cpu']+=w['userCPU']+w['systemCPU']
            aggregate['samples']+=len(w['samples'])
            # Each retained test is a weak-reference observation, not a count of distinct objects.
            ev=rows(p/'capture/events.jsonl')
            check(sum(x['kind']=='boot' for x in ev)==1 and ev[-1]['kind']=='done','one cold entry')
            def point(game,k):
                item,=[(n,r) for n,r in enumerate(ev,1) if r['game']==game and r['kind']==k]
                return item
            spans[name]=[]
            heaps=[]
            ready,=[e for e in ev if e['kind']=='ready']
            for i in (0,1):
                d=read(p/f'decision{i}.json')
                game=d['job']
                _,binding=point(game,'binding')
                _,stage=point(game,'stage')
                final,end=point(game,'life_endpoint')
                line,retire=point(game,'unloaded')
                rline,deferred=point(game,'retired_callbacks')
                callbacks=deferred['data']
                check(callbacks==d['deferred'] and callbacks['refusal']=='' and callbacks['after']==0
                      and callbacks['pending']==callbacks['stopped']==len(callbacks['owners']),'deferred proof')
                if callbacks['pending']:retirements.append(dict(slot=name,index=i,line=rline,**callbacks))
                gc,cohorts=point(game,'cohorts')
                _,clear=point(game,'clear')
                _,ack=point(game,'ack')
                _,drained=point(game,'script_unloaded')
                n=end['tick']
                check(n==d['firstEndpoint'] and end['data']['terminal'] and 0<n<=5400 and n%30==0 and
                      not any(clear['data']['old']) and len(clear['data']['old'])==6*(i+1) and
                      not any(row['alive'] for row in cohorts['data']['rows']) and
                      not d['guard']['liveCount'] and not d['retained'] and d['stats']['draws']==0,
                      'endpoint or survival')
                check(not any(e['kind'] in ('script_paths','root_report','initial_residual') for e in ev),
                      'failed first collection')
                for item in cohorts['data']['rows']:reads[item['kind']]+=item['total']
                reads['primary']+=len(clear['data']['old'])
                reads['timerEntries']+=drained['data']['pending']
                cond=retire['data']['conditions']
                if cond['before']:queue.append(dict(label=name,index=i,line=line,**cond))
                heaps.append(clear['data']['mem']['heap'])
                spans[name].append([stage['mono'],end['mono']])
                aggregate['games']+=1
                aggregate['frames']+=n
                aggregate['early']+=int(n<5400)
                epochs.append(dict(slot=name,index=i,episode=game,pid=w['pid'],frames=n,endpoint=final,gc=gc,
                         stage=stage['mono']-binding['mono'],advance=end['mono']-stage['mono'],
                         clear=clear['data']['seconds'],heap=heaps[-1],rss=clear['data']['mem']['rss'],
                         waitForAck=ack['mono']-clear['mono'],timerCount=drained['data']['pending'],
                         conditions=cond['before'],stopped=callbacks['stopped'],decisions=d['stats']['valid'],new=d['stats']['new']))
            workers.append(dict(slot=name,pid=w['pid'],boot=ready['wall'],staged=w['staged'],
                         prepare=w['started']-w['began'],delta=heaps[1]-heaps[0],peak=w['maxRSSBytes'],
                         seconds=read(p/'finish.json')['at']-w['began']))
        aggregate['peak']=max(aggregate['peak'],sum(current))
        if len(group)==2:
            a,b=group
            gap=read(t/'output'/b/'created.json')['at']-read(t/'output'/a/'created.json')['at']
            overlap=sum(max(0,min(end1,end2)-max(begin1,begin2)) for begin1,end1 in spans[a]
                        for begin2,end2 in spans[b])
            check(gap==signed['launchGap']>=4 and overlap==signed['overlap'],'overlap')
            aggregate.update(overlap=overlap,gap=gap)
    for row in data.values():
        seconds=row['end']-row['start']
        check(seconds>0 and row['games']==4,'group size')
        row.update(seconds=seconds,perHour=14400/seconds,fps=row['frames']/seconds,cores=row['cpu']/seconds)
    check(len(epochs)==24 and len(workers)==12,'trial coverage')
    for prefix,target in [('p','parallel'),('s','serial')]:
        a=[data[prefix+str(i)] for i in (1,2,3)]
        values=[g['perHour'] for g in a]
        b=status[target]
        sec=sum(g['seconds'] for g in a)
        check(sum(g['frames'] for g in a)==b['frames'] and b['seconds']==sec and b['hour']==43200/sec and
              b['fps']==b['frames']/sec and b['cv']==stdev(values)/mean(values) and
              b['peak']==max(g['rss'] for g in a) and b['peakSum']==max(g['peak'] for g in a),'rate replay')
    def comparable(a,b):
        return abs(b['frames']-a['frames'])<=a['frames']*.05
    ok=status['parallel']['cv']<=.1 and comparable(status['serial'],status['parallel'])
    for i in range(1,4):
        a,b=data['s'+str(i)],data['p'+str(i)]
        ok=ok and b['overlap']>0 and comparable(a,b) and b['perHour']/a['perHour']>=1.2 and b['fps']/a['fps']>=1.2
    check(ok==status['gainSupported'],'predeclared comparison')
    return dict(waves=data,workers=workers,games=epochs,checks=reads,itemEvents=queue,stopEvents=retirements,
                medianCold=median(w['boot'] for w in workers),medianHeapChange=median(w['delta'] for w in workers),
                totalWindow=read(t/'window.json')['end']-read(t/'window.json')['begin'],
                attributableGain=ok)


def manifest(folder):
    return {p.relative_to(folder).as_posix():digest(p)
            for p in sorted(folder.rglob('*')) if p.is_file()
            and p not in (folder/'index.json',folder/'receipt.json')}


def verify(folder):
    index=read(folder/'index.json')
    check(index['files']==manifest(folder),'changed archive member')
    names=index['runs']
    check(set(names)=={p.parent.name for p in folder.glob('*/spent.json')} and
          len(set(names))==len(names),'run inventory')
    rejection=read(folder/'review-rejection.json')
    check(rejection['status']=='BLOCKED-PRELAUNCH' and not rejection['nativeStarted']
          and not rejection['spent'] and rejection['request']==digest(folder/'verifya/pending/request.json'),
          'original refusal')
    summaries=report(folder,names)
    summaries['index']=key(index)
    for tag in ('leaseb','verifyf','bench','verifyh','bench2'):
        rec=read(folder/('tests-'+tag+'.json'))
        check(rec['status']=='PASS' and rec['engines']==0 and
              len(set(rec['checks']))==len(rec['checks'])==rec['count'] and
              rec['source']==summaries['attempts'][tag]['request'] and
              rec['reference']==digest(folder/'leasea/output/w/result.json'),'test provenance')
    check(summaries['attempts']['bench']['status']=='STOP','first comparison is closed')
    tests=[json.loads(l) for l in (folder/'routine-tests.jsonl').read_bytes().splitlines()]
    check(tests[0]=={f.name:digest(f) for f in [folder/'implementation/RoutineLease.cs',
          folder/'implementation/tests/Routines.cs']} and len(tests)==15 and
          tests[-1]==dict(status='PASS',cases=13,released=True,calls=0) and
          all(t['executions']==0 for t in tests[1:-1]) and tests[1]['result']['stopped']==6 and
          all(t['result']['refusal'] and t['result']['stopped']==0 and
              t['result']['after']==t['result']['before'] for t in tests[4:-1]),'routine unit')
    source=[json.loads(l) for l in (folder/'scheduler-tests.jsonl').read_bytes().splitlines()]
    check(len(source)==4 and source[0]==dict(**{f.name:digest(f) for f in [
        folder/'implementation/RoutineLease.cs',folder/'implementation/tests/NativeQueue.cs']},
        **{'CoroutineManager.cs':'b3ca17eebd7b4dd4c548245a68acdbc07375b145b77f6cd86240934306416d6e'})
        and source[-1]==dict(status='PASS',calls=0,count=36,alive=0),'standalone scheduler source')
    for i,row in enumerate(source[1:-1]):
        no,yes=row['incomplete'],row['complete']
        check(row['round']==yes['round']==no['round']==i and row['calls']==0 and
              no['refusal']=='unknown component' and no['before']==no['after']==yes['before']==6 and
              no['stopped']==0 and not yes['refusal'] and yes['stopped']==6 and yes['after']==0 and
              all([ticket[k] for ticket in yes['owners']]==list(range(6)) for k in ('handle','component','item')),
              'standalone coroutine ownership')
    if summaries['attempts']['bench2']['status']=='PASS':
        summaries['measurement']=measurements(folder/'bench2')
    return summaries


if __name__=='__main__':
    sys.addaudithook(readonly)
    sys.stdout.buffer.write(encode(verify(Path(__file__).resolve().parent)))
