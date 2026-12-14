"""Independent evaluation reader. No process launcher or training authorization."""
import json,math,sys
from pathlib import Path
from collections import Counter
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from contract import *

IDS=[31,52,88]
SEATS=('h0','h1')

def guard(event,args):
    if event.startswith(('subprocess.','ctypes.','socket.','os.spawn','os.exec','os.posix_spawn')) or event in (
        'os.system','os.kill','os.fork','os.mkdir','os.remove','os.rename','os.rmdir','os.chmod','os.truncate'
        ) or event=='open' and args[2] & (os.O_CREAT|os.O_TRUNC|os.O_APPEND|3):
        raise RuntimeError('read only')

def rows(f):
    b=f.read_bytes()
    need(b.endswith(b'\n'),'incomplete line')
    return [json.loads(x,object_pairs_hook=strict) for x in b.splitlines()]

def history(p):
    sys.path[:0]=[str(p/d) for d in ('source','policy110','policy113')]
    import head,admission
    base=p/'history'
    h=read(p/'historical.json')
    v=read(base/'update.json')
    a=read(base/'collection.json')
    cp=read(base/'state.json')
    need(h==dict(archives=PACKS,collection=PINS,update=UPDATE,model=MODEL,state=STATE,
         velocity=key(cp['velocity']),updates=0,priorSuffixImported=False) and
         pin(base/'spent119.json')==PINS['plan'] and pin(base/'update.json')==UPDATE and pin(base/'collection.json')==PINS['receipt'] and
         pin(base/'state.json')==STATE and pin(base/'model.json')==MODEL and
         pin(p/'probe109/policy.json')==head.OLD and cp['policy']==MODEL==v['model'] and
         cp['seed']==110 and cp['step']==10 and v['checkpoint']==STATE and not v['activeAuthorization']
         and a['behaviorPlan']==PINS['plan'] and a['freeze']==PINS['freeze'] and a['record']==PINS['episode']
         and a['plan']==PINS['jobs'] and not a['authorized'] and not admission.AUTHORIZED,'real parent')
    w=key(cp)
    model=head.restore(cp,STATE)['model']
    need(key(cp)==w==STATE and key(model)==MODEL and pin(base/'state.json')==w,'read-only import')
    return model

def sample_check(r,j,counter,model,ticket,values,mask,legal):
    import head
    need(set(r)==set('ticket policy maskHash counter draw legacy index target probability evaluation'.split()),'model output')
    draw=(int(sha(f"pair-eval/1/120/{j['pair']}/{counter}".encode())[:13],16)+.5)/(1<<52)
    need(type(r['counter']) is int and r['counter']==counter and r['draw']==draw and
         r['ticket']==ticket and r['policy']==MODEL and r['maskHash']==sha(encode(mask).rstrip()),'evaluation stream')
    scores,probs,best,_=head.forward(model,values,mask)
    idx,chance=head.pick(probs,best,draw)
    ev=r['evaluation']
    need(set(ev)==set('scores probabilities greedy index probability'.split()) and
         ev['greedy']==best and type(r['index']) is int and ev['index']==r['index']==idx and
         r['target']==(legal[idx] if idx>=0 else 0),'sample index')
    legacy=[head.linear(model['base'],x) for x in values]
    need(r['legacy']==max(range(len(legacy)),key=legacy.__getitem__,default=-1),'legacy diagnostic')
    def diff(x,y):
        need(len(x)==len(y) and all(type(v) in (int,float) and math.isfinite(v) for v in y),'numeric rows')
        return max([abs(a-b) for a,b in zip(x,y)]+[0])
    err=[diff(scores,ev['scores']),diff(probs+[chance,chance],ev['probabilities']+[ev['probability'],r['probability']])]
    need(max(err)<=2e-12,'numeric tolerance')
    return idx,err

