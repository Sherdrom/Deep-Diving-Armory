"""The case graph is specified here, not obtained from observed candidates."""
from pins import check,encode
from copy import deepcopy

PILOT='sliced cut-link post-cut exact base-read images wrong-image different-instance boxed replaced-edge'.split()
ORDER=('engine-meta physics-meta fifo sliced post-queue cut-link post-cut dormant cctor-count exact '
       'other-object weak weak-table dependent array-rank excluded derived base-read images wrong-image '
       'different-instance boxed two-roots replaced-edge depth read-cap later-round end').split()
EPOCH={k:i for i,keys in enumerate((ORDER[2:9],ORDER[9:26],ORDER[26:])) for k in keys}
IMAGE='ef4b9f9432cda5b4a8209ec89570dbded3537e64fcbc12143973aaa7ada0a8eb'
MODULE='788d3a15-5853-41bb-a8e6-07966c8d142c'


def contract(build):
    pe=build['declarations']
    check(pe['image']==build['image']==IMAGE and pe['module']==MODULE,'compiled module')
    def root(field,owner='Store',mode='witness',instance=0,basis='observed',stop=None,stamp=None):
        declaration=pe['fields'][owner].get(field)
        check((declaration is None)==(mode=='not-declared-static') and
              (not declaration or declaration['static']), 'declaration '+field)
        r=dict(group='dispatch',assembly='Cases',instance=instance,owner=owner,field=field,basis=basis)
        yes=mode in ('no-cctor','witness')
        return dict(root=r,token=declaration and declaration['token'],reason=mode,read=yes,
                    stop=stop or ('complete' if yes else 'refused'),
                    stamp=mode=='witness' if stamp is None else stamp)
    def plain(field,stop=None):
        return root(field,'Plain','no-cctor',basis='no-cctor',stop=stop)
    first=root('First')
    second=root('Second')
    third=root('Third')
    slots={
        'fifo':[plain('Large'),plain('Small')],
        'sliced':[plain('Large','nodes'),plain('Small')],
        'cut-link':[first],
        'dormant':[root('Item','Sleep','no-field-read'),root('Item','Sleep','unbound-instance',-1)],
        'exact':[first,root('Second',mode='no-field-read')],
        'other-object':[second],
        'weak':[third,root('Weak',mode='weak-field',stamp=True)],
        'weak-table':[third], 'dependent':[third], 'array-rank':[root('Third',stop='array')],
        'excluded':[root('Numbers',mode='leaf-field',stamp=True),root('PerThread',mode='literal-or-thread'),
                    root('Absent',mode='not-declared-static'),
                    root('First',mode='catalog-mismatch',basis='no-cctor',stamp=True)],
        'derived':[root('CharacterList','Synthetic.Character','no-field-read'),
                   root('CharacterList','Synthetic.AICharacter','not-declared-static')],
        'base-read':[root('CharacterList','Synthetic.Character'),root('Other','Synthetic.Character','no-field-read')],
        'wrong-image':[root('First',mode='no-field-read',instance=1)],
        'different-instance':[first,root('First',instance=1)],
        'boxed':[second], 'two-roots':[first,second], 'replaced-edge':[first],
        'depth':[root('First',stop='depth')], 'read-cap':[root('First',stop='reads')],
        'later-round':[root('First',mode='no-field-read')]}
    def edge(owner,field,typ,index=-1,boxed=False):
        return dict(owner=owner,field=field,type=typ,index=index,boxed=boxed)
    def proof(name,i):
        r=slots[name][i]['root']
        seq=[('Node132',),('Node132','value','Pad')]
        if name=='sliced':
            seq=[('Node132',),('Node132','value','System.Object[]'),('[]',None,'Pad',0)]
        if name=='base-read':
            t='System.Collections.Generic.List`1'
            seq=[(t,),(t,'_items','Synthetic.Character[]'),('[]',None,'Synthetic.AICharacter',0)]
        if name=='boxed':
            seq=[('System.Object[]',),('[]',None,'Box',0,True),('Box','link','Pad')]
        edges=[edge(r['owner'],r['field'],*seq[0])]+[edge(*a) for a in seq[1:]]
        ok=name not in ('cut-link','replaced-edge')
        return dict(target=0,root=r,edges=edges,confirmed=ok,reason='same-object' if ok else 'changed-reference',
                    replay=['value-step' if e['boxed'] else 'same-reference' for e in edges] if ok else [])
    found={'sliced':[1],'cut-link':[0],'exact':[0],'base-read':[0],'different-instance':[0],
           'boxed':[0],'two-roots':[0,1],'replaced-edge':[0]}
    events={}
    for name,definitions in slots.items():
        rows=deepcopy(definitions)
        for v in rows:
            r=v['root']
            site='fixture.clone' if r['instance']==1 else 'Counts.characters' if r['owner']=='Synthetic.Character' else 'fixture.existing'
            v['witness']=dict(round=EPOCH[name],instance=r['instance'],module=MODULE,token=v['token'],
                              owner=r['owner'],field=r['field'],site=site) if v.pop('stamp') else None
        events[name]=dict(epoch=EPOCH[name],rows=rows,proofs=[proof(name,i) for i in found.get(name,[])])
    return dict(schema='root-cases/133',order=ORDER,pilot=PILOT,events=events,epochs=EPOCH,
                limits=dict(nodes=150000,reads=1000000,seconds=3,depth=56,slice=32),
                identities=[dict(id=i,name='Cases',mvid=MODULE,context=i,proof='case anchor',
                    source=IMAGE if i==0 else None,live=True,active=['Sleep','Synthetic.AICharacter'] if i==0 else [],
                    sameName=2,sameImage=2) for i in (0,1)])


