"""Read-only verification, including the inherited v2 episode reader and release barrier."""
import sys,json,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import lineage as l
from lineage import need,get,encode,digest,sha
from assets118 import TAGS,RECEIPTS,ARCH,R,F,V,A

def rows(p):return list(map(json.loads,p.read_bytes().splitlines()))
def verify_fault(top,name):
    p=top/name
    w=get(p/'watch.json')
    ev,=rows(p/'events.jsonl')
    reason={'bad-motion':'update binding','bad-policy':'plan binding'}[name]
    need(ev['kind']=='fault' and ev['data']['detail']==reason and ev['tick']==0 and
         ev['pid']==w['pid']==w['waitPid'] and w['exit']==1 and w['gone'] and w['deleted'] and
         w['after']['code']==1 and rows(p/'errors.jsonl')[0]['data']['detail']==w['fault'] and
         all(not s['ip'] and not s['children'] for s in w['samples']) and
         [x['kind'] for x in rows(p/'handoff.jsonl')]==['challenge'],'fault and cleanup '+name)
    last=w['samples'][-1]
    unknown=w['fault']=='ValueError: unknown process'
    if unknown:
        need(last['pid']==w['pid'] and last['birth']==w['birth'] and last['code']==-14 and
             last['procErrno']==3 and last['state']!=5 and last['parent']==w['owner'],'diagnostic boundary')
    else:need(w['fault']=='ValueError: exit before release','expected failure only')
    need(all(s['code']==0 and s['pid']==w['pid'] and s['birth']==w['birth']
             for s in (w['samples'][:-1] if unknown else w['samples'])),'pre-exit identity')
    return dict(rejected=reason,monitorFault=w['fault'],lastCode=last['code'],normalRelease=False,
                exit=w['exit'],gone=True,deleted=True)

def verify(p,v):
    b=l.bind(p,True)
    r=v.accept(p,True)
    e=get(p/'episode.json')
    q=e['requests']
    ev=rows(p/'fixture/events.jsonl')
    raw=rows(p/'fixture/runtime.jsonl')
    need(r['status']=='FIXTURE_ONLY' and not r['authorized'] and not r['trainingEligible'] and not r['updates']
         and not e['trainable'] and not (p/'bindings.json').exists() and r['behaviorPlan']==b.pin and
         r['behaviorStep']==b.step and e['schema']=='ordered-six-episode/2','scope')
    need([x['seat'] for x in q]==['h0','h1','h0','h1'] and [x['count'] for x in q]==[0,3,1,3] and
         [x['counter'] for x in q]==list(range(b.cursor,b.cursor+4)) and e['nextCursor']==b.cursor+4 and
         r['decoded']['draws']==4 and r['stats']['cached']==r['stats']['deliveries']==1 and
         q[1]['feedbackChain'] and q[-1]['previous']==q[1]['closure'] and q[-1]['frame']==19 and
         e['deaths'][0]['key']['tick']==18 and e['verdict']['ticks']==30,'flow')
    need([x['channel'] for x in raw[-5:-3]]==['enter','return'] and raw[-4]['data']['target']==q[-1]['target'],'cache')
    data=[x['data'] for x in ev if x['kind']=='neural']
    return dict(step=b.step,policy=b.model,state=b.state,depth=b.depth,pid=e['pid'],plan=b.pin,
        start=b.cursor,next=e['nextCursor'],draws=[x['draw'] for x in data],choices=[x['index'] for x in data],
        scores=data[1]['evaluation']['scores'],maxError=r['stats']['maxError'],trace=digest(data),
        receipt=digest(r),episode=digest(e))

def rejection_ledger(top):
    out={}
    for key in get(top/'rejections.json'):
        native=key=='unsigned native CLI'
        p=top/'native-draft' if native else top/'negative'/key
        cmd=['gate',str(p),'native'] if native or key=='synthetic to native' else [
             'inspect',str(p),sha((p/'plan.json').read_bytes())]
        try:l.cli(cmd)
        except ValueError as e:out[key]=('ValueError: ' if native else '')+str(e)
        else:raise ValueError('rejection missing '+key)
    need(len(out)==15 and out==get(top/'rejections.json'),'rejection ledger')
    return out

def summary(top):
    cases={k:get(top/k/'result.json') for k in TAGS}
    a,b,c,d=cases.values()
    need(len({x['pid'] for x in cases.values()})==4 and c['trace']==d['trace'] and
         a['draws']==b['draws'] and a['scores']!=b['scores'] and a['policy']!=b['policy']
         and a['depth']==b['depth']==2 and c['depth']==3 and c['step']==a['step']+1,'cross-process')
    history=get(top/'history.json')
    need(history['receipts']==RECEIPTS and history['archives']==ARCH and
         history['root']==l.ROOT and history['step9']==l.KNOWN and history['priorGameNext']==212,'history')
    for name,h in RECEIPTS.items():need(sha((top/'historic'/name/'receipt.json').read_bytes())==h,'receipt '+name)
    need(get(top/'historic'/R/'finish.json')['final']==l.ROOT and
         get(top/'historic'/V/'receipt.json')['checkpoint']==l.KNOWN and
         get(top/'historic'/F/'receipt.json')['decoded']['next']==212,'historic bindings')
    native=top/'native-draft'
    pin=sha((native/'plan.json').read_bytes())
    need(l.inspect(native,pin)['scope']=='native' and not get(native/'authority.json')['native'],'unsigned draft')
    faults={k:verify_fault(top,k) for k in ('bad-motion','bad-policy')}
    return dict(status='PASS_OFFLINE_ONLY',history=digest(history),nativeDraft=pin,fixtureRuns=cases,
                rejects=rejection_ledger(top),managedFaults=faults,freeze=sha((top/'freeze.json').read_bytes()),
                budget=get(top/'freeze.json')['budget'],nativeApprovals=[],engineRuns=0,updates=0,authorized=False)

if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__ and sys.argv[1] in TAGS,'read only')
    top=Path.cwd()
    tag=sys.argv[1]
    p=top/tag
    sys.path.insert(0,str(p/'source'))
    l.bind(p,True)
    import verify115 as v
    sys.addaudithook(v.audit111.guard)
    frozen=get(top/'freeze.json')
    for k,h in frozen['files'].items():need(v.sha(v.Evidence(top/k))==h,'pin '+k)
    p=v.Evidence(p)
    v.compare_file(p/'result.json',verify(p,v))
    if tag=='reload':
        obj=summary(top)
        v.compare_file(top/'receipt.json',obj)
        sys.stdout.buffer.write(encode(obj))
