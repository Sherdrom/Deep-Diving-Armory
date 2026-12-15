"""Read-only BCL trace checker. No compiler invocation, launcher or update here."""
import io
import json
import math
import runpy
import struct
from zipfile import ZipFile
from sandbox import CASES, GAME, LAYOUTS, PORT, ROOT, encode, need, sha, pinned

CHANNELS = ('starts','route_inputs','ranks','actions','closure','senses','positions')
CORE = {k+'.jsonl' for k in (*CHANNELS,'runtime','events','sink')} | {GAME+'.registration'}
SCHEDULE = [(1,'h0'),(1,'h1'),(2,'h0'),(2,'h1'),(3,'h0'),(363,'h0')]


def same(a,b,label):
    need(encode(a)==encode(b),label)


def near(a,b):
    need(len(a)==len(b) and all(type(x) in (int,float) and math.isfinite(x) for x in a),'numeric data')
    err=max((abs(x-y) for x,y in zip(a,b)),default=0.)
    need(err<2e-12,'forward mismatch')
    return err


def rows(raw,name):
    data=raw[name+'.jsonl']
    need(data.endswith(b'\n'),name+' truncated')
    return [json.loads(line) for line in data.splitlines()]


def domain(layout,origin):
    # All fixed layouts are lines with 10-wide room ID spacing. Last room of "empty" is isolated.
    if layout=='empty' and origin==90:
        return []
    size=2 if layout in ('arrive','forced') else (8 if layout=='empty' else 9)
    return [10*i for i in range(1,size+1) if 0<abs(origin-10*i)<=60]


def f32(v):
    return struct.unpack('<f',struct.pack('<f',v))[0]


N = list(map(f32,json.loads(pinned(ROOT/'duties/route-v6.json',
    'ceee942113da58fc0913f2816d59931591d2ecc2f766ebc439dfb85a56a633f1'))))


