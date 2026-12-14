"""Same-request audit. Bind the sampling clock to ordered N8 requests, without looking ahead."""
import hashlib
import json
from pathlib import Path
import sys
from types import FunctionType

MODEL='845c2264fd5cea9a6085392f7ed2db975d8c4f0f61fff435b68ad5e637c79ec6'
ZERO='46fc217cf5767035ccaa8b15d95645df32f81625eeba078ab434aa91bd66c85f'
STATE='46a6b90bd7672301022cbcba2bf8dd5d48b5b6563e59886efac3310bf0072ae9'
ORIGINAL='3bee3c8ac628b59c90706660ab0e7a017861a1b92ea93c4f7e514898d14ea754'


def need(ok,why):
    if not ok:raise ValueError(why)


def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def read(f):return json.loads(f.read_bytes())
def lines(f):return [json.loads(x) for x in f.read_bytes().splitlines()]


def load(p):
    sys.path[:0]=[str(p/name) for name in ['probe109','policy110','probe108','pinned/research/guard-learning/duties']]
    import head
    for name,d in [('policy',MODEL),('state',STATE),('initial',ZERO),('original',ORIGINAL)]:
        need(sha(p/(name+'.json'))==d,name)
    model,initial,cp=[read(p/f'{k}.json') for k in ('policy','initial','state')]
    head.restore(cp,STATE)
    need(head.digest(model)==MODEL==cp['policy'] and cp['model']==model and cp['cursor']==160 and
         cp['seed']==110 and cp['step']==8 and initial==head.migrate(),'checkpoint')
    return model,initial


def compare(envelope,answer,counter,models):
    import head
    from harness import route_events as route
    c,packet=route.unpack(envelope)
    obs=route.observation(c,packet)
    need(obs['status'] in ('complete','empty'),'six columns')
    rows=obs['values']
    mask=[True]*len(rows)
    scores,probs,best,_=head.forward(models[0],rows,mask)
    _,zero_p,zero_best,_=head.forward(models[1],rows,mask)
    draw=head.unit('sample',counter)
    idx,chance=head.pick(probs,best,draw)
    reference,_=head.pick(zero_p,zero_best,draw)
    ticket={k:c[k] for k in ('game','seat','seq','call','frame')}
    ticket['binding']=envelope['binding']
    ev=answer['evaluation']
    need(set(answer)==set('ticket policy maskHash counter draw legacy index target probability evaluation'.split())
         and head.encode(answer['ticket'])==head.encode(ticket) and answer['policy']==MODEL and
         answer['maskHash']==head.sha(head.encode(mask).rstrip()) and type(answer['counter']) is int and
         answer['counter']==counter and answer['draw']==draw,'receipt identity')
    need(set(ev)==set('scores probabilities greedy index probability'.split()) and
         all(type(x) is int for x in (answer['index'],answer['legacy'],ev['index'],ev['greedy'],answer['target'])) and
         answer['index']==ev['index']==idx and ev['greedy']==best and answer['legacy']==zero_best and
         answer['target']==(0 if idx<0 else c['legal'][idx]),'sampled action')
    errors={}
    for k,v in [('scores',scores),('probabilities',probs)]:
        need(len(ev[k])==len(v) and all(map(head.real,ev[k])),'distribution width')
        errors[k]=max([abs(a-b) for a,b in zip(ev[k],v)]+[0.])
        need(errors[k]<=head.TOL,'numeric disagreement')
    need(head.real(answer['probability']) and answer['probability']==ev['probability'] and
         abs(chance-answer['probability'])<=head.TOL and
         answer['probability']==(ev['probabilities'][idx] if idx>=0 else 0),'chosen probability')
    return dict(seat=c['seat'],seq=c['seq'],call=c['call'],frame=c['frame'],count=len(rows),counter=counter,
        draw=draw,index=idx,target=answer['target'],probability=answer['probability'],greedy=best,
        zeroIndex=reference,zeroTarget=0 if reference<0 else c['legal'][reference],
        different=idx!=reference,errors=errors,ticket=head.digest(ticket),wire=ticket['binding'])


