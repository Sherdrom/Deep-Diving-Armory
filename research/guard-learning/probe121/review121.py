"""Read either captured arm or the complete pair, never a simulator, launcher or update."""
import sys,math,struct
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from gate121 import *
import journal,life,judge107
from journal import rows

def one(ev,k):
    v,=[x['data'] for x in ev if x['kind']==k]
    return v

def tail(folder,game,pid,fixture):
    ev,raw=[rows(folder/x) for x in ('events.jsonl','runtime.jsonl')]
    kinds=[x['kind'] for x in ev]
    phases=['boot','binding']+([] if fixture else ['content','ready','load','loaded'])+[
        'graph','stage','life_start','life_endpoint','clear','done']
    need(kinds[:2]==phases[:2] and kinds[-2:]==phases[-2:] and [k for k in kinds if k in phases]==phases
        and 'fault' not in kinds and not any(k in kinds for k in ('endpoint','neural','death','sample','motion')),'phases')
    boot,b,end,c,z=[one(ev,k) for k in ('boot','binding','life_endpoint','clear','done')]
    first=0 if fixture else kinds.index('load')
    need((boot.get('fixture') is True if fixture else 'fixture' not in boot) and
         all(e['pid']==pid and e['game']==('' if i<first else game) for i,e in enumerate(ev)) and
         all(all(x[k]<=y[k] for k in ('wall','worlds','tick')) for x,y in zip(ev,ev[1:])),'identity or clock')
    need(b['episode']==game and b['arm'] in ('N','L') and b['cursor']==0 and
         (b['permit']!=PERMIT if fixture else b['permit']==PERMIT and b['plan']==PLAN and game==PAIR+'-'+b['arm'])
         and all(e['tick']==e['worlds']==0 for e in ev[:2]),'binding')
    if fixture:need(c=={'fixture':True},'test cleanup')
    else:
        need(not any(c[k] for k in 'entities items characters subs level bodies coroutines events seats errors started peer clients'.split()),'clear')
    tick=ev[-1]['tick']
    n=kinds.count('choice')
    need(end['terminal'] is True and tick==ev[-2]['tick']==ev[kinds.index('life_endpoint')]['tick'] and
         0<tick<=5400 and end['decisions']==n==kinds.count('proposal')==kinds.count('life_request') and
         z==dict(episode=game,arm=b['arm'],plan=b['plan'],permit=b['permit'],requests=n,
             cursor=n if b['arm']=='L' else 0,worlds=ev[-1]['worlds'],elapsed=z['elapsed'],dev=False,updates=0,authorized=False)
         and z['worlds']==tick+ev[kinds.index('stage')]['worlds'],'managed tail')
    need([x['channel'] for x in raw[-3:]]==['closure','senses','positions'] and
         all(x['episode']==game and x['ordinal']==i for i,x in enumerate(raw,1)) and
         raw[-3]['data']['end']==raw[-3]['data']['sampled']==tick and
         not raw[-3]['data']['lost'] and not raw[-3]['data']['fallbacks'],'runtime tail')
    return dict(events=pin(folder/'events.jsonl'),runtime=pin(folder/'runtime.jsonl'),boot=boot['entry'],
        clear=len(ev)-1,done=len(ev),end=tick,cursor=z['cursor'],rows=len(raw),binding=key(b))