def descriptor(layout,visits,frame,origin,room,actor):
    # No Broadcast/Receive in the hand script. Only visits and explicit expiry age the row.
    neighbors=[n for n in domain(layout,room) if abs(n-room)==10]
    degree=len(neighbors)
    hops=abs(origin-room)//10
    def age(n):
        return min(1.,(frame/60-visits[n])/24) if n in visits else 1.
    frontier=sum(map(age,neighbors))
    row=[age(room),1.,1.,1/hops,frontier/degree,degree/5]
    tie=(room//10*2654435761 ^ actor*2246822519) & 0xffffffff
    tie=((tie ^ (tie>>16))*3266489917) & 0xffffffff
    score=(N[0]*row[0]+N[1]+N[2]+f32(N[3]/hops)+N[4]*frontier/degree+
           f32(N[5]*degree)/5+(tie & 0xffff)*1e-10)
    return row,score


def audit_one(name,layout,mode,kind,raw,head,weights,bank,reference):
    has_model=kind!='none'
    enabled=mode not in ('base','off')
    extras=({'prediction.jsonl'} if has_model else set()) | ({'gate.jsonl'} if enabled else set())
    need(set(raw)==CORE|extras,'file set '+name)
    same(json.loads(raw[GAME+'.registration']),dict(game=GAME,opening='hand',geometry=layout),'registration')
    runtime=rows(raw,'runtime')
    events=rows(raw,'events')
    sinks=rows(raw,'sink')
    gates=rows(raw,'gate') if enabled else []
    predictions=rows(raw,'prediction') if has_model else []
    for key in CHANNELS:
        same(rows(raw,key),[e['data'] for e in runtime if e['channel']==key],'mirror '+key)
    pos=0
    def take(channel):
        nonlocal pos
        item=runtime[pos]
        pos+=1
        need(item['ordinal']==pos and item['episode']==GAME and item['frame']==frame
             and item['channel']==channel,f'{name} line {pos} expected {channel}')
        return item['data']
    frame=0
    need(take('starts')['ids']==[31,52],'initial actors')
    active,counts,ranked,calls,targets,latest=({s:0 for s in ('h0','h1')} for _ in range(6))
    tickets,history,dispatch,closed,decisions,counters=[],[],[],[],[],[]
    visits={'h0':{},'h1':{}}
    error=0.
    def finish(why):
        old=active[seat]
        outcome={'entered':'completed','episode_end':'censored','native_deadline':'failed'}.get(why,'interrupted')
        receipt=take('actions')
        arrived=why=='entered'
        same(receipt,dict(episode=GAME,actor=seat,seq=old['seq'],previousSeq=old['previousSeq'],
             start=old['start'],issued=old['start'],end=frame,origin=old['origin'],target=old['goal'],
             legal=old['legal'],outcome=outcome,reason=why,requests=old['requests'],
             samples=frame-old['start']+int(why!='policy_change'),roomChanges=int(arrived),
             openPath=0,unreachable=0,lastRoom=old['goal'] if arrived else old['origin']),'closure')
        closed.append(dict(line=pos,seat=seat,seq=old['seq'],end=frame,reason=why))
        latest[seat]=receipt
        active[seat]=None

    def opened(legal,goal,previous):
        counts[seat]+=1
        item=dict(seat=seat,seq=counts[seat],origin=origin,goal=goal,legal=legal)
        same(take('execution'),item,'new execution')
        if active[seat]:
            finish('retry' if active[seat]['goal']==goal else 'reassigned')
        active[seat]=dict(item,start=frame,requests=0,previousSeq=previous)

    for frame,seat in SCHEDULE:
        side=int(seat[1])
        origin=90 if not side and layout=='empty' else 20 if layout=='arrive' and not side and frame>=2 else 10
        visits[seat][origin]=frame/60
        calls[seat]+=1
        call=calls[seat]
        if not side and frame==2 and layout in ('arrive','interrupt'):
            finish('entered' if layout=='arrive' else 'policy_change')
        same(take('enter'),dict(seat=seat,call=call,origin=origin),'enter')
        current=dict(game=GAME,seat=seat,frame=frame,call=call,origin=origin)
        if has_model:
            # The current result is still unknown. Build expected features only from previous returns.
            expect=list(reference(json.loads(bank[kind]),history+[current]))[-1]
            got=predictions[len(history)]
            need(near(got['x'],expect['x'])==0,'enter prefix')
            same([got[k] for k in ('game','frame','seat','call')],[current[k] for k in
                 ('game','frame','seat','call')],'intent identity')
            need(got['logits'].keys()==expect['logits'].keys(),'heads')
            error=max(error,near(got['h'],expect['h']),near([got['logits'][k] for k in expect['logits']],
                                                            list(expect['logits'].values())))
        goal=targets[seat]
        legal=domain(layout,origin)
        cached=bool(goal and goal!=origin and frame!=363)
        decision='Legacy'
        if cached and enabled:
            window=seat=='h0' and frame==2 and call==2
            trial=window and mode in ('trial','noKeep','noRank','busy','wrongTicket')
            prior=active[seat]['seq'] if active[seat] else 0
            expected=2 if mode=='wrongTicket' else 1
            match=bool(prior==expected and active[seat]['goal']==goal)
            can_keep=match and mode!='noKeep'
            can_rank=mode!='noRank' and goal in legal
            interrupted=mode=='busy' or not match
            if trial and can_keep and can_rank and not interrupted and has_model and 'renew' in expect['logits']:
                need(expect['x'][2:4]==[1,0] and expect['x'][8]==1,'previous selection')
                decision='Renew' if expect['logits']['renew']>=0 else 'Keep'
            same(gates[len(decisions)],dict(episode=GAME,frame=frame,call=call,seat=seat,cached=goal,prior=prior,
                 expectedPrior=expected,window=window,experiment=trial,canKeep=can_keep,canRank=can_rank,interrupted=interrupted,
                 decision=decision),'single cache gate')
            decisions.append(decision)

        result=dict(current,ranked=not cached or decision=='Renew',options=0,selected=None)
        if result['ranked']:
            if goal and frame==363:
                finish('native_deadline')
                visits[seat][goal]=frame/60
            previous=None if active[seat] else (latest[seat] or None)
            same(take('before'),dict(seat=seat,previous=previous),'previous receipt')
            before=pos
            prior=previous['seq'] if previous else None
            ranked[seat]+=1
            seq=counts[seat]+1
            wire=take('route_inputs')
            binding=sha(wire['wire'].encode())
            need(wire['binding']==binding,'wire hash')
            obj=json.loads(wire['wire'])
            same(obj['context'],dict(game=GAME,opening='hand',geometry=layout,seat=seat,frame=frame,call=ranked[seat],
                 seq=seq,origin=origin,legal=legal),'rank identity')
            packet=obj['packet']
            same([packet['version'],[r['id'] for r in packet['rows']]],['route-descriptor/1',legal],'legal order')
            values=[x['values'] for x in packet['rows']]
            rank=take('ranks')
            original=[]
            for room,x in zip(legal,values):
                vector,native=descriptor(layout,visits[seat],frame,origin,room,(31,52)[side])
                error=max(error,near(x,vector))
                original.append(native)
            error=max(error,near(rank['scores'],original))
            need(rank['room']==origin and rank['seat']==seat and rank['seq']==seq and rank['frame']==frame
                 and rank['id']==(31,52)[side] and rank['legal']==legal and rank['previousSeq']==prior
                 and rank['episode']==GAME and len(rank['scores'])==len(legal),'native rank')
            ordinal=len(tickets)
            p,c=events[2*ordinal:2*ordinal+2]
            ticket=dict(game=GAME,seat=seat,seq=seq,call=ranked[seat],frame=frame,binding=binding)
            for rec,k in ((p,'proposal'),(c,'choice')):
                same([rec['kind'],rec['game'],rec['tick'],rec['data']['ticket']],[k,GAME,frame,ticket],'ticket')
            mask=[True]*len(legal)
            same(p['data']['mask'],mask,'mask')
            sample=p['data']['sample']
            draw=head['unit']('sample',2*ordinal)
            scores,probs,best,_=head['forward'](weights,values,mask)
            index,_=head['pick'](probs,best,draw)
            error=max(error,near(sample['scores'],scores),near(sample['probabilities'],probs))
            same([sample['counter'],sample['draw'],sample['index']],[2*ordinal,draw,index],'sample')
            counters.append(2*ordinal)
            n=max(range(len(legal)),key=rank['scores'].__getitem__,default=-1)
            actual=legal[index] if legal else 0
            same(c['data'],dict(ticket=ticket,source='hot/1',n=ordinal+1,nIndex=n,original=legal[n] if legal else 0,
                                index=index,target=actual),'choice')
            need(rank['original']==c['data']['original'] and rank['pick']['actual']==actual,'ranked target')
            tickets.append(dict(seat=seat,before=before,seq=seq,previous=prior,goal=actual,call=ranked[seat],
                                index=index,counter=2*ordinal,draw=draw,binding=binding))
            result.update(options=len(legal),selected=values[index] if legal else None)
            goal=targets[seat]=actual or None
            if goal:
                opened(legal,goal,prior)
        same(take('return'),dict(seat=seat,call=call,target=goal),'actual return')
        history.append(dict(result,goal=goal))
        if goal:
            same(take('seek_enter'),dict(seat=seat,origin=origin,active=active[seat]['seq'] if active[seat] else 0,
                                        goal=goal),'seek')
            if not active[seat]:
                need(layout=='interrupt' and frame==2,'unexpected resume')
                opened(None,goal,None)
            task=active[seat]
            scope=dict(seat=seat,seq=task['seq'],goal=goal)
            need(task['goal']==goal,'current target')
            same(take('callback'),scope,'dispatch')
            dispatch.append(dict(scope,line=pos,frame=frame))
            same(sinks[len(dispatch)-1],dict(frame=frame,seat=seat,goal=goal),'actual sink invocation')
            same(take('callback_return'),scope,'callback return')
            same(take('seek_return'),scope,'dispatch accepted')
            task['requests']+=1

    for seat in ('h0','h1'):
        if active[seat]:
            finish('episode_end')
    same(take('closure'),dict(episode=GAME,end=363,sampled=363,counts=counts,lost=False,fallbacks=0),'closure count')
    take('senses')
    take('positions')
    need(pos==len(runtime) and len(dispatch)==len(sinks) and len(decisions)==len(gates)
         and len(predictions)==len(history)*int(has_model) and decisions.count('Renew')<=1
         and len(events)==2*len(tickets)+1 and events[-1]['kind']=='drained','incomplete coverage')
    focus=[g for g in gates if g['window']]
    return dict(layout=layout,model=kind,decision=focus[0]['decision'] if focus else None,
                logit=predictions[2]['logits'].get('renew') if has_model else None,
                targets=[h['goal'] for h in history if h['seat']=='h0'],counters=counters,
                dispatch=dispatch,closed=closed,tickets=tickets,maxError=error)


def verify(files,bank,weights):
    head=runpy.run_path(str(ROOT/'policy110/head.py'))
    reference=runpy.run_path(str(PORT/'check.py'))['reference']
    cases={**{'base-'+k:(k,'base','none') for k in LAYOUTS},**CASES}
    need(set(k.split('/')[0] for k in files)==set(cases),'matrix')
    verdicts={}
    def group(label):
        return {k.split('/',1)[1]:v for k,v in files.items() if k.startswith(label+'/')}
    for name,(layout,mode,kind) in cases.items():
        raw=group(name)
        v=audit_one(name,layout,mode,kind,raw,head,weights,bank,reference)
        base=group('base-'+layout)
        same_core=all(raw[k]==base[k] for k in CORE)
        need(same_core==(v['decision']!='Renew'),'unexpected behavioral drift '+name)
        # Prior route and peer dispatch are byte-identical up to and including the chosen enter.
        prefix=lambda g:g['runtime.jsonl'].splitlines()[:22]
        if v['decision']=='Renew':
            need(prefix(raw)==prefix(base) and v['tickets'][2]['previous'] is None and
                 v['closed'][0]['reason'] in ('retry','reassigned') and
                 v['tickets'][-1]['previous']==2,'causal boundary')
        verdicts[name]=dict(v,unchanged=same_core)
    need(verdicts['renew']['decision']=='Renew' and verdicts['keep']['decision']=='Keep' and
         verdicts['forced']['decision']=='Renew' and verdicts['fit']['decision'] in ('Keep','Renew'),'branch coverage')
    negative={}
    for tag,file,index,field,value in (
            ('old-ticket','events',4,('data','ticket','seq'),1),
            ('repeat-counter','events',4,('data','sample','counter'),2),
            ('wrong-draw','events',4,('data','sample','draw'),0.),
            ('stale-receipt','runtime',46,('data','previous','seq'),1),
            ('missing-dispatch','sink',2,('goal',),0),
            ('second-window','gate',2,('decision',),'Renew')):
        sample=group('renew')
        records=rows(sample,file)
        target=records[index]
        for key in field[:-1]:
            target=target[key]
        target[field[-1]]=value
        sample[file+'.jsonl']=b''.join(map(encode,records))
        try:
            audit_one('renew',*CASES['renew'],sample,head,weights,bank,reference)
        except ValueError as e:
            negative[tag]=str(e)
        else:
            raise ValueError('accepted '+tag)
    return dict(schema='intent-sandbox-evidence/1',status='PASS_BCL',engineStarts=0,updates=0,negative=negative,
                raw={k:sha(v) for k,v in files.items()},cases=verdicts)


def recheck(data,plan,bank,weights):
    with ZipFile(io.BytesIO(data)) as z:
        names=z.namelist()
        need(len(set(names))==len(names) and all(p.startswith('evidence/') and '..' not in p for p in names),
             'archive shape')
        files={k[9:]:z.read(k) for k in names}
    need(files.pop('plan.json')==encode(plan),'plan')
    expected=files.pop('receipt.json')
    actual=verify(files,bank,weights)
    need(expected==encode(actual),'receipt')
    return dict(status=actual['status'],receipt=sha(expected),plan=sha(encode(plan)),
                cases={k:[v['decision'],v['logit'],v['targets'],v['counters']] for k,v in actual['cases'].items()})
