"""Derived only after retention. No rollout, eligibility decision or optimizer."""
from pathlib import Path
import sys,json,hashlib
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here/'source' if (here/'source/release119.py').exists() else here))
from release119 import read,need,sha,STATE,MODEL,PIN,KEY

def summarize(p):
    sys.path.insert(0,str(p/'policy110'))
    import head
    e=read(p/'episode.json')
    r=read(p/'receipt.json')
    plan=read(p/'plan.json')
    need(sha(p/'episode.json')==r['record'] and head.digest(plan)==PIN and
         e['model']==MODEL and e['checkpoint']==STATE and r['behaviorPlan']==PIN and
         e['episode']==KEY and not r['authorized'] and r['updates']==0,'retained evidence only')
    raw=list(map(json.loads,(p/'27255/runtime.jsonl').read_bytes().splitlines()))
    events=list(map(json.loads,(p/'27255/events.jsonl').read_bytes().splitlines()))
    watch=read(p/'27255/watch.json')
    q=e['requests']
    flows=[]
    for item in q:
        a=item['action'] or {}
        row=dict(multi=item['pg'],issued=bool(item['callbacks']),successor=bool(a.get('successor')),
            closed=item['closure'] is not None,valid=bool(a.get('valid')),sent=bool(a.get('receivedAt')))
        row['intersection']=all(row.values())
        need(row['intersection']==item['feedbackChain'],'chain')
        flows.append(row)
    def counts(seat=None):
        rows=[f for x,f in zip(q,flows) if seat is None or seat==x['seat']]
        calls=[q1 for q1 in q if seat is None or q1['seat']==seat]
        def last(a):return max(a,default=None)
        return dict(total=len(rows),lastRequest=last(x['frame'] for x in calls),
            lastClose=last(x['closure']['end'] for x in calls if x['closure']),
            callbacks=sum(len(x['callbacks']) for x in calls),
            returns=sum(bool(x['returnLine']) for x in calls),
            callbackReturns=sum(x['channel']=='callback_return' and (seat is None or x['data']['seat']==seat) for x in raw),
            **{k:sum(f[k] for f in rows) for k in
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
    need(e['initialCursor']==plan['cursor'] and e['nextCursor']==plan['cursor']+len(q) and
         [x['counter'] for x in q]==list(range(e['initialCursor'],e['nextCursor'])),'global draws')
    return dict(depth=plan['depth'],model=plan['model'],step=plan['step'],plan=PIN,receipt=sha(p/'receipt.json'),start=e['initialCursor'],next=e['nextCursor'],all=counts(),
        bySeat={a:counts(a) for a in ('h0','h1')},rawRows=len(raw),events=len(events),
        extra=dict(cache=r['stats']['cached'],callbacks=r['stats']['callbackRows'],empty=r['stats']['empty'],
             forced=r['stats']['singleton'],maxError=r['stats']['maxError']),
        first=link,lastBySeat={a:next((dict(counter=x['counter'],frame=x['frame'],choice=x['choice'],
            returned=x['returnLine'],close=(x['action'] or {}).get('close')) for x in reversed(q) if x['seat']==a),None)
            for a in ('h0','h1')},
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
