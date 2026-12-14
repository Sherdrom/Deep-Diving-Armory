"""Independent read-only check of frozen packets after a STOP. No use of once() or merge()."""
import sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path.insert(0,str(HERE))
from frozen import Archive, EPS, PARENT, Refused, encode, key, match, parse, readonly, require, sha, sources
from independent import batch, forward, handwritten
from pair import prepare_step

STATUS={'stage':'merge 0B','first':'consume binding','kind':'Refused','retry':False}


def inspect_transport(journal,trial,order,answers,last):
    """Validate the entire ordered envelope, threading the process number between files."""
    require(journal[0]==dict(kind='begin',data=trial['header']),'begin')
    events=[iter(s) for s in trial['streams']]
    errors=[0.]
    pos=1
    end=[]
    arrival=[]
    for slot in order:
        row=next(events[slot])
        e=journal[pos]
        pos+=1
        if row['kind']!='new':
            require(e==dict(kind=row['kind'],data=row),'link',pos)
            if row['kind']=='end':
                end.append(slot)
            continue
        ticket=row['ticket']
        c,proposal,u=answers[ticket]
        require(e==dict(kind='reserved',data=dict(counter=c,k=row['k'],ticket=ticket,slot=slot)),
                'reserved',pos)
        arrival.append(c)
        last+=1
        want=dict(kind='consumed',data=dict(slot=slot,ticket=ticket,
                  response=dict(counter=c,evaluation=proposal,draw=u,number=last)))
        errors.append(match(want,journal[pos],'transport '+str(last)))
        pos+=1
    require(pos==len(journal) and all(next(s,None) is None for s in events) and sorted(end)==[0,1],
            'terminal coverage')
    return last,end,arrival,max(errors)


def audit():
    def evidence(n):
        return parse((ROOT/(n+'.json')).read_bytes())
    design,claim,stop,tests=map(evidence,['design','claim','STOP','checks'])
    require(key(design)=='323c7ab33eb49aef2d0e4361e9a032c7892ebc84a8e2d35efc577622994c5a9b'
            and key(claim)=='062c8429fc998ea8d1390d9789ef7ed05a252f980b62a56c7cdf1fe5d1ae0f7a'
            and key(tests)==design['tests'] and stop==STATUS and not (ROOT/'complete.json').exists()
            and all(sha((HERE/n).read_bytes())==d for n,d in design['files'].items()),'original STOP')
    # Read-only re-entry of this incomplete claim must stay locked.
    from run import committed
    try:
        committed(ROOT,claim)
    except Refused as exc:
        require(exc.args==('locked',),'reentry reason')
    else:
        raise Refused('incomplete claim was released')
    cp,tape,oracle,runs,env,probe=sources()
    a=Archive('126')
    rec=a.receipt
    freeze=parse(a.read('freeze.json',rec['freeze']))
    result=parse(a.read('result.json',rec['result']))
    reentry=parse(a.read('reentry.json'))
    require(rec['realUpdates']==rec['realCursorWrites']==0 and not rec['trainingAuthorization']
            and result['authorized'] is False and freeze['order']==sorted(runs)
            and reentry==rec['reentry']==dict(cached=True,forwards=0,updates=0,pid=reentry['pid'],result=rec['result'])
            and reentry['pid'] not in (rec['boot']['pid'],probe['boot']['pid']),'cache evidence')
    require(freeze['reloadFrom']=='0S' and result['stats']['childForwards']==1,'child scope')
    errors=[handwritten(tests,cp)]
    batches=[]
    details={}
    previous=0
    base=229
    for n,trial in enumerate(tape['trials']):
        h=trial['header']
        data=runs[str(n)+'A'][1]
        errors.append(match(oracle[n],data,'reference packet'))
        metric,answers,err,gradient=batch(cp,trial,data,base)
        errors.append(err)
        if n==0:
            first=gradient
        metric['prepared']=prepare_step(cp,h,data,[key(x) for x in trial['streams']])
        batches.append(metric)
        base=metric['next']
        for tag in (name for name in freeze['order'] if int(name[0])==n):
            journal,packet=runs[tag]
            require(encode(packet)==encode(data),'order variance')
            order=([i for i,s in enumerate(trial['streams']) for _ in s] if tag.endswith('S')
                   else tape['orders'][n]['AB'.index(tag[-1])])
            count,end,arrival,err=inspect_transport(journal,trial,order,answers,previous)
            errors.append(err)
            signed=rec['runs'][tag]
            require(arrival==signed['arrival'] and end==signed['endOrder']
                    and count-previous==signed['calls'] and key(packet)==signed['canonical'],'crosscheck',tag)
            details[tag]=dict(transport=[previous+1,count] if arrival else [],end=end,
                              packet=key(data),draws=arrival)
            previous=count
    require(previous==rec['parentRequests']==51 and len(details)==9,'request count')
    bad=runs['0B'][0][2]['data']
    require(bad['slot']==1 and bad['response']['number']==14 and bad['response']['counter']==230 and
            bad['ticket']==tape['trials'][0]['streams'][1][0]['ticket'],'failure location')
    for name in freeze['updateOnly']:
        root='runs/'+name+'/'
        def ledger(leaf):
            path=root+leaf
            return parse(a.read('ledger/'+path,result['files'][path]))
        require(ledger('update-intent.json')==dict(parent=PARENT['state'],batch=design['canary'])
                and ledger('synthetic.json')==env,'prior evidence',name)
    c=env['checkpoint']
    require(env['scope']=='synthetic-only/126' and not any(env[k] for k in ('authorized','native','evaluation'))
            and env['batch']==design['canary'] and c['previous']==key(cp) and c['model']['parent']==cp['policy']
            and c['cursor']==247 and c['step']==12 and c['optimizer']==cp['optimizer'] and
            c['policy']==key(c['model'])==probe['boot']['policy'] and key(c)==probe['checkpoint'] and
            probe['boot']['pid']!=rec['boot']['pid'] and probe['continuationOnly'] is True,'isolated readback')
    errors.extend([match([a-.5*b for a,b in zip(c['velocity'],cp['velocity'])],first),
                   match([a-b for a,b in zip(c['model']['theta'],cp['model']['theta'])],
                         [.24*q for q in c['velocity']])])
    e=tape['trials'][0]['streams'][0][0]
    ev,draw,_=forward(c['model'],e['rows'],e['mask'],247)
    errors.append(match(probe['response'],dict(counter=247,number=1,draw=draw,evaluation=ev)))
    return dict(status='STOP',primary=stop,claim=key(claim),design=key(design),transportFailure=dict(
                tag='0B',line=3,slot=1,localExpected=1,observed=14,drawIndex=230),
                independent='FROZEN_VECTORS_MATCH',checks=key(tests),metrics=batches,orders=details,
                maxError=max(errors),tolerance=EPS,processRequests=previous,reference126=dict(
                restored=key(c),cursor=247,index=ev['index'],cached=True,reentryUpdates=0),
                thisRun=dict(interruptedReentry='locked',committedReentry=None,
                             syntheticUpdates=0,nativeUpdates=0,published=False,authorized=False),
                independentCode=sha(Path(__file__).read_bytes()))


if __name__=='__main__':
    sys.addaudithook(readonly)
    sys.stdout.buffer.write(encode(audit()))