def validate_choice(j,model,i,envelope,rank,proposal,choice,at,seq,call,seat,origin):
    import head
    need(set(envelope)=={'wire','binding'} and sha(envelope['wire'].encode())==envelope['binding'],'wire digest')
    wire=json.loads(envelope['wire'],object_pairs_hook=strict)
    need(set(wire)=={'context','packet'},'wire fields')
    c,packet=wire['context'],wire['packet']
    legal=rank['legal']
    need(legal==[h for h in (19,40,71,85,101,121) if h!=origin] and origin in (19,40,71,85,101,121),'fixture legal order')
    expected=dict(game=j['episode'],opening=j['opening'],geometry=j['geometry'],frame=at,seat=seat,
                  seq=seq,call=call,origin=origin,legal=legal)
    need(encode(c)==encode(expected) and set(packet)=={'version','rows'} and packet['version']=='route-descriptor/1'
         and [r['id'] for r in packet['rows']]==legal and all(set(r)=={'id','values'} for r in packet['rows']),'input fields')
    values=[r['values'] for r in packet['rows']]
    mask=[True]*len(legal)
    head.validate_input(values,mask)
    ticket=dict(game=j['episode'],seat=seat,seq=seq,call=call,frame=at,binding=envelope['binding'])
    need(set(proposal)=={'ticket','mask','sample'} and encode(proposal['ticket'])==encode(ticket) and
         encode(proposal['mask'])==encode(mask),'choice ticket')
    # The evaluator only checks the recorded native maximum. It never implements the N scorer.
    scores=rank['scores']
    need(len(scores)==len(legal) and all(math.isfinite(x) for x in scores),'rank domain')
    n=scores.index(max(scores))
    need(rank['id']==IDS[int(seat[1])] and rank['room']==origin and rank['original']==legal[n] and
         rank['seat']==seat and rank['seq']==seq and rank['frame']==at and rank['episode']==j['episode'],'N rank')
    if j['arm']=='N':
        need(proposal['sample'] is None and rank['pick']['status'] in ('sham','peer','restored','prefix','missing','ambiguous'),'N isolation')
        idx,err=n,[0,0]
    else:
        need(j['arm']=='L' and rank['pick']['status']=='external' and proposal['sample'] is not None,'L isolation')
        idx,err=sample_check(proposal['sample'],j,i,model,ticket,values,mask,legal)
    target=legal[idx]
    need(encode(choice)==encode(dict(ticket=ticket,source=j['source'],n=i+1,nIndex=n,original=legal[n],
         index=idx,target=target)) and rank['pick']['actual']==target,'actual source')
    return dict(seat=seat,seq=seq,frame=at,call=call,origin=origin,legal=legal,values=values,mask=mask,nScores=scores,
        native=legal[n],actual=target,source=j['source'],ticket=ticket,counter=i if j['arm']=='L' else None,
        sample=proposal['sample'],error=err)

