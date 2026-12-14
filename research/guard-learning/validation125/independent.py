"""No allocator or primary math imports. Verify the sealed gold vectors read-only."""
import sys
from pathlib import Path
import hashlib
from decimal import Decimal as D, localcontext

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from contract import (B, NS, PARENT, EPS, LIMIT, FIELDS, LIB, ZIP_HASH, RECEIPT,
                      check, code_hashes, digest, sha, encode, unpack, parent)


def readonly(event, args):
    if event=='open':
        if args[2] & (1|2|8|0x200|0x400):
            raise PermissionError('read only')
    if event.startswith(('socket.', 'subprocess.', 'os.exec','os.spawn','os.posix_spawn','os.system',
                         'os.mkdir','os.remove','os.rename','os.rmdir','os.unlink','os.chmod','os.symlink',
                         'os.link','os.truncate','os.fork','ctypes.')):
        raise PermissionError('offline')


def midpoint(counter):
    top = int.from_bytes(hashlib.sha256(('sample/110/%d'%counter).encode('ascii')).digest()[:7],'big') >> 4
    return (2*top+1)/2**53


def decimal_reference(model, event, u):
    # Pairwise score Jacobians, in 60-digit arithmetic. No Adam or model mutation.
    w = list(map(D,model['theta']))
    scores, jac = [], []
    for row in event['rows']:
        features = list(map(D,row))+[D(1)]
        logit = sum(v*D(a) for a,v in zip(model['base'],features))
        d = [D(0)]*64
        for j, readout in enumerate(w[56:]):
            offset = 7*j
            e = (2*sum(a*b for a,b in zip(w[offset:offset+7],features))).exp()
            t = (e-1)/(e+1)
            logit += t*readout
            d[56+j] = t
            for k,x in enumerate(features):
                d[offset+k] = x*readout*4*e/(e+1)**2
        scores.append(logit)
        jac.append(d)
    weights = [x.exp() if enabled else D(0) for enabled,x in zip(event['mask'],scores)]
    total = sum(weights,D(0))
    a, greedy = -1, -1
    vec = [D(0)]*64
    if weights:
        greedy = weights.index(max(weights))
        cut = D(u)*total
        for j,v in enumerate(weights):
            cut -= v
            if cut<0:
                a = j
                break
        check(a!=-1 and weights[a]>0,'decimal sampling')
        for j in range(64):
            vec[j] = sum(v*(jac[a][j]-jac[i][j]) for i,v in enumerate(weights))/total
    return dict(greedy=greedy,index=a,probability=float(weights[a]/total) if weights else 0.,
                probabilities=[float(v/total) for v in weights]),vec


def read_job(head,i,events,model):
    name = head['jobs'][i]
    draws, links, prior = [],[],{}
    elapsed = 0
    g = [D(0)]*64
    base = head['start']
    for lineno,ev in enumerate(events,1):
        loc = name+'#'+str(lineno)
        check(ev['job']==name and ev['slot']==i and 0<ev['frame']>=elapsed,loc+' owner/time')
        elapsed = ev['frame']
        if lineno==len(events):
            check(ev['kind']=='end' and ev['count']==len(draws) and ev['complete'] is True
                  and type(ev['reward']) is int and abs(ev['reward'])==1,loc+' endpoint')
            return dict(job=name,slot=i,samples=draws,links=links,terminal=ev,
                        signed=[float(v*ev['reward']) for v in g]), [v*ev['reward'] for v in g]
        seat_events = [x for x in events[:lineno-1] if x['seat']==ev['seat']]
        check(ev['seat'] in ('h0','h1'),loc+' seat')
        seq = 1+sum(x['kind']=='cache' or (x['kind']=='new' and len(x['rows'])>0) for x in seat_events)
        if ev['kind']=='new':
            k = len(draws)
            n = base+i+(k<<1)
            check(ev['call']==1+sum(x['kind']=='new' for x in seat_events) and ev['seq']==seq,loc+' seq')
            check(ev['consumed'] is True and ev['k']==k and ev['counter']==n and n<LIMIT,loc+' sample')
            mask,rows,ids = ev['mask'],ev['rows'],ev['legal']
            check(len(mask)==len(rows)==len(ids)==len(set(ids))<=64 and all(type(b) is bool for b in mask)
                  and (not rows or any(mask)),loc+' mask')
            check(all(len(x)==6 and all(0<=v<=1 for v in x) and x[3] in {1/m for m in range(1,7)}
                      and x[5] in {.2,.4,.6,.8,1} for x in rows),loc+' matrix')
            check(type(ev['issued']) is bool if rows else ev['issued'] is None,loc+' issue')
            keys = 'job slot kind frame seat seq call k counter rows legal mask'.split()
            token = digest([head,i,{k:ev[k] for k in keys}])
            check(token==ev['ticket'] and token not in prior,loc+' binding')
            u = midpoint(n)
            prediction, term = decimal_reference(model,ev,u)
            dest = ids[prediction['index']] if rows else 0
            prior[token] = (ev['seat'],seq,dest)
            draws.append(dict(prediction,k=k,counter=n,ticket=token,target=dest,draw=u))
            g = [left+right for left,right in zip(g,term)]
        else:
            key = ev['ticket']
            kind = ev['kind']
            check(key in prior and kind in ('cache','delivery') and
                  not any(x['ticket']==key and x['kind']==kind for x in links),loc+' source')
            s,sq,target = prior[key]
            check(target>0 and (s,sq)==(ev['seat'],ev['sourceSeq']) and
                  ev['executionSeq']==(seq if kind=='cache' else None),loc+' link')
            links.append(dict(ev,target=target))
    raise ValueError(name+' empty stream')


