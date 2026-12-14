"""Derived only after retention. No rollout, eligibility decision or optimizer."""
from pathlib import Path
import sys,json,hashlib
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here/'source' if (here/'source/release117.py').exists() else here))
from release117 import read,need,sha,PARENT,STATE,MODEL,PIN,KEY

def summarize(p):
    sys.path.insert(0,str(p/'policy110'))
    import head
    e=read(p/'episode.json')
    r=read(p/'receipt.json')
    parent=read(p/'parent.json')['model']
    need(sha(p/'episode.json')==r['record'] and head.digest(parent)==PARENT and
         e['model']==MODEL and e['checkpoint']==STATE and r['behaviorPlan']==PIN and
         e['episode']==KEY and not r['authorized'] and r['updates']==0,'retained evidence only')
    raw=list(map(json.loads,(p/'27255/runtime.jsonl').read_bytes().splitlines()))
    events=list(map(json.loads,(p/'27255/events.jsonl').read_bytes().splitlines()))
    watch=read(p/'27255/watch.json')
    q=e['requests']
    flows=[]
    diff=[]
    for item in q:
        a=item['action'] or {}
        row=dict(multi=item['pg'],issued=bool(item['callbacks']),successor=bool(a.get('successor')),
            closed=item['closure'] is not None,valid=bool(a.get('valid')),sent=bool(a.get('receivedAt')))
        row['intersection']=all(row.values())
        need(row['intersection']==item['feedbackChain'],'chain')
        flows.append(row)
        _,prob,best,_=head.forward(parent,[x['values'] for x in item['packet']['rows']],item['mask'])
        j,_=head.pick(prob,best,item['draw'])
        if j!=item['index']:
            diff.append(dict(counter=item['counter'],seat=item['seat'],frame=item['frame'],input=item['input'],
                neural=item['neural'],choice=item['choice'],draw=item['draw'],index8=j,index9=item['index'],
                target8=item['context']['legal'][j],target9=item['target']))
    def counts(seat=None):
        rows=[f for x,f in zip(q,flows) if seat is None or seat==x['seat']]
        return dict(total=len(rows),**{k:sum(f[k] for f in rows) for k in
            ('multi','issued','successor','closed','valid','sent','intersection')})
    first=next((x for x,f in zip(q,flows) if f['intersection']),None)
    link=None
    if first:
        a=first['action']
        link=dict(seat=first['seat'],counter=first['counter'],events=[first['neural'],first['choice']],
            runtime=[first['input'],a['execution'],a['firstCallback'],a['close'],a['receivedAt'],first['nextInput']],
            motion=a['successor'])
        need([raw[n-1]['channel'] for n in link['runtime']]==['route_inputs','execution','callback','actions','before','route_inputs']
             and [events[n-1]['kind'] for n in link['events']]==['neural','choice'],'raw lines')
    clock=r['result']['states']
    return dict(receipt=sha(p/'receipt.json'),start=e['initialCursor'],next=e['nextCursor'],all=counts(),
        bySeat={a:counts(a) for a in ('h0','h1')},rawRows=len(raw),events=len(events),
        extra=dict(cache=r['stats']['cached'],callbacks=r['stats']['callbackRows'],empty=r['stats']['empty'],
             forced=r['stats']['singleton'],maxError=r['stats']['maxError']),
        first=link,comparison=dict(first=diff[0] if diff else None,laterConditionalDifferences=max(0,len(diff)-1)),
        singleLife=r['result']['singleLife'],clock={k:clock[k] for k in ('ticks','frames','samples','rawRows','referenceRows','missing','win','removed')},
        deaths=[dict(key=d['key'],line=d['line']) for d in e.get('deaths',[])],beforeDeath=r['stats']['beforeDeath'],
        process={k:watch[k] for k in ('pid','waitPid','gone','exit','fault','deleted','maxRSSBytes')},
        times=r['result']['clocks'],verdictLine=e['verdict']['line'],reward=r['reward'],authorized=False,updates=0)

if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,'-I -B')
    p=Path.cwd()
    sys.path.insert(0,str(p/'source'))
    import plan116
    plan116.bind(p,False)
    import verify115 as v
    sys.addaudithook(v.audit111.guard)
    sys.stdout.buffer.write(v.encode(summarize(p)))
