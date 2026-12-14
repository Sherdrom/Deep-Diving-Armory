"""Standalone R114 receiver. No game, process launcher or optimizer imports."""
from pathlib import Path
from types import FunctionType
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/k) for k in ('probe112','probe111','policy113','probe113')]
import audit as prior
from audit import need,read,rows,sha,encode,digest,Evidence,compare_file
import proof, audit111, life, admission
from whole import Anchor

KEY='p114-27255-01'
RULE='n8-single-life/1'
TEST='fixture-only-114'

def qualification(events):
    kinds=[e['kind'] for e in events]
    stage=kinds.index('stage')
    first=events[stage+1]
    need(first['kind']=='eligibility' and first['tick']==0,'qualification position')
    mode=first['data']['mode']
    count=0
    for j,e in enumerate(events):
        if e['kind']!='eligibility':continue
        d=e['data']
        need(set(d)==set('declared sandbox clients manager bots member mode'.split()) and
             all(type(d[k]) is bool for k in ('declared','sandbox','manager','member')) and
             d['declared'] and type(d['clients']) is int and d['clients']==0 and type(d['bots']) is str,'qualification fields')
        allowed=d['sandbox'] and (not d['manager'] or d['bots']=='Normal' and not d['member'])
        need(mode==d['mode']==(('outside-crew' if d['manager'] else 'no-manager') if allowed else None)
             and e['tick']==count and e['worlds']==events[stage]['worlds']+count,'qualification contradiction')
        if count:
            need(mode and events[j+1]['kind'] in ('life_motion','life_removed'),'qualification order')
        count+=1
    if mode:
        need(kinds[stage+2]=='life_start' and events[stage+2]['data']['mode']==mode and
             count==events[-1]['tick']+1,'qualification coverage')
    else:need(count==1 and not any(k.startswith('life_') for k in kinds),'strict fallback')
    return mode,count

def prepare(p,d,w,job):
    ev=rows(d/'events.jsonl')
    need(ev and ev[0]['kind']=='boot' and ev[-1]['kind']=='done','owned stream')
    mode,_=qualification(ev)
    if not mode:return prior.prepare(p,d,w,job)
    phases='boot binding content ready load loaded stage life_start life_endpoint clear done'.split()
    kinds=[e['kind'] for e in ev]
    for k in phases:need(kinds.count(k)==1,'multiplicity '+k)
    need(kinds[1]=='binding' and [k for k in kinds if k in phases]==phases,'phase order')
    start,end,load=map(kinds.index,['life_start','life_endpoint','load'])
    need(all(e['pid']==w['pid'] and e['game']==('' if i<load else job['episode']) for i,e in enumerate(ev)),'identity')
    need(ev[1]['data']==dict(episode=job['episode'],policy=proof.MODEL,state=proof.STATE,cursor=160)
         and all(x['worlds']==x['tick']==0 for x in ev[:2]),'binding identity')
    need(all(start<i<end for i,k in enumerate(kinds) if k in ('neural','choice','life_request','life_motion','life_sample'))
         and 'fault' not in kinds and all(a['wall']<=b['wall'] and a['tick']<=b['tick'] and
         a['worlds']<=b['worlds'] for a,b in zip(ev,ev[1:])),'clock or phase')
    raw=rows(d/'runtime.jsonl')
    return ev,end+1,raw,prior.decisions(ev,raw,proof.load(p))

def clock(ev,ids,job,dev):
    """Independent projection for the frozen 107 judge. Never synthesize a dead sample."""
    from harness.experience import key
    import receipt as r
    proof2=life.inspect(ev,job['episode'],ev[0]['pid'],ids,job['lifeRule'])
    verdict=proof2['verdict']
    end=ev[verdict['line']-1]['data']
    stage=r.one(ev,'stage')
    setup=next(e['worlds'] for e in ev if e['kind']=='stage')
    need(not dev and setup>=180 and 0<verdict['ticks']<=5400 and 0<end['load']<=180 and end['sim']>0,'bounds')
    closed={}
    removed=[]
    motion=[]
    polls=[]
    total=0
    for j,e in enumerate(ev,1):
        k,t,d=e['kind'],e['tick'],e['data']
        if k=='life_end':
            closed[d['key']['id']]=(d,j)
        elif k=='life_removed':
            removed.append(dict(line=j,tick=t,key=d['key'],delay=t-d['key']['tick']))
        elif k=='life_motion':
            pos={q['id']:q for q in d['positions']}
            need(t==len(motion) and all((i in pos)!=(i in closed) for i in ids),'motion coverage')
            motion.append((j,[pos.get(i) for i in ids]))
        elif k=='life_sample':
            states={}
            for text in d['raw']:
                fields=dict(x.split('=',1) for x in text.split()[1:])
                actor=int(fields['id'])
                need(actor in ids and actor not in closed and fields['dead']=='False' and fields['removed']=='False'
                     and all(0<=int(fields[x])<=65535 for x in ('hull','lastattacker')),'live actor')
                states[str(actor)]=dict(dead=False,down=fields['down']=='True',lastattacker=int(fields['lastattacker']),
                    hull=int(fields['hull']))
                total+=1
            for i,(death,line) in closed.items():
                # Only the dead predicate and, for the entrant, attribution are needed by 107.
                row=dict(dead=True,deathLine=line)
                if i==ids[2]:row.update({x:death['state'][x] for x in ('down','lastattacker')})
                states[str(i)]=row
            polls.append(dict(episode=job['episode'],pid=e['pid'],ticks=t,seconds=d['round']-stage['round'],states=states))
    need(len(motion)==verdict['ticks']+1 and [polls[0]['states'][str(i)]['hull'] for i in ids]==job['rooms'],'coverage')
    return dict(ticks=verdict['ticks'],setup=setup,win=verdict['win'],frames=len(motion),samples=len(polls),
        complete=len(polls),rawRows=total,referenceRows=3*len(polls)-total,missing=0,gaps=[],deaths=proof2['deaths'],
        removed=removed,polls=key(polls),seconds=polls[-1]['seconds'],terminal=True,quality='complete'),polls,motion

