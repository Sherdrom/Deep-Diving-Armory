"""Read-only audit. No policy-gradient calls, episodes, training logs or past scores."""
from collections import Counter, defaultdict
from math import exp, fsum
from pathlib import Path
from random import Random
import sys

from harness import escape_audit as ref, escape_study as old
from harness.escape_study import require, duel, sha, encode, read, board, actor, sg


def probabilities(values):
    raw=[exp(x-max(values)) for x in values]
    return [x/fsum(raw) for x in raw]


def sample(p,moves,u):
    return next((m for i,m in enumerate(moves) if u<sum(p[:i+1],0.0)),moves[-1])


def trace(b,g,stream,row,weights,foe,avoid,stats):
    path=row['trace']
    require(duel.referee(b,g['start'],path)==row['outcome'] and len(row['steps'])==len(path)-1,'terminal')
    draws=[Random(stream+'/'+c) for c in 'sr']
    key=row['name'].split('/')[0]
    for t,(s1,r1) in enumerate(path[1:]):
        s,r=path[t]
        sv=ref.view(b,[x for x,_ in path[:t+1]],r,g['start'][2])
        rv=ref.view(b,[x for _,x in path[:t+1]],s,g['start'][2])
        require(foe.choose(b,sv,draws[0].random())==s1,'opponent or private draw')
        u=draws[1].random()
        a=avoid.choose(b,rv,u)
        step=row['steps'][t]
        require(step['u']==u and step['dest']==r1 and step['legal']==list(rv.legal),'private draw or order')
        stats['turns']+=1
        stats['choice_turns']+=int(len(rv.legal)>1)
        if key=='A':
            require(a==r1 and set(step)=={'u','dest','legal'},'A action')
            continue
        logits,_,costs=ref.scores(b,rv,weights)
        p=probabilities(logits)
        require(step['logits']==logits and step['p']==p,'logits or probability')
        zero=[-0.5*len({y for y in costs if y<x}) for x in costs]
        require(ref.greedy(zero,rv.legal,u)==a,'parent tie rule')
        if key=='Z':
            alt=ref.scores(b,rv,ref.start(90002))[0]
            require(logits==alt==zero and probabilities(alt)==p,'initial score equivalence')
        greedy=ref.greedy(logits,rv.legal,u)
        stochastic=sample(p,rv.legal,u)
        is_g=key.endswith('_G')
        require((greedy if is_g else stochastic)==r1,'execution rule')
        stats['ties' if logits.count(max(logits))>1 else 'unique_max']+=1
        stats['greedy_vs_sample_here']+=int(greedy!=stochastic)
        baseline=a if is_g else sample(probabilities(zero),rv.legal,u)
        stats['changed_by_residual_here']+=int(baseline!=r1)
        stats['residual_nonzero']+=int(logits!=zero)


def check_lane(root,lane):
    plan=read(root/'plan.json')
    roles=plan['source']['roles']
    models=plan['models']
    require(sha(models)==plan['bank'] and plan['contract']==old.net.SPEC,'version')
    versions={'A':dict(rule='avoid/1',id=roles['A']['id']),
              'Z':dict(rule='S',zero=[sha(ref.start(n)) for n in (90001,90002)],contract=plan['contract'])}
    weights={'A':None,'Z':ref.start(90001)}
    for seed in (90001,90002):
        for arm in 'TP':
            m=models[f'{arm}/{seed}']
            require((m['name'],m['seed'],m['updates'],m['contract'])==(arm,seed,8,plan['contract']),'source')
            for mode in 'GS':
                name=f'{arm}_{mode}/{seed}'
                versions[name]=dict(rule=mode,id=sha(m),training=m['training'])
                weights[name]=m['weights']
    require(versions==plan['columns'],'column identity')
    avoid=actor(roles,'A')
    stats={k:Counter() for k in versions}
    records=ref.rows(root/lane/'external.jsonl')
    for i,g in enumerate(plan['test']):
        b=board(g)
        require(next(records)==dict(opened=g['name']),'graph marker')
        for seat in ('active','fixed','history'):
            foe=actor(roles,seat)
            for stream in g['streams']:
                for name,v in versions.items():
                    row=next(records)
                    require((row['index'],row['seat'],row['foe'],row['stream'],row['name'],row['identity'])==
                            (i,seat,roles[seat]['id'],stream,name,sha(v)),'version, stream or pairing')
                    trace(b,g,stream,row,weights[name],foe,avoid,stats[name])
                    stats[name]['games']+=1
    require(next(records,None) is None,'overrun')
    games=sum(x['games'] for x in stats.values())
    require(games==(60 if plan['fixture'] else 1920),'budget')
    return dict(games=games,turns=sum(x['turns'] for x in stats.values()),columns=stats)


