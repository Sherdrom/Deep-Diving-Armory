"""Separate verifier. Only read, never import an optimizer. Works against the original ZIP."""
from pathlib import Path
import sys
import math
import time
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from frozen import parse, encode, key, sha, readonly, require, match, PARENT, PLAN, PINS, parent
from native import Capture, SOURCE, FIXED, RECORD, ZIP, HOLES, ELIGIBLE
from oracle import forward
from regress import regression

ROOT=HERE.parent


def read(name):
    return parse((ROOT/(name+'.json')).read_bytes())


def clock(ev,ids):
    # Index ordered motion, terminal polls and confirmed death references separately.
    motion={r['tick']:r['data'] for r in ev if r['kind']=='life_motion'}
    elig=[r for r in ev if r['kind']=='eligibility']
    require(sorted(motion)==list(range(5401)) and [r['tick'] for r in elig]==list(range(5401))
            and all(r['data']==ELIGIBLE for r in elig),'frames')
    dead={}
    for line,e in enumerate(ev,1):
        t=e['tick']
        d=e['data']
        if e['kind']=='life_end':
            j=d['key']['slot']
            require(j not in dead and d['key']==dict(slot=j,tick=t,id=ids[j])
                    and d['same'] is True and d['state']['dead'] is True and d['state']['id']==ids[j],'death')
            dead[j]=d
        if e['kind']=='life_request':
            require(d['slot'] not in dead and ids[d['slot']]==d['id'],'consumption after death')
    samples=[]
    for n,e in enumerate(ev,1):
        if e['kind']!='life_sample':
            continue
        t=e['tick']
        require(t==30*len(samples),'sample',n)
        samples.append(n)
        d=e['data']
        until={j:x for j,x in dead.items() if x['key']['tick']<=t}
        require(d['refs']==motion[t]['refs']==[until[j]['key'] for j in sorted(until)],'refs',n)
        states={ids[j]:x['state'] for j,x in until.items()}
        for row in d['raw']:
            raw=dict(y.split('=',1) for y in row.split()[1:])
            actor=int(raw['id'])
            require(actor not in states and raw['dead']==raw['removed']=='False' and raw['down'] in
                    ('True','False'),'living actor',n)
            states[actor]=dict(dead=False,down=raw['down']=='True',lastattacker=int(raw['lastattacker']))
        require(set(states)==set(ids),'coverage',n)
        v=states[ids[2]]
        success=(v['down'] or v['dead']) and v['lastattacker'] in ids[:2]
        if success or v['dead'] or all(states[a]['dead'] for a in ids[:2]) or t==5400:
            end=ev[n]
            require(end['kind']=='life_endpoint' and end['tick']==t and end['data']['win'] is success
                    and end['data']['terminal'] is True and len(samples)==181,'first terminal',n)
            return n+1,1 if success else -1
    raise ValueError('incomplete')


def direct(cp,audit,proof):
    """Re-index by wire and reconstruct the selected Jacobian minus mean Jacobian."""
    doc=Capture()
    doc.scope(cp)
    require(encode(audit['source'])==encode(SOURCE) and proof['binding']['independent']==key(audit)
            and proof['binding']['grant']==FIXED['bindings'] and proof['binding']['records']==RECORD
            and audit['ordered']==doc.bindings['entries'] and audit['retirement']==doc.bindings['retirement']
            and audit['capacity']==doc.capacity,'combined evidence')
    errors=[]
    allterms={}
    total=[]
    for i in (0,1):
        ep,rd,rc,ev,rt=doc.unit(i)
        last,reward=clock(ev,ep['actors'])
        require(last==ep['terminalLine'] and reward==ep['reward']==-1,'reward')
        channels={}
        for n,row in enumerate(rt,1):
            channels.setdefault(row['channel'],[]).append((n,row['data']))
        opens={r['binding']:(line,parse(r['wire'])) for line,r in channels['route_inputs']}
        proposals=[n for n,row in enumerate(ev) if row['kind']=='proposal']
        require(len(opens)==len(proposals)==[25,12][i],'unique inputs')
        callbacks={}
        deliveries={}
        for n,d in channels['callback']:
            require(rt[n]['data']==rt[n+1]['data']==d and rt[n]['channel']=='callback_return'
                    and rt[n+1]['channel']=='seek_return','movement',n)
            callbacks.setdefault((d['seat'],d['seq']),[]).append(n)
        for n,d in channels['before']:
            if d['previous'] is not None:
                a=d['previous']
                require(a['actor']==d['seat'] and (d['seat'],a['seq']) not in deliveries,'previous',n)
                deliveries[d['seat'],a['seq']]=(n,a)
        actions={(r['actor'],r['seq']):(line,r) for line,r in channels['actions']}
        local=[]
        for k,n in enumerate(proposals):
            reserve=ev[n-1]['data']
            ticket=ev[n]['data']['ticket']
            resp=ev[n]['data']['sample']
            choice=ev[n+1]['data']
            c=229+2*k+i
            seat=ticket['seat']
            line,w=opens[ticket['binding']]
            x=[r['values'] for r in w['packet']['rows']]
            legal=[r['id'] for r in w['packet']['rows']]
            require(ev[n-1]['kind']=='reservation' and ev[n+1]['kind']=='choice'
                    and reserve==dict(ticket=ticket,k=k,counter=c,slot=i,batch=PLAN['batch'],**PARENT)
                    and choice['ticket']==resp['ticket']==ticket and c==resp['counter']
                    and w['context']['game']==ticket['game']==PLAN['jobs'][i] and
                    w['context']['seat']==seat and w['context']['legal']==legal and
                    ev[n]['data']['mask']==[True]*len(x) and len(x)>1,'raw ticket',c)
            evaluation,u,g=forward(cp['model'],x,[True]*len(x),c)
            errors.append(match(evaluation,resp['evaluation'],'response '+str(c)))
            require(u==resp['draw'] and evaluation['index']==resp['index']==choice['index']
                    and legal[evaluation['index']]==choice['target']==resp['target'],'sample',c)
            seq=seat,ticket['seq']
            close,action=actions[seq]
            calls=callbacks[seq]
            require(action['target']==choice['target'] and len(calls)==action['requests'] and
                    rt[calls[0]-1]['frame']==action['issued'] and line<calls[0]<=calls[-1]<close,'dispatch',c)
            deliver,prior=deliveries.get(seq,(None,None))
            require(prior is None or (prior==action and deliver>close),'previous action',c)
            t=proof['terms'][len(allterms)]
            require(t['counter']==c and t['binding']==ticket['binding'] and t['index']==resp['index']
                    and t['received']==deliver and t['close']==close and t['input']==line
                    and t['choice']==n+2 and t['issued'] is True and c not in allterms,'proof term',c)
            if c==252:
                require(action['issued']==5072 and action['outcome']=='censored' and action['end']==5400
                        and t['valid'] is False and deliver is None,'last censored')
            errors.append(match(g,t['gradient'],'term '+str(c)))
            local.append(g)
            allterms[c]=g
        signed=[reward*math.fsum(v) for v in zip(*local)]
        errors.append(match(signed,proof['perEpisode'][i]['signed'],'signed'))
        total.append(signed)
    g=[math.fsum(v)/2 for v in zip(*total)]
    errors.append(match(g,proof['full']['gradient'],'feedback'))
    require(len(proof['terms'])==37 and len(g)==64 and proof['full']['denominator']==2 and
            proof['full']['next']==279 and proof['full']['start']==229 and proof['full']['feedback']=='SIGNAL'
            and sorted(allterms)==sorted(set(range(229,279))-set(HOLES)),'disjoint')
    return dict(tickets=len(allterms),candidates=sum(t['candidates'] for t in proof['terms']),
                gradient=g,maximum=max(errors),retired=HOLES,steps=[11,12])


