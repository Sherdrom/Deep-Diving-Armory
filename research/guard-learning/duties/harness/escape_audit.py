"""Reconstruct policy, score-function gradients and paired estimates from raw traces, no play or fit."""
from collections import Counter,defaultdict
from math import exp,fsum,isfinite,tanh
from pathlib import Path
from random import Random
import json
import sys

from harness import escape_study as study
from harness.escape_study import duel,sg,read,encode,require,sha,net


def rows(path):
    with path.open('rb') as f:
        for line in f:
            obj=json.loads(line)
            require(encode(obj)==line,'canonical record')
            yield obj


def start(seed):
    rng=Random(str(seed)+'/room-duel/init')
    weights=[]
    for _ in range(8):
        weights.extend(rng.uniform(-0.8,0.8) for _ in range(8))
        weights.append(rng.uniform(-0.1,0.1))
    return weights+[0.0]*8


def view(b,path,s,goal):
    i=path[-1]
    return duel.View(tuple(path),b.links[i],goal,s if b.distance[i][s]<3 else None)


def scores(b,v,w):
    options=[]
    costs=[]
    legal=v.legal
    for dest in legal:
        e=b.distance[dest][v.exit]
        d=len(b.links[dest])
        position=v.trail[-1]
        steps=() if v.visible is None else b.links[v.visible]
        hits=len([j for j in steps if (j,dest)==(position,v.visible) or j==dest])
        count=sum(i==dest for i in v.trail)
        x=[hits/len(steps) if steps else 0,b.distance[position][v.exit]-e,count/12,d/(1+d),
           int(e==0),int(bool(steps)),b.distance[dest][v.visible]/3 if steps else 0,(13-len(v.trail))/12,1]
        h=[tanh(fsum(a*b for a,b in zip(w[j:j+9],x))) for j in range(0,72,9)]
        costs.append((hits,e,count))
        options.append((x,h))
    logits=[fsum(a*b for a,b in zip(h,w[72:]))-len({z for z in costs if z<cost})/2
            for (_,h),cost in zip(options,costs)]
    return logits,options,costs


def greedy(values,legal,u):
    top=max(values)
    tied=[dest for dest,score in zip(legal,values) if score==top]
    return tied[int(len(tied)*u)]


def gradient(logits,options,chosen,w):
    probs=[exp(z-max(logits)) for z in logits]
    norm=fsum(probs)
    terms=zip(options,probs)
    result=[0.]*80
    for j,((x,h),prob) in enumerate(terms):
        error=(1 if j==chosen else 0)-prob/norm
        for a in range(8):
            result[72+a]+=error*h[a]
            for k in range(9):
                result[a*9+k]+=error*x[k]*w[72+a]*(1-h[a]**2)
    return result


def check_trace(b,opening,stream,record,foe,base,weights,stats,sampling):
    path=record['trace']
    require(duel.referee(b,opening,path)==record['outcome'],'terminal')
    require(len(record['logits'])==(len(path)-1 if weights else 0),'logit length')
    left,right=Random(stream+'/s'),Random(stream+'/r')
    s_hist,r_hist=[],[]
    derivatives=[]
    for j,((s,r),(sn,rn)) in enumerate(zip(path,path[1:])):
        s_hist.append(s)
        r_hist.append(r)
        seeker=view(b,s_hist,r,opening[2])
        runner=view(b,r_hist,s,opening[2])
        require(foe.choose(b,seeker,left.random())==sn,'seeker choice')
        draw=right.random()
        ref=base.choose(b,runner,draw)
        stats['turns']+=1
        if not weights:
            require(ref==rn,'frozen reference')
            continue
        logits,options,costs=scores(b,runner,weights)
        require(record['logits'][j]==logits,'feature/logit drift')
        if not any(weights[72:]):
            require(greedy(logits,runner.legal,draw)==ref,'initial policy identity')
            stats['initial_checks']+=1
        require(ref==greedy([-len({z for z in costs if z<k}) for k in costs],runner.legal,draw),'residual base')
        stats['network_turns']+=1
        stats['branching_turns']+=int(len(logits)>1)
        stats['parent_ties']+=int(costs.count(min(costs))>1)
        stats['different_from_own_view_A']+=int(ref!=rn)
        if not sampling:
            require(greedy(logits,runner.legal,draw)==rn,'greedy move')
            continue
        weights_exp=[exp(z-max(logits)) for z in logits]
        total=fsum(weights_exp)
        cumulative=0.
        for i,a in enumerate(weights_exp):
            cumulative+=a/total
            if cumulative>draw:
                break
        require(runner.legal[i]==rn,'sampled action')
        derivatives.append(gradient(logits,options,i,weights))
    return [fsum(v) for v in zip(*derivatives)]


