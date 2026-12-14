"""Strict retention subreader. Neither a complete game verdict nor a release token."""
from collections import Counter
import json
import math


def need(x,label):
    if not x:raise ValueError(label)


def nat(x):
    return type(x) is int and x>=0


def equal(x,y):
    return json.dumps(x,sort_keys=True,allow_nan=False)==json.dumps(y,sort_keys=True,allow_nan=False)


def fixture_catalog(pe):
    return [dict(root=dict(group='test',assembly='Fixture',owner=t,field=f,basis=b),
        site=site,round=0,active='Store',image=pe,token=pe['fields'][t][f]['token'])
        for t,f,b,site in [('Store','Anchor','observed','fixture.read'),
                            ('Store','Sleeping','observed',None),('Plain','Slot','no-cctor',None)]]


def bind(d,catalog):
    p=d['proof']
    ctx=p['instances']
    ledger=d['ledger']
    fields=ledger['fields']
    need(ledger['schema']=='root-read/134' and nat(ledger['round']) and ledger['round']==d['index']==0,'epoch')
    need([x['id'] for x in ctx]==list(range(len(ctx))) and p['planned']==len(fields)==len(catalog)
         and not p['unbound'],'catalog completeness')
    need(p['bound']==sum(x['live'] and x['name']==r['root']['assembly'] for x in ctx for r in catalog),'context count')
    seen=set()
    groups={}
    for row,a in zip(fields,catalog):
        img=a['image']
        root=a['root']
        copies=[x for x in ctx if x['name']==root['assembly'] and x['live'] and a['active'] in x['active']]
        need(len(copies)==1,'ambiguous owner')
        u=copies[0]
        i=u['id']
        need(u['source']==img['sha'] and row['module']==u['mvid']==img['mvid'] and u['proof']
             and nat(row['context']) and row['context']==u['context'] and
             u['sameName']>=u['sameImage']>=1 and equal(row['root'],dict(root,instance=i)),'anchor')
        token=row['token']
        need(nat(token) and 0x04000000<token<0x05000000 and a['token'] in (None,token)
             and (i,token) not in seen,'field token')
        seen.add((i,token))
        need(row['cctor'] is (root['basis']=='observed'),'initializer')
        w=row['witness']
        if w is not None:
            need(a['site'] and a['round']==0 and equal(w,dict(round=0,instance=i,module=img['mvid'],token=token,
                 owner=root['owner'],field=root['field'],site=a['site'])),'completed read')
        groups.setdefault(root['group'],[]).append(row)
    return groups