def reload_only():
    tick=time.perf_counter_ns()
    child=read('state-12')
    model=read('model-12')
    need=read('intent')
    require(key(child)==need['checkpoint'] and key(model)==child['policy']==need['model'] and
            child['model']==model and child['step']==model['step']==12 and child['cursor']==279 and
            child['seed']==110 and child['previous']==PARENT['state'] and model['parent']==PARENT['model']
            and all(math.isfinite(q) for q in model['theta']+child['velocity'])
            and len(model['theta'])==len(child['velocity'])==64,'restored identity')
    return dict(model=key(model),checkpoint=key(child),reloadNs=time.perf_counter_ns()-tick,
                cursor=child['cursor'],step=child['step'],updates=0,policyForwards=0)


def independent():
    cp=parent()
    pre=read('design')
    intent=read('intent')
    claim=read('claim')
    require(all(sha((HERE/n).read_bytes())==pin for n,pin in pre['files'].items()) and
            pre['source']==SOURCE and intent['design']==key(pre) and claim['intent']==key(intent) and
            claim['source']==SOURCE and key(read('regression'))==pre['regression'],'frozen code')
    require(encode(regression())==encode(read('regression')['vectors']),'nine schedules')
    audit=read('independent')
    proof=read('optimizer-proof')
    require(key(proof)==intent['proof'] and key(audit)==intent['audit'] and
            key(proof['full']['gradient'])==intent['gradient'],'locked evidence')
    check=direct(cp,audit,proof)
    require(encode(check)==encode(read('expected')['direct']) and key(read('expected'))==intent['expected'],
            'expectation')
    ver=reload_only()
    child=read('state-12')
    old=cp['model']['theta']
    new=child['model']['theta']
    errors=[match([v-.5*q for v,q in zip(child['velocity'],cp['velocity'])],check['gradient']),
            match([a-b for a,b in zip(new,old)],[.24*x for x in child['velocity']])]
    require(child['optimizer']==cp['optimizer'] and child['model']['base']==cp['model']['base'] and
            key(child['velocity'])==intent['velocity'] and key(new)==intent['theta'],'optimizer')
    return dict(checked=check['tickets'],candidates=check['candidates'],maxInputAndGradientError=check['maximum'],
                maxResidual=max(errors),cursor=[229,279],retired=HOLES,model=ver['model'],
                checkpoint=ver['checkpoint'],updates=0,eligibility=10802,samples=362,source=ZIP)


def verify():
    result=independent()
    require(result==read('recheck'),'post check')
    r=read('receipt')
    require(all(sha((ROOT/n).read_bytes())==d for n,d in r['files'].items()) and
            r['checkpoint']==result['checkpoint'] and r['model']==result['model'] and
            r['grant']==FIXED['bindings'] and r['source']==ZIP and r['sourceReceipt']==FIXED['receipt']
            and r['step']==[11,12] and r['cursor']==[229,279] and r['updates']==1 and
            r['status']=='PASS' and r['denominator']==2 and r['activeAuthorization'] is False and
            r['parent']==PARENT['model'] and r['previous']==PARENT['state']
            and r['gradient']==key(read('optimizer-proof')['full']['gradient']) and
            read('spent')['updates']==1 and read('reentry')['updates']==read('reentry')['forwards']==0
            and read('reentry')['checkpoint']==r['checkpoint'] and read('spent')['claim']==key(read('claim')),
            'receipt')
    return r


if __name__=='__main__':
    sys.addaudithook(readonly)
    fn={'reload':reload_only,'check':independent,'verify':verify}[sys.argv[1]]
    sys.stdout.buffer.write(encode(fn()))