def decode(p,d,w,job,ref):
    proof.load(p)
    import receipt as r
    events,_,raw,calls=prepare(p,d,w,job)
    mode,count=qualification(events)
    need('lifeRule' not in ref['job'] and job['lifeRule']==RULE,'plan rule')
    # The only extra plan field is separately checked. Keep 107 opening and job checks intact.
    ref=dict(ref,job=dict(ref['job'],lifeRule=RULE))
    original=r.game
    def one(rows,k):
        return r.one(rows,'life_endpoint' if k=='endpoint' else k)
    # Reuse the full ordered 112 action decoder, including original watch, sidecars, prefix,
    # 107 judge and receipts. Scope the two v2 reader hooks to this single-threaded call.
    try:
        if mode:r.game=FunctionType(original.__code__,dict(original.__globals__,clock=clock,one=one))
        decoder=FunctionType(prior.decode.__code__,dict(vars(prior),prepare=lambda *_:(events,
            next(j for j,e in enumerate(events,1) if e['kind']==('life_endpoint' if mode else 'endpoint')),raw,calls)))
        result,stats,legacy=decoder(p,d,w,job,ref)
    finally:r.game=original
    result['singleLife']=dict(mode=mode,checks=count)
    if not mode:return result,stats,legacy,events
    obj=life.assemble(events,game=job['episode'],pid=w['pid'],actors=result['ids'],rule=RULE,
        requests=calls,model=proof.MODEL,checkpoint=proof.STATE,cursor=160,columns=legacy['columns'],
        evidence=legacy['evidence'],source=legacy['source'])
    deaths={x['key']['id']:x['key']['tick'] for x in obj['deaths']}
    ids=obj['actors']
    for row in raw:
        data=row['data']
        if row['channel']=='positions':
            need(all(x[0]<=deaths[ids[0]] for x in data.get('positions',[]) if ids[0] in deaths),'postmortem position')
        if row['channel']=='senses':
            need(all(x[1] in ids[:2] and x[0]<=deaths.get(x[1],5400) for x in data.get('observations',[])),'postmortem sense')
        if row['channel'] in ('enter','before','callback','execution','seek_enter'):
            need(row['frame']<=deaths.get(ids[int(data['seat'][1])],5400),'postmortem decision')
    first=next((q for q in calls if q['feedbackChain']),next(iter(calls),None))
    stats.update(deliveries=sum(q['previous'] is not None for q in calls),
        callbackRows=sum(len(q['callbacks']) for q in calls),issued=sum(bool(q['callbacks']) for q in calls),
        closed=sum(q['closure'] is not None for q in calls),successors=sum(bool(q['action'] and q['action']['successor']) for q in calls),
        first={k:first.get(k) for k in ('seat','seq','counter','input','neural','choice','rank','returnLine','callbacks',
            'action','nextInput','feedbackChain')} if first else None,
        seats={a:sum(q['seat']==a for q in calls) for a in ['h0','h1']},
        beforeDeath=sum(q['pg'] and ids[int(q['seat'][1])] in deaths for q in calls))
    return result,stats,obj,events