def verify_report(report,rows,graphs):
    # Signed contrasts are independently specified. A and Z have one observation per base.
    formulas={'interaction':(1,-1,-1,1,0,0),'T_S-P_S':(1,-1,0,0,0,0),
              'T_G-P_G':(0,0,1,-1,0,0),'T_S-T_G':(1,0,-1,0,0,0),
              'P_S-P_G':(0,1,0,-1,0,0),'T_S-A':(1,0,0,0,-1,0),
              'T_G-A':(0,0,1,0,-1,0),'T_S-Z':(1,0,0,0,0,-1),'P_S-Z':(0,1,0,0,0,-1)}
    names=['T_S','P_S','T_G','P_G','A','Z']
    counts=defaultdict(lambda:defaultdict(Counter))
    cells=defaultdict(lambda:defaultdict(Counter))
    for (i,seat,stream),data in rows.items():
        for seed in ('90001','90002'):
            values=[data[k+'/'+seed] if k not in ('A','Z') else data[k] for k in names]
            scores=[{'meet':-1,'swap':-1,'escape':1,'timeout':0}[a['outcome']] for a in values]
            for tag in (graphs[i]['name'],seat,graphs[i]['family'],seed,'all'):
                for name,x in zip(names,scores):
                    if seed=='90002' and tag!=seed and name in ('A','Z'):
                        continue
                    counts[tag][name].update(dict(wins=int(x>0),draws=int(x==0),losses=int(x<0),net=x))
                for key,coef in formulas.items():
                    c=cells[key][tag]
                    c['n']+=1
                    c['wins']+=sum(w for w,x in zip(coef,scores) if x==1)
                    c['net']+=sum(w*x for w,x in zip(coef,scores))
                    if key!='interaction':
                        a,b=coef.index(1),coef.index(-1)
                        c['paths']+=int(values[a]['trace']!=values[b]['trace'])
                        c['scores']+=int(scores[a]!=scores[b])
                        c['endings']+=int(values[a]['outcome']!=values[b]['outcome'])
                        c[f'{scores[b]}>{scores[a]}']+=1
    require(sha(counts)==sha(report['counts']) and set(formulas)==set(report['contrasts']),'totals')
    strata=[[i for i,g in enumerate(graphs) if g['family']==label] for label in sg.FAMILIES]
    rng=Random(91030)
    resamples=[[rng.choice(group) for group in strata for _ in group] for _ in range(4000)]
    require(sha(resamples)==report['draws'],'paired sampling')
    width=len(rows)*2
    for key,group in cells.items():
        result=report['contrasts'][key]
        require(set(group)==set(result),'slices')
        for tag,c in group.items():
            r=result[tag]
            require(all(r[k]==v for k,v in c.items() if '>' not in k),'contrast direction')
            if key!='interaction':
                left,right=key.split('-')
                require(r['transitions']=={k:v for k,v in c.items() if '>' in k},'transition')
                for col,arm in [('target',left),('reference',right)]:
                    scale=2 if arm in ('A','Z') and tag not in ('90001','90002') else 1
                    require(r[col]=={k:v*scale for k,v in counts[tag][arm].items()},'reference weight')
        allrow=result['all']
        require(group['all']['n']==width,'denominator')
        for metric in ('wins','net'):
            bygraph=[group[g['name']][metric] for g in graphs]
            dist=sorted(sum(map(bygraph.__getitem__,indices))/width for indices in resamples)
            require(allrow[metric+'_ci']==[dist[99],dist[3899]] and
                    allrow[metric+'_delta']==group['all'][metric]/width and
                    allrow[metric+'_graphs']==[sum(x>0 for x in bygraph),sum(x<0 for x in bygraph)],'bootstrap')
    require(report['interaction']==(report['contrasts']['interaction']['all']['wins_ci'][0]>0)
            and report['sampling_advantage']==(min(cells['T_S-P_S'][s]['wins'] for s in ('90001','90002'))>0
            and report['contrasts']['T_S-P_S']['all']['wins_ci'][0]>0),'verdict')


if __name__=='__main__':
    old.guard('audit')
    sys.stdout.buffer.write(encode(check_lane(Path(sys.argv[1]),sys.argv[2])))
