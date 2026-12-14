"""Chronological join. All E/R numbers are absolute within S1 or S2."""
from sources import locked, need, enc, parse, rules, check_join, confirm_ticket

algo=locked('prefix')


def bind(b,rec):
    E,R=b['E'],b['R']
    check_join(E,R,b['job']['episode'])
    queue=[n for n,x in E.items() if x['kind']=='life_request']
    ranks=[m for m,x in R.items() if x['channel']=='ranks']
    need(len(queue)==len(ranks)==len(rec['requests']),'count')
    ledger={s:dict(tickets=[]) for s in rules.SEATS}
    for i,(n,m) in enumerate(zip(queue,ranks)):
        need(E[n+1]['kind']=='proposal' and E[n+2]['kind']=='choice','sequence',n)
        t=confirm_ticket(b,rec,i,n,m)
        ledger[R[m]['data']['seat']]['tickets'].append(t)
    b['meta']['ledger']=ledger


def merged(b):
    rows={k:[] for k in ('ordinal','target','decision','execution','dispatch','calls','returns','close')}
    active=set()
    for n,line in b['R'].items():
        d,k,t=line['data'],line['channel'],line['frame']
        seat=d.get('seat',d.get('actor'))
        def add(name,*values):
            rows[name].append(['R'+str(n),t,list(values)])
        if k=='ranks':
            c=parse(b['R'][n-1]['data']['wire'])['context']
            goal=d['pick']['actual']
            add('ordinal',seat,d['seq'],c['call'])
            add('target',seat,goal)
            add('decision',seat,d['seq'],c['call'],d['legal'].index(goal),goal)
        if k=='execution':
            add('execution',seat,d['seq'],d['origin'],d['goal'])
        if k=='callback':
            if (seat,d['seq']) not in active:
                active.add((seat,d['seq']))
                add('dispatch',seat,d['seq'],d['goal'])
            add('calls',seat,d['seq'],d['goal'])
        if k=='return':
            add('returns',seat,d['call'],d['target'])
        if k=='actions':
            add('close',seat,d['seq'],d['target'],d['issued'],d['outcome'],d['reason'])
    return rows


def comparison(pair):
    for b in pair:
        check_join(b['E'],b['R'],b['job']['episode'])
    result=algo.run(pair)
    x,y=map(merged,pair)
    joint={}
    for layer,left in x.items():
        right=y[layer]
        i=0
        while i<min(len(left),len(right)) and enc(left[i][1:])==enc(right[i][1:]):
            i+=1
        u=left[i] if i<len(left) else None
        v=right[i] if i<len(right) else None
        kind='missing' if not left or not right else ('same' if u is v is None else
                'end' if not u or not v else 'time' if u[1]!=v[1] else 'value')
        joint[layer]=dict(prefix=i,total=[len(left),len(right)],kind=kind,left=u,right=v,
                          last=[t[i-1] for t in (left,right)] if i else None)
    return dict(comparison=result,joint=joint)


def run():
    from sources import intake
    rows,evidence=intake()
    for b,_,rec in rows:
        bind(b,rec)
    pair=[x[0] for x in rows]
    return dict(comparison(pair),origins=evidence,
                tickets=[b['meta']['ledger'] for b in pair])