def fixtures(p):
    cases=read(p/'cases.json')
    requests=cases['requests']
    responses=cases['responses']
    models=load(p)
    need(len(requests)==len(responses)==7 and [r['reset'] for r in requests]==[True,True,True,False,False,False,True],'fixture count')
    result=[]
    for req,res in zip(requests,responses):
        if req['reset']:cursor=160
        env=dict(wire=req['wire'],binding=hashlib.sha256(req['wire'].encode()).hexdigest())
        result.append(compare(env,res,cursor,models))
        cursor+=1
    need([r['wire'] for r in requests[:2]]==[x['wire'] for x in read(p/'prefix.json')] and
         result[2]['index']==-1 and result[3]['index']==0 and result[2]==result[6] and
         [x['seat'] for x in result[2:6]]==['h0','h1','h0','h1'],'prefix/reset')
    return result


def replay(p,d,check_watch):
    import receipt as r
    import decisions as legacy
    models=load(p)
    events=lines(d/'events.jsonl')
    raw=lines(d/'runtime.jsonl')
    binding=r.one(events,'binding')
    need(binding==dict(cursor=160,policy=MODEL,state=STATE),'loaded policy')
    neural=[(n,e) for n,e in enumerate(events,1) if e['kind']=='neural']
    routes=[(n,e) for n,e in enumerate(raw,1) if e['channel']=='route_inputs']
    need(len(neural)==len(routes) and r.one(events,'done')['cursor']==160+len(routes),'total cursor')
    audit=[]
    for i,((line,request),(ln,answer)) in enumerate(zip(routes,neural)):
        q=compare(request['data'],answer['data'],160+i,models)
        need(answer['tick']==q['frame']==request['frame'] and events[ln]['kind']=='choice'
             and events[ln]['data']['ticket']==answer['data']['ticket'] and events[ln]['data']['n']==i+1 and
             events[ln]['data']['index']==q['index'] and events[ln]['worlds']==answer['worlds'],'ordered draw')
        audit.append(dict(q,input=line,neural=ln,choice=ln+1))
    # Keep the frozen 109 journal, prefix, N score, physical successor and delivery checks.
    # Its ranking comparison consumes independently recomputed actions in wire order.
    selected=iter(q['index'] for q in audit)
    def sample(_,rows):
        return next(selected)
    def policy(obj):
        need(obj==models[0],'model bytes')
        return obj
    decode=FunctionType(legacy.actions.__code__,dict(legacy.actions.__globals__,select=sample))
    game=FunctionType(r.game.__code__,dict(r.game.__globals__,validate_policy=policy,actions=decode,verify_watch=check_watch))
    job,=read(p/'jobs.json')
    ref,=read(p/'reference.json')
    need(job['seed']==27255 and job['episode']=='p111-27255' and job['mode']=='N','scope')
    result=game(p,d,job,ref,False)
    need(next(selected,None) is None,'unconsumed action')
    rows=result['choices']['rows']
    chains=[]
    for row in rows:
        if row['valid'] and row['successor'] and row['receivedAt']:
            seq=row['seq']
            receipt=raw[row['receivedAt']-1]
            following=raw[row['receivedAt']]
            c=json.loads(following['data']['wire'])['context']
            need(receipt['data']['previous']==raw[row['close']-1]['data'] and
                 following['channel']=='route_inputs' and c['seat']==row['seat'] and c['seq']==seq+1 and
                 c['frame']>=row['end'],'next personal receipt')
            chains.append(dict(row,nextInput=following['ordinal']))
    multi={a:sum(q['seat']==a and q['count']>1 for q in audit) for a in ('h0','h1')}
    result.update(draws=audit,zeroDifferent=sum(q['different'] for q in audit),multi=multi,
        deliveredChains=chains,controlled=all(multi.values()) and bool(chains))
    return result
