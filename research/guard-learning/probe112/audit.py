"""Production receiver and sealed, offline, single-episode reader. No launcher imports."""
from pathlib import Path
from types import FunctionType
from collections import Counter, defaultdict
import sys, json, hashlib


class Evidence(type(Path())):
    # Only the two SB texts have a redacted home in the portable copy.
    def read_bytes(self):
        b=super().read_bytes()
        if self.suffix=='.sb':
            b=b.replace(b'$HOME/Library/',str(Path.home()).encode()+b'/Library/')
        return b

    def read_text(self,*args,**kwargs):
        return self.read_bytes().decode() if self.suffix=='.sb' else super().read_text(*args,**kwargs)


def encode(v):
    return (json.dumps(v,sort_keys=True,allow_nan=False,separators=(',',':'))+'\n').encode()


def digest(x):
    return hashlib.sha256(encode(x)).hexdigest()


def need(condition,why):
    if not condition:raise ValueError(why)


def read(f):
    return json.loads(f.read_bytes())


def sha(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()


def rows(f):
    return [json.loads(x) for x in f.read_bytes().splitlines()]


def phases(events,pid,name,model,state):
    kinds=[e['kind'] for e in events]
    need(kinds and kinds[0]=='boot' and kinds[-1]=='done','owned stream')
    order='boot binding content ready load loaded stage endpoint clear done'.split()
    for k in order:need(kinds.count(k)==1,'multiplicity '+k)
    need(kinds[1]=='binding' and all(kinds.index(a)<kinds.index(b) for a,b in zip(order,order[1:])), 'phase order')
    need(all(e['pid']==pid and e['game']==('' if i<kinds.index('load') else name) for i,e in enumerate(events)), 'identity')
    need(all(e['tick']==e['worlds']==0 for e in events[:2]) and events[1]['data']==
         dict(episode=name,policy=model,state=state,cursor=160),'binding identity')
    start,stop=kinds.index('stage'),kinds.index('endpoint')
    need(all(start<i<stop for i,k in enumerate(kinds) if k in ('choice','neural','sample','motion')), 'out of round')
    need(all(a['worlds']<=b['worlds'] and a['tick']<=b['tick'] and a['wall']<=b['wall']
             for a,b in zip(events,events[1:])) and 'fault' not in kinds, 'time or fault')
    return stop+1


def decisions(events,raw,models):
    import proof
    calls=[(j,x) for j,x in enumerate(raw,1) if x['channel']=='route_inputs']
    answers=[(j,x) for j,x in enumerate(events,1) if x['kind']=='neural']
    need(len(calls)==len(answers)==events[-1]['data']['cursor']-160,'cursor end')
    out=[]
    for i,((line,request),(ln,ans)) in enumerate(zip(calls,answers)):
        q=proof.compare(request['data'],ans['data'],160+i,models)
        choice=events[ln]
        ticket=ans['data']['ticket']
        need(ans['tick']==q['frame']==request['frame']==choice['tick'] and choice['kind']=='choice'
             and choice['data']['ticket']==ticket and choice['data']['n']==i+1 and
             choice['data']['index']==q['index'] and choice['worlds']==ans['worlds'],'ordered consumption')
        payload=json.loads(request['data']['wire'])
        out.append(dict(q,ticketData=ticket,context=payload['context'],packet=payload['packet'],
            mask=[True]*q['count'],input=line,neural=ln,choice=ln+1,rank=line+1,before=line-1,
            consumed=choice['data']['index'],original=choice['data']['original'],legacy=ans['data']['legacy'],
            pg=q['count']>1))
    return out


def prepare(p,d,w,job):
    import proof
    events=rows(d/'events.jsonl')
    endpoint=phases(events,w['pid'],job['episode'],proof.MODEL,proof.STATE)
    raw=rows(d/'runtime.jsonl')
    calls=decisions(events,raw,proof.load(p))
    return events,endpoint,raw,calls


def decode(p,d,w,job,ref):
    import proof,receipt as r,decisions as legacy,audit111
    from harness import route_events
    events,end,raw,calls=prepare(p,d,w,job)
    # Reuse the 109 external-action decoder. Its selector consumes the independently
    # recomputed indices in the original global order, never the logged targets.
    ids=iter(q['index'] for q in calls)
    def policy(model):
        need(model==read(p/'policy.json'),'model')
        return model
    actions=FunctionType(legacy.actions.__code__,dict(legacy.actions.__globals__,select=lambda _,x:next(ids)))
    game=FunctionType(r.game.__code__,dict(r.game.__globals__,validate_policy=policy,actions=actions,verify_watch=audit111.watch))
    result=game(p,d,job,ref,False)
    need(next(ids,None) is None,'unconsumed')
    choices=result['choices']
    lookup={row['input']:row for row in choices['rows']}
    callbacks=defaultdict(list)
    for i,x in enumerate(raw,1):
        if x['channel']=='callback':
            a=x['data']
            callbacks[a['seat'],a['seq']].append(i)
    for q in calls:
        i=q['input']
        q['previous']=raw[i-2]['data']['previous']
        row=lookup.pop(i,None)
        q.update(action=row,feedbackChain=False,callbacks=[],closure=None,returnLine=None)
        j=i+1
        if row:
            need(q['index']==row['index'] and q['choice']==row['choice'] and q['target']==row['target'],'mapping')
            lines=callbacks[q['seat'],q['seq']]
            need(len(lines)==row['requests'],'callbacks')
            q.update(callbacks=lines,closure=raw[row['close']-1]['data'])
            j+=1
            if raw[j]['channel']=='actions':j+=1
            rcv=row['receivedAt']
            if rcv:
                following=raw[rcv]
                c=json.loads(following['data']['wire'])['context']
                need(raw[rcv-1]['data']['previous']==q['closure'] and following['channel']=='route_inputs'
                     and c['seat']==q['seat'] and c['seq']==q['seq']+1 and c['frame']>=row['end'],'next receipt')
                q['nextInput']=rcv+1
                q['feedbackChain']=bool(row['valid'] and row['successor'])
        else:need(not q['count'] and q['index']==-1,'missing action')
        need(raw[j]['channel']=='return' and raw[j]['data']['seat']==q['seat'] and
             raw[j]['data']['target']==(q['target'] or None),'return')
        q['returnLine']=j+1
    need(not lookup,'extra action')
    multi={a:sum(q['pg'] and q['seat']==a for q in calls) for a in ['h0','h1']}
    stats=dict(episodes=1,requests=len(calls),multi=multi,pg=sum(multi.values()),
               valid=choices['counts']['valid'],chains=sum(q['feedbackChain'] for q in calls),
               singleton=sum(q['count']==1 for q in calls),empty=sum(not q['count'] for q in calls),
               zeroDifferent=sum(q['different'] for q in calls),cached=sum(x['channel']=='enter' for x in raw)-len(calls),
               maxError={k:max([q['errors'][k] for q in calls]+[0.]) for k in ('scores','probabilities')})
    complete=result['states']['terminal'] and result['states']['quality']=='complete'
    endpoint=events[end-1]['data']
    verdict=dict(source='107/at90',line=end,ticks=result['states']['ticks'],win=result['states']['win'],
                 states=endpoint['states'],pollDigest=result['states']['polls'],complete=complete,
                 samples=[j for j,e in enumerate(events,1) if e['kind']=='sample'])
    return result,stats,dict(schema='ordered-six-episode/1',episode=job['episode'],pid=w['pid'],
         actors=result['ids'],source='fixture-only' if job['episode'].startswith('fixture-') else 'native-development',
         seed=110,model=proof.MODEL,checkpoint=proof.STATE,initialCursor=160,nextCursor=160+len(calls),
         columns=list(route_events.COLUMNS),trainable=False,requests=calls,verdict=verdict,
         evidence={name:sha(d/name) for name in ['runtime.jsonl','events.jsonl','boundary.jsonl']})


def edges(p):
    root=p/'small'
    cases=[read(root/str(i)/'watch.json') for i in range(1,7)]
    need([(x['mode'],x['exit']) for x in cases]==[('zombie',71),('zombie',0),('denied',125),
          ('cutoff',124),('cutoff',124),('normal',0)],'safety cases')
    need(all(x['gone'] and x['deleted'] and x['waitPid']==x['pid'] and x['after']['code']==1 and
             x['reapedAt']<x['started']+x['limit'] for x in cases),'bounded collection')
    need(cases[3]['samples'][-1]['code']==-101 and cases[3]['fault']=='ValueError: unknown process'
         and all(not cases[i]['fault'] for i in [1,4,5]) and cases[4]['reapedAt']>=cases[4]['cold'],'deadline')
    z=rows(root/'2/edge.jsonl')[0]['data']
    need(z['code']==2 and z['state']==5 and z['pid']==cases[1]['pid'] and z['birth']==cases[1]['birth'],'zombie')
    need([x['data']['detail'] for x in rows(root/'3/errors.jsonl')]==[
        'RuntimeError: fixture first error','PermissionError: injected denial'],'fault preservation')


def compute(p,fixture):
    sys.path.insert(0,str(p/'probe111'))
    import proof,audit111
    spec=read(p/'freeze.json')
    for name,h in spec['files'].items():need(sha(p/name)==h,'frozen '+name)
    edges(p)
    job,=read(p/'jobs.json')
    ref,=read(p/'reference.json')
    need(spec['fixture'] is fixture and job['episode']==('fixture-only-112' if fixture else 'p112-27255-01') and
         job['mode']=='N' and spec['seed']==job['seed']==27255 and spec['cursor']==160 and
         spec['entry']==read(p/'engine.json')['Probe.dll'] and spec['model']==proof.MODEL and
         spec['state']==proof.STATE and not (p/'STOP').exists(),'release identity')
    if not fixture:
        pre=read(p/'precheck.json')
        need(pre['verified'] and pre['entry']==spec['entry'] and pre['source']==
             {k:v for k,v in spec['files'].items() if k.startswith(('source/','probe111/'))} and
             pre['groups']<=40 and pre['children']<=10 and pre['negative'],'precheck')
    d=p/('fixture' if fixture else '27255')
    intent,w,finish=read(d/'intent.json'),read(d/'watch.json'),read(p/'finish.json')
    need(intent['fixture'] is fixture and sha(d/'policy.sb')==spec['sandbox'] and intent['exe']==spec['exe']
         and intent['entry']==spec['entry'] and intent['freeze']==sha(p/'freeze.json') and intent['began']==w['began']
         and w['pid']==finish['pid'] and finish['absent']['code']==1 and finish['deleted'] and
         w['removedAt']<=finish['end']<=w['began']+600 and finish['baseline']==read(p/'source.json')['base']==spec['base']
         and not (d/'errors.jsonl').exists(),'cleanup')
    need(rows(d/'guard.jsonl')==[dict(kind='ready',data=w['ready']),dict(kind='staged',data=w['staged']),
         dict(kind='tail',data=dict(pid=w['pid'],wait=w['pid'],gone=True,fault=''))],'guard receipt')
    proof.load(p)
    result,stats,record=decode(p,d,w,job,ref)
    good=all(stats['multi'].values()) and stats['chains']>0 and record['verdict']['complete']
    receipt=dict(status='FIXTURE_ONLY' if fixture else 'PASS' if good else 'PARTIAL',
        episode=job['episode'],record=digest(record),freeze=sha(p/'freeze.json'),stats=stats,
        raw={f.name:sha(f) for f in d.iterdir() if f.is_file()},finish=sha(p/'finish.json'),
        result=result,total=finish['end']-w['began'],trainingEligible=False,updates=0)
    return record,receipt


def compare_file(p,expected):
    actual=p.read_bytes()
    want=encode(expected)
    if actual!=want:
        j=next((j for j,(x,y) in enumerate(zip(actual,want)) if x!=y),min(len(actual),len(want)))
        raise ValueError(f'{p.name} mismatch offset {j} expected {want[j:j+80]!r} actual {actual[j:j+80]!r}')


def issue(p,fixture):
    data,receipt=compute(p,fixture)
    for name,obj in [('episode.json',data),('receipt.json',receipt)]:
        with (p/name).open('xb') as f:f.write(encode(obj))
    return receipt


def accept(p,fixture):
    data,receipt=compute(p,fixture)
    compare_file(p/'episode.json',data)
    compare_file(p/'receipt.json',receipt)
    return receipt


if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__ and sys.argv[1:] in ([],['fixture']),'offline')
    p=Evidence.cwd()
    sys.path.insert(0,str(p/'probe111'))
    from audit111 import guard
    sys.addaudithook(guard)
    sys.stdout.buffer.write(encode(accept(p,bool(sys.argv[1:]))))