def score_check(graph,ids,weights):
    # Reconstruct ordered reachability from observed topology, independent of captured legal rows.
    rooms=graph['ids']
    links=graph['links']
    need(rooms==sorted(set(rooms)) and len(rooms)==len(links) and graph['weights']==WEIGHTS and
        all(row==sorted(set(row)) and all(0<=x<len(rooms) and x!=i and i in links[x] for x in row)
            for i,row in enumerate(links)),'room graph')
    def distances(origin):
        here=rooms.index(origin)
        dist={here:0}
        for n in range(6):
            for a in [k for k,v in dist.items() if v==n]:
                for b in links[a]:dist.setdefault(b,n+1)
        return {r:dist[i] for i,r in enumerate(rooms) if links[i] and dist.get(i,0)>0}
    def f32(v):return struct.unpack('f',struct.pack('f',v))[0]
    w=list(map(f32,weights))
    def evaluate(r):
        dist=distances(r['origin'])
        salt=ids[int(r['seat'][1])]
        errors=[]
        for target,values,recorded in zip(r['legal'],r['values'],r['nScores']):
            i=rooms.index(target)
            degree=min(len(links[i]),5)
            hops=dist[target]
            need(values[3]==1/hops and values[5]==degree/5,'map features')
            u=((i+1)*2654435761 ^ salt*2246822519)&0xffffffff
            tie=(((u^(u>>16))*3266489917)&0xffff)*1e-10
            score=sum(w[k]*values[k] for k in range(3))+f32(w[3]/hops)+w[4]*values[4]+f32(w[5]*degree)/5+tie
            errors.append(abs(recorded-score))
        need(max(errors,default=0)<=2e-12,'native score '+str(max(errors,default=0)))
        return max(errors,default=0)
    return lambda origin:list(distances(origin)),evaluate

def endpoint(ev,job,proof):
    v=proof['verdict']
    stage=one(ev,'stage')
    ids=stage['ids']
    polls=[]
    closed={}
    motion={}
    raw=refs=0
    for line,e in enumerate(ev,1):
        k,d,t=e['kind'],e['data'],e['tick']
        if k=='life_motion':
            motion[t]=(line,{x['id']:x for x in d['positions']})
        if k=='life_end':closed[d['key']['id']]=(line,d['state'])
        if k!='life_sample':continue
        states={}
        for x in d['raw']:
            fields=dict(z.split('=',1) for z in x.split()[1:])
            a=fields['id']
            need(int(a) in ids and int(a) not in closed and fields['dead']==fields['removed']=='False' and
                 all(0<=int(fields[f])<=65535 for f in ('hull','lastattacker')),'actor')
            states[a]=dict(dead=False,down=fields['down']=='True',lastattacker=int(fields['lastattacker']),hull=int(fields['hull']))
            raw+=1
        for a,(ln,s) in closed.items():
            row=dict(dead=True,deathLine=ln)
            if a==ids[2]:row.update(down=s['down'],lastattacker=s['lastattacker'])
            states[str(a)]=row
            refs+=1
        polls.append(dict(episode=job['episode'],pid=e['pid'],ticks=t,seconds=d['round']-stage['round'],states=states))
    name,pid=job['episode'],ev[0]['pid']
    g=dict(version=judge107.SOURCE,source='native-development',pid=pid,game=name,opening=job['opening'],
           geometry=job['geometry'],job=key(job),hunters=ids[:2],entrant=ids[2])
    result=dict(episode=name,hunters=ids[:2],entrant=ids[2],at90=dict(ticks=v['ticks'],win=v['win'],final=polls[-1]['states']))
    final=dict(registration=key(g),source=judge107.JUDGE,judge=result)
    record=dict(final,pid=pid,profile=job['profile'],mode=job['mode'],build=job['build'],fixture=job['fixture'],
                seed=job['seed'],verified=True,actors=ids[:2],episode=name,frames=v['ticks'],polls=key(polls))
    need(judge107.judge(g,job,record,polls)==final and len(motion)==v['ticks']+1 and
         raw+refs==3*len(polls),'independent 107 endpoint')
    return dict(verdict=v,frames=len(motion),samples=len(polls),raw=raw,references=refs,polls=key(polls),
                deaths=proof['deaths'],removed=[dict(line=i,tick=x['tick'],ref=x['data']['key']) for i,x in enumerate(ev,1)
                    if x['kind']=='life_removed']),motion

