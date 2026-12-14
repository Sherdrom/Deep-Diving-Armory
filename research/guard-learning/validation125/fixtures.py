"""Handwritten data only. Small checks use no parent forward pass."""
from copy import deepcopy
from contract import B, FIELDS, LIMIT, NS, PARENT, check, digest, encode
from oracle import Ledger, binding, draw

# Arbitrary legal local observations. No game IDs, actions or outcomes used.
X = {
    'a':[.125,.875,.25,1,.375,.2],
    'b':[.75,.125,0,1/2,.625,.6],
    'c':[1,.5,.75,1/3,0,1],
    'd':[.25,1,.5,1/4,.875,.4],
    'e':[0,.25,1,1/5,.5,.8],
    'f':[.625,0,.125,1/6,1,.2],
}
# frame, seat, descriptors (uppercase = masked), issued. A link names the
# ordinal of its earlier sample. A terminal appears even without any samples.
PAIRS = [
    ('asymmetric',
     [(1,0,'abc',True),(1,1,'bd',True),(2,0,'cache',0),(3,1,'delivery',1),
      (4,0,'delivery',0),(5,1,'',None),(5,1,'f',True),(6,0,'fAb',True),
      (8,1,'dec',True),(8,0,'b',True),(9,0,'da',True),(10,1,'cfa',False),(11,1)],
     [(2,1,'fec',True),(2,0,'a',True),(3,1,'delivery',0),(4,0,'cache',1),
      (5,1,'aBc',False),(7,0,'',None),(9,-1)]),
    ('one-empty', [(6,-1)],
     [(1,0,'ea',True),(1,1,'bfc',True),(4,0,'delivery',0),(5,0,'acf',False),(6,1)]),
    ('both-empty', [(2,1)], [(8,-1)]),
    ('no-choice', [(1,0,'',None),(1,1,'d',False),(3,-1)],
     [(1,1,'Ae',True),(2,1,'delivery',0),(4,1)]),
]


def stream(header, slot, records):
    seq, calls, samples, events = [1,1], [0,0], [], []
    for r in records:
        item = dict(job=header['jobs'][slot], slot=slot, frame=r[0])
        if len(r)==2:
            item.update(kind='end', complete=True, reward=r[1], count=len(samples))
        else:
            _, s, pattern, value = r
            item.update(seat='h'+str(s))
            if pattern in ('cache','delivery'):
                source = samples[value]
                item.update(kind=pattern, sourceSeq=source['seq'], ticket=source['ticket'],
                            executionSeq=seq[s] if pattern=='cache' else None)
                seq[s] += int(pattern=='cache')
            else:
                k = len(samples)
                calls[s] += 1
                item.update(kind='new', seq=seq[s], call=calls[s], k=k, consumed=True, issued=value,
                            counter=header['start']+2*k+slot, rows=[list(X[c.lower()]) for c in pattern],
                            mask=[c.islower() for c in pattern], legal=[ord(c.lower())-96 for c in pattern])
                item['ticket'] = binding(header,slot,item)
                seq[s] += int(bool(pattern))
                samples.append(item)
        events.append(item)
    return events


def orders(streams):
    result = []
    for lead in (0,1):
        left,right = len(streams[lead]),len(streams[1-lead])
        shared = min(left-1,right-1)
        result.append([lead,1-lead]*shared + [lead]*(left-shared) + [1-lead]*(right-shared))
    return result


def inputs():
    start = B
    trials, schedules = [], []
    for key,a,b in PAIRS:
        h = dict(namespace=NS,parent=dict(PARENT),batch='synth-'+key,start=start,
                 jobs=['Z-'+key,'A-'+key])
        streams = [stream(h,0,a),stream(h,1,b)]
        trials.append(dict(header=h,streams=streams))
        schedules.append(orders(streams))
        start += 2*max(s[-1]['count'] for s in streams)
    return dict(schema=NS,columns=FIELDS,trials=trials,orders=schedules)


def registry(plan):
    return {x['header']['batch']:(list(x['header']['jobs']),digest(x),j) for j,x in enumerate(plan['trials'])}