def runtime(j,raw,events,proof,model):
    game=j['episode']
    final=proof['verdict']['ticks']
    actions=proof['requests']
    need(raw[0]['channel']=='starts' and raw[0]['data']==dict(episode=game,ids=IDS[:2],
         initial=[[0,14200,0,71,1],[0,14200,0,71,1],[0,8000,0,40,1]]),'runtime start')
    need([x['channel'] for x in raw[-3:]]==['closure','senses','positions'] and
         all(r['ordinal']==i and r['episode']==game and 0<=r['frame']<=final and
             (i==1 or r['frame']>=raw[i-2]['frame']) for i,r in enumerate(raw,1)),'journal order')
    clocks=Counter()
    fresh=Counter()
    count=Counter()
    last={}
    active={}
    closed={}
    executions={}
    records=[]
    returns=[]
    dispatch=[]
    current=None
    pending=None
    resume=None
    resume_count=0
    def line(k,name):
        need(0<k<=len(raw) and raw[k-1]['channel']==name,'missing '+name)
        return raw[k-1]['data']
    for pos,row in enumerate(raw[1:-3],2):
        t,k,d=row['frame'],row['channel'],row['data']
        seat=d.get('seat',d.get('actor'))
        if seat:need(seat in SEATS and (seat!='h0' or t<7),'seat or posthumous')
        if k=='enter':
            need(current is None and resume is None and pending is None,'overlapping returns')
            clocks[seat]+=1
            need(d['call']==clocks[seat],'call number')
            current=(seat,t,d['origin'])
        elif k=='before':
            need(current and current[:2]==(seat,t) and line(pos-1,'enter')['seat']==seat,'before scope')
            prev=d['previous']
            prior=(seat,count[seat])
            need(prev==(closed.get(prior) if seat not in active else None),'personal feedback')
            if prev:
                x=executions[prior]
                need(x['received'] is None and x['close']<pos,'duplicate delivery')
                x['received']=pos
            line(pos+1,'route_inputs')
        elif k=='route_inputs':
            seat,at,origin=current
            need(at==t and pos>1 and line(pos-1,'before')['seat']==seat,'request order')
            rank=line(pos+1,'ranks')
            prior=line(pos-1,'before')['previous']
            need(rank['previousSeq']==(prior['seq'] if prior else None),'previous seq')
            i=len(records)
            fresh[seat]+=1
            a=actions[i]
            need((a['seat'],a['frame'],a['seq'])==(seat,t,count[seat]+1),'ordered request')
            item=validate_choice(j,model,i,d,rank,events[a['proposal']-1]['data'],events[a['choice']-1]['data'],
                                 t,a['seq'],fresh[seat],seat,origin)
            item.update(input=pos,rank=pos+1,proposal=a['proposal'],choice=a['choice'],previous=rank['previousSeq'])
            records.append(item)
            last[seat]=pending=item
        elif k=='ranks':
            need(pending and pending['rank']==pos and t==pending['frame'],'unexpected rank')
            line(pos+1,'execution')
        elif k=='execution':
            cache=d['legal'] is None
            item=last[seat]
            if cache:
                need(resume==(seat,t,item['actual']) and seat not in active,'cache resume')
                resume_count+=1
            else:
                need(pending is item and d['legal']==item['legal'] and d['origin']==item['origin'] and
                     t==item['frame'] and d['seq']==item['seq'],'execution ticket')
            count[seat]+=1
            need(d['seq']==count[seat] and d['goal']==item['actual'],'wrong dispatch target')
            x=dict(seat=seat,seq=d['seq'],start=t,origin=d['origin'],goal=d['goal'],cache=cache,source=item['input'],
                   open=pos,callbacks=[],close=None,received=None)
            executions[seat,d['seq']]=x
            active[seat]=x
            if not cache:item['execution']=x
        elif k=='return':
            need(current and current[:2]==(seat,t) and d['call']==clocks[seat] and
                 d['target']==last[seat]['actual'],'returned target')
            if pending:
                need('execution' in pending and pending['seat']==seat,'return before execution')
                pending['returned']=pos
            returns.append((t,dict(slot=int(seat[1]),origin=current[2],target=d['target'])))
            current=pending=None
        elif k=='seek_enter':
            need(current is None and resume is None and d['goal']==last[seat]['actual'] and
                 d['active']==active.get(seat,{}).get('seq',0),'seek')
            resume=(seat,t,d['goal'])
        elif k=='callback':
            x=active[seat]
            need(resume==(seat,t,x['goal']) and d==dict(seat=seat,seq=x['seq'],goal=x['goal']) and
                 d==line(pos+1,'callback_return')==line(pos+2,'seek_return') and raw[pos+1]['frame']==t,'callback')
            x['callbacks'].append(pos)
            dispatch.append((t,dict(slot=int(seat[1]),goal=d['goal'])))
            resume=None
        elif k in ('callback_return','seek_return'):
            need(d==line(pos-(1 if k=='callback_return' else 2),'callback'),'unbound return')
        elif k=='actions':
            k2=(seat,d['seq'])
            x=executions[k2]
            cb=x['callbacks']
            need(k2 not in closed and d['episode']==game and d['end']==t and d['start']==x['start'] and
                 d['issued']==(raw[cb[0]-1]['frame'] if cb else None) and d['requests']==len(cb) and
                 d['origin']==x['origin'] and d['target']==x['goal'] and d['legal']==(None if x['cache'] else line(x['open']-1,'ranks')['legal'])
                 and d['previousSeq']==(None if x['cache'] else line(x['open']-1,'ranks')['previousSeq']),'closure')
            closed[k2]=d
            x.update(close=pos,end=t,outcome=d['outcome'],reason=d['reason'])
            if active.get(seat) is x:del active[seat]
            else:need(active[seat]['start']==t and d['reason'] in ('retry','reassigned'),'same-frame replacement')
        else:raise ValueError('unexpected journal row')
    need(not active and current is pending is resume is None and len(executions)==len(closed) and
         len(actions)==len(records) and raw[-3]['data']==dict(episode=game,end=final,sampled=final,counts={s:count[s] for s in SEATS},
         lost=False,fallbacks=0),'runtime completeness')
    need([(x['tick'],x['data']) for x in events if x['kind']=='returned']==returns and
         [(x['tick'],x['data']) for x in events if x['kind']=='dispatched']==dispatch,'driver callback')
    for x in records:
        e=x['execution']
        x['valid']=len(x['legal'])>1 and bool(e['callbacks']) and e['outcome']!='censored'
    return records,list(executions.values()),dict(choose=sum(clocks.values()),new=len(records),cache=sum(clocks.values())-len(records),
        executions=len(executions),resumed=resume_count,dispatched=sum(bool(x['callbacks']) for x in executions.values()),
        freshIssued=sum(bool(x['execution']['callbacks']) for x in records),callbackRows=len(dispatch),closed=len(closed),
        feedback=sum(x['received'] is not None for x in executions.values()),
        freshFeedback=sum(x['execution']['received'] is not None for x in records),valid=sum(x['valid'] for x in records),
        draws=len(records) if j['arm']=='L' else 0)

