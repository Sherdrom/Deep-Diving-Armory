"""No transport, no optimizer. Consume validated per-job records in canonical slot order."""
from math import exp, tanh, fsum, isfinite
from frozen import require, key, sha, match, SYN, RAW, PLAN, PARENT

SEATS=('h0','h1')
TOY='fixture-only/130-V'


def number(x):
    return type(x) is int and 0<=x<2**63


def clock(b,i,k):
    require(number(b) and number(i) and i<2 and number(k) and number(b+2*(k+1)),'counter overflow')
    return b+2*k+i


def sample(model,xs,mask,c):
    require(len(xs)==len(mask)<=64 and all(type(m) is bool for m in mask)
            and (not xs or any(mask)),'mask')
    w=model['theta']
    def dot(a,b):
        y=0.
        for u,v in zip(a,b):
            y+=u*v
        return y
    hidden=[]
    scores=[]
    for x in xs:
        require(len(x)==6 and all(type(y) in (float,int) and isfinite(y) and 0<=y<=1 for y in x)
                and x[3] in {1/i for i in range(1,7)} and x[5] in {i/5 for i in range(1,6)},'descriptor')
        h=[tanh(dot(w[z:z+6],x)+w[z+6]) for z in range(0,56,7)]
        hidden.append(h)
        scores.append(dot(model['base'],x)+dot(w[56:],h))
    draw=(int(sha(f'sample/110/{c}'.encode())[:13],16)+.5)/(1<<52)
    ix=[i for i,m in enumerate(mask) if m]
    best=max(ix,key=scores.__getitem__,default=-1)
    mass=[exp(v-scores[best]) if m else 0. for v,m in zip(scores,mask)]
    p=[v/fsum(mass) for v in mass]
    a=next((i for i in ix if draw<fsum(p[:i+1])),ix[-1] if ix else -1)
    grad=[0.]*64
    if len(ix)>1:
        for i,(x,h) in enumerate(zip(xs,hidden)):
            for j,y in enumerate(h):
                d=(i==a)-p[i]
                grad[56+j]+=d*y
                local=d*w[56+j]*(1-y*y)
                for k,u in enumerate(x+[1.]):
                    grad[7*j+k]+=local*u
    return dict(scores=scores,probabilities=p,greedy=best,index=a,probability=p[a] if ix else 0.),draw,grad


def binding(h,i,e):
    return key([h,i,{k:v for k,v in e.items() if k not in ('ticket','issued','consumed')}])


def frozen_streams(trial,journal,transport=0):
    """Join the two original 125-V streams to 126's durable reserve/consume pairs."""
    h=trial['header']
    require(h['namespace']==SYN and journal[0]==dict(kind='begin',data=h),'journal header')
    cursor=[0,0]
    bundles=[dict(header=h,slot=i,job=h['jobs'][i],items=[]) for i in (0,1)]
    require(number(transport),'transport offset')
    n,numbered=1,transport
    ends=[]
    while n<len(journal):
        rec=journal[n]
        n+=1
        require(rec['kind']!='locked','interrupted')
        i=rec['data']['slot']
        require(number(i) and i<2 and cursor[i]<len(trial['streams'][i]),'journal overrun')
        x=trial['streams'][i][cursor[i]]
        cursor[i]+=1
        if x['kind']=='new':
            expect=dict(slot=i,counter=x['counter'],k=x['k'],ticket=x['ticket'])
            require(rec==dict(kind='reserved',data=expect),'reserve')
            require(n<len(journal) and journal[n]['kind']=='consumed','interrupted')
            a=journal[n]['data']
            n+=1
            numbered+=1
            require(a['ticket']==x['ticket'] and a['slot']==i,'consume binding')
            require(a['response']['number']==numbered,'transport continuity',numbered)
            bundles[i]['items'].append((x,a['response']))
        else:
            require(rec==dict(kind=x['kind'],data=x),'journal link')
            bundles[i]['items'].append((x,None))
            if x['kind']=='end':
                ends.append(i)
    require(cursor==list(map(len,trial['streams'])) and sorted(ends)==[0,1],'missing terminal')
    return [bundles[i] for i in ends]


