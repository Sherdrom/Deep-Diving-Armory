"""R99. Fixed room-duel runners on one new paired panel. No fitting or league writes."""
from collections import Counter,defaultdict
from itertools import combinations
from pathlib import Path
from random import Random
import json
import sys
import subprocess
import zipfile

from harness import greedy_growth as g, escape_audit as ref
from harness.escape_study import (SEATS,TRACKS,SCORE,STORE,net,actor,duel,require,sg,league,
                                  invariant,board,encode,digest,sha,put,read)

ARCHIVE='greedy-growth-20261214-IUStj5mo.zip'
PIN='e092ef80439701a40a1cd20b92da4dc458c91384022ff159ff4b0868ff4eccc5'
RECEIPT='0aa81c2b9f58597df613e89acfa7fb162eb2903b00a06b81c7c89eb3fb65ba50'
UNION='2e8bd28a66fcf944c13fbae6c0af81b1021cfe5b4ddd5d9b509b02ac5787fff2'
SEEDS=('90001','90002')
COMPARE=('M-A','M-U','F-U','M-F','M-I')
EXEC='room-duel/1:avoid-first/1'
COLUMNS=['A','I']+[f'{mode}/{s}' for s in SEEDS for mode in 'UMF']
RULES=dict(contract=net.SPEC,version=EXEC,methods=dict(U='full greedy N2',M='min hits then full logits',
           F='first out-of-set use M, otherwise U'),order=COLUMNS,effects=list(COMPARE),primary='M-A',
           checks=['wins_ci[0]>0','wins by seed >0','family net >=0','seat net mean >=-0.10'],
           map_seeds=[99010,99011,99013],draws=99030,reps=4000,quantiles=[100,3900],max_games=3072)


def previous(p,plan):
    # Counts only. No old game is played and no old row is passed to an actor.
    c=Counter()
    for (_,_,_),data in g.prior.old.external(p/'main').items():
        for s in SEEDS:
            a,i,n=[data[name] for name in ('A','I','N2/'+s)]
            x,y=SCORE[a['outcome']],SCORE[n['outcome']]
            c['pairs']+=1
            if y==1:
                require(x==1 and i['outcome']=='escape','old win outside references')
                c['shared_wins']+=1
            if x==y:
                continue
            require(y==-1,'old direction')
            path=a['trace']
            k=next(t for t,z in enumerate(n['trace']) if z!=path[t])
            require(path[:k]==n['trace'][:k] and path[k][0]==n['trace'][k][0],'old prefix')
            graph=plan['batches']['test'][a['index']]
            b=board(graph)
            v=ref.view(b,[r for _,r in path[:k]],path[k-1][0],graph['start'][2])
            _,_,costs=ref.scores(b,v,plan['base'][s]['weights'])
            old,new=[costs[v.legal.index(r['trace'][k][1])] for r in (a,n)]
            require(new[0]>old[0] or new==old,'old comparison class')
            c[('higher_' if new[0]>old[0] else 'same_')+('win' if x==1 else 'draw')]+=1
    for j in (1,2):
        for row in ref.rows(p/f'main/g{j}.jsonl'):
            if 'opened' in row:
                continue
            vals=[SCORE[t['outcome']] for t in row['runs']]
            for high,low in row['pairs']:
                require(vals[high]>vals[low],'old pair direction')
                c['original' if high==0 else 'alternative' if low==0 else 'between']+=1
    require(c==Counter(pairs=384,shared_wins=157,higher_win=35,higher_draw=36,same_win=4,
                       original=216,alternative=9,between=40),'R98 evidence mismatch')
    return dict(c)


