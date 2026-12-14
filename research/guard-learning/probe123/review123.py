"""Independently validate type-only route certificates. No object data or addresses."""
from spec123 import *
from collections import Counter,defaultdict

def inspect(p,report,test,old):
    f=p/('dry' if test else 'native')
    catalog=read(f/'roots.json')
    if test:
        need(report['propertyHits']==report['initializerHits']==0,'code ran')
        trace=report['report']
        need(trace['before']==[True,True,True,False,False,True,True,True] and
            trace['after']==[True,True,True,False,False,True,True,False],'control liveness')
    else:
        trace=report
        need(pin(f/'roots.json')==read(p/'inventory.json')['catalog'] and len(catalog)>=100 and
            len(old)==6 and trace['before']==old and len(trace['after'])==6 and
            all(not b or a for a,b in zip(old,trace['after'])),'round liveness')
        need(set(read(p/'metadata.json').items())<=set(read(p/'engine.json').items()),'metadata')
    groups=defaultdict(list)
    for root in catalog:groups[root['group']].append(root)
    need(trace['limits']==dict(Levels=56,Nodes=630000,Reads=4500000,seconds=18)
         and [r['group'] for r in trace['searches']]==list(groups) and trace['seconds']>0,'search groups')
    read_roots=[]
    for s in trace['searches']:
        g=groups[s['group']]
        need(s['roots']==len(g) and sorted(s['accepted']+s['rejected'])==list(range(len(g)))
             and s['cutoff'] in ('','nodes','reads','time') and 0<=s['cursor']<=s['nodes'] and
             s['maxDepth']<=56 and (s['cutoff'] or s['nodes']==s['cursor']),'bounds')
        read_roots.extend(g[i] for i in s['accepted'])
    if not test:
        need({'dispatch','content','work','plain'}<={x['group'] for x in read_roots} and
            any(x['assembly']=='LuaCsForBarotraumaPluginServer' for x in read_roots),'no incremental evidence')
    seen=set()
    hits=defaultdict(list)
    for row in trace['proofs']:
        t,r,e=row['target'],row['root'],row['edges']
        need(type(t) is int and 0<=t<len(trace['before']) and trace['before'][t] and r in read_roots and
            r['basis'] in ('observed','no-cctor') and (t,r['group']) not in seen and 0<len(e)<=57,'root identity')
        seen.add((t,r['group']))
        need(e[0]['owner']==r['owner'] and e[0]['field']==r['field'] and not e[-1]['boxed'],'static binding')
        for j,edge in enumerate(e):
            need(set(edge)=={'owner','field','type','index','boxed'} and type(edge['boxed']) is bool and
                isinstance(edge['type'],str) and type(edge['index']) is int and
                not any(k in edge['type'] for k in ('WeakReference','DependentHandle','ConditionalWeakTable','GCHandle')),'forbidden edge')
            if edge['field'] is None:
                need(j>0 and edge['owner']=='[]' and edge['index']>=0 and e[j-1]['type'].endswith('[]'),'array')
            else:need(edge['field'] and edge['owner'] and edge['index']==-1,'field')
        need(row['confirmed'] is (row['reason']=='same-object'),'confirmation')
        if row['confirmed']:
            need(trace['after'][t],'lost identity')
            if not test:
                need(e[-1]['type']==['Barotrauma.GameSession','FarseerPhysics.Dynamics.World',
                    'Barotrauma.Submarine','Barotrauma.Character','Barotrauma.Character','Barotrauma.Character'][t],'witness class')
            hits[t].append(row)
    if test:
        by={x['target']:x for x in trace['proofs']}
        need(set(by)=={0,1,2,7} and set(hits)=={0,1,2} and
             by[0]['root']['field']=='Direct' and len(by[0]['edges'])==1 and
             by[1]['root']['field']=='Map' and any(e['boxed'] for e in by[1]['edges']) and
             any(e['index']>=0 for e in by[1]['edges']) and
             by[2]['root']['field']=='Signal' and any(e['field']=='_target' for e in by[2]['edges'])
             and by[7]['reason']=='changed-reference' and trace['searches'][0]['rejected']==[9] and
             trace['searches'][0]['weak']>=3 and not trace['searches'][0]['errors'],'identity controls')
    targets=sorted(hits)
    shared=defaultdict(list)
    for t in targets:
        for h in hits[t]:
            r=h['root']
            shared[r['assembly']+'/'+r['owner']+'.'+r['field']].append(t)
    return dict(status='FIXTURE' if test else 'HIT' if targets else 'UNRESOLVED',targets=targets,
        unlocated=[i for i,x in enumerate(trace['after']) if x and i not in targets],roots=dict(shared),
        accepted=len(read_roots),groups=len(groups),paths=sum(map(len,hits.values())),elapsed=trace['seconds'],
        examined=sum(x['nodes'] for x in trace['searches']),truncated=[x['group'] for x in trace['searches'] if x['cutoff']],
        certificate=key(report),releaseAttempted=False)
