"""Read-only audit from ordered references, private draws and raw terminal traces."""
from collections import Counter
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from random import Random
import json
import os
import sys

from harness import following as f
from harness.following import RUN, SEEK, SIDES, ARMS, ROLES, FAMILIES, a, b, d, l, sha, read, require
from harness.step_audit import stats


def loaded(side,model):
    key = sha(model)
    w = model.get('weights')
    tag = ['linear',w] if w is not None else ['script',model['version']]
    who = sha([side,a.duel.RULES,tag])
    if w==[0]*7:
        # Independent of either linear policy implementation.
        actor = a.duel.Policy('uniform',lambda board,view,u:view.legal[int(u*len(view.legal))])
    else:
        actor = l.policy(dict(models={side:{key:model}}),side,key)
    return who,actor


class Games:
    def __init__(self,folder,plan):
        self.rows = d.log_rows(folder/'matches.jsonl')
        self.seen = {}
        self.opened = {}
        self.volume = {}
        self.actions = 0
        self.banned = set(plan['source']['banned'])
        self.boards = {k:a.duel.Board.load(k) for k in a.duel.MAPS}
        self.boards.update({g['name']:a.sg.board(g['n'],g['edges']) for job in plan['batches'] for g in job})

    def check(self,stage,index,side,ours,foe,name,start,stream,g=None):
        (s,left),(r,right) = (ours,foe) if side==SEEK else (foe,ours)
        external = stage=='test'
        require(((s in self.banned)+(r in self.banned))==int(external),'External seat leakage')
        key = (name,tuple(start),stream,s,r)
        cnt = self.volume.setdefault(stage,Counter())
        cnt['logical'] += 1
        require(type(index) is int and 0<=index<len(self.rows),'Bad reference')
        if key not in self.seen:
            require(index==len(self.seen),'Not canonical first use')
            self.seen[key] = index
            cnt['opened'] += 1
            row = self.rows[index]
            require(row==dict(map=name,start=list(start),seed=stream,seeker=s,runner=r,game=row['game']),
                    'Bad reuse identity')
            if g:
                self.opened[name] = g['signature']
            result,path = row['game']
            self.actions += d.verify(row['game'],self.boards[name],tuple(start),left,right,stream)
            for t,((x,y),(i,j)) in enumerate(zip(path,path[1:]),1):
                raw = 1 if i==j or (i==y and j==x) else -int(j==start[2])
                require((raw!=0 or t==12)==(t==len(path)-1),'Wrong end time')
            require(raw==result,'Bad payoff')
        require(index==self.seen[key],'Incorrect reuse index')
        score,trace = self.rows[index]['game']
        return (score if side==SEEK else -score),trace


@lru_cache(None)
def samples(seed):
    rng = Random(seed)
    return [[rng.choice(range(start,start+16)) for start in (0,16) for _ in range(16)] for _ in range(4000)]


def interval(blocks,n,seed):
    boot = sorted(sum(blocks[j] for j in row) for row in samples(seed))
    return [boot[99]/n,boot[3899]/n]


def paired(audit,stage,job,indices,side,actors,opponents):
    rows = []
    require(len(indices)==64*len(opponents),'Wrong paired volume')
    for j,g in enumerate(job):
        for rep,stream in enumerate(g['streams']):
            for opp in opponents:
                ids = indices[len(rows)]
                require(len(ids)==len(actors),'Incomplete comparison')
                rows.append([audit.check(stage,k,side,actor,opp,g['name'],g['start'],stream,g)
                             for k,actor in zip(ids,actors)])
    return rows