def read_arm(p,j):
    f=p/j['episode']
    need(pin(f/'job.json')==key(j),'job identity')
    need(read(f/(j['episode']+'.registration'))==dict(game=j['episode'],opening=j['opening'],geometry=j['geometry']),'registration')
    learned=j['arm']=='L'
    need((f/'model.json').is_file()==learned and (f/'original.json').is_file()==learned and
         (not learned or pin(f/'model.json')==MODEL and pin(f/'original.json')==pin(p/'probe109/policy.json')),'model identity')
    raw=[]
    if j['arm']!='bare':
        raw=rows(f/'runtime.jsonl')
        for name in ('starts','actions','closure','senses','positions','ranks','route_inputs'):
            expected=[x['data'] for x in raw if x['channel']==name]
            side=f/(name+'.jsonl')
            need(rows(side)==expected if expected else not side.exists(),'sidecar '+name)
    return dict(job=j,raw=raw,events=rows(f/'events.jsonl'),exit=read(f/'exit.json'))

def arm(p,expected,journal,model):
    import life
    events,raw,z,j=[journal[k] for k in ('events','raw','exit','job')]
    game=j['episode']
    need(encode(j)==encode(expected) and z['job']==key(expected) and z['exit']==0 and z['ordinal']==j['ordinal']
         and 0<z['start']<z['end'] and z['pid']>0,'paired identity')
    kinds=[x['kind'] for x in events]
    need(kinds[:4]==['boot','binding','stage','life_start'] and kinds[-2:]==['life_endpoint','done'] and
         all(kinds.count(k)==1 for k in kinds[:4]+kinds[-2:]) and
         all(k in ('boot','binding','stage','life_start','life_end','life_request','proposal','choice','returned',
                   'dispatched','life_motion','life_sample','life_endpoint','done') for k in kinds),'first endpoint or truncation')
    need(all(x['game']==game and x['pid']==z['pid'] and x['tick']==x['worlds'] and
             (not i or x['tick']>=events[i-1]['tick']) for i,x in enumerate(events)),'event clock')
    need(events[0]['data']==dict(jobHash=key(j),fixture=True,arm=j['arm'],assembly=read(p/'build.json')['binary'])
         and events[1]['data']==dict(source=j['source'],model=j['model'],stream=j['stream']),'boot version')
    need(events[2]['data']==dict(ids=IDS,rooms=[71,71,40],round=0,physics=0,**{'global':0}),'opening')
    proof=life.inspect(events,game,z['pid'],IDS,RULE)
    verdict=proof['verdict']
    terminal=verdict['ticks']
    calls=proof['requests']
    need(events[-1]['tick']==terminal and events[-1]['data']==dict(jobHash=key(j),requests=len(calls),
        modelCalls=len(calls) if j['arm']=='L' else 0,trainable=False),'tail')
    motion={x['tick']:x['data']['positions'] for x in events if x['kind']=='life_motion'}
    need([x['hull'] for x in motion[0]]==[71,71,40],'initial motion')
    trace=[dict(tick=x['tick'],kind=x['kind'],**x['data']) for x in events if x['kind'] in ('returned','dispatched')]
    # Verify the synthetic environment independently of the reported winner and end tick.
    silent=j['pair']=='zero'
    timeline=[(x['tick'],x['slot']) for x in trace if x['kind']=='returned']
    need(timeline==([] if silent else [(1,0),(1,1),(2,0),(2,1),(3,0),(3,1),(4,0),(4,1),(8,1)]),'ordered calls')
    sent=[x for x in trace if x['kind']=='dispatched']
    need([(x['tick'],x['slot']) for x in sent]==[v for v in timeline if v!=(4,1)],'actual seeks')
    arrival=71 if silent else sent[0]['goal']
    hit=not silent and (j['pair']=='both' or arrival==(85 if j['pair']=='beta' else 40))
    need(terminal==(30 if hit else 60) and verdict['win'] is hit,'fixture first stop')
    deaths=[(d['key']['slot'],d['key']['tick']) for d in proof['deaths']]
    need(deaths==([] if silent else [(0,7)])+([] if hit else [(2,45)]),'individual endpoints')
    for t,positions in motion.items():
        loc=[arrival if t>=3 else 71,71,85 if t>=20 and j['pair']=='beta' else 40]
        need(positions==[dict(id=uid,x=loc[i]*200,y=0,hull=loc[i],path=0) for i,uid in enumerate(IDS)
                         if not any(i==a and t>=at for a,at in deaths)],'physical fixture step')
    if j['arm']=='bare':
        need(not calls and not raw,'observation control')
        return dict(pid=z['pid'],trace=trace,verdict=verdict)
    route,executions,stats=runtime(j,raw,events,proof,model)
    need((not silent and len(route)==7 or silent and not route) and
         all(x['origin']==next(y['hull'] for y in motion[x['frame']] if y['id']==IDS[int(x['seat'][1])]) for x in route),
         'decision origin')
    if not silent:
        need(stats==dict(choose=9,new=7,cache=2,executions=8,resumed=1,dispatched=7,freshIssued=6,
             callbackRows=8,closed=8,feedback=4,freshFeedback=3,valid=6,draws=7 if j['arm']=='L' else 0),
             'independent fixture counts')
        retired=route[2]['execution']
        new=route[4]['execution']
        need(retired['end']==new['start']==4 and new['open']<retired['close']<route[4]['returned'] and
             retired['reason'] in ('retry','reassigned') and route[4]['previous'] is None and
             route[0]['execution']['goal']==arrival and route[0]['execution']['received'] and
             route[-1]['frame']==8 and route[-1]['seat']=='h1','same-frame replacement or survivor')
    # Everything observable before the first ticket, excluding episode, policy and process identifiers.
    start=dict(stage=events[2]['data'],motion=events[4]['data'],sample=events[5]['data'],starts=raw[0]['data']['initial'])
    need(events[4]['kind']=='life_motion' and events[5]['kind']=='life_sample' and events[5]['tick']==0,'common start')
    return dict(openingPrefix=start,schema='route-evaluation-only/1',episode=game,source=SCOPE,trainable=False,authorized=False,
        pair=j['pair'],scenario=j['scenario'],arm=j['arm'],policy=j['source'],ordinal=j['ordinal'],job=key(j),
        pid=z['pid'],result='win' if verdict['win'] else 'loss',ticks=terminal,verdict=verdict,
        deaths=proof['deaths'],stats=stats,trace=trace,requests=route,executions=executions,
        raw=key(raw),events=key(events))

