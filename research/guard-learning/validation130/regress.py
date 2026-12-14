"""Read only frozen synthetic fixtures. No optimizer or policy publication."""
from copy import deepcopy
from frozen import sources, require, match, encode, key, Refused, PARENT, Archive
from checks import suite
from pair import frozen_streams, merge, prepare_step
from oracle import batch, schedules, handwritten, forward


def regression():
    cp,tape,expected,runs,env,probe=sources()
    controls=suite(cp,tape,runs)
    require(len(controls['rejected'])==19,'negative count')
    # The toy can be independently read here without giving it any native identity.
    errs=[handwritten(controls,cp)]
    rc=Archive('126').receipt
    table={}
    processNumber=independentNumber=0
    boundary=229
    canonical={}
    for n,trial in enumerate(tape['trials']):
        h=trial['header']
        require(h['start']==boundary,'retirement')
        for tag in sorted(k for k in runs if k.startswith(str(n))):
            journal,ref=runs[tag]
            parts=frozen_streams(trial,journal,processNumber)
            b=merge(cp,h,parts)
            errs.extend([match(b,expected[n]),match(b,ref)])
            require(encode(b)==encode(ref),'canonical',tag)
            canonical[tag]=dict(journal=key(journal),finish=[p['slot'] for p in parts],result=key(b))
            count=sum(b['counts'])
            require(key(b)==rc['runs'][tag]['canonical'] and count==rc['runs'][tag]['calls']
                    and canonical[tag]['finish']==rc['runs'][tag]['endOrder'],'process',tag)
            table[tag]=dict(**canonical[tag],numbers=[processNumber+1,processNumber+count] if count else [],
                            draws=b['used'],start=b['start'],stop=b['next'],signal=b['status'])
            processNumber+=count
        _,consumed,delta,g=batch(cp,trial,b,boundary)
        otherError,independentNumber=schedules(n,tape,b,canonical,consumed,runs,independentNumber)
        errs.extend([delta,otherError])
        require(processNumber==independentNumber,'numbered')
        if n==0:
            gradient=g
        packet=prepare_step(cp,h,b,[key(s) for s in trial['streams']])
        if n>=2:
            require(packet['decision']=='SKIP_OPTIMIZER' and not any(g),'no drift')
        boundary=b['next']
    require(processNumber==51 and [table[t]['numbers'][0] for t in ('0A','0B','0S')]==[1,14,27],'global')
    require(rc['reentry']['cached'] and rc['reentry']['forwards']==rc['reentry']['updates']==0,'cached')
    child=env['checkpoint']
    require(env['scope']=='synthetic-only/126' and not env['authorized'] and not env['native'] and
            child['previous']==PARENT['state'] and child['step']==12 and child['cursor']==247
            and key(child)==probe['checkpoint'] and probe['boot']['policy']==key(child['model']),'toy child')
    errs.append(match([a-.5*b for a,b in zip(child['velocity'],cp['velocity'])],gradient))
    e=tape['trials'][0]['streams'][0][0]
    ev,u,_=forward(child['model'],e['rows'],e['mask'],247)
    errs.append(match(dict(counter=247,draw=u,number=1,evaluation=ev),probe['response']))
    rejects=controls['rejected']
    for name,offset in [('log reset',0),('uses draw as transport',229)]:
        try:
            frozen_streams(tape['trials'][0],runs['0B'][0],offset)
        except Refused as exc:
            require(exc.args[0]=='transport continuity','refusal reason')
            rejects[name]=exc.args[0]
        else:
            raise Refused(name)
    return dict(orders=table,count=len(table)+len(rejects)+2,rejects=rejects,
                hand=controls['toy'],maximum=max(errs),responses=processNumber,updates=0,
                toyCheckpoint=key(child),reloaded=ev['index'],status='MATCH')
