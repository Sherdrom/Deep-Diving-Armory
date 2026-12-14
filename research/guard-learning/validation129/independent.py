"""Read-only audit. No intake, merger, test runner or update imports."""
from pathlib import Path
import sys
import math
import time
from collections import Counter
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from frozen import EPS, PINS, PARENT, PLAN, parse, encode, key, sha, match, readonly, require, sources
ROOT=HERE.parent


def forward(model,xs,mask,counter):
    """Compute log-gradient as the selected Jacobian minus its expectation."""
    w=model['theta']
    scores=[]
    jac=[]
    for x in xs:
        hidden=[math.tanh(math.fsum(a*b for a,b in zip(x+[1],w[j:j+7]))) for j in range(0,56,7)]
        scores.append(math.fsum(a*b for a,b in zip(x+hidden,model['base']+w[56:])))
        jac.append([w[56+k]*(1-hidden[k]**2)*v for k in range(8) for v in x+[1]]+hidden)
    domain=[j for j,x in enumerate(mask) if x]
    best=max(domain,default=-1,key=lambda j:scores[j])
    norm=math.fsum(math.exp(scores[j]) for j in domain)
    p=[math.exp(v)/norm if mask[i] else 0. for i,v in enumerate(scores)]
    u=(2*int(sha(('sample/110/'+str(counter)).encode('ascii'))[:13],16)+1)/2**53
    a=-1
    if domain:
        a=domain[-1]
        remaining=u
        for j in domain:
            remaining-=p[j]
            if remaining<0:
                a=j
                break
    g=[jac[a][k]-math.fsum(d[k]*v for d,v in zip(jac,p)) for k in range(64)] if len(domain)>1 else [0.]*64
    return dict(index=a,greedy=best,scores=scores,probabilities=p,probability=p[a] if domain else 0.),u,g


