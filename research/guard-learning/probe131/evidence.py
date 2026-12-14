"""Offline review, shared with the admission checkpoints. Does not create a grant."""
import sys
from pathlib import Path
from rules import *
import meter, boundary, macos_pressure
from journal import rows

REG=('Resident','Life','Binding','Identity','Cycle','Paths','Entry','Cleanup','NativeCatalog','Trust')
REVIEWER='mcp:launch:65d424ad9f6fd82bf24d00c87d19c1c8ec658b2a2ea3f3dd0e953be842aa655c'
DDAFILE='LocalMods/Deep-Diving-Armory/bin/Mac/Server/Deep-Diving-ArmoryServer.dll'


def bundles(d,t):
    # Exclude only derived envelopes to avoid a digest cycle.
    base={str(x.relative_to(d)):pin(x) for x in sorted(d.rglob('*')) if x.is_file() and
          str(x.relative_to(d)) not in ('request.json','receipt.json','SHA256SUMS') and
          x not in [d/'plans'/name/'freeze.json' for name in LABELS]}
    b=read(d/'build.json')
    e=read(d/'engine.json')
    need(key(e)==b['engine'] and e['Probe.dll']==b['entry'] and e['Probe']==b['host']
         and e[DDAFILE]==read(d/'source.json')['dda']=='0fc717482d4bf7c59f3293f77c39baf15b4a61d8d4e1e259474fab36422d108d'
         and e['DedicatedServer.dll']=='75b302925372d358d38a4a52ef24df9058bbcf590e54138a8d078ff3789c3a62','native versions')
    need(b['registered']=={k+'.cs':base['source/'+k+'.cs'] for k in REG} and
         len(b['metadata'])==7 and all(e[k]==r['sha'] and r['mvid'] for k,r in b['metadata'].items()),'PEs')
    items=descriptors(d)
    need((d/'source/Trust.cs').read_text()==trust(items),'production constants')
    freezes={}
    tuples=[]
    for i,name in enumerate(LABELS):
        p=d/'plans'/name
        data=items[name]
        need(all(pin(p/(k+'.json'))==key(v) for k,v in data.items()),'deployment')
        sb=profile(t,name,False)
        need(read(p/'policy.json')['transport']==sha(sb.encode()) and (p/'transport.sb').read_text()==sb,'sandbox transport')
        z=dict(schema='sealed-residency/131',ordinal=i,label=name,files=base,root=str(t),proposal=PROP,
            entry=e['Probe.dll'],host=e['Probe'],exe=str(t/('unit-'+name)/'game/Probe'),
            image=sha(str(t/('unit-'+name)/'game/Probe').encode()),observer=b['observer'],
            sandbox=read(p/'policy.json'),limits=LIMITS,engine=key(e),inventory=read(d/'inventory.json'),
            base=read(d/'source.json')['base'],training=False,**{k:key(v) for k,v in data.items()})
        freezes[name]=z
        tuples.append([PROP,z['plan'],z['jobs'],z['permit'],key(z),z['entry']])
    request=dict(schema='residency-request/131',root=str(t),pending=True,enabled=False,attemptsTaken=0,
        columns=['proposal','plan','jobs','permit','freeze','entry'],tuples=tuples,order=list(LABELS),
        host=b['host'],imageByLabel={k:freezes[k]['image'] for k in LABELS},observer=b['observer'],
        serial=True,maximumBoots=3,maximumGames=4,retries=0,training=False)
    return freezes,request


def sealed(d):
    q=read(d/'request.json')
    t=Path(q['root'])
    z,computed=bundles(d,t)
    need(pin(d/'request.json')==key(computed) and all(pin(d/'plans'/k/'freeze.json')==key(z[k]) for k in LABELS),'frozen tuple')
    return q


def authority(request,grant,external):
    need(key(grant)==external and set(grant)=={'schema','issuer','request','tuples','batches','training'}
        and grant['schema']=='review-131/1' and grant['issuer']==REVIEWER and grant['request']==key(request)
        and encode(grant['tuples'])==encode(request['tuples']) and len(grant['tuples'])==3 and
        type(grant['batches']) is int and grant['batches']==1 and grant['training'] is False,'external approval')
    return frozenset(tuple(x) for x in grant['tuples'])