def schedule_audit(trial, order, expected):
    cursor = [0,0]
    end = []
    counter_order = []
    for i in order:
        ev = trial['streams'][i][cursor[i]]
        cursor[i] += 1
        if ev['kind']=='end':
            end.append(i)
        if ev['kind']=='new':
            s = expected['episodes'][i]['samples'][ev['k']]
            check(ev['ticket']==s['ticket'],'schedule binding')
            counter_order.append(s['counter'])
    check(cursor==list(map(len,trial['streams'])) and sorted(end)==[0,1],'schedule completeness')
    return dict(finish=end,arrival=counter_order)


def compare(expected,actual,loc,errors):
    check(type(expected) is type(actual),loc+' type')
    if isinstance(expected,dict):
        check(set(expected)==set(actual),loc+' fields')
        for k,v in expected.items():
            compare(v,actual[k],loc+'.'+k,errors)
    elif isinstance(expected,list):
        check(len(expected)==len(actual),loc+' length')
        for i,(a,b) in enumerate(zip(expected,actual)):
            compare(a,b,loc+'['+str(i)+']',errors)
    elif type(expected) is float and '.draw' not in loc:
        category = ('gradient' if '.gradient' in loc else 'episode' if '.signed' in loc else 'forward')
        err = abs(expected-actual)
        check(err<=EPS,f'{loc} {expected!r} != {actual!r}')
        errors[category] = max(err,errors[category])
    else:
        check(expected==actual,f'{loc} {expected!r} != {actual!r}')


def review(root,library):
    def read(name):
        return unpack((root/name).read_bytes())
    seal = read('design.json')
    check(sha((root/'design.json').read_bytes())==(root/'design.sha256').read_text().strip(),'design hash')
    check(seal['files']==code_hashes(HERE) and seal['eps']==EPS and seal['parent']==PARENT
          and seal['zip']==ZIP_HASH and seal['receipt']==RECEIPT,'seal')
    plan, tests = read('inputs.json'),read('tests.json')
    check(digest(plan)==seal['inputs'] and digest(tests)==seal['fixtures'] and
          plan['columns']==FIELDS and plan['schema']==NS,'data seal')
    check(len(tests['rejections'])==24 and not tests['pendingReleased'] and tests['zeroBatchRetained'],
          'contract fixtures')
    check(read('once.json')==dict(design=digest(seal),scope=NS),'main marker')
    model = parent(library)
    observed = read('vectors.json')
    check(set(observed)=={'collision','batches','runs'} and
          len(plan['trials'])==len(plan['orders'])==len(observed['batches'])==len(observed['runs'])==4,
          'batch count')
    check(observed['collision']==dict(counters=[B,B],draws=[midpoint(B)]*2),'collision')
    high, names, facts, seen, reserved = B,set(),[],set(),set()
    errors = dict(gradient=0.,episode=0.,forward=0.)
    with localcontext() as ctx:
        ctx.prec = 60
        for j,trial in enumerate(plan['trials']):
            head = trial['header']
            key = head['batch']
            check(head['parent']==PARENT and head['namespace']==NS and head['start']==high and
                  len(set(head['jobs']))==2 and not names.intersection(head['jobs']) and
                  key not in names and len(trial['streams'])==2,'registry')
            names.update(head['jobs']+[key])
            pairs = [read_job(head,i,events,model) for i,events in enumerate(trial['streams'])]
            episodes = [p[0] for p in pairs]
            counts = [len(x['samples']) for x in episodes]
            boundary = high+2*max(counts)
            check(sum(counts)<=24 and boundary<LIMIT,'budget')
            used = sorted(e['counter'] for x in episodes for e in x['samples'])
            skipped = [n for n in range(high,boundary) if (n-high)//2>=counts[(n-high)%2]]
            check(sorted(used+skipped)==list(range(high,boundary)) and
                  not (seen|reserved).intersection(used+skipped),'reuse')
            seen.update(used)
            reserved.update(skipped)
            gradient = [float((a+b)/2) for a,b in zip(pairs[0][1],pairs[1][1])]
            r = dict(batch=key,start=high,next=boundary,counts=counts,used=used,skipped=skipped,
                     denominator=2,episodes=episodes,gradient=gradient,status='SIGNAL' if any(gradient) else 'SKIP')
            compare(r,observed['batches'][j],key,errors)
            traces = [schedule_audit(trial,order,r) for order in plan['orders'][j]]
            check([t['finish'] for t in traces]==[[0,1],[1,0]],'finish order')
            for t in traces:
                t.update(result=digest(observed['batches'][j]),reentryCalls=0,forwardCalls=sum(counts))
            compare(traces,observed['runs'][j],key+'.runs',errors)
            facts.append(dict(batch=key,counts=counts,start=high,next=boundary,skipped=skipped,status=r['status']))
            high = boundary
    check(facts==seal['expected'],'locked facts')
    return dict(schema=NS,scope='SYNTHETIC_ONLY',parent=PARENT,design=digest(seal),vectors=digest(observed),
                tests=seal['fixtures'],batches=facts,consumed=len(seen),retired=len(reserved),
                reentryForward=0,drawsExact=True,decisionsExact=True,orders=8,coordinates=256,
                maxAbs=errors,tolerance=EPS,rejections=len(tests['rejections']),status='MATCH',
                realUpdates=0,realCursorWrites=0,trainingAuthorization=False)


if __name__=='__main__':
    sys.addaudithook(readonly)
    root = HERE.parent
    result = encode(review(root, Path(sys.argv[1]) if len(sys.argv)>1 else LIB))
    if (root/'receipt.json').exists():
        check((root/'receipt.json').read_bytes()==result,'changed receipt')
    sys.stdout.buffer.write(result)