def sources():
    path=STORE/ARCHIVE
    require(g.filehash(path)==PIN,'R98 ZIP')
    with zipfile.ZipFile(path) as z:
        p=zipfile.Path(z)
        rec=read(p/'receipt.json')
        require(len(set(z.namelist()))==len(z.namelist())==67 and sha(rec)==RECEIPT
                and g.seal(p)==rec['seal'] and rec['tracks']==2 and not rec['fixture'],'receipt or seal')
        for item in z.read('SHA256SUMS').decode().splitlines():
            h,name=item.split()
            require(digest(z.read(name))==h,'R98 membership')
        plan=read(p/'plan.json')
        src,base,tables=g.sources()
        require(sha(plan)==rec['plan'] and plan['source']==src and base==plan['base']
                and rec['source']==sha(src) and plan['rules']==g.RULES,'ancestor')
        for phase in g.PHASES:
            tables['retired']=league.extend(tables['retired'],plan['batches'][phase])
        require(tables=={k:read(p/(k+'.json')) for k in tables} and rec['tables']=={k:sha(t) for k,t in tables.items()}
                and rec['counts']==dict(retired=1824,reserved=32,unused=96)
                and sha(g.prior.union(tables))==UNION==rec['excluded'],'R98 ledger')
        g.prior.old.paired(p)
        for lane in TRACKS:
            lineage=g.chain(plan,p/lane,2)
            require(g.columns(plan,lineage)==rec['models']==read(p/lane/'roster.json'),'R98 lineage')
        models=lineage[2]
        require(all(m['t']==32 and len(m['weights'])==80 for m in models.values()),'N2 moments')
        evidence=previous(p,plan)
    return dict(origin=PIN,seal=rec['seal'],receipt=RECEIPT,excluded=UNION,counts98=evidence,
                state=src['state'],receipt69=src['receipt69'],roles=src['roles'],
                identities={s:rec['models']['N2/'+s] for s in SEEDS}),models,tables