def audit_probe(plan,models,base):
    choices=[]
    ties=0
    for game in plan['train']:
        b=study.board(game)
        s,r,e=game['start']
        rng=Random('90014/'+game['name'])
        cases=[([r],s)]
        for x in b.links[s]:
            for y in b.links[r]:
                if x!=y and y!=e and [x,y]!=[r,s]:
                    cases.append(([r,y],x))
        for trail,other in cases:
            v=view(b,trail,other,e)
            u=rng.random()
            parent=base.choose(b,v,u)
            row={'A':parent}
            for seed in (90001,90002):
                logits,_,costs=scores(b,v,start(seed))
                require(parent==greedy(logits,v.legal,u)==net.actor(net.initial(seed)).choose(b,v,u),
                        'zero output must preserve exact ties')
                ties+=int(costs.count(min(costs))>1)
            for k,m in models.items():
                row[k]=greedy(scores(b,v,m['weights'])[0],v.legal,u)
            choices.append(row)
    return dict(positions=len(choices),choices=sha(choices),
                changed={k:sum(r[k]!=r['A'] for r in choices) for k in models}),ties


def verify_training(folder,plan):
    logs=rows(folder/'training.jsonl')
    updates=rows(folder/'updates.jsonl')
    roster=plan['source']['roles']
    seekers={k:study.actor(roster,k) for k in ('active','fixed')}
    parent=study.actor(roster,'A')
    boards=list(map(study.board,plan['train']))
    n=len(boards)
    require(list(rows(folder/'opened-train.jsonl'))==[g['name'] for g in plan['train']],'training exposure')
    models=read(folder/'models.json')
    require(set(models)=={'T/90001','P/90001','T/90002','P/90002'},'trained models')
    stats=Counter()
    max_error=0.
    seeds={}
    for seed in (90001,90002):
        effects=Counter()
        previous={}
        batch_log=[]
        learned=[]
        for arm in ('T','P'):
            w=start(seed)
            require(sha(w)==plan['initial'][str(seed)] and w==net.initial(seed),'initialization')
            history=[]
            for b in range(8):
                evidence=next(updates)
                raw,labels,grads,batch=[],[],[],[]
                seat_ids=defaultdict(list)
                local=Counter()
                paths=wins=0
                for i,g in enumerate(plan['train']):
                    row=next(logs)
                    role='fixed' if (i+b)%2 else 'active'
                    stream=f'90013/{seed}/{b}/{g["name"]}/{role}'
                    slot=plan['batches'][str(seed)][b]
                    require(slot['seats'][i]==role and slot['streams'][i]==stream and
                            [row[k] for k in ('index','seed','arm','batch','seat')]==[i,seed,arm,b,role],'train binding')
                    seat_ids[role].append(i)
                    grads.append(check_trace(boards[i],g['start'],stream,row,seekers[role],parent,w,stats,True))
                    batch.append(row)
                    raw.append(int(row['outcome']=='escape'))
                    local[row['outcome']]+=1
                    if arm=='T':
                        previous[b,i]=row
                    else:
                        a=previous[b,i]
                        changed=a['trace']!=row['trace']
                        if b==0:
                            require(not changed and row==dict(a,arm='P'),'paired first batch')
                        paths+=int(changed)
                        wins+=int(raw[-1]!=int(a['outcome']=='escape'))
                        effects['path_changes']+=int(changed)
                        effects['result_changes']+=int(a['outcome']!=row['outcome'])
                        effects['win_changes']+=int(raw[-1]!=int(a['outcome']=='escape'))
                labels=raw[:]
                changed={}
                for role,group in seat_ids.items():
                    original=group[:]
                    Random(f'90015/{seed}/{b}/{role}').shuffle(original)
                    require([slot['shuffle'][i] for i in group]==original and len(group)==n//2,'shuffle')
                    if arm=='P':
                        for dst,src in zip(group,original):
                            labels[dst]=raw[src]
                    changed[role]=sum(labels[i]!=raw[i] for i in group)
                    effects['labels_changed']+=changed[role]
                require([evidence[k] for k in ('seed','arm','batch','source','before','raw','assigned')]==
                        [seed,arm,b,sha(batch),w,raw,labels],'training evidence')
                target=[fsum(grad[j] for grad,credit in zip(grads,labels) if credit)/n for j in range(80)]
                actual=evidence['gradient']
                require(len(actual)==80 and all(map(isfinite,actual)),'gradient size')
                max_error=max(max_error,max(abs(y-z) for y,z in zip(target,actual)))
                require(max_error<=1e-11,'gradient error')
                w=[x+0.6*dx for x,dx in zip(w,actual)]
                require(w==evidence['after'] and all(map(isfinite,w)),'update recurrence')
                history.append(sha(evidence))
                batch_log.append(dict(arm=arm,batch=b,counts=dict(local),changed=changed,update=any(actual),
                                     paired_paths=paths if arm=='P' else None,paired_wins=wins if arm=='P' else None))
            name=f'{arm}/{seed}'
            checkpoint=models[name]
            require(checkpoint['weights']==w and checkpoint['training']==sha(history),'last update only')
            net.restore(checkpoint,sha(checkpoint),arm,seed)
            learned.append(w[:72]!=start(seed)[:72] and any(w[72:]))
        seeds[str(seed)]=dict(**effects,batches=batch_log,learned=all(learned))
    require(next(logs,None) is None and next(updates,None) is None,'excess training')
    probe,ties=audit_probe(plan,models,parent)
    require(read(folder/'probe.json')==probe,'development coverage')
    return dict(games=n*32,updates=32,actions=dict(stats),seeds=seeds,max_gradient_error=max_error,
                models=sha(models),ties=ties,**probe)


def independent_summary(blocks,graphs):
    # Aggregate from terminal strings and traces. The two seeds share reference rows.
    def outcome(row):
        return {'escape':1,'meet':-1,'swap':-1,'timeout':0}[row['outcome']]
    def stats(records):
        wins=sum(outcome(r)==1 for r in records)
        losses=sum(outcome(r)==-1 for r in records)
        return dict(wins=wins,losses=losses,draws=len(records)-wins-losses,net=wins-losses)
    full={}
    targets={'T-P','T-A','P-A','T-I','P-I','I-A'}
    for comp in targets:
        left,right=comp.split('-')
        groups=defaultdict(list)
        for (i,seat,stream),data in blocks.items():
            for seed in ([None] if comp=='I-A' else [90001,90002]):
                a,b=[data[k] if k in ('I','A') else data[k+'/'+str(seed)] for k in (left,right)]
                for label in ('all',graphs[i]['name'],graphs[i]['family'],seat,str(seed or 'shared')):
                    groups[label].append((a,b))
        cells={}
        for label,pairs in groups.items():
            a,b=zip(*pairs)
            cells[label]=dict(n=len(pairs),target=stats(a),reference=stats(b),
                wins=sum(int(outcome(x)>0)-int(outcome(y)>0) for x,y in pairs),
                net=sum(outcome(x)-outcome(y) for x,y in pairs),
                paths=len(pairs)-sum(x['trace']==y['trace'] for x,y in pairs),
                endings=len(pairs)-sum(x['outcome']==y['outcome'] for x,y in pairs),
                scores=sum(outcome(x)!=outcome(y) for x,y in pairs),
                transitions=dict(Counter(str(outcome(y))+'>'+str(outcome(x)) for x,y in pairs)))
        full[comp]=cells
    rng=Random(90030)
    strata=[[g['name'] for g in graphs if g['family']==f] for f in ('two_cycles','many_cycles')]
    draws=[[rng.choice(names) for names in strata for _ in names] for _ in range(4000)]
    for name,cells in full.items():
        a=cells['all']
        require(a['n']==len(graphs)*(6 if name=='I-A' else 12),'denominator')
        for field in ('wins','net'):
            d=sorted(sum(cells[k][field] for k in index)/a['n'] for index in draws)
            a[field+'_ci']=[d[99],d[3899]]
            a[field+'_delta']=a[field]/a['n']
            a[field+'_graphs']=[sum(cells[g['name']][field]*sign>0 for g in graphs) for sign in (1,-1)]
    return full


def verify_external(folder,plan):
    models=read(folder/'models.json')
    roles=plan['source']['roles']
    ids={k:sha(m) for k,m in models.items()}
    ids.update(A=roles['A']['id'],I=roles['I']['id'])
    contract=read(folder/'test-plan.json')
    require(contract==dict(identities=ids,roles=roles,test=plan['test'],streams=plan['streams']),'test binding')
    trained=read(folder/'train-proof.json')
    require(trained['models']==sha(models) and any(trained['changed'].values()),'stop bypass')
    trace=rows(folder/'external.jsonl')
    actors={k:study.actor(roles,k) for k in roles}
    stats=Counter()
    blocks={}
    by_name=defaultdict(Counter)
    for i,g in enumerate(plan['test']):
        require(next(trace)=={'opened':g['name']},'graph exposure')
        b=study.board(g)
        for seat in ('active','fixed','history'):
            for stream in plan['streams'][i]:
                block={}
                for _ in range(6):
                    row=next(trace)
                    name=row['name']
                    require((row['index'],row['seat'],row['stream'])==(i,seat,stream)
                            and row['identity']==ids[name] and name not in block,'duplicate or misbound test row')
                    w=models[name]['weights'] if name in models else None
                    check_trace(b,g['start'],stream,row,actors[seat],actors.get(name,actors['A']),w,by_name[name],False)
                    block[name]=row
                require(block.keys()==ids.keys(),'missing test column')
                blocks[i,seat,stream]=block
    require(next(trace,None) is None and len(blocks)==len(plan['test'])*6,'extra test data')
    for part in by_name.values():
        stats.update(part)
    result=independent_summary(blocks,plan['test'])
    t=result['T-P']
    a=result['T-A']
    eligible=all(x['labels_changed']>0 and x['path_changes']>0 for x in trained['seeds'].values())
    flags=dict(treatment=eligible,interval=t['all']['wins_ci'][0]>0,
               both_seeds=min(t[str(i)]['wins'] for i in (90001,90002))>0,
               more_escapes=a['all']['wins']>0,net=a['all']['net']>=0,
               families=min(a[f]['net'] for f in ('two_cycles','many_cycles'))>=0)
    return dict(games=6*len(blocks),actions=dict(stats),per_name=dict(by_name),summary=sha(result),gates=flags)


if __name__=='__main__':
    root,track,mode=sys.argv[1:]
    study.guard('audit')
    require(track in study.TRACKS and mode in ('train','test'),'audit request')
    folder=Path(root)/track
    plan=read(Path(root)/'plan.json')
    src,tables=study.sources()
    require(plan['source']==src,'trusted source')
    study.check_plan(plan,tables)
    result=(verify_training if mode=='train' else verify_external)(folder,plan)
    sys.stdout.buffer.write(encode(result))