def process(p,d,j,job,test,freeze):
    import verify115 as v
    i,w,z=[read(d/(k+'.json')) for k in ('intent','watch','finish')]
    a=j['arm']
    spec=read(p/'build.json')
    sb=(d/'policy.sb').read_text()
    restored=sb.replace('$HOME',str(Path.home()))
    exe=freeze['arms'][a]['exe']
    need(all(s in restored for s in ('(deny network*)','(deny process-fork)','(deny process-exec)','(deny file-write*)',
         '(deny file-read*','/ResearchArchives','/evidence"',f'(allow process-exec (literal "{exe}"))'))
         and '(allow network' not in sb and '(allow process-fork' not in sb and restored.count('(allow process-exec ')==1
         and sha(restored.encode())==i['profile']==freeze['arms'][a]['sandbox'],'sandbox')
    need(i['job']==j and i['exe']==exe and i['entry']==(spec['bcl']['Flow.dll'] if test else spec['entry'])
         and i['fixture'] is test and i['deployment']==key([job]) and i['freeze']==key(freeze) and
         i['began']==w['began']<=w['started'] and w['limit']<=565,'intent')
    barrier=v.validate(d,w,j['episode'],test)
    base=sentinel(p)
    need(read(p/'preflight-origin.json')['preflight']==base,'origin')
    need(z['pid']==w['pid'] and z['deleted'] and z['absent']['code']==1 and w['reapedAt']<=w['removedAt']<=z['end']<=w['began']+600
         and z['baseline']==base==freeze['base'] and w['trust']==(None if test else base['trust']),'cleanup')
    boundary=[dict(kind='spawn',data=dict(pid=w['pid'],exe=exe,started=w['started']))]
    boundary.extend(dict(kind='sample',data={k:x for k,x in sample.items() if k!='kind'}) for sample in w['samples'])
    boundary.extend([dict(kind='wait',data=dict(pid=w['pid'],exit=0,elapsed=w['elapsed'])),dict(kind='gone',data=dict(pid=w['pid'],gone=True))])
    need(rows(d/'boundary.jsonl')==boundary and rows(d/'guard.jsonl')==[dict(kind='ready',data=w['ready']),
         dict(kind='staged',data=w['staged']),dict(kind='tail',data=dict(pid=w['pid'],wait=w['pid'],gone=True,fault=''))],'boundary')
    return w,barrier,z,i

def engine(p,ev,job,exe,initial):
    b,r,c,l,s,e=[one(ev,k) for k in 'boot ready content loaded stage life_endpoint'.split()]
    eng=read(p/'engine.json')
    ref,=read(p/'history/reference.json')
    need(pin(p/'history/reference.json')=='631c93ce9f3c64d4be3df7d50c6542009c7c5b7bde6128a1a2cd7821afd2dbec','107 opening')
    need(b['version']=='1.15.38.1' and b['exe']==exe and b['engine']==str(Path(exe).with_name('DedicatedServer.dll'))
         and b['sha']==eng['DedicatedServer.dll']=='75b302925372d358d38a4a52ef24df9058bbcf590e54138a8d078ff3789c3a62'
         and not any(r[k] for k in ['clients','steam','peer','started','errors']),'engine')
    need(not c['errors'] and c['packages']==['Vanilla','LuaCsForBarotrauma','Deep-Diving-Armory','GunsmithFramework',
         'Press-R-to-Reload','Vanilla_Components_Expanded'] and job['build']==eng[DDAFILE] and
         job['build'] in [m['sha'] for m in c['mods']] and
         all(m['sha']==eng[str(Path(m['path']).relative_to(Path(exe).parent))] for m in c['mods']) and
         any(h['data']['method']=='DDA.EnemyAI.GuardSystem.Update' for h in ev if h['kind']=='hook'),'mods')
    need(l['level']==job['opening'] and l['sub']==job['fixture']['layout'] and
         l['round']==l['difficulty']==0 and min(l[k] for k in ['bodies','entities','ways'])>0 and
         dict(job,episode=ref['job']['episode'],build=ref['job']['build'])==dict(ref['job'],lifeRule=RULE)
         and job['sub']==eng[job['start']['sub_path']] and not s['inactive'],'world')
    ids=s['ids']
    need([int(x['id']) for x in s['profile']]==ids and
          [{k:v for k,v in x.items() if k!='id'} for x in s['profile']]==job['profile'],'profile')
    commands={x['data']['cmd']:' '.join(x['data']['answer']) for x in ev if x['kind']=='command'}
    for h in ids[:2]:
        status=commands[str(h)].split('|')[0]+' '+commands[f'duty {h}']+' '
        need(all(t in status for t in [f'id={h} N8 ',' station=Hunter ',' route=6 ',' executor=registered ',' barrier=None ']),'roles')
    name=job['episode']
    need('ship=Team2 offensive=True' in commands[f'spararena {ids[2]} awayactive'] and
         commands['stage actions '+name+' N']=='DDAACTIONS '+name and commands['stage actionend']=='DDAACTIONS ended','mapping')
    delta=max(abs(a[i]-b[i]) for a,b in zip(initial,ref['initial']) for i in [1,2])
    need(delta<=2 and 0<e['load']<=180 and e['sim']>0 and next(x for x in ev if x['kind']=='stage')['worlds']>=180,'setup')
    return dict(delta=delta,random=l['random'],cold=r['elapsed'],load=e['load'],advance=e['sim'],clear=one(ev,'clear')['seconds'])

