"""Fail closed on fixture mutations, independent of any native suffix."""
from spec128 import *
import copy

def mutations(p):
    import export,policy,unit124
    from journal import rows
    f=p/'dry'
    o=check(p,True)[0]
    docs=[read(f/k/'episode.json') for k in KEYS]
    result={}
    def reject(label,fn):
        try:fn()
        except (ValueError,IndexError,KeyError) as e:result[label]=str(e)[:120]
        else:raise ValueError('false accept '+label)
    def altered(k,v):
        data=copy.deepcopy(docs)
        data[0]['requests'][0][k]=v
        return data
    reject('absent',lambda:export.retire(o,docs[:1]))
    reject('swapped',lambda:export.retire(o,docs[::-1]))
    for k,v in [('counter',START+1),('consumed',False),('k',1),('slot',1)]:
        reject(k,lambda:export.retire(o,altered(k,v)))
    reject('wrong-state',lambda:export.retire(o,[dict(docs[0],checkpoint='0'*64),docs[1]]))
    reject('promote',lambda:export.retire(check(p,False)[0],docs))
    reject('overflow',lambda:policy.reserve(o['jobs'][0],2**62,{}))
    d=f/'P1'
    ev=rows(d/'events.jsonl')
    raw=rows(d/'runtime.jsonl')
    z=read(f/'freeze.json')['slots'][0]
    first=next(i for i,x in enumerate(ev) if x['kind']=='binding')
    end=next(i for i,x in enumerate(ev) if x['kind']=='round_end')
    part=ev[first:end+1]
    def review(events):return unit124.inspect_round(p,events,raw,ev[:first],0,True,z)
    review(part)
    pos=next(i for i,x in enumerate(part) if x['kind']=='reservation')
    reject('late',lambda:review(part[:pos]+[part[pos+1],part[pos]]+part[pos+2:]))
    reject('missing',lambda:review(part[:pos]+part[pos+1:]))
    reject('duplicate',lambda:review(part[:pos]+part[pos:pos+1]+part[pos:]))
    for k,v in [('counter',START+1),('model','0'*64),('slot',1),('state','f'*64),('k',1),('batch','old')]:
        bad=copy.deepcopy(part)
        bad[pos]['data'][k]=v
        reject('reserved-'+k,lambda:review(bad))
    for k,v in [('probability',-1),('counter',START+1),('draw',-1),('index',-1),('policy','0'*64)]:
        bad=copy.deepcopy(part)
        bad[pos+1]['data']['sample'][k]=v
        reject('consumed-'+k,lambda:review(bad))
    return result