def prefix(n,l):
    # Compare the two actual prefixes. Remove only run-specific identifiers, never sort candidates.
    a,b=n['requests'],l['requests']
    common=[]
    need(n['scenario']==l['scenario'] and n['pair']==l['pair'],'opening mismatch')
    need(encode(n['openingPrefix'])==encode(l['openingPrefix']),'common starting state')
    for x,y in zip(a,b):
        def before(q):
            return {k:q[k] for k in ('seat','frame','seq','call','origin','legal','values','mask','native','nScores','previous')}
        if encode(before(x))!=encode(before(y)):
            return dict(common=common,stop='input',index=len(common))
        if x['actual']!=y['actual']:
            def evidence(q):
                ex=q['execution']
                return dict(actual=q['actual'],source=q['source'],input=q['input'],proposal=q['proposal'],choice=q['choice'],
                     rank=q['rank'],returned=q['returned'],opened=ex['open'],callback=next(iter(ex['callbacks']),None),
                     close=ex['close'],received=ex['received'])
            def prior(record,q):
                return [v for v in record['trace'] if v['tick']<q['frame']]
            if prior(n,x)!=prior(l,y):return dict(common=common,stop='trace',index=len(common))
            return dict(common=common,stop='selection',index=len(common),request=before(x),
                        opening=n['scenario'],initial=key(n['openingPrefix']),priorTrace=prior(n,x),N=evidence(x),L=evidence(y))
        common.append(dict(input=key(before(x)),target=x['actual']))
    return dict(common=common,stop='length' if len(a)!=len(b) else 'equal',index=len(common))