def analyze(p,ev,raw,plan,j,job,grant,test,exe):
    import verify115 as v
    need(one(ev,'binding')==binding(j,grant,[job]),'deployment binding')
    mode,checks=v.qualification(ev)
    need(mode,'single life required')
    stage=one(ev,'stage')
    ids=stage['ids']
    first=raw[0]['data']['initial']
    need(len(first)==3 and [x[3] for x in first]==job['rooms'] and all(x[0]==0 and x[4]==1 for x in first),'spawn')
    times={} if test else engine(p,ev,job,exe,first)
    proof=life.inspect(ev,j['episode'],ev[0]['pid'],ids,RULE)
    end,motion=endpoint(ev,job,proof)
    graph=one(ev,'graph')
    domain,evaluate=score_check(graph,ids,read(p/'source/route-v6.json'))
    journal.domain=domain
    journal.IDS=ids
    sys.path.insert(0,str(p/'policy110'))
    model=journal.history(p) if j['arm']=='L' else None
    records,executions,summary=journal.runtime(j,raw,ev,proof,model)
    nerr=max(map(evaluate,records),default=0)
    errors=[max((r['error'][i] for r in records),default=0) for i in (0,1)]
    need(one(ev,'done')['cursor']==summary['draws'],'counter')
    need([x['channel'] for x in raw].count('callback')==sum(len(x['callbacks']) for x in executions)
         ==sum(x['channel']=='callback_return' for x in raw)==sum(x['channel']=='seek_return' for x in raw),'returns')
    for row in proof['deaths']:
        a=row['key']
        need(not any(x[0]>a['tick'] and x[1]==a['id'] for x in raw[-2]['data']['observations']),'late senses')
        if a['slot']==0:need(not any(x[0]>a['tick'] for x in raw[-1]['data']['positions']),'late positions')
    for x in executions:
        x['successor']=None
        if not x['callbacks']:continue
        issued=raw[x['callbacks'][0]-1]['frame']
        ident=ids[int(x['seat'][1])]
        before=motion[issued-1][1].get(ident)
        close=raw[x['close']-1]['data']
        for t in range(issued+1,x['end']+1):
            after=motion[t][1].get(ident)
            if before and after and (math.hypot(after['x']-before['x'],after['y']-before['y'])>1 or
                                      (after['path'] or 0)>0 and close['openPath']>0):
                x['successor']=dict(before=motion[issued-1][0],after=motion[t][0],tick=t)
                if after['hull']==x['goal']:break
    def counts(seat):
        requests=[x for x in records if x['seat']==seat]
        events=[x for x in raw if x['data'].get('seat')==seat]
        es=[x for x in executions if x['seat']==seat]
        calls=sum(x['channel']=='enter' for x in events)
        need(calls==sum(x['channel']=='return' for x in events),'return coverage')
        fresh=[x for x in es if not x['cache']]
        return dict(calls=calls,new=len(requests),cache=calls-len(requests),resumed=len(es)-len(fresh),executions=len(es),
            issued=sum(bool(x['callbacks']) for x in es),freshIssued=sum(bool(x['callbacks']) for x in fresh),
            callbacks=sum(len(x['callbacks']) for x in es),returns=sum(x['channel']=='callback_return' for x in events),
            seeksReturned=sum(x['channel']=='seek_return' for x in events),successors=sum(bool(x['successor']) for x in es),
            closed=len(es),received=sum(bool(x['received']) for x in es),freshReceived=sum(bool(x['received']) for x in fresh),
            valid=sum(x['valid'] for x in requests),chains=sum(bool(x['valid'] and x['execution']['successor'] and
                 x['execution']['received']) for x in requests),empty=sum(not x['legal'] for x in requests),
            forced=sum(len(x['legal'])==1 for x in requests),multi=sum(len(x['legal'])>1 for x in requests))
    seats={seat:counts(seat) for seat in journal.SEATS}
    if test:
        need(summary['choose']==9 and summary['new']==7 and summary['executions']==8 and summary['valid']==6
             and proof['deaths'][0]['key']['tick']==7 and records[-1]['frame']==8 and records[-1]['seat']=='h1','flow')
    opening=dict(ids=ids,spawn=first,motion=list(motion[0][1].values()),map=key(graph),
                 sample=next(x['data']['positions'] for x in ev if x['kind']=='life_sample'),profile=stage.get('profile'))
    need([x['hull'] for x in opening['motion']]==job['rooms'],'initial rooms')
    return dict(schema='route-evaluation-only/121',source=plan['scope'],episode=j['episode'],pair=j['pair'],arm=j['arm'],
        scenario=j['scenario'],policy=j['source'],opening=opening,job=key(j),binding=one(ev,'binding'),
        trainable=False,trainingEligible=False,authorized=False,updates=0,trainingDraws=0,pid=ev[0]['pid'],
        result='win' if proof['verdict']['win'] else 'loss',checks=checks,**end,stats=summary,seats=seats,
        error=dict(N=nerr,model=errors[0],probability=errors[1]),requests=records,executions=executions,clocks=times)

