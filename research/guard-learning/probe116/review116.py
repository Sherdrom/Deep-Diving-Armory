"""Independent, read-only reconstruction of one Flow116 record and the aggregate."""
import hashlib,json,sys,os
from pathlib import Path
from copy import deepcopy
CASES=('eight','nine','clock','reload')

def read(f):return json.loads(f.read_bytes())
def encode(x):return (json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
def digest(x):return hashlib.sha256(encode(x)).hexdigest()
def need(ok,msg):
    if not ok:raise ValueError(msg)

def rejects(p,v,b,plan,episode,events):
    cp=read(p/'state.json')
    parent=read(p/'parent.json')
    model=read(p/'policy.json')
    r=read(p/'plan.json')
    out={}
    def deny(k,fn):
        try:fn()
        except (ValueError,KeyError,TypeError) as e:out[k]=str(e)[:85]
        else:raise ValueError('invalid case admitted '+k)
    deny('native fixture',lambda:plan.bind(p,False))
    deny('source pin',lambda:plan.inspect(p,'fixture',digest(dict(r,source='native-reviewed'))))
    deny('model',lambda:plan.chain(cp,parent['model'],parent))
    deny('parent state',lambda:plan.chain(dict(cp,previous='a'*64),model,parent))
    deny('parent policy',lambda:plan.chain(dict(cp,model=dict(model,parent='b'*64),
         policy=digest(dict(model,parent='b'*64))),dict(model,parent='b'*64),parent))
    deny('optimizer',lambda:plan.chain(dict(cp,optimizer=dict(cp['optimizer'],rate=0.9)),model,parent))
    deny('seed',lambda:plan.chain(dict(cp,seed=111),model,parent))
    deny('cursor',lambda:plan.inspect(p,'fixture',digest(dict(r,cursor=b.cursor+1))))
    req=deepcopy(episode)
    req['requests'][-1]['ticketData']=req['requests'][1]['ticketData']
    deny('old ticket',lambda:v.old.admission.decode(p/'fixture',req,read(p/'receipt.json'),model,b.cursor,v.RULE))
    deny('first binding',lambda:v.old.admission.decode(p/'fixture',dict(episode,initialCursor=b.cursor-1),
         read(p/'receipt.json'),model,b.cursor-1,v.RULE))
    return out

def verify(p,tag,v,plan):
    b=plan.bind(p,True)
    r=v.accept(p,True)
    e=read(p/'episode.json')
    data=v.rows(p/'fixture/events.jsonl')
    records=v.rows(p/'fixture/runtime.jsonl')
    need(not e['trainable'] and not r['trainingEligible'] and not r['authorized'] and r['updates']==0 and
         r['status']=='FIXTURE_ONLY' and r['behaviorPlan']==b.pin and r['behaviorStep']==b.step and
         r['record']==r['assembled']==digest(e) and not (p/'bindings.json').exists(),'fixture isolation')
    need(v.old.behavior_binding()==dict(state=e['checkpoint'],policy=e['model'],start=e['initialCursor']),'candidate identity')
    q=e['requests']
    need(len(q)==4 and [x['seat'] for x in q]==['h0','h1','h0','h1'] and
         [x['count'] for x in q]==[0,3,1,3] and [x['counter'] for x in q]==list(range(b.cursor,b.cursor+4))
         and e['initialCursor']==b.cursor and e['nextCursor']==b.cursor+4 and
         r['stats']['cached']==r['stats']['deliveries']==1 and q[-1]['previous']==q[1]['closure'] and
         e['verdict']['ticks']==30 and e['deaths'][0]['key']['tick']==18 and q[-1]['frame']==19,'flow')
    need(all(x['draw']==plan.head.unit('sample',x['counter']) and x['mask']==[True]*x['count'] for x in q),'clock')
    next_hash=hashlib.sha256(('sample/'+str(b.seed)+'/'+str(e['nextCursor'])).encode()).hexdigest()
    need((int(next_hash[:13],16)+.5)/2**52==plan.head.unit('sample',e['nextCursor']),'next draw')
    if tag=='clock':
        side=read(p/'fixture/checks.json')
        mask=[False,True,False]
        vals=[x['values'] for x in q[1]['packet']['rows']]
        scores,prob,greedy,_=plan.head.forward(read(p/'policy.json'),vals,mask)
        a=side['first']
        need(len(side['rejected'])==8 and a['counter']==b.cursor and side['cursor']==b.cursor+1 and
             a['maskHash']==hashlib.sha256(encode(mask).rstrip()).hexdigest() and
             a['draw']==plan.head.unit('sample',b.cursor) and a['index']==greedy==1 and
             a['evaluation']['probabilities']==prob and max(abs(x-y) for x,y in zip(scores,a['evaluation']['scores']))<=2e-12,
             'masked port')
        need(read(p/'rejections.json')==rejects(p,v,b,plan,e,data),'rejection replay')
    delivery=q[1]['action']['receivedAt']
    need(records[delivery-1]['channel']=='before' and records[delivery-1]['data']['previous']==q[1]['closure']
         and delivery+1==q[-1]['input'] and q[1]['feedbackChain'],'feedback link')

def summary(top):
    manifest=read(top/'freeze.json')
    out={}
    traces={}
    scores={}
    for tag in CASES:
        p=top/tag
        ep=read(p/'episode.json')
        receipt=read(p/'receipt.json')
        plan=read(p/'plan.json')
        events=list(map(json.loads,(p/'fixture/events.jsonl').read_bytes().splitlines()))
        traces[tag]=[e['data'] for e in events if e['kind']=='neural']
        scores[tag]=[q['evaluation']['scores'] for q in traces[tag]]
        nxt=ep['nextCursor']
        n=hashlib.sha256(('sample/'+str(plan['seed'])+'/'+str(nxt)).encode()).hexdigest()
        out[tag]=dict(plan=digest(plan),step=plan['step'],policy=ep['model'],state=ep['checkpoint'],start=ep['initialCursor'],
            next=nxt,nextDraw=(int(n[:13],16)+.5)/2**52,pid=ep['pid'],draws=[x['draw'] for x in traces[tag]],
            choices=[x['index'] for x in traces[tag]],receipt=digest(receipt),record=digest(ep),trace=digest(traces[tag]),
            errors=receipt['stats']['maxError'],cache=receipt['stats']['cached'],delivery=receipt['stats']['deliveries'])
    need(len({x['pid'] for x in out.values()})==4 and traces['clock']==traces['reload'] and
         scores['eight']!=scores['nine'] and scores['clock']==scores['nine'] and
         out['clock']['draws']!=out['nine']['draws'] and out['clock']['choices']!=out['nine']['choices'],'cross-process evidence')
    return dict(status='PASS_OFFLINE_ONLY',freeze=sha(top/'freeze.json'),cases=out,budget=manifest['budget'],
                rejects=read(top/'clock/rejections.json'),managedRejects=read(top/'clock/fixture/checks.json')['rejected'],
                authorized=False,engineRuns=0,updates=0,trainingEligible=False)

if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__ and sys.argv[1] in CASES,'offline')
    tag=sys.argv[1]
    base=Path.cwd()
    p=base/tag
    sys.path.insert(0,str(p/'source'))
    import plan116
    plan116.bind(p,True)
    import verify115 as v
    sys.addaudithook(v.audit111.guard)
    p=v.Evidence(p)
    frozen=read(base/'freeze.json')
    for k,h in frozen['cases'][tag].items():need(v.sha(p/k)==h,'case '+k)
    for k,h in frozen['fixed'].items():need(sha(base/k)==h,'source '+k)
    verify(p,tag,v,plan116)
    if tag=='reload':
        obj=summary(base)
        v.compare_file(base/'receipt.json',obj)
        sys.stdout.buffer.write(encode(obj))
