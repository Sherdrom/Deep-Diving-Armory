"""From signed targets back to choice -> proposal -> wire, never importing front."""
from sources import locked, need, enc, parse, rules, check_join, confirm_ticket

reverse = locked('reverse')


def bind(b,rec):
    E,R=b['E'],b['R']
    index={}
    for n,e in E.items():
        if e['kind']=='choice':
            key=e['data']['ticket']['binding']
            need(key not in index,'duplicate choice')
            index[key]=n
    ledger={s:dict(tickets=[]) for s in rules.SEATS}
    wires=[n for n in R if R[n]['channel']=='route_inputs']
    need(len(wires)==len(index)==len(rec['requests']),'wire count')
    for i in reversed(range(len(wires))):
        x=R[wires[i]]['data']
        e=index.pop(x['binding'])
        need(E[e-2]['kind']=='life_request' and E[e-1]['kind']=='proposal','events',e)
        t=confirm_ticket(b,rec,i,e-2,wires[i]+1)
        s=parse(x['wire'])['context']['seat']
        ledger[s]['tickets'].insert(0,t)
    need(not index,'orphan choice')
    return ledger


def extract(b,layer):
    R=b['R']
    # For first dispatch start from the closure, not the first callback observed.
    if layer=='dispatch':
        sent=[]
        for r in R.values():
            if r['channel']!='actions' or r['data']['issued'] is None:
                continue
            a=r['data']
            p=dict(seat=a['actor'],seq=a['seq'],goal=a['target'])
            m=next(n for n,x in R.items() if x['channel']=='callback' and x['data']==p)
            need(R[m]['frame']==a['issued'],'first send',m)
            sent.append((m,['R'+str(m),a['issued'],list(p.values())]))
        return [r for _,r in sorted(sent)]
    op=dict(ordinal='ranks',target='ranks',decision='ranks',execution='execution',calls='callback',
            returns='return',close='actions')[layer]
    out=[]
    for n,r in R.items():
        if r['channel']!=op:
            continue
        d=r['data']
        if op=='ranks':
            e=b['E']
            matches=[y['data'] for y in e.values() if y['kind']=='choice' and
                     y['data']['ticket']['binding']==R[n-1]['data']['binding']]
            choice,=matches
            ticket=choice['ticket']
            v=[ticket['seat'],ticket['seq'],ticket['call']]
            if layer=='target':
                v=[v[0],choice['target']]
            if layer=='decision':
                v.extend((choice['index'],choice['target']))
        else:
            keys=dict(execution='seat seq origin goal',calls='seat seq goal',returns='seat call target',
                      close='actor seq target issued outcome reason')
            v=[d[k] for k in keys[layer].split()]
        out.append(['R'+str(n),r['frame'],v])
    return out


def verify(pair,report):
    for b in pair:
        check_join(b['E'],b['R'],b['job']['episode'])
    decision=reverse.verify(pair,report['comparison'])
    keys='calls close decision dispatch execution ordinal returns target'.split()
    need(sorted(report['joint'])==keys,'joint keys')
    for k in keys:
        a,b=[extract(x,k) for x in pair]
        n=min(len(a),len(b))
        split=next((j for j in range(n) if enc(a[j][1:])!=enc(b[j][1:])),n)
        p,q=[x[split] if len(x)>split else None for x in (a,b)]
        reason=('missing' if not n else 'same' if len(a)==split==len(b)
                else 'end' if split==n else 'value' if p[1]==q[1] else 'time')
        expected=dict(prefix=split,total=[len(a),len(b)],kind=reason,left=p,right=q,
                      last=[a[split-1],b[split-1]] if split else None)
        need(enc(report['joint'][k])==enc(expected),'joint break',k)
    return decision


def run(report):
    from sources import intake
    rows,ev=intake()
    need(enc(ev)==enc(report['origins']),'sources')
    for i,(b,_,record) in enumerate(rows):
        need(enc(bind(b,record))==enc(report['tickets'][i]),'reverse tickets',i)
    return verify([r[0] for r in rows],report)