def classify(ev,build,test):
    """Read the diagnostic independently of the complete-round reader, even on a rejected prefix."""
    result=[]
    start=None
    for line,e in enumerate(ev,1):
        d=e['data']
        if e['kind']=='retention_start':
            need(start is None,'duplicate diagnostic start')
            start=(line,d)
        if e['kind']=='retention_failure':
            need(start and d['index']==start[1]['index'],'diagnostic failure provenance')
            result.append(dict(status='scan-failed',line=line,error=d['kind'],alive=d['alive']))
            start=None
        if e['kind']!='retention':continue
        need(start and start[1]=={k:d[k] for k in ('index','alive','subscribers')},'scan provenance')
        idx=d['index']
        x=d['proof']['instances']
        need([q['id'] for q in x]==list(range(len(x))) and len(d['alive'])==6*(idx+1),'instances')
        if not test:
            for typ,file in [('Barotrauma.GameMain','DedicatedServer.dll'),('DDA.EnemyAI.GuardSystem',DDAFILE),
                             ('DDA.EnemyAI.PatrolBridge',DDAFILE),('Probe','Probe.dll')]:
                instance,=[q for q in x if typ in q['active'] and q['live']]
                expect=build['metadata'][file]
                need(instance['name']==expect['name'] and instance['mvid']==expect['mvid']
                     and instance['source']==expect['sha'] and instance['context']>=0,'loaded PE '+typ)
        hits=[]
        cut=[]
        errors=0
        trace=d['trace']
        if any(d['alive']):
            need(trace and trace['before']==d['alive'] and trace['after']==d['after'],'diagnostic targets')
            roots=[]
            for group in trace['searches']:
                g=group['stats']
                need(g['roots']==len(group['roots']) and sorted(g['accepted']+g['rejected'])==list(range(g['roots'])),'coverage')
                roots.extend(group['roots'][i] for i in g['accepted'])
                if g['cutoff']:cut.append([g['group'],g['cutoff']])
                if g['depthLimit']:cut.append([g['group'],'depth'])
                errors+=g['errors']
            for proof in trace['proofs']:
                if not proof['confirmed']:continue
                root=proof['root']
                need(0<=root['instance']<len(x),'instance ordinal')
                owner=x[root['instance']]
                steps=proof['edges']
                target=proof['target']
                need(root in roots and owner['live'] and owner['id']==root['instance'] and owner['name']==root['assembly']
                     and owner['mvid'] and owner['context']>=0 and 0<=target<len(d['alive']) and
                     d['alive'][target] and d['after'][target] and proof['reason']=='same-object' and
                     steps[0]['owner']==root['owner'] and steps[0]['field']==root['field'] and not steps[-1]['boxed']
                     and proof['replay']==['value-step' if t['boxed'] else 'same-reference' for t in steps],'strong path')
                hits.append(dict(target=target,root=root,mvid=owner['mvid'],context=owner['context'],
                   source=owner['source'],steps=steps,replay=proof['replay']))
        else:need(trace is None and not any(d['after']),'unexpected survivors')
        targets=[]
        for i,alive in enumerate(d['alive']):
            state=('released' if not alive else 'confirmed' if any(h['target']==i for h in hits) else
                   'scan-error' if errors else 'bounded' if cut else 'not-found-in-scope')
            targets.append(dict(slot=i//6,kind=boundary.TAGS[i%6],alive=alive,after=d['after'][i],state=state))
        result.append(dict(index=idx,start=start[0],line=line,targets=targets,cut=cut,errors=errors,
            missedAssemblies=d['proof']['unbound'],confirmed=hits,elapsed=d['seconds'],heap=d['mem']['heap']))
        start=None
    if start:result.append(dict(status='scan-incomplete',line=start[0],alive=start[1]['alive']))
    return result


def resources(p,w,pressure):
    samples=w['samples']
    records=rows(p/'resources.jsonl')
    prev='0'*64
    accounts=[]
    sites=[]
    for i,record in enumerate(records,1):
        x=record['data']
        site=x['site']
        sites.append(site)
        need(record['kind']=='guard' and x['seq']==i and x['previous']==prev and x['thresholds']==LIMITS
             and x['begin']<=x['at'] and x['injected'] is None,'resource ledger')
        tag=pressure.observe(x['raw']['pressure'],x['at'],site)
        hits=meter.violations(x['raw'],x['errors'],site,x['one'],x['combined'],tag)
        need(x['decision']==tag and x['hit']==hits and not hits,'resource replay')
        if site=='host.account':
            sample=samples[len(accounts)]
            need(x['pid']==sample['pid']==w['pid'] and x['one']==x['combined']==sample['rss'] and
                 sample['guard']==i and x['number']==len(accounts)+1 and sample['rssAt']==x['at'] and
                 all(sample[k]==v for k,v in x['raw'].items()),'RSS owner')
            accounts.append(x)
        if site=='wait4.peak':need(x['one']==x['combined']==w['maxRSSBytes'],'peak')
        prev=key(x)
    polls=[x['data'] for x in records if x['data']['site']=='host.before_sample']
    linked=[s for s in samples if s['poll'] is not None]
    need(len(linked)==len(polls) and all(q['number']==i and q['seq']==s['poll'] and
         q['pid']==w['pid'] and q['at']<=s['at']<=s['rssAt'] for i,(q,s) in enumerate(zip(polls,linked),1)),'pre-sample coverage')
    ledger=read(p/'ledger.json')
    need(ledger['count']==len(records) and prev==ledger['last'] and ledger['digest']==pin(p/'resources.jsonl') and
         len(samples)==len(accounts) and sites.count('wait4.peak')==1 and
         all(k in sites for k in ('private.start','private.ready','dispatch','host.before_open','host.before_sample',
                                  'batch.before','sign.primary','batch.after')),'protection')
    return dict(count=len(records),pressure=sorted(set(x['data']['raw']['pressure'] for x in records)),
        peak=w['maxRSSBytes'],samplePeak=max(x['rss'] for x in samples),digest=ledger['digest'])


def outcome(p,build,test,pressure):
    import verify115 as v
    m=read(p/'manifest.json')
    w=read(p/'observed.json')
    z=read(p/'freeze.json')
    finish=read(p/'finish.json')
    ev=rows(p/'capture/events.jsonl')
    need(m['pid']==w['pid']==w['waitPid']==finish['pid'] and w['after']['code']==finish['absent']['code']==1
         and w['gone'] and finish['deleted'] and finish['base']==z['base'] and finish['trust']==z['base']['trust']
         and finish['at']-w['began']<LIMITS['process'] and m['entry']==z['entry'] and m['exe']==z['exe']
         and m['birth']==w['birth'] and m['image']==z['image'] and m['parent']==w['owner'] and m['nonce']==w['nonce'],
         'recovery or identity')
    diagnosis=classify(ev,build,test)
    guards=resources(p,w,pressure)
    releases=sorted(p.glob('release*.json'))
    present=len(list(p.glob('gate*.ready')))
    need(1<=present<=len(read(p/'jobs.json'))<=2,'prefix count')
    complete=not w['fault']
    recs,events=boundary.review(p,m,present,complete,test)
    need(len(diagnosis)==len(recs) and len(releases)==present-(0 if complete else 1),'barriers')
    for i,r in enumerate(recs):
        need(key(r)==pin(p/f'decision{i}.json') and key(diagnosis[i])==pin(p/f'trace{i}.json'),'decision integrity')
        if i<len(releases):
            row=read(releases[i])
            sample=w['samples'][row['sample']-1]
            v.live(sample,w,m['exe'])
            need(row['record']==key(r) and row['offer']==r['offer'] and not r['guard']['fault'] and
                 sample['at']<=row['sent']<w['hard'] and row['sent']-row['begin']<24,'release')
            gate=rows(p/'resources.jsonl')[row['guard']-1]['data']
            need(gate['site']=='gate.send' and gate['pid']==w['pid'] and
                 sample['at']<=gate['at']<=row['sent'] and not gate['hit'],'gate pressure')
    clocks=[]
    for i,r in enumerate(recs):
        events=[x for x in ev if x['game']==r['job']]
        def stamp(k):return next(v['wall'] for v in events if v['kind']==k)
        clocks.append(dict(key=r['job'],setup=stamp('stage')-stamp('binding'),
              mapLoad=None if test else stamp('loaded')-stamp('load'),frames=r['firstEndpoint'],
              advance=r['advance'],before=r['before'],clear=r['clearSeconds'],trace=r['guard']['diagnosisSeconds'],
              gate=stamp('ack')-stamp('round_end') if i<len(releases) else None))
    hand=None
    if complete:
        need(not (p/'first.json').exists() and not (p/'errors.jsonl').exists() and not w.get('storageFault'),'clean stop')
        summary=v.tail(p/'capture',recs[0]['job'],m['pid'],test)
        hand=v.handoff(w,m['exe'],recs[0]['job'],summary,rows(p/'handoff.jsonl'))
    else:
        first=read(p/'first.json')
        need(w['exit']==-9 and first['at']<=w['reapedAt'] and recs[-1]['guard']['fault'] and
             any(x['kind']=='signal' and x['data']['pid']==m['pid'] and x['data']['time']>=first['at']
                 for x in rows(p/'errors.jsonl')),'negative stop')
        import watch
        for s in w['samples']:watch.live(s,w['pid'],w['owner'],m['exe'],w['birth'])
        v.live(w['samples'][-1],w,m['exe'])
    need(not complete or all(r['guard']['liveCount']==0 for r in recs),'release of a survivor')
    return dict(status='PASS' if complete else 'STOP',pid=m['pid'],decisions=recs,paths=diagnosis,
                handoff=hand,resources=guards,stages=clocks,
                cold=None if test else next(x['wall'] for x in ev if x['kind']=='ready'),
                preparation=w['started']-w['began'],recovery=finish['at']-w['reapedAt'],exit=w['exit'],deleted=True,wall=finish['at']-w['began'],
                cursor=None,updates=0,authorized=False)