def merge(cp,h,bundles):
    """Returns 126-style batch.json with no implicit lease, permission or state mutation."""
    require(key(cp)==PARENT['state'] and h['parent']==PARENT,'parent')
    require(h['namespace'] in (SYN,RAW,TOY) and (h['namespace']!=RAW or h==PLAN),'domain')
    require(number(h['start']) and h['start']>=cp['cursor'] and len(set(h['jobs']))==len(h['jobs'])==2
            and all(type(n) is str and n for n in h['jobs']+[h['batch']]),'schedule')
    require(len(bundles)==2,'missing slot')
    require(all(number(b['slot']) for b in bundles) and sorted(b['slot'] for b in bundles)==[0,1],'duplicate slot')
    require(all(b['header']==h for b in bundles),'cross batch')
    seen=set()
    games=[]
    used=[]
    multi=0
    for unit in sorted(bundles,key=lambda z:z['slot']):
        i=unit['slot']
        name=h['jobs'][i]
        require(unit['job']==name,'job')
        if h['namespace']!=SYN:
            require(unit['proof']['scope']==h['namespace'] and unit['proof']['stream']==key(unit['items']),
                    'unsigned stream')
        seq=dict.fromkeys(SEATS,1)
        calls=dict.fromkeys(SEATS,1)
        targets={}
        observed=set()
        terms=[]
        links=[]
        samples=[]
        finished=None
        frame=0
        for e,resp in unit['items']:
            require(finished is None,'after terminal')
            require(number(e['slot']) and e['slot']==i and e['job']==name,'slot owner')
            require(number(e['frame']) and 0<e['frame'] and frame<=e['frame'],'event clock')
            frame=e['frame']
            if e['kind']=='end':
                require(set(e)==set('complete count frame job kind reward slot'.split()) and
                        e['complete'] is True and type(e['reward']) is int and e['reward'] in (-1,1)
                        and number(e['count']) and e['count']==len(samples) and resp is None,'terminal')
                finished=e
                continue
            t,s=e['ticket'],e['seat']
            require(s in SEATS,'seat')
            if e['kind'] in ('cache','delivery'):
                require(set(e)==set('kind job slot frame ticket seat sourceSeq executionSeq'.split()),'link fields')
                if h['namespace']==SYN:
                    require((e['kind'],t) not in observed,'duplicate link')
                    observed.add((e['kind'],t))
                require(resp is None and t in targets and targets[t][:2]==(s,e['sourceSeq']),'link')
                restore=e['kind']=='cache'
                require(e['executionSeq']==(seq[s] if restore else None),'link sequence')
                seq[s]+=int(restore)
                links.append(dict(e,target=targets[t][2]))
                continue
            require(e['kind']=='new' and e['consumed'] is True and resp is not None,'unconsumed')
            require(set(e)==set('kind job slot frame ticket seat k seq call counter consumed rows mask legal issued'.split())
                    and all(number(e[x]) for x in ('seq','call','k')),'new fields')
            require(t not in seen,'duplicate ticket')
            seen.add(t)
            k=len(samples)
            c=clock(h['start'],i,k)
            require(number(e['counter']) and c==e['counter']==resp['counter'] and e['k']==k,'stripe')
            require(e['call']==calls[s] and e['seq']==seq[s],'seat sequence')
            require(t==binding(h,i,e),'ticket')
            xs,mask,legal=e['rows'],e['mask'],e['legal']
            require(len(xs)==len(legal)==len(set(legal)) and all(number(j) and j for j in legal),'legal')
            require(type(e['issued']) is bool if xs else e['issued'] is None,'issue')
            ev,u,g=sample(cp['model'],xs,mask,c)
            require(resp['draw']==u,'draw')
            match(ev,resp['evaluation'],f'counter {c}')
            a=ev['index']
            goal=legal[a] if xs else 0
            if h['namespace']!=SYN:
                require((a,goal)==(resp['consumedIndex'],resp['actual']),'action')
            actual=resp['evaluation']
            samples.append(dict(k=k,counter=c,ticket=t,draw=u,target=goal,
                                **{k:v for k,v in actual.items() if k!='scores'}))
            used.append(c)
            calls[s]+=1
            if xs:
                targets[t]=(s,seq[s],goal)
                seq[s]+=1
            if sum(mask)>1:
                multi+=1
                terms.append(g)
        require(finished is not None,'missing terminal')
        signed=[finished['reward']*fsum(col[j] for col in terms) for j in range(64)]
        games.append(dict(job=name,slot=i,samples=samples,links=links,terminal=finished,signed=signed))
    counts=[len(g['samples']) for g in games]
    stop=h['start']+2*max(counts)
    require(number(stop) and len(used)==len(set(used)),'boundary')
    grad=[fsum(x['signed'][j] for x in games)/2 for j in range(64)]
    require(all(map(isfinite,grad)),'gradient')
    return dict(batch=h['batch'],start=h['start'],next=stop,used=sorted(used),counts=counts,
                skipped=sorted(set(range(h['start'],stop))-set(used)),episodes=games,
                denominator=2,gradient=grad,status='SIGNAL' if multi else 'SKIP')


def prepare_step(cp,h,b,pins):
    """Content address the two original records and one arithmetic input. Never an approval."""
    require(key(cp)==PARENT['state'] and h['parent']==PARENT and len(pins)==len(set(pins))==2 and
            all(type(x) is str and len(x)==64 for x in pins),'step inputs')
    require(h['start']==b['start'] and h['batch']==b['batch'] and b['denominator']==len(b['episodes'])==2
            and b['status'] in ('SIGNAL','SKIP') and b['next']==b['start']+2*max(b['counts']),'step scope')
    ordered=[]
    for i,x in enumerate(b['episodes']):
        end=x['terminal']
        require(end['complete'] is True and end['slot']==x['slot']==i and x['job']==end['job']==h['jobs'][i]
                and end['count']==len(x['samples'])==b['counts'][i] and end['reward'] in (-1,1),'step linkage')
        ordered.append(dict(slot=i,job=x['job'],pin=pins[i],end=key(end),requests=end['count']))
    require(len(b['gradient'])==64 and b['gradient']==[(a+c)/2 for a,c in
            zip(*(x['signed'] for x in b['episodes']))],'step arithmetic')
    updating=b['status']=='SIGNAL'
    require(updating or not any(b['gradient']),'skip')
    return dict(schema='prepared-pair/130',identity=key(h),plan=h,ordered=ordered,vector=key(b),
                feedback=key(b['gradient']),nextCounter=b['next'],retired=b['skipped'],
                denominator=2,decision='REVIEW_ONE_STEP' if updating else 'SKIP_OPTIMIZER',
                authorized=False,updates=0)