def compare(plan,records):
    """Only validated records may enter. Missing/invalid slots remain in the registered denominator."""
    jobs=plan['jobs']
    need(len(records)==len(jobs),'slot count')
    pairs=[]
    buckets=dict(bothWin=0,bothLose=0,LOnly=0,NOnly=0,incomplete=0)
    openings={}
    for i in range(0,len(jobs)-1,2):
        a,b=jobs[i:i+2]
        need(a['pair']==b['pair'] and a['scenario']==b['scenario'] and {a['arm'],b['arm']}=={'N','L'},'pair registration')
        items={}
        for j,r in zip((a,b),records[i:i+2]):
            good=(r and r.get('job')==key(j) and r['episode']==j['episode'] and r['ordinal']==j['ordinal'] and
                  r['arm']==j['arm'] and r['scenario']==j['scenario'] and r['pair']==j['pair'] and
                  r['verdict']['complete'] and r['result']==('win' if r['verdict']['win'] else 'loss'))
            items[j['arm']]=r if good else None
        n,l=items['N'],items['L']
        name='incomplete'
        entry=dict(pair=a['pair'],opening=a['opening'],scenario=a['scenario'],order=a['arm']+b['arm'],delta=None)
        for side,r in items.items():
            entry[side]=dict(result='incomplete') if not r else dict(result=r['result'],ticks=r['ticks'],stats=r['stats'])
        if n and l:
            wins=(n['result']=='win',l['result']=='win')
            name={(True,True):'bothWin',(True,False):'NOnly',(False,True):'LOnly',(False,False):'bothLose'}[wins]
            entry.update(delta=int(wins[1])-int(wins[0]),prefix=prefix(n,l))
        buckets[name]+=1
        entry['outcome']=name
        pairs.append(entry)
        opening=openings.setdefault(a['opening'],dict(planned=0,complete=0,N=0,L=0))
        opening['planned']+=1
        if n and l:
            opening['complete']+=1
            for k in ('N','L'):opening[k]+=int(items[k]['result']=='win')
    complete=len(pairs)-buckets['incomplete']
    return dict(pairs=pairs,counts=buckets,planned=len(pairs),complete=complete,openings=openings,
                direction='L-N',difference=None if not complete else (buckets['LOnly']-buckets['NOnly'])/complete)