def verify_gate(p,test):
    f=p/('dry' if test else 'native')
    plan,r,freeze=[read(f/(k+'.json')) for k in ('plan','permit','freeze')]
    check(plan,r,release(p,test),test)
    spec=read(p/'build.json')
    need(key(plan)==pin(f/'plan.json')==freeze['plan'] and key(r)==pin(f/'permit.json')==freeze['permit']
         and freeze['fixture'] is test and key(freeze)==pin(f/'freeze.json') and
         pin(p/'engine.json')==spec['engine'] and not spec['defines'],'freeze')
    for name,h in {**freeze['files'],**{'source/'+k:v for k,v in spec['source'].items()}}.items():
        need(pin(p/name)==h,name)
    orig=read(p/'history/engine.json')
    eng=read(p/'engine.json')
    need({k for k in set(orig)|set(eng) if orig.get(k)!=eng.get(k)}=={DDAFILE,'Probe.dll'} and
        spec['host']==eng['Probe'] and eng[DDAFILE]==spec['dda'] and eng['Probe.dll']==spec['entry'],'binary manifest')
    return f,plan,r,freeze

def read_arm(p,test,index):
    f,plan,r,freeze=verify_gate(p,test)
    j=plan['jobs'][index]
    d=f/j['arm']
    job,=deployed(plan,j,read(p/'build.json')['dda'])
    w,barrier,z,i=process(p,d,j,job,test,freeze)
    ev,raw=[rows(d/k) for k in ('events.jsonl','runtime.jsonl')]
    for k in judge107.CHANNELS:
        path=d/(k+'.jsonl')
        need([x['data'] for x in raw if x['channel']==k]==(rows(path) if path.exists() else []),'sidecar '+k)
    need(read(d/(j['episode']+'.registration'))==dict(game=j['episode'],opening=j['opening'],geometry=j['geometry']),'registration')
    record=analyze(p,ev,raw,plan,j,job,r,test,i['exe'])
    record.update(events=barrier['tail']['events'],runtime=barrier['tail']['runtime'])
    receipt=dict(schema='route-eval-arm-receipt/121',status='FIXTURE_ONLY' if test else 'EVALUATED',episode=j['episode'],
        fixture=test,record=key(record),plan=key(plan),freeze=key(freeze),job=key(j),permit=key(r),pid=w['pid'],
        birth=w['birth'],entry=i['entry'],watch=pin(d/'watch.json'),finish=pin(d/'finish.json'),barrier=barrier,
        start=w['began'],end=z['end'],staged=w['staged'],process=w['elapsed'],reclaim=w['removedAt']-w['started']-w['elapsed'],
        maxRSSBytes=w['maxRSSBytes'],result=record['result'],tick=record['verdict']['ticks'],clocks=record['clocks'],
        authorized=False,trainingEligible=False,trainingDraws=0,updates=0)
    sys.path.insert(0,str(p/'policy113'))
    import admission
    try:admission.admit(record,receipt)
    except ValueError as e:need(str(e)=='fixture isolation' and not admission.AUTHORIZED,'reject training')
    else:raise ValueError('evaluation admitted')
    return record,receipt