def inspect_case(name,t,spec,mini=False):
    s=spec['events'][name]
    check(t['before']==[True] and t['after']==[name!='cut-link'],name+'/lifetime')
    g,=t['searches']
    check(encode(g['roots'])==encode([x['root'] for x in s['rows']]),name+'/roots')
    check(g['stats']['group']=='dispatch',name+'/group')
    if name!='fifo':
        lanes=g['stats']['byRoot']
        check(len(lanes)==len(s['rows']),name+'/partition')
        for i,(a,b) in enumerate(zip(lanes,s['rows'])):
            check(a['root']==i and a['reason']==b['reason'] and a['read'] is b['read'],name+'/admission')
            check(encode(a['witness'])==encode(b['witness']),name+'/witness')
            stop='complete' if mini and name=='sliced' else b['stop']
            check(a['stop']==stop,name+'/lane')
    check(len(t['proofs'])==len(s['proofs']),name+'/candidates')
    for actual,expected in zip(t['proofs'],s['proofs']):
        check(encode(actual['root'])==encode(expected['root']),name+'/path-root')
        check(actual['edges'] and encode(actual['edges'][0])==encode(expected['edges'][0]),name+'/first-edge')
        check(encode(actual['edges'])==encode(expected['edges']),name+'/path')
        check(encode(actual)==encode(expected),name+'/replay')


def expect(log,spec,mini):
    names=spec['pilot' if mini else 'order']
    check(list(log)==names,'issuance order')
    for name in names:
        if name in spec['events']:
            inspect_case(name,log[name],spec,mini)
    check(encode(log['images'])==encode(dict(instances=spec['identities'],planned=1,bound=2,unbound=[])),
          'instance table')
    check(log['post-cut'] is False,'cut remains')


def mutations(log,spec):
    # Each attack starts from an untouched, asymmetric pilot event. Check the rejection site too.
    changes=[
        ('cut-link','witness',lambda w:w.update(round=1)),
        ('exact','witness',lambda w:w.update(round=0)),
        ('exact','witness',lambda w:w.update(token=w['token']+1)),
        ('base-read','witness',lambda w:w.update(module='00000000-0000-0000-0000-000000000000')),
        ('different-instance','witness',lambda w:w.update(instance=1)),
        ('sliced','path-root',lambda p:p['root'].update(field='Large')),
        ('cut-link','first-edge',lambda p:p['edges'].pop(0)),
        ('replaced-edge','first-edge',lambda p:p['edges'][0].update(field=None,owner='[]')),
        ('sliced','path',lambda p:p['edges'][-1].update(index=1)),
        ('replaced-edge','replay',lambda p:p.update(reason='same-object',confirmed=True,replay=['same-reference']*2))]
    bad=[]
    for name,where,change in changes:
        t=deepcopy(log[name])
        if where=='witness':
            change(t['searches'][0]['stats']['byRoot'][0]['witness'])
        else:
            change(t['proofs'][0])
        try:
            inspect_case(name,t,spec,True)
        except ValueError as exc:
            check(str(exc)==name+'/'+where,'other rejection '+str(exc))
            bad.append(dict(case=name,where=where,event=t))
        else:
            raise ValueError('accepted mutation '+name)
    return bad