def products(p,plan,journals):
    model=history(p)
    import admission
    jobs=plan['jobs']
    need(len(journals)==len(jobs),'missing jobs')
    exit_rows=[x['exit'] for x in journals]
    need(len(set(x['pid'] for x in exit_rows))==len(jobs) and
         all(a['end']<b['start'] for a,b in zip(exit_rows,exit_rows[1:])),'fresh processes in order')
    records=[arm(p,j,x,model) for j,x in zip(jobs,journals)]
    bare=records[-1]
    need(jobs[-1]['arm']=='bare' and bare['trace']==records[0]['trace'] and
         bare['verdict']['win']==records[0]['verdict']['win'] and bare['verdict']['ticks']==records[0]['ticks'],'N observer')
    pairs=compare(plan,records)
    need(pairs['complete']==4 and pairs['pairs'][2]['N']['stats']['new']==pairs['pairs'][2]['L']['stats']['new']==0 and
         any(q['prefix']['stop']=='selection' and q['prefix']['N']['callback'] and q['prefix']['L']['callback'] and
             q['delta'] and q['N']['ticks']!=q['L']['ticks'] for q in pairs['pairs']),'paired coverage')
    files={}
    for j,r in zip(jobs,records):
        if j['arm']=='bare':continue
        receipt=dict(schema='evaluation-receipt/1',episode=r['episode'],record=key(r),status='FIXTURE_ONLY',
                     trainingEligible=False,authorized=False,updates=0,result=r['result'],ticks=r['ticks'])
        try:admission.admit(r,receipt)
        except ValueError as exc:need(str(exc)=='fixture isolation','training rejection')
        else:raise ValueError('evaluation admitted to training')
        for name,obj in (('detail',r),('receipt',receipt)):files[j['episode']+'/'+name+'.json']=obj
    files['control.json']=bare
    files['pairs.json']=pairs
    return files,records

def diagnostics(p,plan,journals,records):
    """Pure negative tests, reused by the read-only auditor. No candidate issuance."""
    from copy import deepcopy
    failures={}
    def reject(label,fn,reason):
        try:fn()
        except ValueError as e:
            need(str(e)==reason,'unexpected rejection '+label+' '+str(e))
            failures[label]=reason
        else:raise ValueError('accepted '+label)
    for label,bad,reason in [
        ('training grant',dict(plan,training=[MODEL]),'permissions'),
        ('native grant',dict(plan,native=[key(plan)]),'permissions'),
        ('spent 119',read(p/'history/spent119.json'),'not an evaluation plan')]:
        reject(label,lambda:gate(bad,plan),reason)
    for name,change in [('unapproved',dict(episode='other')),('training stream',dict(stream=dict(domain='sample',seed=110,start=212))),
                        ('wrong weights',dict(model=STATE)),('mixed arms',dict(arm='N',source='native-route-v6'))]:
        bad=deepcopy(plan)
        bad['jobs'][1].update(change)
        reject(name,lambda:gate(bad,plan),'frozen pairing')
    model=history(p)
    def mutation(name,change,reason):
        data=deepcopy(journals[1])
        change(data)
        reject(name,lambda:arm(p,plan['jobs'][1],data,model),reason)
    def reseal(x):
        x['job'].update(arm='N',source='native-route-v6',stream=None,model=None)
        x['exit']['job']=x['events'][0]['data']['jobHash']=key(x['job'])
        x['events'][0]['data']['arm']='N'
    def leak(x):
        env=x['raw'][3]['data']
        obj=json.loads(env['wire'])
        obj['packet']['rows'][0]['winner']=True
        env['wire']=encode(obj).decode().strip()
        env['binding']=sha(env['wire'].encode())
        for k in [x['events'][7]['data'],x['events'][8]['data'],x['events'][7]['data']['sample']]:
            k['ticket']['binding']=env['binding']
    mutation('rehashed arm',reseal,'paired identity')
    mutation('future input',leak,'input fields')
    mutation('wrong version',lambda x:x['events'][1]['data'].update(model=STATE),'boot version')
    mutation('wrong opening',lambda x:x['events'][2]['data'].update(rooms=[71,40,40]),'opening')
    mutation('mixed draw',lambda x:x['events'][7]['data']['sample'].update(counter=229),'evaluation stream')
    mutation('shadow as execution',lambda x:x['raw'][5]['data'].update(goal=x['raw'][4]['data']['original']),'wrong dispatch target')
    mutation('truncated',lambda x:x['events'].pop(),'first endpoint or truncation')
    mutation('foreign receipt',lambda x:x['raw'][37]['data']['previous'].update(actor='h1'),'personal feedback')
    # Missing or displaced arms must not be re-paired or scored as defeats.
    for label,value in (('missing',None),('misaligned',records[3]),('partial',dict(records[1],verdict={'complete':False}))):
        changed=records.copy()
        changed[1]=value
        table=compare(plan,changed)
        need(table['planned']==4 and table['complete']==3 and table['counts']['incomplete']==1 and
             table['pairs'][0]['delta'] is None and table['pairs'][0]['L']['result']=='incomplete','unscorable pair')
        failures[label]='incomplete, no delta'
    return failures