def tests(plan):
    from independent import read_job, midpoint
    trials, schedule = plan['trials'], plan['orders']
    zero = trials[2]
    check(midpoint(0)==draw(0), 'unit convention')
    for i in (0,1):
        z, derivative = read_job(zero['header'],i,zero['streams'][i],None)
        check(not z['samples'] and not any(derivative), 'empty control')
    pins = registry(plan)
    calls = []
    def dummy(rows,mask,u):
        calls.append(1)
        return {'index':next((i for i,x in enumerate(mask) if x),-1)}, [0.]*64
    def fresh():
        return Ledger(pins,dummy)
    caught = []
    def expect(reason, op):
        try:
            op()
        except ValueError as err:
            check(str(err)==reason, f"wanted {reason}, got {err}")
            caught.append(reason)
        else:
            raise AssertionError('accepted '+reason)

    # Only shape/allocator checks, repeated schedules of the same four fixtures.
    ledger = fresh()
    for t, (first, reverse) in zip(trials,schedule):
        before = len(calls)
        r = ledger.play(t,first)
        after = len(calls)
        check(after-before==sum(r['counts']), 'non-sample charged')
        check(encode(ledger.play(t, reverse))==encode(r) and len(calls)==after, 'replay side effect')
    check(len(ledger.saved)==4 and ledger.next==257, 'zero-batch identity')
    check(draw(0)>0 and draw(LIMIT-1)<1, 'unit endpoint')
    expect('counter range',lambda:draw(LIMIT))
    expect('start range',lambda:Ledger(pins,dummy,True))
    missing = deepcopy(trials[0])
    missing['streams'].pop()
    expect('missing job',lambda:fresh().play(missing,schedule[0][0]))
    t = deepcopy(trials[0])
    t['header']['start'] = LIMIT-2
    expect('boundary overflow',lambda:Ledger(pins,dummy,LIMIT-2).play(t,schedule[0][0]))
    def mutate(reason, changes, index=0, slot=0, header=False):
        u = deepcopy(trials[0])
        target = u['header'] if header else u['streams'][slot][index]
        target.update(changes)
        expect(reason,lambda:fresh().play(u,schedule[0][0]))
    mutate('namespace',dict(namespace='native'),header=True)
    mutate('parent',dict(parent=dict(PARENT,state='0'*64)),header=True)
    mutate('registration',dict(jobs=trials[0]['header']['jobs'][::-1]),header=True)
    mutate('slot',dict(slot=1))
    mutate('job',dict(job='A-asymmetric'))
    mutate('counter',dict(counter=B+1))
    mutate('ordinal',dict(k=1))
    mutate('ticket',dict(ticket='a'*64))
    mutate('duplicate ticket',dict(ticket=trials[0]['streams'][0][0]['ticket']),1)
    mutate('link owner',dict(seat='h1'),2)
    mutate('not consumed',dict(consumed=False))
    mutate('legal mask',dict(mask=[False]*3))
    mutate('reward',dict(reward=0),-1)
    mutate('interrupted',dict(complete=False),-1)
    # A coherent replacement of a terminal cannot defeat the pinned input.
    mutate('stream pin',dict(reward=-1),-1)
    incomplete = fresh()
    expect('incomplete',lambda:incomplete.play(trials[0],schedule[0][0][:-1]))
    pending = sorted(incomplete.pending[2])
    check(len(pending)==13 and not incomplete.saved, 'interruption accounting')
    expect('locked',lambda:incomplete.play(trials[0],schedule[0][1]))
    changed = deepcopy(trials[2])
    changed['streams'][0][-1]['reward'] = -1
    expect('replay mismatch',lambda:ledger.play(changed,schedule[2][0]))
    # The first retired hole is 238. The next batch must start at 247.
    next_book = fresh()
    r = next_book.play(trials[0],schedule[0][0])
    hole = deepcopy(trials[1])
    hole['header']['start'] = r['skipped'][0]
    expect('start mismatch',lambda:next_book.play(hole,schedule[1][0]))
    clone = deepcopy(trials[1])
    clone['header']['jobs'][0] = trials[0]['header']['jobs'][0]
    next_book.registry = dict(pins,**{clone['header']['batch']:(clone['header']['jobs'],digest(clone),1)})
    expect('job reuse',lambda:next_book.play(clone,schedule[1][0]))
    check(len(caught)==24, 'negative budget')
    return dict(rejections=caught, pendingAtLock=pending, pendingReleased=False, schedules='shape-only',
                zeroBatchRetained=True, protocolChecksOnly=True)