def contrast(rows,roles,x,y,seed):
    groups = {k:[] for k in ('total',*FAMILIES,*roles)}
    blocks,changes = [],[]
    w = 2*len(roles)
    for j in range(32):
        pairs = [(r[x],r[y]) for r in rows[w*j:w*(j+1)]]
        blocks.append(sum(v[0]-u[0] for u,v in pairs))
        changes.append(sum(v[0]!=u[0] for u,v in pairs))
        groups['total'].extend(pairs)
        groups[FAMILIES[j//16]].extend(pairs)
        for k,role in enumerate(roles):
            groups[role].extend(pairs[k::len(roles)])
    return dict(scores={k:stats(pairs) for k,pairs in groups.items()},blocks=blocks,changes=changes,
                interval=interval(blocks,len(rows),seed))


def proposal(audit,plan,folder,state,arm,i,head):
    side,foe = (RUN,SEEK) if i in (1,3) else (SEEK,RUN)
    src = plan['source']
    own = state['pointers'][side]
    pool = state['models'][foe]
    live,fixed = state['pointers'][foe],src['fixed'][foe]
    seen = {loaded(foe,pool[k])[0] for k in (live,fixed)}
    require(len(seen)==2,'Duplicated opponents')
    for kind in ('former','rejected','fallback'):
        choices = [src['fallback'][foe]] if kind=='fallback' else state[kind][foe]
        hist = next((k for k in choices if loaded(foe,pool[k])[0] not in seen),None)
        if hist:
            break
    require(hist is not None,'No history')
    train = live if arm=='D' else plan['zero'][foe]
    info = dict(step=i,side=side,foe=foe,arm=arm,previous=head,plan=sha(plan),incumbent=own,
                active=live,fixed=fixed,history=hist,history_role=kind,train=train)
    require(info==read(folder/'input.json'),'Broken handoff or training seat')
    center = state['models'][side][own]['weights']
    rng = Random(70000+i)
    weights = [center]
    for _ in range(4):
        delta = [rng.randint(-8,8) for _ in center]
        for sign in (1,-1):
            weights.append([x+sign*y for x,y in zip(center,delta)])
    search = read(folder/'search.json')
    require(search['weights']==weights and len(search['indices'])==9,'Bad center or proposals')
    starts = [(m,p) for m in a.duel.MAPS for p in src['dev'][m]]
    rivals = [loaded(foe,pool[k]) for k in (train,fixed)]
    scores = []
    for trial,w in enumerate(weights):
        actor = loaded(side,dict(weights=w,side=side,rules=a.duel.RULES))
        refs = search['indices'][trial]
        require(len(refs)==32,'Trial volume')
        values = [audit.check(f'train{i}',refs[j*2+k],side,actor,rival,m,start,f'70012/{i}/{j}')[0]
                  for j,(m,start) in enumerate(starts) for k,rival in enumerate(rivals)]
        scores.append(dict(wins=values.count(1),losses=values.count(-1),draws=values.count(0),net=sum(values)))
    pick = min(range(9),key=lambda k:(-scores[k]['net'],k))
    require(search['scores']==scores and pick==search['selected'],'Wrong training winner')
    child = None
    if pick:
        child = dict(weights=weights[pick],parent=own,side=side,rules=a.duel.RULES,trial=pick,
                     input=sha(info),search=sha(search))
    require(child==read(folder/'candidate.json'),'Wrong frozen model')
    return info,child


def decision(audit,plan,folder,state,info,child):
    side,foe,i = info['side'],info['foe'],info['step']
    out = deepcopy(state)
    out['step'] = i
    report = key = None
    action = 'retain'
    if child:
        key = sha(child)
        out['models'][side][key] = child
        actors = [loaded(side,out['models'][side][k]) for k in (info['incumbent'],key)]
        opponents = [loaded(foe,state['models'][foe][info[r]]) for r in ROLES]
        rows = paired(audit,f'gate{i}',plan['batches'][i-1],read(folder/'evaluation.json'),
                      side,actors,opponents)
        report = contrast(rows,ROLES,0,1,70025+i)
        scores = report['scores']
        gates = dict(interval=report['interval'][0]>0,families=min(scores[k]['delta'] for k in FAMILIES)>=0,
                     opponents=min(scores[k]['delta'] for k in ROLES)>=-.10,
                     success=scores['total']['after']['wins']>=scores['total']['before']['wins'])
        report['gates'] = gates
        if all(gates.values()):
            action = 'promote'
            out['former'][side].insert(0,info['incumbent'])
            out['pointers'][side] = key
        else:
            out['rejected'][side].insert(0,key)
    else:
        require(not (folder/'evaluation.json').exists(),'Holdout without nomination')
    expected = dict(step=i,side=side,action=action,candidate=key,report=report,pointers=out['pointers'])
    require(read(folder/'decision.json')==expected,'Bad adjudication')
    return out


def verify_commit(folder,state,prior):
    seal = dict(previous=prior,step=state['step'],files=l.files(folder))
    require(read(folder/'current.json')==state and read(folder/'seal.json')==seal,'Damaged chain')
    return sha(seal)


def terminal(audit,plan,bank,states,folder,activated):
    indices = read(folder/'external.json')
    out = {}
    for side,foe in (SIDES,SIDES[::-1]):
        actors = [loaded(side,b.zero(side))]+[loaded(side,st['models'][side][st['pointers'][side]])
                                             for st in (states['D'],states['F'])]
        roles = plan['source']['external'][side]
        opp = [loaded(foe,bank[foe][k]) for k in roles]
        rows = paired(audit,'test',plan['batches'][4],indices[side],side,actors,opp)
        for name,x,y in [('D-F',2,1),('D-Z',0,1),('F-Z',0,2)]:
            out.setdefault(name,dict(sides={}))['sides'][side] = contrast(rows,roles,x,y,70030)
    for v in out.values():
        left,right = v['sides'].values()
        blocks = [x+y for x,y in zip(left['blocks'],right['blocks'])]
        changes = sum(u+v>0 for u,v in zip(left['changes'],right['changes']))
        v.update(blocks=blocks,delta=sum(blocks)/256,interval=interval(blocks,256,70030),
                 changed_graphs=changes,nonzero_graphs=sum(x!=0 for x in blocks))
    gates = dict(activated=bool(activated),interval=out['D-F']['interval'][0]>0)
    for side in SIDES:
        sc = out['D-F']['sides'][side]['scores']['total']
        for label,metric in [('success','wins'),('net','net')]:
            gates[side+'_'+label] = sc['after'][metric]>=sc['before'][metric]
    return dict(contrasts=out,gates=gates,activated=activated,support=all(gates.values()))


def check(folder,plan,bank,ledgers):
    audit = Games(folder,plan)
    states,heads = {},{}
    for arm in ARMS:
        require({t.name for t in (folder/arm).iterdir()}==set('01234'),'Unexpected league step')
        initial = read(folder/arm/'0/current.json')
        require(initial['pointers']==plan['zero'] and initial['arm']==arm and initial['step']==0 and
                initial['plan']==sha(plan),'Wrong start')
        for side in SIDES:
            expected = {plan['source'][role][side]:bank[side][plan['source'][role][side]]
                        for role in ('fixed','fallback')}
            expected[plan['zero'][side]] = b.zero(side)
            require(initial['models'][side]==expected and not initial['former'][side]
                    and not initial['rejected'][side], 'Imported contender or external model')
        states[arm] = initial
        heads[arm] = verify_commit(folder/arm/'0',initial,sha(plan))
    activated = []
    for i in range(1,5):
        choices = {}
        locks = read(folder/f'lock-{i}.json')
        for arm in ARMS:
            path = folder/arm/str(i)
            subset = {k:v for k,v in l.files(path).items() if k in ('input.json','search.json','candidate.json')}
            require(locks[arm]==sha(subset),'Altered nomination after lock')
            choices[arm] = proposal(audit,plan,path,states[arm],arm,i,heads[arm])
        D,F = choices['D'][0],choices['F'][0]
        foe = D['foe']
        if states['D']['models'][foe][D['train']]['weights']!=states['F']['models'][foe][F['train']]['weights']:
            require(F['train']==plan['zero'][foe] and any(read(folder/'D'/str(j)/'decision.json')['candidate']==D['train']
                            and read(folder/'D'/str(j)/'decision.json')['action']=='promote'
                            for j in range(1,i)),'No actual promotion')
            activated.append(i)
        for arm in ARMS:
            path = folder/arm/str(i)
            states[arm] = decision(audit,plan,path,states[arm],*choices[arm])
            heads[arm] = verify_commit(path,states[arm],heads[arm])
        if i==1:
            require(read(folder/'D/1/search.json')==read(folder/'F/1/search.json'),'First step mismatch')
            if choices['D'][1]:
                require(read(folder/'D/1/evaluation.json')==read(folder/'F/1/evaluation.json'),'Unshared step 1')
    require(read(folder/'final.json')==dict(heads=heads,pointers={k:v['pointers'] for k,v in states.items()}),
            'Wrong terminal lineup')
    report = terminal(audit,plan,bank,states,folder,activated)
    require(report==read(folder.parent/'report.json'),'Wrong paired final analysis')
    n = sum(v['logical'] for v in audit.volume.values())
    opened = len(audit.rows)
    require(n<=6144 and opened==len(audit.seen)<=5472 and audit.volume['test']['logical']==768 and
            read(folder/'budget.json')==dict(logical=n,opened=opened,reused=n-opened),'Bad accounting')
    unused = ledgers['unused'].copy()
    for batch in plan['batches']:
        for g in batch:
            if g['name'] not in audit.opened:
                unused[g['name']] = g['signature']
    require(d.log_rows(folder/'opened.jsonl')==[list(item) for item in audit.opened.items()]
            and audit.opened==read(folder/'delta.json') and unused==read(folder/'unused.json')
            and read(folder/'retired.json')=={**ledgers['retired'],**audit.opened}
            and read(folder/'reserved.json')==ledgers['reserved'],'Lost or duplicate exposure')
    return dict(actions=audit.actions,volume=audit.volume,heads=heads,materials=sha(f.materials(folder)),
                report=sha(report),plan=sha(plan),activated=activated)


if __name__=='__main__':
    f.previous.forbid_games()
    root,path,key = Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3]
    inputs = f.inputs(root,path,key)
    proofs = {k:check(root/'experiment'/k,*inputs) for k in ('main','replay')}
    print(json.dumps(dict(pid=os.getpid(),**proofs)))