def reread(p,test,index):
    record,r=read_arm(p,test,index)
    d=p/('dry' if test else 'native')/record['arm']
    need(pin(d/'detail.json')==key(record) and pin(d/'receipt.json')==key(r),'arm receipt')
    return record,r

def prefix(n,l):
    diff=[k for k in n['opening'] if encode(n['opening'][k])!=encode(l['opening'][k])]
    if diff:return dict(common=0,stop='initial',differences=diff)
    a,b=n['requests'],l['requests']
    for i,(x,y) in enumerate(zip(a,b)):
        diff=[k for k in ('seat','seq','frame','call','origin','legal','values','mask','nScores','native','previous')
              if encode(x[k])!=encode(y[k])]
        if diff:return dict(common=i,stop='input',differences=diff)
        if x['actual']!=y['actual']:
            return dict(common=i,stop='selection',N=x['actual'],L=y['actual'],inputs=[x['input'],y['input']])
    return dict(common=min(len(a),len(b)),stop='length' if len(a)!=len(b) else 'equal')

def pair(p,test):
    f,plan,r,freeze=verify_gate(p,test)
    spent=read(f/'spent.json')
    need(spent==dict(permit=key(r),plan=key(plan),freeze=key(freeze),jobs=r['jobDigests'],batch=1,retries=0),'exclusive')
    results=[reread(p,test,i) for i in (0,1)]
    (n,a),(l,b)=results
    need(a['end']<b['start'] and a['pid']!=b['pid'] and a['entry']==b['entry'] and a['barrier']['challenge']!=b['barrier']['challenge']
         and n['pair']==l['pair'] and n['scenario']==l['scenario']==TEMPLATE and n['opening']['map']==l['opening']['map'],'paired identity')
    staged=read(f/'L/intent.json')
    need(staged['prior']==key(a) and read(f/'N/intent.json')['prior'] is None,'order')
    delta=int(l['result']=='win')-int(n['result']=='win')
    return dict(schema='route-eval-pair-receipt/121',status='FIXTURE_ONLY' if test else 'EVALUATED',pair=n['pair'],
        plan=key(plan),permit=key(r),freeze=key(freeze),jobs=r['jobDigests'],order=['N','L'],planned=1,complete=1,
        engineRandomnessLocked=False,comparison='L-N',difference=delta,prefix=prefix(n,l),updates=0,authorized=False,
        trainingEligible=False,trainingDraws=0,engineStarts=0 if test else 2,arms={x['arm']:dict(receipt=key(z),pid=z['pid'],
        result=x['result'],ticks=z['tick'],stats=x['stats'],seats=x['seats'],checks=x['checks'],samples=x['samples'],
        raw=x['raw'],references=x['references'],deaths=x['deaths'],removed=x['removed'],error=x['error'],clocks=x['clocks'],
        monitor=z['barrier']['samples'],wall=z['end']-z['start'],staged=z['staged'],reclaim=z['reclaim'],process=z['process'],
        maxRSSBytes=z['maxRSSBytes']) for x,z in results})

def main():
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,'-I -B')
    sys.addaudithook(journal.guard)
    p=Path.cwd()
    test=sys.argv[1]=='dry'
    need(test or sys.argv[1]=='native','scope')
    f=p/sys.argv[1]
    if len(sys.argv)==3:
        result=reread(p,test,{'N':0,'L':1}[sys.argv[2]])[1]
    else:
        result=pair(p,test)
        need(pin(f/'receipt.json')==key(result),'pair receipt')
    sys.stdout.buffer.write(encode(result))

if __name__=='__main__':main()