def graphs(tables):
    seen=set(g.prior.union(tables).values())
    result=[]
    for family in sg.FAMILIES:
        for n in range(32,48):
            name=f'r99/test/{family}/{n}'
            for attempt in range(4):
                rng=Random(f'99010/{name}/{attempt}')
                tree={(rng.randrange(1,i),i) for i in range(2,n+1)}
                extra=rng.sample(sorted(set(combinations(range(1,n+1),2))-tree),2 if family=='two_cycles' else n//2)
                m=dict(name=name,n=n,family=family,edges=list(map(list,sorted(tree.union(extra)))),attempt=attempt)
                sig=invariant(m)
                if sig not in seen:
                    seen.add(sig)
                    break
            else:
                raise ValueError('construction limit')
            result.append(dict(**m,signature=sig,start=list(duel.openings(board(m),'99011/'+name,1)[0]),
                               streams=[f'99013/{name}/{j}' for j in (0,1)]))
    league.extend(g.prior.union(tables),result)
    return result


def roster(src,models):
    ids={k:src['roles'][k]['id'] for k in ('A','I')}
    for s,m in models.items():
        for mode in 'UMF':
            ids[mode+'/'+s]=sha(dict(role='runner',seed=int(s),mode=mode,model=sha(m),entry=EXEC))
    return ids


def plan_for(source,models,maps,fixture):
    return dict(fixture=fixture,rules=RULES,source=source,models=models,roster=roster(source,models),test=maps)


def decision(b,v,u,mode,w,spent):
    hidden=v.visible is None
    possible=() if hidden else b.links[v.visible]
    here=v.trail[-1]
    costs=[[sum(i==j or (i==v.visible and j==here) for j in possible),
            b.distance[i][v.exit],v.trail.count(i)] for i in v.legal]
    minimum=min(row[0] for row in costs)
    allowed=[i for i,c in enumerate(costs) if c[0]==minimum]
    cache=net.forward(w,b,v)
    scores=cache[0]
    full=net.action(v,u,cache,False)
    ties=lambda ids:[i for i in ids if scores[i]==max(scores[t] for t in ids)]
    all_best=ties(range(len(v.legal)))
    restricted=ties(allowed)
    masked=v.legal[restricted[int(u*len(restricted))]]
    outside=v.legal.index(full) not in allowed
    intervene=outside and (mode=='M' or (mode=='F' and not spent))
    move=masked if intervene else full
    require(mode in 'UMF' and (not hidden or not outside) and (outside or masked==full),'priority')
    return dict(legal=list(v.legal),draw=u,costs=costs,allowed=allowed,scores=scores,
                ties=all_best,restricted_ties=restricted,U=full,M=masked,outside=outside,
                changed=intervene,execute=move)


def reference(b,v,u,chosen,w):
    here,other=v.trail[-1],v.visible
    moves=() if other is None else b.links[other]
    nearest=min((b.distance[here][j] for j in moves),default=None)
    costs=[]
    for x in v.legal:
        hits=[j for j in moves if j==x or (x==other and j==here)]
        a=[len(hits),b.distance[x][v.exit],v.trail.count(x)]
        if w is not None:
            a.extend([-len(b.links[x]),-b.distance[x].get(other,0),-int(x==v.exit),
                      sum(b.distance[j][here]==nearest for j in hits)])
        costs.append(a)
    ranks=costs if w is None else [sum(a*c for a,c in zip(w,row)) for row in costs]
    ties=[i for i,val in enumerate(ranks) if val==min(ranks)]
    require(v.legal[ties[int(u*len(ties))]]==chosen,'reference tie')
    return dict(legal=list(v.legal),draw=u,execute=chosen,costs=costs,ties=ties)


def play(b,group,opp,roles,name,models,stream):
    log=[]
    if name in ('A','I'):
        policy=actor(roles,name)
        def choose(board,v,u):
            chosen=policy.choose(board,v,u)
            log.append(reference(board,v,u,chosen,roles[name]['model'].get('weights')))
            return chosen
    else:
        mode,seed=name.split('/')
        w=models[seed]['weights']
        def choose(board,v,u):
            step=decision(board,v,u,mode,w,any(d['changed'] for d in log))
            log.append(step)
            return step['execute']
    result,path=duel.play(b,group['start'],opp,duel.Policy(name,choose),stream)
    return dict(outcome=result,trace=path,steps=log)


def worker(plan,folder):
    from harness.priority_audit import preflight
    roles=plan['source']['roles']
    ids=plan['roster']
    preflight(plan,ids)
    put(folder/'preflight.json',dict(plan=sha(plan),columns=ids))
    games=0
    with (folder/'external.jsonl').open('xb') as out:
        for i,group in enumerate(plan['test']):
            b=board(group)
            out.write(encode(dict(opened=group['name'])))
            out.flush()
            for seat in SEATS:
                foe=actor(roles,seat)
                for stream in group['streams']:
                    for name in COLUMNS:
                        require(games<(48 if plan['fixture'] else 1536),'game cap')
                        record=play(b,group,foe,roles,name,plan['models'],stream)
                        out.write(encode(dict(**record,index=i,seat=seat,stream=stream,foe=roles[seat]['id'],
                                              name=name,identity=ids[name])))
                        games+=1
    require(games==(48 if plan['fixture'] else 1536),'incomplete')


def details(index,seat,stream,seed,rows):
    # The same row can be reused across seeds only for A and I.
    a,m=rows['A'],rows['M']
    first=next((t for t,(x,y) in enumerate(zip(a['trace'],m['trace'])) if x!=y),None)
    cost_delta=None
    category='identical'
    if first is not None:
        step=m['steps'][first-1]
        c0,c1=[step['costs'][step['legal'].index(z['trace'][first][1])] for z in (a,m)]
        require(c0[0]==c1[0] and c0<=c1,'M must preserve minimum hits')
        category='equal' if c0==c1 else ('distance' if c0[1]!=c1[1] else 'visits')
        cost_delta=[c0,c1]
    hits={k:[t for t,d in enumerate(rows[k]['steps'],1) if d['changed']] for k in 'FM'}
    values={k:SCORE[v['outcome']] for k,v in rows.items()}
    return dict(index=index,seat=seat,stream=stream,seed=seed,scores=values,
                first_M_A=first,costs_A_M=cost_delta,category=category,overrides=hits)


def slices(graph,seat,s):
    return ['all',graph['name'],graph['family'],seat,s,s+'/'+seat,s+'/'+graph['family']]


def probes(items):
    origin=defaultdict(Counter)
    effects={k:Counter() for k in 'FM'}
    for row in items:
        v=row['scores']
        a,u=v['A'],v['U']
        origin[row['category']][str(a)+'>'+str(v['M'])]+=1
        for k,c in effects.items():
            x=v[k]
            c.update(dict(interventions=len(row['overrides'][k]),changed_games=int(bool(row['overrides'][k])),
                          new_vs_A=int(a<1 and x==1),lost_vs_A=int(a==1 and x<1),
                          kept_A_win=int(a==x==1),restored_A_win=int(a==1 and u<1 and x==1),
                          saved_A_draw=int(a==0 and u<0 and x==0),new_win_over_both=int(x==1 and max(u,a)<1),
                          U_win_lost=int(u==1 and x<1),gained_vs_U=int(u<1 and x==1),
                          lost_shared_win=int(u==a==1 and x<1),score_recovery=int(u<a and x>=a)))
            c[f'{a}/{u}/{x}']+=1
    return dict(first_cost=origin,recovery=effects)


def verdict(effects):
    gates={}
    for key in ('M-A','M-U'):
        q=effects[key]
        rules=dict(lower=q['all']['wins_ci'][0]>0,
                   seeds={s:q[s]['wins']>0 for s in SEEDS},
                   families={f:q[f]['net']>=0 for f in sg.FAMILIES},
                   seats={s:q[s]['net']/q[s]['n']>=-.10 for s in SEATS})
        gates[key]=dict(**rules,passed=rules['lower'] and all(all(rules[t].values())
                                         for t in ['seeds','families','seats']))
    return gates


def report(folder,graphs):
    rows=g.prior.old.external(folder)
    counts=defaultdict(lambda:defaultdict(list))
    paired={k:defaultdict(list) for k in COMPARE}
    groups=defaultdict(list)
    for (i,seat,stream),batch in rows.items():
        require(set(batch)==set(COLUMNS),'incomplete pairing')
        for s in SEEDS:
            data={k:batch[k if k in 'AI' else k+'/'+s] for k in 'AIUMF'}
            item=details(i,seat,stream,s,data)
            for tag in slices(graphs[i],seat,s):
                groups[tag].append(item)
                for k,v in data.items():
                    if k in 'AI' and s==SEEDS[1] and not tag.startswith(s):
                        continue
                    counts[tag][k].append(v)
                for key in COMPARE:
                    paired[key][tag].append((data[key[0]],data[key[-1]]))
    totals={t:{k:g.prior.absolute(seq) for k,seq in groups_.items()} for t,groups_ in counts.items()}
    effects={k:{t:g.cell(seq) for t,seq in group.items()} for k,group in paired.items()}
    rng=Random(99030)
    n=len(graphs)//2
    samples=[[offset+rng.randrange(n) for offset in (0,n) for _ in range(n)] for _ in range(4000)]
    for levels in effects.values():
        combined=levels['all']
        for metric in ('wins','net'):
            vals=[levels[graph['name']][metric] for graph in graphs]
            totals_=sorted(sum(vals[i] for i in ids) for ids in samples)
            combined[metric+'_ci']=[totals_[i]/combined['n'] for i in (99,3899)]
            combined[metric+'_delta']=sum(vals)/combined['n']
            combined[metric+'_graphs']=[sum(x>0 for x in vals),sum(x<0 for x in vals)]
    return dict(counts=totals,comparisons=effects,gates=verdict(effects),draws=sha(samples),
                diagnostics={tag:probes(seq) for tag,seq in groups.items()}),groups['all']


def accounting(root,tables,plan):
    used=set()
    for lane in TRACKS:
        file=root/lane/'external.jsonl'
        if file.is_file():
            for line in file.read_bytes().splitlines():
                if line.startswith(b'{"opened":'):
                    used.add(json.loads(line)['opened'])
    ledger={k:v.copy() for k,v in tables.items()}
    for b in plan['test']:
        ledger['retired' if b['name'] in used else 'unused'][b['name']]=b['signature']
    g.prior.union(ledger)
    return ledger


def controller(root,stamp,fixture=False,verify=False):
    from harness import priority_audit as audit
    require(g.seal(root)==stamp,'seal')
    plan=read(root/'plan.json')
    require(plan['fixture'] is fixture and plan['rules']==RULES and duel.TURNS==12,'contract')
    tables={k:{} for k in ['retired','reserved','unused']}
    if not fixture:
        src,models,tables=sources()
        require(plan['source']==src and plan['models']==models,'original checkpoints')
        audit.graphs(plan['test'],tables)
    lanes=TRACKS[:1] if fixture else TRACKS
    def retain(file,obj):
        g.retain(root/file,obj,verify)
    retain('started.json',dict(seal=stamp,plan=sha(plan),fixture=fixture))
    try:
        for lane in lanes:
            folder=root/lane
            if verify:
                retain(lane+'/audit.json',audit.lane(plan,folder))
            else:
                folder.mkdir()
                for stage in ('collect','audit'):
                    subprocess.run([sys.executable,'-B','-m','harness.priority_test',stage,str(root),stamp,lane],
                                   check=True,timeout=120)
        require(g.seal(root)==stamp,'changed sources')
        if not fixture:
            g.prior.old.paired(root)
        proof=read(root/'main/audit.json')
        out,items=report(root/'main',plan['test'])
        for lane in lanes:
            audit.summary(plan,root/lane,out,items)
        retain('report.json',out)
        retain('paired.json',items)
        ledger=accounting(root,tables,plan)
        require(len(ledger['retired'])==len(tables['retired'])+len(plan['test']),'missing used maps')
        for k,v in ledger.items():
            retain(k+'.json',v)
        rec=dict(fixture=fixture,seal=stamp,plan=sha(plan),origin=sha(plan['source']),report=sha(out),
                 pairs=sha(items),gates=out['gates'],tracks=len(lanes),per_track={p.name:g.filehash(p)
                 for p in (root/'main').iterdir()},games_per_track=proof['games'],turns_per_track=proof['turns'],
                 attempts=sum(t['attempt']+1 for t in plan['test']),counts={k:len(t) for k,t in ledger.items()},
                 tables={k:sha(t) for k,t in ledger.items()},excluded=sha(g.prior.union(ledger)),
                 train=False,write_back=False)
        require(not (root/'STOP.json').exists(),'stopped')
        retain('receipt.json',rec)
        return rec
    except BaseException as e:
        if not verify:
            ledger=accounting(root,tables,plan)
            put(root/'STOP.json',dict(error=type(e).__name__,message=str(e),seal=stamp,tables=ledger,
                                       excluded=sha(g.prior.union(ledger))))
        raise


def readonly():
    from harness import priority_audit
    def deny(event,args):
        if event.startswith(('socket.','subprocess.','os.spawn','os.exec')) or event in ('os.system','os.fork',
            'os.remove','os.mkdir','os.rename','os.posix_spawn') or (event=='open' and args[2]&3):
            raise RuntimeError('read only')
    sys.addaudithook(deny)
    def guard(frame,event,arg):
        if event=='call' and frame.f_code.co_name in ('play','worker','collect','fit','train'):
            raise RuntimeError('no play or fit')
    sys.setprofile(guard)


if __name__=='__main__':
    from harness import priority_audit as audit
    op,path,*more=sys.argv[1:]
    root=Path(path).resolve()
    if op=='plan':
        src,models,tables=sources()
        put(root/'plan.json',plan_for(src,models,graphs(tables),False))
    elif op in ('collect','audit'):
        stamp,lane=more
        plan=read(root/'plan.json')
        require(lane in TRACKS and g.seal(root)==stamp and read(root/'started.json')==
                dict(seal=stamp,plan=sha(plan),fixture=plan['fixture']),'child binding')
        if op=='collect':
            worker(plan,root/lane)
        else:
            put(root/lane/'audit.json',audit.lane(plan,root/lane))
    elif op in ('verify','run'):
        if op=='verify':
            readonly()
        result=controller(root,more[0],verify=op=='verify')
        print(sha(result),result['games_per_track'],result['gates'])
    else:
        raise ValueError('mode')
