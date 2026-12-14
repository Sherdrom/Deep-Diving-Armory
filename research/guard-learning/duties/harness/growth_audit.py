"""Independent score/gradient, branch, source and paired-result checks. Never opens games."""
from collections import Counter,defaultdict
from itertools import combinations
from math import exp,fsum,isfinite,log1p,sqrt
from random import Random
from harness import escape_audit as ref
from harness import greedy_growth as study
from harness.escape_study import actor,board,duel,invariant,league,net,read,require,sg,sha

SEEDS=('90001','90002')
SEATS=('active','fixed','history')
ORDER=['A','I']+[f'N{i}/{s}' for i in range(3) for s in SEEDS]
VALUE=dict(escape=1,meet=-1,swap=-1,timeout=0)


def graphs(plan,tables):
    all_seen=study.prior.union(tables)
    streams=[]
    for phase in ('g1','g2','test'):
        batch=plan['batches'][phase]
        used=set(all_seen.values())
        for i,g in enumerate(batch):
            n=32+i%16
            family=sg.FAMILIES[i//16]
            name=f'r98/{phase}/{family}/{n}'
            require(g['name']==name and n==g['n'] and 0<=g['attempt']<4,'map cell')
            for attempt in range(g['attempt']+1):
                rng=Random('98010/'+name+'/'+str(attempt))
                edges={(rng.randint(1,k-1),k) for k in range(2,n+1)}
                rest=[e for e in combinations(range(1,n+1),2) if e not in edges]
                edges.update(rng.sample(rest,2 if i<16 else n//2))
                trial=dict(g,edges=list(map(list,sorted(edges))))
                if attempt<g['attempt']:
                    require(invariant(trial) in used,'skipped acceptable map')
                else:
                    require(trial==g and invariant(g) not in used,'duplicate or changed graph')
            used.add(g['signature'])
            require(g['start']==list(duel.openings(board(g),'98011/'+name,1)[0])
                    and g['streams']==['98013/'+name+'/'+str(j) for j in range(1+(phase=='test'))],'opening')
            streams.extend(g['streams'])
        all_seen=league.extend(all_seen,batch)
    require(len(set(streams))==len(streams)==128 and len(all_seen)==1952,'coverage')


def inspect_game(b,g,stream,game,foe,runner,forced=None,baseline=None):
    path=game['trace']
    require(set(game)=={'trace','outcome'} and duel.referee(b,g['start'],path)==game['outcome'],'referee')
    s_rng,r_rng=Random(stream+'/s'),Random(stream+'/r')
    changed=False
    for k,(sx,rx) in enumerate(path[1:],1):
        s,r=path[k-1]
        sv=ref.view(b,[p[0] for p in path[:k]],r,g['start'][2])
        rv=ref.view(b,[p[1] for p in path[:k]],s,g['start'][2])
        require(sx==foe.choose(b,sv,s_rng.random()),'opponent or draw')
        u=r_rng.random()
        if isinstance(runner,list):
            y=ref.greedy(ref.scores(b,rv,runner)[0],rv.legal,u)
        else:
            y=runner.choose(b,rv,u)
        if forced and k==forced[0]:
            require(y!=forced[1] and forced[1] in rv.legal,'forced legal alternative')
            y=forced[1]
        require(rx==y,'wrong actual move')
        if baseline is not None and not changed:
            changed=ref.greedy(ref.scores(b,rv,baseline)[0],rv.legal,u)!=rx
    return changed


def position(b,g,foe,seed,seat,par,entry,base):
    require(entry['name']==g['name'] and entry['seed']==int(seed) and entry['seat']==seat
            and entry['parent']==sha(par) and entry['stream']==g['streams'][0],'line, parent or stream')
    games=entry['runs']
    path=games[0]['trace']
    different=inspect_game(b,g,entry['stream'],games[0],foe,par['weights'],baseline=base)
    multi=[j+1 for j,(_,loc) in enumerate(path[:-1]) if len(b.links[loc])>=2]
    pick=Random('/'.join(['98015',seed,g['name'],seat]))
    k=multi[pick.randrange(len(multi))] if multi else 0
    moves=[]
    if k:
        moves=[path[k][1]]
        left=list(b.links[path[k-1][1]])
        left.remove(moves[0])
        moves+=pick.sample(left,min(len(left),3))
    require(entry['k']==k and entry['moves']==moves and len(games)==max(1,len(moves)),'position or sample')
    for j,game in enumerate(games[1:],1):
        trace=game['trace']
        require(trace[:k]==path[:k] and trace[k]==[path[k][0],moves[j]],'fork prefix')
        inspect_game(b,g,entry['stream'],game,foe,par['weights'],(k,moves[j]))
    vals=[VALUE[r['outcome']] for r in games]
    pairs=sorted(([a,c] if vals[a]>vals[c] else [c,a]) for a,c in combinations(range(len(vals)),2)
                 if vals[a]!=vals[c])
    require(entry['labels']==vals and entry['pairs']==pairs,'outcomes or preference')
    sample=None
    if pairs:
        view=ref.view(b,[p[1] for p in path[:k]],path[k-1][0],g['start'][2])
        sample=(b,view,[(view.legal.index(moves[a]),view.legal.index(moves[c])) for a,c in pairs])
    flags=dict(parents=1,multi_turns=len(multi),selectable=int(bool(multi)),sampled=int(k>0),
               effective=int(bool(pairs)),branches=len(vals)-1,strict_pairs=len(pairs),
               better=sum(v>vals[0] for v in vals[1:]),worse=sum(v<vals[0] for v in vals[1:]),
               equal=sum(v==vals[0] for v in vals[1:]),positions_better=int(max(vals)>vals[0]),
               positions_worse=int(min(vals)<vals[0]),parent_wins=int(vals[0]==1),parent_losses=int(vals[0]==-1),
               parent_draws=int(vals[0]==0),parent_net=vals[0],different_from_N0=int(different),
               turns=sum(len(v['trace'])-1 for v in games))
    return sample,flags


def objective_derivative(data,w):
    # Differentiate each ordered joint outcome comparison separately. Do not reuse the runner's backprop.
    gradient=[0.]*80
    loss=0.
    for b,v,pairs in data:
        z,features,_=ref.scores(b,v,w)
        for a,c in pairs:
            margin=z[c]-z[a]
            unit=1./(len(data)*len(pairs))
            loss+=unit*log1p(exp(margin))
            multiplier=unit/(1.+exp(-margin))
            for idx,sign in [(c,1),(a,-1)]:
                x,h=features[idx]
                for i,y in enumerate(h):
                    gradient[72+i]+=sign*y*multiplier
                    d=(1-y*y)*w[72+i]*sign
                    for j,xj in enumerate(x):
                        gradient[i*9+j]+=multiplier*xj*d
    return loss,gradient


def optimizer(parent,j,s,entries,data,steps,model,source):
    w=parent['weights']
    t=0 if j==1 else parent['t']
    first=[0.]*80 if j==1 else parent['m']
    second=[0.]*80 if j==1 else parent['v']
    require(len(steps)==(16 if data else 0),'update count')
    err=0.
    for step in steps:
        loss,grad=objective_derivative(data,w)
        t+=1
        require(len(step['gradient'])==80 and step['t']==t,'Adam clock')
        diff=max(abs(x-y) for x,y in zip(grad+[loss],step['gradient']+[step['loss']]))
        require(isfinite(diff) and diff<2e-12,'objective or gradient error')
        err=max(err,diff)
        out=[]
        first=first[:]
        second=second[:]
        for i,g in enumerate(step['gradient']):
            first[i]=first[i]*.9+g*.1
            second[i]=second[i]*.999+(.001*g)*g
            mhat=first[i]/(1-.9**t)
            vhat=second[i]/(1-.999**t)
            out.append(w[i]-(.02*mhat)/(sqrt(vhat)+1e-8))
        require(step['m']==first and step['v']==second and out==step['weights'] and all(map(isfinite,out)),'Adam step')
        w=out
    expected=dict(weights=w,m=first,v=second,t=t,contract=net.SPEC,generation=j,seed=int(s),
                  parent=sha(parent),optimizer=dict(name='Adam',lr=.02,beta=[.9,.999],eps=1e-8,steps=16,decay=0),
                  data=source,source=sha(entries),effective=len(data),
                  initialization='R90 T8 + zero Adam' if j==1 else 'committed N1 + Adam')
    require(sha(model)==sha(expected),'checkpoint content')
    return dict(gradient_and_loss_max_error=err,updates=len(steps),clock=t,parent=sha(parent),model=sha(model),
                hidden_changes=sum(x!=y for x,y in zip(w[:72],parent['weights'][:72])),
                output_changes=sum(x!=y for x,y in zip(w[72:],parent['weights'][72:])),
                initial_loss=steps[0]['loss'] if data else None,
                final_loss=objective_derivative(data,w)[0] if data else None)


def training(plan,folder,j):
    roles=plan['source']['roles']
    parent=study.chain(plan,folder,j-1)[-1]
    after=read(folder/f'N{j}.json')
    steps=read(folder/f'updates{j}.json')
    require(set(steps)==set(after)==set(SEEDS),'seed coverage')
    file=folder/f'g{j}.jsonl'
    rows=ref.rows(file)
    data={s:[] for s in SEEDS}
    entries={s:[] for s in SEEDS}
    groups={s:defaultdict(Counter) for s in SEEDS}
    graphs=plan['batches'][f'g{j}']
    for g in graphs:
        b=board(g)
        require(next(rows)==dict(opened=g['name']),'training marker')
        for name in ('active','fixed'):
            foe=actor(roles,name)
            for s in SEEDS:
                row=next(rows)
                require(row['foe']==roles[name]['id'],'seat identity')
                item,flags=position(b,g,foe,s,name,parent[s],row,plan['base'][s]['weights'] if j==2 else None)
                for tag in ('all',name,g['name'],g['family']):
                    groups[s][tag].update(flags)
                entries[s].append(row)
                if item:
                    data[s].append(item)
    require(next(rows,None) is None,'training overflow')
    stats={}
    for s in SEEDS:
        counts=groups[s]['all']
        require(counts['parents']==2*len(graphs) and counts['branches']<=counts['parents']*3,'budget')
        proof=optimizer(parent[s],j,s,entries[s],data[s],steps[s],after[s],study.filehash(file))
        proof['coverage']={tag:sum(groups[s][g['name']][tag]>0 for g in graphs)
                           for tag in ('sampled','effective','better','worse','different_from_N0')}
        proof['counts']=groups[s]
        stats[s]=proof
    return dict(generation=j,seeds=stats,**{field:sum(groups[s]['all'][field] for s in SEEDS)
                                         for field in ('parents','branches','turns')})


def preflight(plan,folder,cols):
    # Derive the expected identities from the original signer and staged children, not column order.
    roles=plan['source']['roles']
    ids={'I':roles['I']['id'],'A':net.PARENT}
    require(all(sha(x['model'])==x['id'] for x in roles.values()) and roles['A']['id']==net.PARENT,
            'frozen reference identities')
    for s in SEEDS:
        ids['N0/'+s]=plan['source']['originals'][s]
        for j in (1,2):
            child=read(folder/f'N{j}.json')[s]
            require(child['parent']==ids[f'N{j-1}/{s}'] and child['seed']==int(s)
                    and child['generation']==j,'child provenance')
            ids[f'N{j}/{s}']=sha(child)
    require(cols==ids and tuple(cols)==tuple(ORDER) and len(set(cols.values()))==8,'roster mapping')
    fake=[dict(outcome=v,trace=[]) for v in ('escape','timeout','meet')]
    for i,a in enumerate(fake):
        for j,b in enumerate(fake):
            cell=study.cell([(a,b)])
            require((cell['wins'],cell['net'])==(int(i==0)-int(j==0),j-i),'orientation')


def external(plan,folder):
    roles=plan['source']['roles']
    cols=read(folder/'roster.json')
    require(set(cols)==set(ORDER),'test columns')
    preflight(plan,folder,{k:cols[k] for k in ORDER})
    policies={k:actor(roles,k) for k in ('A','I')}
    for j in range(3):
        origin=plan['base'] if not j else read(folder/f'N{j}.json')
        for s in SEEDS:
            require(sha(origin[s])==cols[f'N{j}/{s}'],'test version')
            policies[f'N{j}/{s}']=origin[s]['weights']
    evidence=ref.rows(folder/'external.jsonl')
    turns=games=0
    for i,g in enumerate(plan['batches']['test']):
        b=board(g)
        require(next(evidence)=={'opened':g['name']},'test marker')
        for seat in SEATS:
            foe=actor(roles,seat)
            for stream in g['streams']:
                for name in ORDER:
                    row=next(evidence)
                    require(tuple(row.pop(k) for k in ('index','seat','foe','stream','name','identity'))==
                            (i,seat,roles[seat]['id'],stream,name,cols[name]),'test identity or pairing')
                    inspect_game(b,g,stream,row,foe,policies[name])
                    turns+=len(row['trace'])-1
                    games+=1
    require(next(evidence,None) is None and games==(48 if plan['fixture'] else 1536),'test coverage')
    return dict(games=games,turns=turns,roster=sha(cols),conditions=games//8)


def verify_summary(plan,folder,report):
    graphs=plan['batches']['test']
    rows=ref.rows(folder/'external.jsonl')
    keys=['N2-A','N2-N0','N1-N0','N2-N1','N2-I']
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
                    games={k:byname[k if k in ('A','I') else k+'/'+s] for k in ['A','I','N0','N1','N2']}
                    scores={k:VALUE[v['outcome']] for k,v in games.items()}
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
    rng=Random(98030)
    draws=[[rng.choice(t) for t in groups for _ in t] for _ in range(4000)]
    require(sha(draws)==report['draws'] and set(report['contrasts'])==set(keys),'bootstrap pairing')
    checks={}
    for key,group in values.items():
        actual=report['contrasts'][key]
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
    result=all(all([g['lower'],*g['seeds'].values(),*g['families'].values()]) for g in checks.values())
    require(report['checks']==checks and report['supported']==result,'verdict')
