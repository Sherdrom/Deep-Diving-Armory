"""Independent R105 reconstruction. No rollout, fitting or policy selection for execution."""
from collections import Counter, defaultdict
from itertools import combinations
from math import fsum, sqrt, isfinite, isclose, dist
from random import Random
from harness import priority_audit as prior, greedy_growth as growth, escape_audit as ref
from harness.escape_study import require, board, actor, net, duel, invariant, sg, league, sha, read

SEEDS=('90001','90002')
SEATS=('active','fixed','history')
VALUE={'escape':1,'meet':-1,'swap':-1,'timeout':0}
ENTRY='room-duel/1:avoid-first/1'


def maps(plan,tables):
    seen=growth.prior.union(tables)
    require(len(seen)==1984,'source set')
    for phase,base in [('train',105010),('test',105110)]:
        gs=plan[phase]
        require(len(gs)==32,'map count')
        known=set(seen.values())
        for i,m in enumerate(gs):
            n,family=32+i%16,sg.FAMILIES[i//16]
            name=f'r105/{phase}/{family}/{n}'
            require((m['name'],m['n'],m['family'])==(name,n,family) and m['attempt'] in range(4),'cell')
            for a in range(m['attempt']+1):
                rng=Random(str(base)+'/'+name+'/'+str(a))
                edges={(rng.randint(1,j-1),j) for j in range(2,n+1)}
                opts=[x for x in combinations(range(1,n+1),2) if x not in edges]
                edges.update(rng.sample(opts,2 if i<16 else n//2))
                h=dict(m,edges=[list(e) for e in sorted(edges)])
                if a<m['attempt']:
                    require(invariant(h) in known,'passed over an eligible graph')
                else:
                    require(h==m and invariant(h)==m['signature'] not in known,'structural duplicate')
            known.add(m['signature'])
            require(m['start']==list(duel.openings(board(m),str(base+1)+'/'+name,1)[0])
                    and m['streams']==[str(base+3)+'/'+name+'/'+str(i) for i in range(1 if phase=='train' else 2)],
                    'stream or opening')
        seen=league.extend(seen,gs)
    require(len(seen)==2048,'final exclusion count')


def proposals(plan):
    for seed in SEEDS:
        p=plan['source']['parents'][seed]
        require(p==plan['bank']['0/'+seed] and p['M']==sha(dict(role='runner',mode='M',model=p['N2'],
                seed=int(seed),entry=ENTRY)),'M parent')
        rng=Random('105015/'+seed)
        w=p['weights']
        length=sqrt(fsum(t*t for t in w))*0.5
        for j in range(1,9,2):
            v=[rng.gauss(0.0,1.0) for _ in range(80)]
            factor=length/sqrt(fsum(t*t for t in v))
            for i in (j,j+1):
                item=plan['bank'][f'{i}/{seed}']
                delta=[a*factor for a in v]
                expected=[w[k]+delta[k] if i==j else w[k]-delta[k] for k in range(80)]
                require(item==dict(entry=ENTRY,mode='M',contract=net.SPEC,seed=int(seed),index=i,
                                   parent=p['M'],origin=p['N2'],optimizer=None,method='whole-selection/1',
                                   weights=expected) and isclose(dist(w,expected),length,rel_tol=1e-14),'proposal')


def names(phase):
    return ([str(j)+'/'+s for s in SEEDS for j in range(9)] if phase=='train' else
            ['A','I','M/90001','C/90001','M/90002','C/90002'])


def roster(roles,bank,columns,ids,phase):
    require(sha(roles)=='fbd00a1a9defdfb3c7151a7a5f1172b58f89101de315dd196fef81edb8c9a10f'
            and all(v['id']==sha(v['model']) for v in roles.values()),'R69 identity')
    require(names(phase)==columns and set(bank)==set(columns)-{'A','I'},'column order')
    expected={}
    for col in columns:
        if col in ('A','I'):
            expected[col]=roles[col]['id']
            continue
        method,s=col.split('/')
        p=bank[('0/' if phase=='train' else 'M/')+s]
        require(p['M']==sha(dict(seed=int(s),role='runner',mode='M',model=p['N2'],entry=ENTRY)),'parent version')
        m=bank[col]
        require(len(m['weights'])==80 and all(type(x) is float and isfinite(x) for x in m['weights']),'tensor')
        if m==p:
            require(method in ('0','C','M'),'duplicate proposal')
            expected[col]=p['M']
        else:
            require(m['parent']==p['M'] and m['origin']==p['N2'] and m['entry']==ENTRY and m['mode']=='M'
                    and m['contract']==net.SPEC and m['seed']==int(s) and m['optimizer'] is None and
                    (method=='C' or str(m['index'])==method),'execution mismatch')
            expected[col]=sha(m)
    require(ids==expected,'wrong column identity')


def panel(folder,plan,phase,bank,binding):
    rec=read(folder/(phase+'-roster.json'))
    roles=plan['source']['roles']
    roster(roles,bank,rec['columns'],rec['ids'],phase)
    require(rec['binding']==binding,'roster receipt')
    rows=ref.rows(folder/(phase+'.jsonl'))
    counts=Counter()
    groups=[]
    for i,m in enumerate(plan[phase]):
        require(next(rows)==dict(opened=m['name']),'opening evidence')
        b=board(m)
        for seat in SEATS[:2 if phase=='train' else 3]:
            foe=actor(roles,seat)
            for u in m['streams']:
                group={}
                for name in names(phase):
                    r=next(rows)
                    require([r[k] for k in ('name','index','seat','stream','foe','identity')]==
                            [name,i,seat,u,roles[seat]['id'],rec['ids'][name]],'mispaired or wrong actor')
                    if name in ('A','I'):
                        checked,models=r,{}
                    else:
                        s=name.split('/')[1]
                        checked,models=dict(r,name='M/'+s),{s:bank[name]}
                    counts.update(prior.inspect(b,m,u,checked,foe,roles,models))
                    group[name]=r
                groups.append((i,seat,group))
    require(next(rows,None) is None and counts['games']==len(groups)*len(names(phase)),'panel length')
    if not plan['fixture']:
        require(counts['games']==1152,'budget')
    return dict(counts),groups


def tally(rows):
    c=Counter(VALUE[r['outcome']] for r in rows)
    return dict(wins=c[1],losses=c[-1],draws=c[0],net=c[1]-c[-1])


def contrast(rows):
    gains,losses=Counter(),Counter()
    paths,ends,score_changes=0,0,0
    affected,changed=set(),set()
    pairs,first=Counter(),Counter()
    for i,a,b in rows:
        left,right=VALUE[a['outcome']],VALUE[b['outcome']]
        pairs[str(right)+'>'+str(left)]+=1
        if left==1 and right<1:
            gains[i]+=1
        if right==1 and left<1:
            losses[i]+=1
        if left!=right:
            changed.add(i)
            score_changes+=1
        ends+=a['outcome']!=b['outcome']
        if a['trace']!=b['trace']:
            paths+=1
            affected.add(i)
            for t,(x,y) in enumerate(zip(a['trace'],b['trace'])):
                if x!=y:
                    require(t>0 and x[0]==y[0],'opponent before first divergence')
                    first[str(t)]+=1
                    break
    x=tally(a for i,a,b in rows)
    y=tally(b for i,a,b in rows)
    return dict(target=x,reference=y,n=len(rows),wins=sum(gains.values())-sum(losses.values()),
                net=x['net']-y['net'],paths=paths,first=dict(first),endings=ends,scores=score_changes,
                transitions=dict(pairs),gains=sum(gains.values()),lost=sum(losses.values()),
                gain_maps=len(gains),loss_maps=len(losses),max_gain_on_one=max(gains.values(),default=0),
                max_loss_on_one=max(losses.values(),default=0),path_maps=len(affected),score_maps=len(changed))


def training(folder,plan):
    proposals(plan)
    counts,blocks=panel(folder,plan,'train',plan['bank'],sha(plan))
    stats,chosen,versions={},{},{}
    for s in SEEDS:
        base=plan['bank']['0/'+s]
        results=[contrast([(i,b[str(t)+'/'+s],b['0/'+s]) for i,seat,b in blocks]) for t in range(9)]
        parent=results[0]['target']
        ordered=sorted((-v['target']['wins'],-v['target']['net'],j) for j,v in enumerate(results)
                       if v['target']['wins']>parent['wins'] and v['target']['net']>=parent['net'])
        j=ordered[0][-1] if ordered else 0
        chosen[s]=j
        versions['M/'+s]=base
        versions['C/'+s]=plan['bank'][str(j)+'/'+s]
        stats[s]=results
    summary=read(folder/'selection.json')
    require(summary==dict(chosen=chosen,stats=stats),'nomination or training change')
    c=read(folder/'commit.json')
    roster(plan['source']['roles'],versions,names('test'),c['roster'],'test')
    require(c==dict(plan=sha(plan),training=growth.filehash(folder/'train.jsonl'),summary=sha(summary),
                    selected=chosen,versions=versions,roster=c['roster'],execution=ENTRY,
                    roles=plan['source']['roles'],maps=plan['test'],fixture=plan['fixture']),'checkpoint')
    return dict(stats=counts,commit=sha(c),eligible=any(chosen.values()))


def external(folder,plan):
    c=read(folder/'commit.json')
    proof=read(folder/'train-audit.json')
    require(sha(c)==proof['commit'] and proof['eligible'],'unsigned external')
    counts,_=panel(folder,plan,'test',c['versions'],sha(c))
    return dict(stats=counts,commit=sha(c),evidence=growth.filehash(folder/'test.jsonl'))


def summary(folder,plan,report):
    maps=plan['test']
    groups=defaultdict(list)
    for row in ref.rows(folder/'test.jsonl'):
        if 'opened' not in row:
            groups[row['index'],row['seat'],row['stream']].append(row)
    slices=defaultdict(list)
    singles=defaultdict(lambda:defaultdict(list))
    for (i,seat,u),rows in groups.items():
        require([v['name'] for v in rows]==names('test'),'reordered names')
        for seed in SEEDS:
            cols={r['name'].split('/')[0]:r for r in rows if '/' not in r['name'] or r['name'].endswith(seed)}
            for k in [maps[i]['family'],maps[i]['name'],seat,'all',seed,seed+'/'+seat,seed+'/'+maps[i]['family']]:
                slices[k].append((i,cols))
                for x,v in cols.items():
                    if x in 'CM' or k.startswith(seed) or seed=='90001':
                        singles[k][x].append(v)
    counts={k:{x:tally(v) for x,v in cells.items()} for k,cells in singles.items()}
    rng=Random(105030)
    ids=[[i for i,m in enumerate(maps) if m['family']==f] for f in sg.FAMILIES]
    draws=[[rng.choice(f) for f in ids for _ in f] for _ in range(4000)]
    gates,comparisons={},{}
    for ref_ in 'MAI':
        key='C-'+ref_
        cells={k:contrast([(i,cols['C'],cols[ref_]) for i,cols in rows]) for k,rows in slices.items()}
        total=cells['all']
        require(total['n']==(12 if plan['fixture'] else 384),'paired count')
        for metric in ('wins','net'):
            delta=[cells[m['name']][metric] for m in maps]
            n=total['n']
            dist_=sorted(sum(delta[i] for i in d)/n for d in draws)
            total[metric+'_ci']=[dist_[99],dist_[3899]]
            total[metric+'_delta']=total[metric]/n
            total[metric+'_maps']=[len([x for x in delta if x>0]),len([x for x in delta if x<0])]
            mags=sorted(abs(v) for v in delta)
            total[metric+'_top2_share']=sum(mags[-2:])/sum(mags) if sum(mags) else None
        comparisons[key]=cells
        if ref_!='I':
            a=dict(lower=total['wins_ci'][0]>0,seeds={s:cells[s]['wins']>=0 for s in SEEDS},
                   families={f:cells[f]['net']>=0 for f in sg.FAMILIES},
                   seats={s:cells[s]['net']*10>=-cells[s]['n'] for s in SEATS})
            gates[key]=dict(**a,passed=a['lower'] and all(all(v.values()) for v in list(a.values())[1:]))
    require(report==dict(counts=counts,comparisons=comparisons,gates=gates,draws=sha(draws)),'external findings')