def batch(cp,trial,b,base):
    h=trial['header']
    require(h['start']==b['start']==base and h['parent']==PARENT and b['batch']==h['batch'],'header')
    errors=[0.]
    terms=[]
    consumed={}
    categories=Counter()
    no_send=[]
    counts=[]
    for i,stream in enumerate(trial['streams']):
        game=b['episodes'][i]
        terminal=stream[-1]
        name=h['jobs'][i]
        require(game['terminal']==terminal and terminal['kind']=='end' and terminal['complete'] is True
                and terminal['reward'] in (-1,1) and game['slot']==i and name==game['job']
                and all(z['job']==name and z['slot']==i for z in stream),'slot')
        local=[]
        k=0
        links=[]
        target={}
        for e in stream[:-1]:
            kind=e['kind']
            t=e['ticket']
            if kind!='new':
                require(kind in ('cache','delivery') and target[t][0:2]==(e['seat'],e['sourceSeq']),'feedback')
                links.append(dict(e,target=target[t][2]))
                categories[kind]+=1
                continue
            c=base+i+2*k
            require(c==e['counter'] and k==e['k'] and e['consumed'] is True and t not in consumed and
                    key([h,i,{f:e[f] for f in ('kind','slot','job','seat','counter','k','call','seq',
                                                'frame','rows','mask','legal') }])==t,'ticket',c)
            ev,u,g=forward(cp['model'],e['rows'],e['mask'],c)
            a=ev['index']
            goal=e['legal'][a] if a>=0 else 0
            target[t]=(e['seat'],e['seq'],goal)
            consumed[t]=(c,ev,u)
            want=dict(k=k,counter=c,ticket=t,draw=u,target=goal,**{x:y for x,y in ev.items() if x!='scores'})
            errors.append(match(want,game['samples'][k],'selection '+str(c)))
            n=sum(e['mask'])
            categories['multi' if n>1 else 'forced' if n else 'empty']+=1
            if n>1:
                local.append(g)
                terms.append([terminal['reward']*x/2 for x in g])
                if not e['issued']:
                    no_send.append(c)
            k+=1
        require(len(game['samples'])==terminal['count']==k and links==game['links'],'consumption count')
        counts.append(k)
        errors.append(match([terminal['reward']*math.fsum(v[j] for v in local) for j in range(64)],game['signed']))
    counters=sorted(c for c,_,_ in consumed.values())
    boundary=base+2*max(counts)
    skipped=[n for n in range(base,boundary) if (n-base)//2>=counts[(n-base)%2]]
    require(b['next']==boundary and b['counts']==counts and b['denominator']==2 and b['skipped']==skipped
            and b['used']==counters and b['status']==('SIGNAL' if terms else 'SKIP'),'boundary')
    g=[math.fsum(term[j] for term in terms) for j in range(64)]
    errors.append(match(g,b['gradient'],'pair gradient'))
    return dict(batch=h['batch'],counts=counts,status=b['status'],next=boundary,skipped=skipped,
                categories=dict(categories),unissuedMulti=sorted(no_send)),consumed,max(errors),g


def schedules(n,tape,b,canonical,consumed,runs):
    errs=[0.]
    trial=tape['trials'][n]
    for x,order in enumerate(tape['orders'][n]+([[0]*len(trial['streams'][0])+[1]*len(trial['streams'][1])] if n==0 else [])):
        tag=str(n)+'ABS'[x]
        journal,ref=runs[tag]
        require(encode(ref)==encode(b) and journal[0]==dict(kind='begin',data=trial['header']),'126 packet',tag)
        tail=list(reversed(journal[1:]))
        byslot=[[],[]]
        arrivals=[]
        ends=[]
        calls=0
        while tail:
            r=tail.pop()
            d=r['data']
            i=d['slot']
            arrivals.append(i)
            if r['kind']=='reserved':
                k=d['k']
                t=d['ticket']
                c,ev,u=consumed[t]
                calls+=1
                require(c==d['counter'] and b['episodes'][i]['samples'][k]['ticket']==t,'reservation')
                q=tail.pop()
                require(q['kind']=='consumed' and q['data']['slot']==i and q['data']['ticket']==t,'commit')
                errs.append(match(dict(number=calls,counter=c,draw=u,evaluation=ev),q['data']['response'],tag))
                byslot[i].append(t)
            else:
                require(r['kind']==d['kind'],'side link')
                byslot[i].append(d)
                if r['kind']=='end':
                    ends.append(i)
        require(arrivals==order and byslot==[[e['ticket'] if e['kind']=='new' else e for e in stream]
                  for stream in trial['streams']] and canonical[tag]==dict(journal=key(journal),finish=ends,result=key(b)),
                'interleaving',tag)
    return max(errs)


def handwritten(report,cp):
    """Check the input and both first terminals again from the synthetic tapes."""
    require(len(report['rejected'])==19 and report['interrupted']=='locked','controls')
    b=report['toyBatch']
    errors=[]
    for src,ev,rt in report['toySource']:
        i=src['slot']
        g=b['episodes'][i]
        samples=[x for x in ev if x['kind']=='life_sample']
        life=[x for x in ev if x['kind']=='life_end']
        require([x['tick'] for x in samples]==[0,30] and [x['tick'] for x in ev if x['kind']=='life_motion']==list(range(31))
                and len(life)==1 and life[0]['data']['state']['dead'] is True,'test clocks')
        actors=src['actors']
        require(life[0]['data']['key']['id']==actors[2 if i else 0],'test death')
        for poll in samples:
            rows=[dict(kv.split('=') for kv in line.split()[1:]) for line in poll['data']['raw']]
            inv=next((x for x in rows if int(x['id'])==actors[2]),None)
            if inv is None:
                require(life[0]['data']['key']['tick']==poll['tick'],'death reference')
                win=False
            elif inv['down']=='True':
                win=int(inv['lastattacker']) in actors[:2]
            else:
                require(poll['tick']==0,'no terminal')
                continue
            require(g['terminal']['frame']==poll['tick']==30 and g['terminal']['reward']==(1 if win else -1),'first terminal')
        choices=[x['data'] for x in ev if x['kind']=='choice']
        ins=[parse(x['data']['wire']) for x in rt if x['channel']=='route_inputs']
        require(len(choices)==len(ins)==len(g['samples'])==2*(1-i),'toy count')
        for k,wire in enumerate(ins):
            rows=[x['values'] for x in wire['packet']['rows']]
            d,u,v=forward(cp['model'],rows,[True]*len(rows),229+2*k+i)
            require(choices[k]['index']==d['index'] and g['samples'][k]['draw']==u,'toy index')
            errors.append(v)
    return match([math.fsum(g[j] for g in errors)/2 for j in range(64)],b['gradient'],'toy gradient')


def verify(cp_bytes):
    read=lambda name:parse((ROOT/(name+'.json')).read_bytes())
    d,r,claim,final,data,reentry=map(read,('design','checks','claim','complete','vectors','reentry'))
    require(all(sha((HERE/f).read_bytes())==v for f,v in d['files'].items()) and d['tests']==key(r)
            and d['target']==PLAN and d['tolerance']==EPS and encode(d['inputs'])==encode(PINS),'design')
    cp,tape,oracle,runs,envelope,probe=sources()
    require(claim==dict(scope='synthetic/129',design=key(d),header=tape['trials'][0]['header'],
            input=key(tape),journal=key(runs['0A'][0]),expected=d['canary']),'claim')
    require(final==dict(claim=key(claim),result=key(data),child=probe['checkpoint'],newUpdates=1,published=False)
            and reentry==dict(claim=key(claim),result=key(data),child=probe['checkpoint'],newUpdates=0,newRequests=0),
            'dedup')
    require(len(data['batches'])==4 and len(data['orders'])==9 and data['maxError']<=EPS,'batch count')
    errs=[handwritten(r,cp)]
    metrics=[]
    offset=cp['cursor']
    for n,(trial,b) in enumerate(zip(tape['trials'],data['batches'])):
        errs.append(match(oracle[n],b,'125'))
        info,rows,error,g=batch(cp,trial,b,offset)
        header=trial['header']
        p=data['prepared'][n]
        require(p['identity']==key(header) and p['plan']==header and p['authorized'] is False and
                p['updates']==0 and p['vector']==key(b) and p['feedback']==key(b['gradient'])
                and p['nextCounter']==b['next'] and p['retired']==b['skipped'] and p['denominator']==2
                and p['decision']==('REVIEW_ONE_STEP' if b['status']=='SIGNAL' else 'SKIP_OPTIMIZER')
                and p['ordered']==[dict(slot=j,job=header['jobs'][j],pin=key(stream),
                  end=key(stream[-1]),requests=b['counts'][j]) for j,stream in enumerate(trial['streams'])],
                'preparation',n)
        if not n:
            first=g
        metrics.append(info)
        errs.extend([error,schedules(n,tape,b,data['orders'],rows,runs)])
        offset=info['next']
    require(key(data['batches'][0])==d['canary']==envelope['batch'],'fixed synthetic only')
    tick=time.perf_counter_ns()
    child=parse(cp_bytes) if cp_bytes else envelope['checkpoint']
    require(child==envelope['checkpoint'] and key(child)==probe['checkpoint'] and
            child['previous']==key(cp) and child['step']==12 and child['cursor']==247 and
            child['policy']==key(child['model'])==probe['boot']['policy'] and
            child['model']['parent']==cp['policy'] and child['optimizer']==cp['optimizer'],'readback')
    elapsed=time.perf_counter_ns()-tick
    # Residuals only. Never invoke an optimizer or create a candidate here.
    errs.extend([match([v-.5*p for v,p in zip(child['velocity'],cp['velocity'])],first,'velocity residual'),
                 match([x-y for x,y in zip(child['model']['theta'],cp['model']['theta'])],
                       [.24*v for v in child['velocity']],'parameter residual')])
    e=tape['trials'][0]['streams'][0][0]
    ev,u,_=forward(child['model'],e['rows'],e['mask'],247)
    errs.append(match(dict(counter=247,number=1,evaluation=ev,draw=u),probe['response'],'reload'))
    receipt=dict(status='SYNTHETIC_MATCH',design=key(d),checks=key(r),claim=key(claim),results=key(data),
                metrics=metrics,schedules=9,maxError=max(errs),tolerance=EPS,parent=PARENT,
                child=key(child),model=child['policy'],reloadCounter=247,reloadIndex=ev['index'],
                replay=key(reentry),fixtures=32,syntheticMath=1,realJobs=0,nativeUpdates=0,
                published=False,authorization=False,timing=key(read('timing')))
    if cp_bytes:
        return dict(receipt=receipt,readbackNs=elapsed)
    require(read('readback')['receipt']==key(receipt) and read('readback')['readbackNs']>0,'recorded timing')
    return receipt


if __name__=='__main__':
    sys.addaudithook(readonly)
    sys.stdout.buffer.write(encode(verify(sys.stdin.buffer.read())))
