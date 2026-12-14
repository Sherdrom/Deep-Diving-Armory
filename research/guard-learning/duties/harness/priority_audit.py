"""R99 verifier. No rollout or fitting. Recompute each local decision from recorded transitions."""
from collections import Counter,defaultdict
from itertools import combinations
from math import isfinite
from random import Random

from harness import escape_audit as ref, greedy_growth as growth
from harness.escape_study import actor,board,duel,invariant,league,net,read,require,sg,sha

SEEDS=('90001','90002')
SEATS=('active','fixed','history')
ORDER=['A','I','U/90001','M/90001','F/90001','U/90002','M/90002','F/90002']
VALUE=dict(escape=1,meet=-1,swap=-1,timeout=0)


def graphs(batch,tables):
    seen=growth.prior.union(tables)
    require(len(seen)==1952 and len(batch)==32,'map count')
    used=set(seen.values())
    for i,g in enumerate(batch):
        n=32+i%16
        family=sg.FAMILIES[i//16]
        name=f'r99/test/{family}/{n}'
        require(g['name']==name and g['family']==family and g['n']==n and 0<=g['attempt']<4,'map cell')
        for a in range(g['attempt']+1):
            rng=Random('99010/'+name+'/'+str(a))
            edges={(rng.randint(1,k-1),k) for k in range(2,n+1)}
            rest=[e for e in combinations(range(1,n+1),2) if e not in edges]
            edges.update(rng.sample(rest,2 if i<16 else n//2))
            candidate=dict(g,edges=list(map(list,sorted(edges))))
            if a<g['attempt']:
                require(invariant(candidate) in used,'skipped first structure')
            else:
                require(candidate==g and invariant(candidate)==g['signature'] not in used,'map isolation')
        used.add(g['signature'])
        require(g['start']==list(duel.openings(board(g),'99011/'+name,1)[0]) and
                g['streams']==['99013/'+name+'/'+str(j) for j in range(2)],'opening or stream')
    require(len(league.extend(seen,batch))==1984,'ledger')


def preflight(plan,ids):
    source=plan['source']
    roles=source['roles']
    expected={'A':net.PARENT,'I':roles['I']['id']}
    require(set(roles)==set(SEATS)|{'A','I'} and all(sha(v['model'])==v['id'] for v in roles.values())
            and roles['A']['id']==net.PARENT and actor(roles,'A').version=='avoid/1','reference binding')
    require(set(plan['models'])==set(SEEDS) and plan['rules']['order']==ORDER,'order')
    for s in SEEDS:
        m=plan['models'][s]
        require(sha(m)==source['identities'][s] and m['seed']==int(s) and m['generation']==2 and
                m['contract']==net.SPEC and m['t']==32 and len(m['weights'])==80 and
                all(type(x) is float and isfinite(x) for x in m['weights']),'wrong N2')
        for method in ('M','F','U'):
            expected[method+'/'+s]=sha(dict(seed=int(s),mode=method,model=source['identities'][s],
                                           role='runner',entry='room-duel/1:avoid-first/1'))
    require(ids==expected and len(set(ids.values()))==8,'execution identity')
    for x in VALUE:
        for y in VALUE:
            z=growth.cell([(dict(trace=[],outcome=x),dict(trace=[],outcome=y))])
            require(z['net']==VALUE[x]-VALUE[y] and z['wins']==(x=='escape')-(y=='escape'),'orientation')


def inspect(b,graph,stream,row,foe,roles,models):
    path=row['trace']
    require(duel.referee(b,graph['start'],path)==row['outcome'] and
            len(path)==len(row['steps'])+1,'terminal or missing action')
    name=row['name']
    left,right=Random(stream+'/s'),Random(stream+'/r')
    spent=False
    stats=Counter(games=1,turns=len(path)-1)
    for k,(sx,rx) in enumerate(path[1:],1):
        s,r=path[k-1]
        sv=ref.view(b,[p[0] for p in path[:k]],r,graph['start'][2])
        rv=ref.view(b,[p[1] for p in path[:k]],s,graph['start'][2])
        require(foe.choose(b,sv,left.random())==sx,'seeker response or stream')
        draw=right.random()
        legal=list(rv.legal)
        d=dict(legal=legal,draw=draw,execute=rx)
        if name in ('A','I'):
            require(actor(roles,name).choose(b,rv,draw)==rx,'reference action')
            costs=[list(c) for c in ref.scores(b,rv,[0.]*80)[2]]
            ranks=costs
            if name=='I':
                ranks=[]
                for x,c in zip(legal,costs):
                    joint=() if rv.visible is None else b.links[rv.visible]
                    near=sum((x==j or (x==s and j==r)) and
                             all(b.distance[j][r]<=b.distance[k][r] for k in joint) for j in joint)
                    c.extend([-len(b.links[x]),0 if rv.visible is None else -b.distance[s][x],-int(x==rv.exit),near])
                    ranks.append(sum(a*z for a,z in zip(c,roles['I']['model']['weights'])))
            d.update(costs=costs,ties=[j for j,val in enumerate(ranks) if val==min(ranks)])
        else:
            mode,seed=name.split('/')
            z,_,cost=ref.scores(b,rv,models[seed]['weights'])
            ok=[j for j,c in enumerate(cost) if c[0]==min(cost)[0]]
            filtered=[z[i] if i in ok else float('-inf') for i in range(len(z))]
            u=ref.greedy(z,legal,draw)
            m=ref.greedy(filtered,legal,draw)
            unsafe=u!=m
            require(unsafe==(legal.index(u) not in ok),'tie rule')
            if rv.visible is None:
                stats['invisible']+=1
                require(all(t[0]==0 for t in cost) and not unsafe,'hidden-state leak')
            ties=[i for i,x in enumerate(z) if x==max(z)]
            allowed_ties=[i for i,x in enumerate(filtered) if x==max(filtered)]
            stats['ties']+=int(len(ties)>1)
            y=u if mode=='U' or (mode=='F' and spent) else m
            require(y==rx,'executed action')
            d.update(scores=z,costs=list(map(list,cost)),U=u,M=m,ties=ties,allowed=ok,
                     restricted_ties=allowed_ties,outside=unsafe,changed=y!=u)
            if y!=u:
                stats['changes_'+mode]+=1
                spent=True
        require(sha(d)==sha(row['steps'][k-1]),'step evidence or draw')
    return stats


def lane(plan,folder):
    roles=plan['source']['roles']
    ids=plan['roster']
    preflight(plan,ids)
    require(read(folder/'preflight.json')==dict(plan=sha(plan),columns=ids),'preflight receipt')
    evidence=ref.rows(folder/'external.jsonl')
    stats=Counter()
    for i,graph in enumerate(plan['test']):
        require(next(evidence)==dict(opened=graph['name']),'map order')
        b=board(graph)
        for seat in SEATS:
            foe=actor(roles,seat)
            for stream in graph['streams']:
                group={}
                for name in ORDER:
                    row=next(evidence)
                    require(tuple(row[k] for k in ('index','seat','foe','stream','name','identity'))==
                            (i,seat,roles[seat]['id'],stream,name,ids[name]),'wrong pairing')
                    group[name]=row
                    stats.update(inspect(b,graph,stream,row,foe,roles,plan['models']))
                for s in SEEDS:
                    u,m,f=[group[k+'/'+s] for k in 'UMF']
                    t=next((j for j,d in enumerate(u['steps']) if d['outside']),None)
                    if t is None:
                        require(u['trace']==m['trace']==f['trace'] and u['steps']==m['steps']==f['steps'],
                                'unexpected change')
                        stats['no_trigger']+=1
                    else:
                        require(m['trace'][:t+2]==f['trace'][:t+2] and u['trace'][:t+1]==m['trace'][:t+1]
                                and m['trace'][t+1][0]==u['trace'][t+1][0]
                                and m['trace'][t+1][1]!=u['trace'][t+1][1]
                                and [j for j,d in enumerate(f['steps']) if d['changed']]==[t],
                                'common prefix or first intervention')
                        stats['trigger']+=1
                        stats['diverged_again']+=int(m['trace']!=f['trace'])
    require(next(evidence,None) is None and stats['games']==(48 if plan['fixture'] else 1536),'coverage')
    return dict(**stats,roster=sha(ids),conditions=stats['games']//8)


def explain(games,graph,seat,stream,s,i,record,scores):
    a,m=games['A']['trace'],games['M']['trace']
    t=next((j for j in range(1,min(len(a),len(m))) if a[j]!=m[j]),None)
    cat='identical'
    pair=None
    if t:
        b=board(graph)
        v=ref.view(b,[r for _,r in a[:t]],a[t-1][0],graph['start'][2])
        def cost(x):
            moves=() if v.visible is None else b.links[v.visible]
            hits=len([j for j in moves if x==j or (j==a[t-1][1] and x==v.visible)])
            return [hits,b.distance[x][v.exit],v.trail.count(x)]
        pair=[cost(a[t][1]),cost(m[t][1])]
        require(pair[0]==min(map(cost,v.legal)) and pair[0][0]==pair[1][0],'priority at divergence')
        cat='distance' if pair[0][1]!=pair[1][1] else 'visits' if pair[0][2]!=pair[1][2] else 'equal'
    changes={k:[j for j,d in enumerate(games[k]['steps'],1) if d['execute']!=d['U']] for k in ('F','M')}
    require(record==dict(index=i,seat=seat,stream=stream,seed=s,scores=scores,first_M_A=t,
                         costs_A_M=pair,category=cat,overrides=changes),'pair evidence')


def summary(plan,folder,report,items):
    graphs=plan['test']
    pairs=iter(items)
    rows=ref.rows(folder/'external.jsonl')
    keys=['M-A','M-U','F-U','M-F','M-I']
    counts=defaultdict(lambda:defaultdict(Counter))
    values={key:defaultdict(Counter) for key in keys}
    series={key:[[0,0] for _ in graphs] for key in keys}
    for i,g in enumerate(graphs):
        require(next(rows)==dict(opened=g['name']),'report order')
        for seat in SEATS:
            for stream in g['streams']:
                byname={}
                for _ in ORDER:
                    row=next(rows)
                    byname[row['name']]=row
                for s in SEEDS:
                    games={k:byname[k if k in ('A','I') else k+'/'+s] for k in 'AIUMF'}
                    scores={k:VALUE[v['outcome']] for k,v in games.items()}
                    explain(games,g,seat,stream,s,i,next(pairs),scores)
                    for tag in ('all',g['name'],seat,g['family'],s,s+'/'+seat,s+'/'+g['family']):
                        for k,v in scores.items():
                            if s=='90002' and k in ('A','I') and not tag.startswith(s):
                                continue
                            c=counts[tag][k]
                            c.update(dict(wins=int(v==1),losses=int(v==-1),draws=int(v==0),net=v))
                        for key in keys:
                            a,b=key.split('-')
                            x,y=scores[a],scores[b]
                            dw=int(x>0)-int(y>0)
                            c=values[key][tag]
                            c.update(dict(n=1,wins=dw,net=x-y,scores=int(x!=y),
                                          endings=int(games[a]['outcome']!=games[b]['outcome']),
                                          paths=int(games[a]['trace']!=games[b]['trace'])))
                            c[str(y)+'>'+str(x)]+=1
                            for t,(p,q) in enumerate(zip(games[a]['trace'],games[b]['trace'])):
                                if p!=q:
                                    require(p[0]==q[0],'first opponent action')
                                    c['first'+str(t)]+=1
                                    break
                            if tag=='all':
                                series[key][i][0]+=dw
                                series[key][i][1]+=x-y
    require(next(rows,None) is None and sha(counts)==sha(report['counts']),'absolute counts')
    groups=[[i for i,g in enumerate(graphs) if g['family']==f] for f in sg.FAMILIES]
    rng=Random(99030)
    draws=[[rng.choice(t) for t in groups for _ in t] for _ in range(4000)]
    require(sha(draws)==report['draws'] and set(report['comparisons'])==set(keys),'bootstrap pairing')
    checks={}
    for key,group in values.items():
        actual=report['comparisons'][key]
        require(set(group)==set(actual),'stratification')
        for tag,c in group.items():
            a,b=key.split('-')
            match=actual[tag]
            require(all(match[k]==c[k] for k in ['n','wins','net','paths','scores','endings']),'paired change')
            for k,field in [(a,'target'),(b,'reference')]:
                count=counts[tag][k]
                factor=c['n']//sum(count[h] for h in ('wins','losses','draws'))
                require(match[field]=={z:x*factor for z,x in count.items()},'denominator')
            require(match['first']=={k[5:]:x for k,x in c.items() if k.startswith('first')} and
                    match['transitions']=={k:x for k,x in c.items() if '>' in k},'turn or transition')
        n=group['all']['n']
        require(n==(12 if plan['fixture'] else 384),'paired coverage')
        for col,metric in enumerate(('wins','net')):
            delta=[a[col] for a in series[key]]
            sorted_means=sorted(sum(delta[i] for i in draw)/n for draw in draws)
            lo,hi=sorted_means[99],sorted_means[3899]
            require(actual['all'][metric+'_ci']==[lo,hi] and actual['all'][metric+'_delta']==sum(delta)/n
                    and actual['all'][metric+'_graphs']==[len([d for d in delta if d>0]),len([d for d in delta if d<0])],
                    'paired interval or graph contribution')
            if key in keys[:2] and col==0:
                checks[key]=dict(lower=lo>0,seeds={s:group[s]['wins']>=1 for s in SEEDS},
                                 families={f:group[f]['net']>=0 for f in sg.FAMILIES})
                checks[key]['seats']={k:group[k]['net']*10>=-group[k]['n'] for k in SEATS}
                rule=checks[key]
                rule['passed']=rule['lower'] and all(all(rule[k].values()) for k in ('seeds','families','seats'))
    require(next(pairs,None) is None and report['gates']==checks,'verdict or extra pairs')
    for tag,stats in report['diagnostics'].items():
        selected=[x for x in items if tag in ('all',x['seed'],x['seat'],graphs[x['index']]['name'],
            graphs[x['index']]['family'],x['seed']+'/'+x['seat'],x['seed']+'/'+graphs[x['index']]['family'])]
        for k in ('F','M'):
            c=stats['recovery'][k]
            triples=Counter(tuple(x['scores'][t] for t in ('A','U',k)) for x in selected)
            require({f'{a}/{u}/{v}':n for (a,u,v),n in triples.items()}=={t:n for t,n in c.items() if '/' in t},
                    'joint recovery')
            for field,test in [('restored_A_win',lambda a,u,v:a==v==1 and u!=1),
                               ('new_vs_A',lambda a,u,v:v==1 and a!=1),
                               ('lost_vs_A',lambda a,u,v:a==1 and v!=1),
                               ('U_win_lost',lambda a,u,v:u==1 and v!=1),
                               ('score_recovery',lambda a,u,v:a>u and v>=a)]:
                require(c[field]==sum(n for triple,n in triples.items() if test(*triple)),'recovery')
        for cat,hist in stats['first_cost'].items():
            require(hist==Counter(str(x['scores']['A'])+'>'+str(x['scores']['M'])
                                  for x in selected if x['category']==cat),'first divergence')