def check_inputs(p,fixture):
    frozen=read(p/'freeze.json')
    for name,h in frozen['files'].items():need(sha(p/name)==h,'frozen '+name)
    prior.edges(p)
    job,=read(p/'jobs.json')
    ref,=read(p/'reference.json')
    source=read(p/'source.json')
    need(frozen['fixture'] is fixture and job['episode']==(TEST if fixture else KEY) and job['lifeRule']==RULE and
         job['mode']=='N' and job['tier']==8 and frozen['seed']==job['seed']==27255 and frozen['cursor']==160 and
         frozen['entry']==read(p/'engine.json')['Probe.dll'] and frozen['model']==proof.MODEL and
         frozen['state']==proof.STATE and not (p/'STOP').exists() and source['adapter']==sha(p/'ChoiceBridge.cs')
         ==source['bridge']['generated'] and source['dda']==job['build'],'release identity')
    if not fixture:
        pre=read(p/'precheck.json')
        need(pre['verified'] and pre['entry']==frozen['entry'] and
             pre['groups']<=40 and pre['children']<=10 and pre['negative'] and
             all(sha(p/k)==v for k,v in pre['source'].items()) and
             pre['receipts']==[sha(p/name/'receipt.json') for name in ('testflow','testzero')],'preflight')
    d=p/('fixture' if fixture else '27255')
    intent,w,finish=read(d/'intent.json'),read(d/'watch.json'),read(p/'finish.json')
    need(rows(d/'events.jsonl')[0]['kind']=='boot','owned stream')
    need(intent['fixture'] is fixture and sha(d/'policy.sb')==frozen['sandbox'] and intent['exe']==frozen['exe']
         and intent['entry']==frozen['entry'] and intent['freeze']==sha(p/'freeze.json') and intent['began']==w['began']
         and w['pid']==finish['pid'] and finish['absent']['code']==1 and finish['deleted'] and
         w['removedAt']<=finish['end']<=w['began']+600 and finish['baseline']==source['base']==frozen['base']
         and not (d/'errors.jsonl').exists() and w.get('fixture',False) is fixture and
         rows(d/'events.jsonl')[0]['data'].get('fixture',False) is fixture,'cleanup or provenance')
    need(rows(d/'guard.jsonl')==[dict(kind='ready',data=w['ready']),dict(kind='staged',data=w['staged']),
         dict(kind='tail',data=dict(pid=w['pid'],wait=w['pid'],gone=True,fault=''))],'guard receipt')
    return d,w,finish,job,ref

def compute(p,fixture):
    d,w,finish,job,ref=check_inputs(p,fixture)
    result,stats,assembled,events=decode(p,d,w,job,ref)
    v2=bool(result['singleLife']['mode'])
    quality=v2 and not fixture
    receipt=dict(status='FIXTURE_ONLY' if fixture else 'PASS' if v2 else 'STRICT_ONLY',episode=job['episode'],
        assembled=digest(assembled),freeze=sha(p/'freeze.json'),plan=sha(p/'jobs.json'),source=sha(p/'source.json'),
        stats=stats,raw={f.name:sha(f) for f in d.iterdir() if f.is_file()},finish=sha(p/'finish.json'),
        result=result,total=finish['end']-w['began'],trainingEligible=False,authorized=False,updates=0)
    if v2:
        model=Anchor(proof.STATE,proof.MODEL,160).restore(read(p/'state.json'))
        info,_,reward,_=admission.decode(d,assembled,receipt,model,160,RULE)
        need(info['draws']==stats['requests'] and info['multi']==stats['pg'] and info['next']==assembled['nextCursor']
             and reward==life.settle(assembled,events,RULE)==(1 if result['states']['win'] else -1),'joint verdict')
        # decode does not emit delivery events in its optimizer stream. Count actual personal receipts above.
        receipt.update(decoded=info,reward=reward,verdict=digest(assembled['verdict']))
    record=dict(assembled,trainable=quality)
    receipt.update(record=digest(record),trainingEligible=quality)
    need(not admission.AUTHORIZED,'authorization drift')
    if quality:
        admission.admit(record,receipt)
        need(admission.decode(d,record,receipt,model,160,RULE)[0]==info,'candidate decoding')
    return assembled,record,receipt

def products(p,fixture):
    original,record,receipt=compute(p,fixture)
    items=[('assembled.json',original),('episode.json',record),('receipt.json',receipt)]
    if not fixture and receipt['status']=='PASS':
        entry=dict(folder='.',journal='27255',episode=KEY,receipt=digest(receipt),
                   **{k:receipt[k] for k in ('plan','source','freeze','record','verdict')})
        items.append(('bindings.json',dict(schema='native-grant/1',state=proof.STATE,policy=proof.MODEL,start=160,entries=[entry])))
    return items,receipt

def issue(p,fixture):
    items,receipt=products(p,fixture)
    for name,obj in items:
        with (p/name).open('xb') as f:f.write(encode(obj))
    return receipt

def accept(p,fixture):
    items,receipt=products(p,fixture)
    for name,obj in items:compare_file(p/name,obj)
    if not fixture and receipt['status']=='PASS':
        record=read(p/'episode.json')
        sealed=read(p/'receipt.json')
        admission.admit(record,sealed)
        admission.decode(p/'27255',record,sealed,read(p/'policy.json'),160,RULE)
    else:need(not (p/'bindings.json').exists(),'unqualified bindings')
    return receipt

if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__ and sys.argv[1:] in ([],['fixture']),'offline')
    sys.addaudithook(audit111.guard)
    sys.stdout.buffer.write(encode(accept(Evidence.cwd(),bool(sys.argv[1:]))))