def unique(keys):
    need(len(keys)==len(set(keys)),'duplicate acceptance')

def assess(p):
    plan=schedule(p)
    gate(read(p/'plan.json'),plan)
    build=read(p/'build.json')
    need(build['source']==hashes(p/'source') and build['native']==[] and not build['engine'] and
         build['beforeAdapter']['HunterPatrol']==DDA and pin(p/'source/route-v6.json')==WEIGHTS and
         all(pin(p/'source'/(k+'.cs'))==v for k,v in build['beforeAdapter'].items() if k!='ChoiceBridge'),'compiled route sources')
    freeze=read(p/'freeze.json')
    need(freeze['plan']==key(plan) and freeze['build']==pin(p/'build.json') and freeze['native']==[] and
         freeze['jobs']==[key(x) for x in plan['jobs']] and freeze['updates']==0,'release')
    for k,h in freeze['files'].items():need(pin(p/k)==h,k)
    unique(freeze['jobs'])
    need({x.name for x in p.glob('fixture-*')}=={j['episode'] for j in plan['jobs']},'unknown arm directory')
    need(read(p/'spent.json')==dict(freeze=pin(p/'freeze.json'),attempts=1),'one batch')
    journals=[read_arm(p,j) for j in plan['jobs']]
    files,records=products(p,plan,journals)
    negative=diagnostics(p,plan,journals,records)
    try:unique(freeze['jobs']+[freeze['jobs'][0]])
    except ValueError as exc:negative['duplicate receipt']=str(exc)
    else:raise ValueError('duplicate accepted')
    need(len(negative)==19,'negative ledger')
    files['negative.json']=negative
    new=[q for r in records[:-1] for q in r['requests']]
    metrics={side:{k:sum(x['stats'][k] for x in records[:-1] if x['arm']==side)
                       for k in records[0]['stats']} for side in ('N','L')}
    receipt=dict(schema='paired-evaluation-receipt/1',status='OFFLINE_ONLY',freeze=pin(p/'freeze.json'),
        plan=key(plan),files={k:key(v) for k,v in files.items()},raw={j['episode']:hashes_before(p/j['episode']) for j in plan['jobs']},
        evaluation=metrics,counts=files['pairs.json']['counts'],opening=files['pairs.json']['openings'],
        difference=files['pairs.json']['difference'],direction='L-N',matchedNObserver=True,
        errors=[max(q['error'][i] for q in new) for i in (0,1)],native=[],authorized=False,updates=0,
        trainingEligible=False,source=SCOPE,engineStarts=0,developmentChildren=2,formalChildren=len(records),
        mutationCases=len(negative),trainAdmissionDenials=len(records)-1,
        exclusiveReceiptCase=1,budget=2+len(records)+len(negative)+len(records)-1+1)
    dev=read(p/'development.json')
    need(len(dev['children'])==2 and not {d['pid'] for d in dev['children']}.intersection(r['pid'] for r in records),
         'development separation')
    need(receipt['budget']<=40 and receipt['formalChildren']+2<=12,'caps')
    return files,receipt

def hashes_before(folder):
    return {k:h for k,h in hashes(folder).items() if k not in ('receipt.json','detail.json')}

def check(p):
    files,receipt=assess(p)
    for k,v in files.items():need((p/k).read_bytes()==encode(v),'detached mismatch '+k)
    need((p/'receipt.json').read_bytes()==encode(receipt),'receipt difference')
    return receipt

if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__ and len(sys.argv)==1,'read only')
    sys.addaudithook(guard)
    sys.stdout.buffer.write(encode(check(HERE.parent)))