def trace134(d,groups):
    trace=d['trace']
    if not any(d['alive']):
        need(trace is None and not any(d['after']),'empty trace')
        return [],[],[]
    need(trace and equal(trace['before'],d['alive']) and equal(trace['after'],d['after']),'trace targets')
    limits=trace['limits']
    freq=limits['frequency']
    need(nat(freq) and freq and equal(limits,dict(Levels=56,Nodes=150000,Reads=1000000,seconds=3,slice=32,
         frequency=freq)),'limits')
    need([s['stats']['group'] for s in trace['searches']]==list(groups),'group order')
    sums='nodes cursor reads replayBudget errors depthLimit skippedArrays weak excluded'.split()
    lanes={}
    gaps=[]
    elapsed=0
    for g in trace['searches']:
        a=g['stats']
        label=a['group']
        rows=groups[label]
        costs=a['byRoot']
        need(a['roots']==len(costs)==len(rows) and equal(g['roots'],[r['root'] for r in rows]),'root vector')
        need(all(a[k]==sum(c[k] for c in costs) and nat(a[k]) for k in sums)
             and a['maxDepth']==max(c['maxDepth'] for c in costs),'accounting')
        need(a['nodes']<=150000 and a['reads']+a['replayBudget']<=1000000 and a['maxDepth']<=56
             and 0<=a['seconds']<3 and sum(c['workTicks'] for c in costs)<=freq*(a['seconds']+0.000001),'budget')
        elapsed+=a['seconds']
        need(a['cutoff'] in ('','time','nodes','reads'),'cutoff')
        if a['cutoff']:gaps.append([label,a['cutoff']])
        for use,idx in [(True,'accepted'),(False,'rejected')]:
            need(a[idx]==[j for j,c in enumerate(costs) if c['read'] is use],'account partition')
        for j,(r,c) in enumerate(zip(rows,costs)):
            root=r['root']
            name=(label,root['instance'],root['owner'],root['field'])
            need(name not in lanes and nat(c['root']) and c['root']==j and type(c['read']) is bool
                 and all(nat(c[k]) for k in sums+['workTicks','next','pending','maxDepth','discarded','slices'])
                 and c['pending']==c['nodes']-c['cursor'] and c['nodes']<=c['reads']
                 and equal(c['witness'],r['witness']),'lane')
            if c['read']:
                need(c['reads']>0 and (c['reason']=='no-cctor' and not r['cctor'] or
                     c['reason']=='witness' and r['witness'] is not None),'unwitnessed access')
                stop='error' if c['errors'] else a['cutoff'] if c['pending'] else 'depth' if c['depthLimit'] else (
                    'array' if c['skippedArrays'] else 'complete')
            else:
                need(not (c['nodes'] or c['cursor'] or c['replayBudget'] or c['slices'] or c['discarded']),'refused work')
                reason=c['reason']
                need(reason in ('not-started','budget','no-field-read','excluded-field','weak-field','leaf-field',
                      'literal-or-thread','unsupported-owner') or reason.startswith('lookup-') and c['errors'],'refusal')
                if reason=='no-field-read':need(r['cctor'] and r['witness'] is None,'false refusal')
                stop='error' if c['errors'] else a['cutoff'] if reason in ('not-started','budget') else 'refused'
            need(stop and stop==c['stop'],'stop classification')
            if stop!='complete' or c['discarded']:gaps.append([label,j,stop,c['reason'],c['discarded']])
            lanes[name]=(r,c)
    need(math.isfinite(d['seconds']) and elapsed<=trace['seconds']+0.000001<=d['seconds']+0.000002,'total time')
    claims=[]
    unique=set()
    charges=Counter()
    for n,path in enumerate(trace['proofs']):
        root=path['root']
        name=tuple(root[k] for k in ('group','instance','owner','field'))
        target=path['target']
        need(name in lanes and nat(target) and target<6 and d['alive'][target] and (name,target) not in unique,'proof key')
        unique.add((name,target))
        row,c=lanes[name]
        edges=path['edges']
        need(c['read'] and c['stop']=='complete' and equal(root,row['root']) and 1<=len(edges)<=c['maxDepth']+1
             and edges[0]['owner']==root['owner'] and edges[0]['field']==root['field']
             and edges[0]['index']==-1 and edges[-1]['boxed'] is False,'root edge')
        charges[name]+=len(edges)
        for e in edges:
            need(type(e['boxed']) is bool and e['type'] and e['owner'] and
                 (e['field'] and e['index']==-1 and e['owner']!='[]' or
                  e['field'] is None and e['owner']=='[]' and nat(e['index'])),'edge')
        checks=['value-step' if e['boxed'] else 'same-reference' for e in edges]
        why=path['reason']
        ok=why=='same-object'
        need(path['confirmed'] is ok and (ok and d['after'][target] and path['replay']==checks or
            not ok and why in ('lost-instance','unsafe-root','lost-root','unsafe-field','changed-array',
            'changed-field','changed-reference','changed-target') and path['replay']==checks[:len(path['replay'])]
            and (len(path['replay'])==len(checks))==(why=='changed-target')),'replay')
        claims.append(dict(ordinal=n,field=row,**path))
    need(all(charges[name]==c['replayBudget'] for name,(_,c) in lanes.items()),'missing proof')
    return claims,gaps,[dict(root=r['root'],cost=c) for r,c in lanes.values()]


def inspect134(events,catalog,game,inspect):
    names=[x['kind'] for x in events]
    need(all(names.count(k)==1 for k in ('clear','retention_start','retention')),'one diagnostic')
    i=names.index('retention')
    need(i>=2 and names[i-2:i]==['clear','retention_start'],'diagnostic order')
    slab=events[i-2:i+1]
    need(all(e['game']==game and e['pid']==slab[0]['pid'] and e['tick']==slab[0]['tick'] and
             e['worlds']==slab[0]['worlds'] for e in slab) and
         slab[0]['wall']<=slab[1]['wall']<=slab[2]['wall'],'boundary identity')
    clear,begin,d=[e['data'] for e in slab]
    need(nat(d['index']) and d['index']==0 and equal(begin,{k:d[k] for k in ('index','alive','subscribers')})
         and nat(d['subscribers']),'start')
    groups=bind(d,catalog)
    paths,gaps,costs=trace134(d,groups)
    guard=inspect(d,clear,0,None)
    confirmed=[p for p in paths if p['confirmed']]
    need(len(confirmed)==len(guard['confirmed']),'independent path counts')
    if any(d['alive']):need(guard['fault'],'survivor')
    return dict(line=i+1,alive=d['alive'],after=d['after'],retained=sum(d['alive']),confirmed=len(confirmed),
        pathConfirmed=bool(confirmed),first=next(iter(confirmed),None),paths=paths,coverage=d['ledger']['fields'],
        gaps=gaps,costs=costs,blocked=bool(guard['fault'] or gaps),canReuse=False,authorized=False)


def extend(records,events,catalog,game,inspect):
    if any(e['kind']=='retention' for e in events):
        need(len(records)==1,'extra round')
        z=inspect134(events,catalog,game,inspect)
        records[0]['diagnostic134']=z
    else:
        for r in records:
            r.update(canReuse=False,authorized=False,pathConfirmed=None)
    return records
