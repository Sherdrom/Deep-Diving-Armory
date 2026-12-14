"""Read-only verifier for a staged turn. Never call the training or evaluation drivers."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
from random import Random
import json
import os
import sys

from harness import verified_step as s
from harness.verified_step import a, d, l, f, RUN, SEEK, ROLES, encode, read, require, sha


def stats(pairs):
    def count(games):
        ys = [game[0] for game in games]
        return dict(wins=ys.count(1),losses=ys.count(-1),draws=ys.count(0),net=sum(ys),
                    success=ys.count(1)/len(ys))
    x,y = map(count,zip(*pairs))
    return dict(before=x,after=y,delta=(y['net']-x['net'])/len(pairs),
                success_delta=(y['wins']-x['wins'])/len(pairs),
                changed=sum(u[1]!=v[1] for u,v in pairs),outcomes=sum(u[0]!=v[0] for u,v in pairs))


def verify(game,b,start,seeker,runner,stream):
    result,path = game
    require(type(result) is int and 2<=len(path)<=13 and path[0]==list(start[:2]),'Bad record')
    for t,((x,y),(i,j)) in enumerate(zip(path,path[1:]),1):
        require(i in b.links[x] and j in b.links[y], 'Illegal edge')
        score = -1 if i==j or (i==y and j==x) else int(j==start[2])
        require((score!=0 or t==12)==(t==len(path)-1), 'Wrong terminal time')
    require(score==result,'Wrong runner reward')
    return d.verify((-result,path),b,tuple(start),seeker,runner,stream)


def nomination(folder,plan,state,info,foes,old_weights):
    rows = d.log_rows(folder/'training.jsonl')
    require(len(rows)==9 and plan['seed']==69003,'Wrong optimizer')
    slots = []
    for name in a.duel.MAPS:
        b = a.duel.Board.load(name)
        starts = a.duel.openings(b,'41001/'+name,16)
        require(starts==list(map(tuple,plan['dev'][name])),'Wrong dev')
        for j,start in enumerate(starts):
            stream = f"69004/{info['step']}/{name}/{j}"
            require(plan['streams'][name][j]==stream,'Training stream')
            slots.extend((b,start,role,stream) for role in ('active','fixed'))
    rng,totals = Random(69003),Counter()
    center = state['models'][RUN][info['incumbent']]['weights']
    trials,eligible = [],[]
    for k,row in enumerate(rows):
        if k:
            if k==5 and eligible:
                center = trials[min(eligible)[1]]['weights']
            width = [r if k<=4 else max(r//2,1) for r in a.rg.WIDTH]
            delta = [rng.randint(-r,r) for r in width]
            w = [x+y for x,y in zip(center,delta)]
            require(delta==plan['offsets'][k-1] and w not in old_weights, 'Proposal provenance')
            actor = a.rg.policy(w)
        else:
            w = None
            actor = f.q.player(state,RUN,info['incumbent'])
        games = row['games']
        require(row['trial']==k and len(games)==len(slots)==64,'Incomplete trial')
        for game,(b,start,role,stream) in zip(games,slots):
            totals['actions'] += verify(game,b,start,foes[role],actor,stream)
            totals[role] += 1
        result = stats(list(zip(rows[0]['games'],games)))
        net = result['after']['net']
        trials.append(dict(weights=w,net=net,**result))
        if k and result['changed']:
            eligible.append((-net,k))
    best = min(eligible)[1] if eligible else None
    require(totals['active']==totals['fixed']==288 and totals['history']==0,'Unexpected training seats')
    require(encode(dict(selected=best,trials=trials))==(folder/'search.json').read_bytes(),'Bad nomination')
    candidate = None
    if best is not None:
        files = s.manifest(folder)
        candidate = dict(rules=a.duel.RULES,side=RUN,source=s.CODE,parent=info['incumbent'],trial=best,
                         weights=trials[best]['weights'],input=files['input.json'],
                         training=files['training.jsonl'],search=files['search.json'])
    require(encode(candidate)==(folder/'candidate.json').read_bytes(), 'Broken candidate identity')
    return candidate,totals


def assessment(folder,plan,state,info,foes,child):
    if child is None:
        require(not (folder/'evaluation.jsonl').exists() and not (folder/'opened.jsonl').exists(),
                'Unnominated holdout')
        return None,{}
    rows = d.log_rows(folder/'evaluation.jsonl')
    require(len(rows)==32 and d.log_rows(folder/'opened.jsonl')==
            [[g['name'],g['signature']] for g in plan['graphs']], 'Holdout exposure')
    actors = (f.q.player(state,RUN,info['incumbent']),a.rg.policy(child['weights']))
    groups = {k:[] for k in ('total',*a.sg.FAMILIES,*ROLES)}
    blocks = {k:[] for k in a.sg.FAMILIES}
    totals = Counter()
    for j,(row,g) in enumerate(zip(rows,plan['graphs'])):
        b = a.sg.board(g['n'],g['edges'])
        start, = a.duel.openings(b,'69002/'+g['name'],1)
        require(g['start']==list(start) and row['graph']==g['name'] and set(row['games'])==set(ROLES),
                'Holdout mapping')
        gain = 0
        for role in ROLES:
            pairs = row['games'][role]
            require(len(pairs)==2, 'Expected two shared streams')
            for k,(old,new) in enumerate(pairs):
                seed = f"69005/{info['step']}/{j}/{k}"
                require(g['streams'][k]==seed,'Wrong paired stream')
                for game,actor in zip((old,new),actors):
                    totals['actions'] += verify(game,b,start,foes[role],actor,seed)
                    totals[role] += 1
                for name in ('total',g['family'],role):
                    groups[name].append((old,new))
                gain += new[0]-old[0]
        blocks[g['family']].append(gain)
    require([len(x) for x in groups.values()]==[192,96,96,64,64,64]
            and all(totals[r]==128 for r in ROLES),'Pair counts')
    scores = {k:stats(rows) for k,rows in groups.items()}
    flat = [n for family in a.sg.FAMILIES for n in blocks[family]]
    draws = s.v.m.draws(69025)
    boot = sorted(sum(flat[j] for j in ix) for ix in draws)
    interval = [boot[99]/192,boot[3899]/192]
    gates = dict(interval=interval[0]>0,families=min(scores[k]['delta'] for k in a.sg.FAMILIES)>=0,
                 opponents=min(scores[k]['delta'] for k in ROLES)>=-.10,
                 success=scores['total']['after']['wins']>=scores['total']['before']['wins'])
    return dict(blocks=blocks,scores=scores,interval=interval,gates=gates),totals


def audit(root,key,where,track,nonce,paths):
    s.forbid_games()
    require(track in s.TRACKS and where in ('pending','commit') and len(nonce)==48, 'Bad challenge')
    base = root/'experiment/base'
    folder = root/'experiment'/where/track
    plan = s.sealed(root,key)
    before = s.binding(plan,base,folder,nonce)
    src = s.origin(paths)
    require(plan['anchor']==src['anchor'] and plan['dev']==src['dev']
            and s.manifest(base)=={k+'.json':sha(obj) for k,obj in src.items()}, 'Origin drift')
    state = src['current']
    roster = l.roster(state)
    info = dict(**roster,previous=sha(src['anchor']),plan=sha(plan),event=s.event(plan))
    require(info==read(folder/'input.json') and roster==src['anchor']['roster']
            and src['quarantine']['status']=='STOP', 'Wrong prior or roster')
    excluded = {**src['retired'],**src['reserved'],**src['unused']}
    l.extend(excluded,plan['graphs'])
    for j,g in enumerate(plan['graphs']):
        require(g['n']==32+j%16 and 0<=g['attempt']<4 and g['name']==f"r69/{g['family']}/{g['n']}"
                and len(g['edges'])==g['n']-1+(2 if j<16 else g['n']//2), 'Bad graph cell')
    foes = {r:f.q.player(state,SEEK,roster[r]) for r in ROLES}
    child,training = nomination(folder,plan,state,info,foes,src['old_weights'])
    report,testing = assessment(folder,plan,state,info,foes,child)
    expected = deepcopy(state)
    expected['step'] += 1
    action = 'retain'
    delta = {}
    if child:
        delta = {g['name']:g['signature'] for g in plan['graphs']}
        expected['models'][RUN][sha(child)] = child
        if all(report['gates'].values()):
            action = 'promote'
            expected['former'][RUN],expected['pointers'][RUN] = info['incumbent'],sha(child)
        else:
            expected['rejected'][RUN].insert(0,sha(child))
    verdict = dict(side=RUN,step=expected['step'],incumbent=info['incumbent'],report=report,
                   action=action,candidate=sha(child) if child else None)
    unused = src['unused'] if child else {**src['unused'],**{g['name']:g['signature'] for g in plan['graphs']}}
    for name,obj in [('decision',verdict),('current',expected),('retired',{**src['retired'],**delta}),
                     ('unused',unused),('reserved',src['reserved']),('delta',delta)]:
        require(encode(obj)==(folder/(name+'.json')).read_bytes(), 'Audit mismatch: '+name)
    s.validate(expected)
    require(before==s.binding(plan,base,folder,nonce), 'Changed during audit')
    receipt = dict(status='PASS',binding=before,checks=dict.fromkeys(s.CHECKS,True),
                   training=training,evaluation=testing,decision=sha(verdict),state=sha(expected))
    return dict(receipt,id=sha(receipt))


if __name__=='__main__':
    root,key,where,track,nonce = sys.argv[1:6]
    proof = audit(Path(root),key,where,track,nonce,list(map(Path,sys.argv[6:])))
    print(json.dumps(dict(pid=os.getpid(),receipt=proof)))
