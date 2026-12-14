"""Shared, side-effect-free admission checks for complete N prefixes. No launcher imports."""
import json
from pathlib import Path
from make import need, sha, key, read

LIMITS=dict(cap=2,load=177,gate=24,watch=565,process=600,physical=12*2**30,disk=12*2**30,
            rss=1536*2**20,totalRSS=2560*2**20,heap=512*2**20,growth=64*2**20)
TAGS=('session','world','main','h0','h1','entrant')


def jobs(o):
    entries=o['jobs']
    keys=[j['episode'] for j in entries]
    need(0<len(keys)<=o['cap']==2 and len(set(keys))==len(keys) and all(keys),'one or two unique keys')
    need(o['scenario']['seed']==27255 and o['scenario']['lifeRule']=='n8-single-life/1' and
         not o['authorized'] and o['training']==[] and o['updates']==0 and o['model'] is None,'diagnostic')
    for i,j in enumerate(entries):
        need(j['ordinal']==i and j['arm']=='N' and j['source']=='native-route-v6' and
             j['model'] is None and j['stream'] is None and not j['trainable'] and not j['authorized'],'no policy')
    return keys


def table(d):
    t=d['table']
    need(set(t)=={'n','handles','bindings','counters','labels'} and
         [len(t[k]) for k in ('n','handles','bindings','counters','labels')]==[3,4,3,9,5] and
         not any(any(a) for a in t.values()) and d['counts'] and all(v==0 for v in d['counts'].values()),'active table')


def memory(m,first):
    need(0<m['rss']<=LIMITS['rss'] and 0<m['heap']<=LIMITS['heap'] and
         (first is None or m['heap']-first<=LIMITS['growth']),'memory gate')


def inspect(data,clear,index,first):
    need(data['index']==index and len(data['alive'])==len(data['after'])==6*(index+1)
         and data['alive']==clear['old'] and all(type(b) is bool for b in data['alive']+data['after'])
         and all(not b or a for a,b in zip(data['alive'],data['after'])),'GC witnesses')
    for item in [clear,data]:memory(item['mem'],first)
    alive=data['alive']
    names=[str(i//6)+':'+TAGS[i%6] for i,x in enumerate(alive) if x]
    trace=data['trace']
    confirmed=[]
    if any(alive):
        need(trace and trace['before']==alive and trace['after']==data['after'],'diagnostic slab')
        instances=data['proof']['instances']
        for path in trace['proofs']:
            if not path['confirmed']:continue
            i=path['target']
            root=path['root']
            n=root['instance']
            need(0<=n<len(instances) and 0<=i<len(alive) and data['after'][i] and
                 path['reason']=='same-object' and path['edges'] and path['edges'][0]['field']==root['field'] and
                 path['edges'][0]['owner']==root['owner'],'root edge')
            identity=instances[n]
            need(identity['name']==root['assembly'] and identity['id']==n and identity['live']
                 and identity['context']>=0 and identity['mvid'] and identity['proof'],'actual image')
            confirmed.append(dict(target=i,instance=n,context=identity['context'],mvid=identity['mvid'],
                edges=[e['field'] if e['field'] is not None else '['+str(e['index'])+']' for e in path['edges']]))
    else:
        need(trace is None,'unnecessary trace')
    dirty='subscriptions' if data['subscribers'] else 'retained' if names else ''
    return dict(fault=dirty,alive=names,liveCount=len(names),after=sum(data['after']),confirmed=confirmed,
                unresolved=[i for i,v in enumerate(alive) if v and all(x['target']!=i for x in confirmed)],
                heap=clear['mem']['heap'],rss=clear['mem']['rss'],diagnosisSeconds=data['seconds'],
                delta=None if first is None else clear['mem']['heap']-first)


def entry(part,index,k,prev):
    need(part[0]['kind']=='binding' and part[0]['tick']==0 and part[0]['data']['index']==index and
         part[0]['data']['episode']==k and all(e['game']==k for e in part),'job reset')
    need(part[0]['worlds']==prev and all(a['wall']<=b['wall'] and a['worlds']<=b['worlds']
         for a,b in zip(part,part[1:])),'world reset')
    def one(kind):
        item,=[e for e in part if e['kind']==kind]
        return item
    stage=one('stage')
    zero=one('loaded') if any(x['kind']=='loaded' for x in part) else stage
    need(stage['tick']==0 and abs(zero['data']['round'])<1e-5 and part[-1]['worlds']==stage['worlds']+part[-1]['tick'],'local clock')
    for kind in ('isolated','clear_check'):table(one(kind)['data'])
    need([x['kind'] for x in part[-4:]]==['clear_check','clear','retention','round_end'],'barrier order')
    return one('life_endpoint')['wall']-stage['wall']


def feedback(r,k):
    need(r['episode']==k and r['stats']['draws']==0 and r['verdict']['complete'],'settlement')
    seen=set()
    for q in r['requests']:
        seat=q['seat']
        need(q['ticket']['game']==k and q['sample'] is None,'cross-job ticket')
        if seat not in seen:
            need(q['seq']==1 and q['previous'] is None,'inherited receipt')
            seen.add(seat)


def review(case,manifest,count,complete,test=True):
    import audit122 as core
    p=Path(case)
    d=p/'capture'
    o=read(p/'plan.json')
    keys=jobs(o)
    need(key(o)==manifest['plan'] and 1<=count<=len(keys) and (not complete or count==len(keys)),'process cap')
    need(manifest==read(p/'manifest.json'),'identity')
    records,ev=core.tapes(p,d,test,manifest,manifest,count,complete)
    need(len(records)==count and sum(x['kind']=='boot' for x in ev)==1,'one boot')
    first=None
    out=[]
    prev=0
    for i,(r,offer) in enumerate(records):
        a=r['offset']['events']
        b=next(n for n in range(a,len(ev)) if ev[n]['kind']=='round_end')
        part=ev[a:b+1]
        advance=entry(part,i,keys[i],prev)
        prev=part[-1]['worlds']
        feedback(r,keys[i])
        guard=inspect(part[-2]['data'],part[-3]['data'],i,first)
        if i==0:first=guard['heap']
        before=next(x['data']['mem'] for x in part if x['kind']=='before_clear')
        need(part[-3]['data']['mem']['gen2']>=before['gen2']+2,'full collections')
        need(offer==read(p/f'gate{i}.ready'),'prefix owner')
        digest=sha((p/f'gate{i}.ready').read_bytes())
        if i+1<count or complete:
            need(ev[b+1]['data']['offer']==digest and not guard['fault'],'unauthorized continuation')
            table(ev[b+2]['data'])
            after=ev[b+3]['data']
            need(not any(after['old']) and len(after['old'])==6*(i+1),'prior survivors')
            memory(after['mem'],first)
        out.append(dict(job=keys[i],index=i,offer=digest,record=key(r),stats=r['stats'],guard=guard,
                        firstEndpoint=r['verdict']['ticks'],advance=advance,before=before,
                        clearSeconds=part[-3]['data']['seconds'],worlds=prev))
    if complete:
        core.tail(d,keys[0],manifest['pid'],test)
        need(all(r['guard']['fault']=='' for r in out),'bad terminal')
    return out,ev


def resource(row,pressure):
    import macos_pressure as mg
    d=pressure.observe(row['level'],row['at'],row['site'])
    hits=[]
    if mg.blocks_pressure(d):hits.append('pressure')
    for k in ('physical','disk'):
        if row[k]<LIMITS[k]:hits.append(k)
    if row['rss'] is not None and not 0<row['rss']<=LIMITS['rss']:hits.append('rss')
    return d,hits
