"""Lossless slot records. Only the complete ordered pair can retire a stripe range."""
from spec128 import *
from journal import rows

def episode(d,r,test):
    ids=r['opening']['ids']
    offset=r['offset']['events']
    raw=rows(d/'runtime.jsonl')
    items=[]
    covered=set()
    for x in r['executions']:
        if x['callbacks']:
            first=raw[x['callbacks'][0]-1]['frame']
            need(first<=x['end'],'negative interval')
            covered.update(range(first,x['end']))
    for x in r['requests']:
        s=x['sample']
        e=x.get('execution')
        item=dict(k=x['k'],counter=x['counter'],slot=x['slot'],seat=x['seat'],frame=x['frame'],
            call=x['call'],seq=x['seq'],origin=x['origin'],ticket=x['ticket'],legal=x['legal'],rows=x['values'],
            mask=x['mask'],index=s['index'],target=s['target'],draw=s['draw'],probability=s['probability'],
            evaluation=s['evaluation'],consumed=True,issued=bool(e['callbacks']) if e else None,
            execution=e,previous=x['previous'],valid=x['valid'],reference=x['native'],
            lines=dict(reservation=x['reservation']+offset,proposal=x['proposal']+offset,choice=x['choice']+offset,
                       input=x['input'],rank=x['rank'],returned=x['returned']))
        items.append(item)
    verdict=r['verdict']
    return dict(schema='ordered-six-striped/1',source='fixture' if test else 'native-development',
        batch=r['binding']['batch'],slot=r['binding']['slot'],episode=r['episode'],pid=r['pid'],actors=ids,
        model=MODEL,checkpoint=PARENT,seed=110,start=START,stride=2,step=11,
        count=len(items),multi=sum(sum(x['mask'])>1 for x in items),inFlightFrames=len(covered),
        requests=items,executions=r['executions'],deaths=r['deaths'],removed=r['removed'],eventOffset=offset,
        verdict=verdict,reward=1 if verdict['win'] else -1,terminalLine=verdict['line']+offset,
        evidence=dict(events=pin(d/'events.jsonl'),runtime=pin(d/'runtime.jsonl'),round=key(r)),
        authorized=False,updates=0)

def retire(o,docs):
    need(len(docs)==2,'missing slot')
    used=[]
    counts=[]
    for i,(j,r) in enumerate(zip(o['jobs'],docs)):
        need(r['episode']==j['episode'] and r['batch']==o['batch'] and r['slot']==i and
             r['checkpoint']==PARENT and r['model']==MODEL and r['start']==START and r['stride']==2 and
             r['source']==('fixture' if o['scope']=='fixture' else 'native-development') and
             r['count']==len(r['requests']) and r['reward']==(1 if r['verdict']['win'] else -1)
             and not r['authorized'] and not r['updates'],'source or slot')
        counts.append(r['count'])
        for k,q in enumerate(r['requests']):
            c=START+2*k+i
            need(encode([q['slot'],q['k'],q['counter'],q['consumed']])==encode([i,k,c,True]),'counter binding')
            used.append(c)
    boundary=START+2*max(counts)
    need(len(set(used))==sum(counts) and boundary<2**63,'pair')
    return dict(batch=o['batch'],counts=counts,used=sorted(used),skipped=sorted(set(range(START,boundary))-set(used)),
                start=START,stride=2,next=boundary,model=MODEL,state=PARENT,committed=False,
                multi=[r['multi'] for r in docs],inFlight=[r['inFlightFrames'] for r in docs])

def retirement(p,test):
    f=p/('dry' if test else 'native')
    o=check(p,test)[0]
    docs=[read(f/k/'episode.json') for k in KEYS]
    for k,r in zip(KEYS,docs):
        d=f/k
        need(read(d/'accepted.json')['receipt']==pin(d/'receipt.json') and
             read(d/'receipt.json')['record']==key(r) and (d/'finish.json').exists(),'unsigned')
    return retire(o,docs)

def bind(self_root,test,receipt):
    p=self_root
    f=p/('dry' if test else 'native')
    claim=retirement(p,test)
    need(claim==receipt['retirement'] and receipt['accepted']==2 and key(receipt)==pin(f/'receipt.json'),'group')
    entries=[]
    for i,k in enumerate(KEYS):
        d=f/k
        entries.append(dict(slot=i,folder=k,episode=read(d/'episode.json')['episode'],record=pin(d/'episode.json'),
                      receipt=pin(d/'receipt.json'),accepted=pin(d/'accepted.json'),events=pin(d/'events.jsonl'),
                      runtime=pin(d/'runtime.jsonl'),round=pin(d/'round1.json'),spent=pin(d/'spent.json')))
    return dict(schema='striped-review/1',entries=entries,receipt=key(receipt),freeze=pin(f/'freeze.json'),
        plan=pin(f/'plan.json'),jobs=pin(f/'jobs.json'),permit=pin(f/'permit.json'),retirement=claim,
        state=PARENT,policy=MODEL,lineage=TREE,denominator=2,authorized=False,trainingEligible=not test,updates=0)
