"""Two paired, independently committed zero-start lines. No prior game is a training input."""
from copy import deepcopy
from itertools import combinations
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json
import os
import subprocess
import sys

from harness import bilateral as b, verified_step as previous
from harness.bilateral import RUN, SEEK, a, d, l, digest, encode, read, require, sha

ARCHIVE = '6b062921022b429d569c4d1a4eb90bf7e0eda8763d8f1b7bce83da6fb6e7706c'
SEAL = '7ce733e8425aa8dd53e34e9863118ab2a0188ac5b91b324d861a7db4a6a553b2'
HEAD = '84380f2aea9749961396a0679a45d2609910cf4e71a1cd836071f3bbbc5f4882'
STATE = '73ae8634996c07315fca4071b9e4d20071e84c00ea31e8fd3c133ca676454454'
EXCLUDED = '5e636056ede68636eb1ba15e22f33a276256e17d4d3b54e598da1d3e15f1156e'
PLAN = '6d10b73c41f1091cd1c8e10ab6b968d7ebec2d8b47b73857a97262c0a1872467'
ARMS = ('D','F')
SIDES = (RUN,SEEK)
ROLES = ('active','fixed','history')
FAMILIES = a.sg.FAMILIES


def content(side,model):
    """Execution identity ignores provenance but includes the side, rules and entire policy."""
    require(model['rules']==a.duel.RULES and model.get('side',side)==side and
            'interface' not in model,'Invalid execution interface')
    w = model.get('weights')
    if w is not None:
        require(len(w)==7 and all(type(x) is int for x in w),'Invalid linear model')
    return sha([side,model['rules'],['linear',w] if w is not None else ['script',model['version']]])


def origin(path):
    require(digest(path.read_bytes())==ARCHIVE,'Wrong source archive')
    with TemporaryDirectory() as tmp, ZipFile(path) as z:
        root = Path(tmp)
        z.extractall(tmp)
        # Recheck both receipt bindings and material hashes, without replaying any old matches.
        ack = previous.reenter(root,SEAL,HEAD)
        folder = root/'experiment/commit/main'
        state = read(folder/'current.json')
        require(ack['state']==sha(state)==STATE and ack['step']==3,'Wrong predecessor')
        ledgers = {k:read(folder/(k+'.json')) for k in ('retired','reserved','unused')}
        dev = {k:v[:8] for k,v in read(root/'experiment/base/dev.json').items()}
        audits = read(root/'experiment/commit/receipt.json')['tickets']
    union = {k:v for table in ledgers.values() for k,v in table.items()}
    require([len(t) for t in ledgers.values()]==[1088,32,64] and
            len(union)==len(set(union.values()))==1184 and sha(union)==EXCLUDED,'Exclusion drift')
    for name in a.duel.MAPS:
        require(a.duel.openings(a.duel.Board.load(name),'41001/'+name,8)==list(map(tuple,dev[name])),
                'Changed dev slots')
    models,ptr = state['models'],state['pointers']
    def rejected(prefix):
        k, = [k for k in state['rejected'][SEEK] if k.startswith(prefix)]
        return k
    parent = models[RUN][ptr[RUN]]['parent']
    fixed = state['fixed']
    fallback = {RUN:models[RUN][parent]['parent'], SEEK:rejected('492d41d7')}
    external = {RUN:[ptr[SEEK],rejected('b3537c9b')],SEEK:[ptr[RUN],parent]}
    require(parent==state['former'][RUN] and [k[:8] for s in SIDES for k in external[s]]
            ==['8f356ce1','b3537c9b','de4238d0','26528c14'],'Wrong external roles')
    bank,ban = {},[]
    for side,other in ((RUN,SEEK),(SEEK,RUN)):
        keys = [fixed[side],fallback[side],*external[other]]
        bank[side] = {k:models[side][k] for k in keys}
        identities = [content(side,models[side][key]) for key in keys]
        require(len(set(identities))==4,'Duplicated panel')
        ban.extend(identities[2:])
        for k in keys:
            l.policy(state,side,k)
    require(l.policy(state,RUN,fallback[RUN]).version=='avoid/1'
            and l.policy(state,RUN,fixed[RUN]).version=='direct/1'
            and l.policy(state,SEEK,fixed[SEEK]).version=='scan/1','Bad fixed roster')
    src = dict(zip=ARCHIVE,seal=SEAL,head=HEAD,state=STATE,tickets=audits,excluded=EXCLUDED,dev=dev,
               fixed=fixed,fallback=fallback,external=external,banned=ban,models=sha(bank))
    return src,bank,ledgers,union


def offsets(step):
    rng = Random(70000+step)
    vectors = [[rng.randint(-8,8) for _ in range(7)] for _ in range(4)]
    return [p for vector in vectors for p in (vector,[-x for x in vector])]


def prepare(root,path):
    src,_,_,union = origin(path)
    batches = []
    seen = set(union.values())
    for i in range(1,6):
        graphs = []
        for family in FAMILIES:
            for n in range(32,48):
                name = f'r70/{i}/{family}/{n}'
                for attempt in range(4):
                    rng = Random(f'70010/{name}/{attempt}')
                    tree = {(rng.randrange(1,j),j) for j in range(2,n+1)}
                    pool = sorted(set(combinations(range(1,n+1),2))-tree)
                    edges = sorted(tree.union(rng.sample(pool,2 if family=='two_cycles' else n//2)))
                    g = dict(name=name,n=n,family=family,edges=edges,attempt=attempt)
                    sig = a.prev.invariant(g)
                    if sig not in seen:
                        seen.add(sig)
                        break
                else:
                    raise ValueError('No unused structure')
                start, = a.duel.openings(a.sg.board(n,edges),'70011/'+name,1)
                streams = [f'70013/{i}/{len(graphs)}/{r}' for r in range(2)]
                graphs.append(dict(**g,signature=sig,start=start,streams=streams))
        union = l.extend(union,graphs)
        batches.append(graphs)
    plan = dict(source=src,protocol=digest((root/'protocol.md').read_bytes()),batches=batches,
                zero={s:sha(b.zero(s)) for s in SIDES},offsets=[offsets(i) for i in range(1,5)],
                train=[[f'70012/{i}/{j}' for j in range(16)] for i in range(1,5)],
                bootstrap=list(range(70026,70031)),blocked=sha(union),
                attempts=sum(g['attempt']+1 for job in batches for g in job))
    l.write(root,'plan.json',plan)
    print(sha(plan),plan['attempts'],plan['blocked'])


def inputs(root,path,key):
    raw = (root/'sealed.sha256').read_bytes()
    require(digest(raw)==key,'Bad precommitment')
    for line in raw.decode().splitlines():
        check,name = line.split()
        require(digest((root/name).read_bytes())==check,'Sealed file changed')
    d.c.sources((root/'source.sha256').read_bytes())
    plan = read(root/'plan.json')
    src,bank,ledgers,union = origin(path)
    require(sha(plan)==PLAN and plan['source']==src and plan['protocol']==digest((root/'protocol.md').read_bytes()) and
            plan['zero']=={s:sha(b.zero(s)) for s in SIDES} and plan['attempts']<=640 and
            plan['offsets']==[offsets(i) for i in range(1,5)] and len(plan['batches'])==5 and
            plan['bootstrap']==list(range(70026,70031)),'Wrong plan')
    for i,job in enumerate(plan['batches'],1):
        union = l.extend(union,job)
        for j,g in enumerate(job):
            require(g['n']==32+j%16 and 0<=g['attempt']<4 and g['name']==f"r70/{i}/{g['family']}/{g['n']}"
                    and len(g['edges'])==g['n']-1+(2 if j<16 else g['n']//2)
                    and g['streams']==[f'70013/{i}/{j}/{k}' for k in range(2)]
                    and [tuple(g['start'])]==a.duel.openings(a.sg.board(g['n'],g['edges']),'70011/'+g['name'],1),
                    'Wrong graph cell or stream')
    require(len(union)==1344 and sha(union)==plan['blocked'] and
            plan['train']==[[f'70012/{i}/{j}' for j in range(16)] for i in range(1,5)],'Stream drift')
    return plan,bank,ledgers


def initial(plan,bank,arm):
    src = plan['source']
    models = {s:{src[k][s]:bank[s][src[k][s]] for k in ('fixed','fallback')} for s in SIDES}
    for side in SIDES:
        models[side][plan['zero'][side]] = b.zero(side)
    return dict(step=0,arm=arm,models=models,pointers=plan['zero'].copy(),plan=sha(plan),
                former={s:[] for s in SIDES},rejected={s:[] for s in SIDES})


def roster(state,plan,head):
    step = state['step']+1
    require(1<=step<=4 and state['arm'] in ARMS,'Hard stop')
    side,foe = SIDES if step%2 else SIDES[::-1]
    src = plan['source']
    for s in SIDES:
        for key,m in state['models'][s].items():
            require(key==sha(m) and content(s,m) not in src['banned'],'Invalid or external player in line')
    active,fixed = state['pointers'][foe],src['fixed'][foe]
    excluded = {content(foe,state['models'][foe][k]) for k in (active,fixed)}
    choices = [(role,k) for role in ('former','rejected') for k in state[role][foe]]
    choices.append(('fallback',src['fallback'][foe]))
    role,history = next((r,k) for r,k in choices if content(foe,state['models'][foe][k]) not in excluded)
    require(len(excluded)==2,'Overlapping seats')
    train = active if state['arm']=='D' else plan['zero'][foe]
    return dict(arm=state['arm'],step=step,previous=head,side=side,foe=foe,plan=state['plan'],
                incumbent=state['pointers'][side],train=train,active=active,fixed=fixed,
                history=history,history_role=role)


def player(state,side,key):
    model = state['models'][side][key]
    require(sha(model)==key,'Player identity')
    return content(side,model),b.reload_player(state,side,key)


class Pool:
    """Indices are shared only for exact execution inputs, in first-use order."""
    def __init__(self,folder,plan):
        self.index,self.games,self.used = {},[],{}
        self.log = (folder/'matches.jsonl').open('xb')
        self.opened = (folder/'opened.jsonl').open('xb')
        self.logical = 0
        self.plan = plan

    def get(self,name,board,start,seed,side,ours,theirs,graph=None):
        self.logical += 1
        require(self.logical<=6144,'Logical budget')
        (s,seeker),(r,runner) = d.matchup(side,ours,theirs)
        require(graph and graph['name']==name or name in a.duel.MAPS,'Map mismatch')
        if graph is None or name.split('/')[1]!='5':
            require(s not in self.plan['source']['banned'] and r not in self.plan['source']['banned'],
                    'External content before final test')
        spec = dict(map=name,start=list(start),seed=seed,seeker=s,runner=r)
        key = sha(spec)
        if key not in self.index:
            require(len(self.games)<5472,'Physical budget')
            if graph and name not in self.used:
                self.used[name] = graph['signature']
                self.opened.write(encode([name,graph['signature']]))
                self.opened.flush()
            game = a.gen.game(board,tuple(start),seeker,runner,seed)
            self.log.write(encode(dict(**spec,game=game)))
            self.index[key] = len(self.games)
            self.games.append(game)
        return self.index[key]

    def close(self):
        self.log.close()
        self.opened.close()


def train(folder,plan,state,info,pool):
    side,foe,i = info['side'],info['foe'],info['step']
    l.write(folder,'input.json',info)
    center = state['models'][side][info['incumbent']]['weights']
    weights = [center]+b.r.proposals(center,plan['offsets'][i-1])
    opp = [player(state,foe,info[k]) for k in ('train','fixed')]
    boards = {name:a.duel.Board.load(name) for name in a.duel.MAPS}
    starts = [(name,board,v) for name,board in boards.items() for v in plan['source']['dev'][name]]
    indices,scores = [],[]
    for trial,w in enumerate(weights):
        model = dict(side=side,rules=a.duel.RULES,weights=w)
        actor = (content(side,model),b.actor(model,sha(model))) if trial else player(state,side,info['incumbent'])
        ids = [pool.get(name,board,start,plan['train'][i-1][j],side,actor,p)
               for j,(name,board,start) in enumerate(starts) for p in opp]
        indices.append(ids)
        points = [d.own(side,pool.games[k])[0] for k in ids]
        scores.append(dict(net=sum(points),wins=points.count(1),losses=points.count(-1),draws=points.count(0)))
    pick = b.r.winner([row['net'] for row in scores])
    search = dict(weights=weights,scores=scores,selected=pick,indices=indices)
    l.write(folder,'search.json',search)
    child = None
    if pick:
        require(scores[pick]['net']>scores[0]['net'],'Not a strict improvement')
        child = dict(side=side,parent=info['incumbent'],rules=a.duel.RULES,weights=weights[pick],
                     trial=pick,input=sha(info),search=sha(search))
    l.write(folder,'candidate.json',child)
    return sha(l.files(folder))


def paired(pool,job,side,actors,opponents):
    rows = []
    for g in job:
        board = a.sg.board(g['n'],g['edges'])
        for seed in g['streams']:
            for opp in opponents:
                rows.append([pool.get(g['name'],board,g['start'],seed,side,p,opp,g) for p in actors])
    return rows


def interval(blocks,count,seed):
    rng = Random(seed)
    dist = sorted(sum(blocks[k+rng.randrange(16)] for k in (0,16) for _ in range(16))
                  for _ in range(4000))
    return [dist[k]/count for k in (99,3899)]


def compare(games,indices,side,roles,left,right,seed):
    groups = {k:[] for k in ('total',*FAMILIES,*roles)}
    blocks = [0]*32
    changes = [0]*32
    require(len(indices)==64*len(roles),'Pair denominator')
    for j,row in enumerate(indices):
        g = j//(2*len(roles))
        x,y = [d.own(side,games[row[k]]) for k in (left,right)]
        blocks[g] += y[0]-x[0]
        changes[g] += int(y[0]!=x[0])
        for k in ('total',FAMILIES[g//16],roles[j%len(roles)]):
            groups[k].append((x,y))
    return dict(scores={k:l.compare(v,side) for k,v in groups.items()},blocks=blocks,changes=changes,
                interval=interval(blocks,len(indices),seed))


def commit(line,state,previous):
    pending = line/'pending'
    l.write(pending,'current.json',state)
    seal = dict(step=state['step'],previous=previous,files=l.files(pending))
    l.write(pending,'seal.json',seal)
    pending.rename(line/str(state['step']))
    return sha(seal)


def restore(line,i,head):
    folder = line/str(i)
    seal = read(folder/'seal.json')
    require(sha(seal)==head and seal['files']==l.files(folder),'Changed commit')
    state = read(folder/'current.json')
    require(seal['step']==i==state['step'] and state['arm']==line.name,'Cross-arm commit')
    return state


def contest(folder,plan,bank,ledgers,pool):
    heads = {}
    for arm in ARMS:
        line = folder/arm
        (line/'pending').mkdir(parents=True)
        heads[arm] = commit(line,initial(plan,bank,arm),sha(plan))
    for i in range(1,5):
        frozen = {}
        for arm in ARMS:
            line = folder/arm
            pending = line/'pending'
            pending.mkdir()
            state = restore(line,i-1,heads[arm])
            frozen[arm] = train(pending,plan,state,roster(state,plan,heads[arm]),pool)
        l.write(folder,f'lock-{i}.json',frozen)
        if i==1:
            require(read(folder/'D/pending/search.json')==read(folder/'F/pending/search.json'),
                    'Step one must share training')
        for arm in ARMS:
            line = folder/arm
            pending = line/'pending'
            require(read(folder/f'lock-{i}.json')[arm]==sha(l.files(pending)),'Changed nomination')
            state = restore(line,i-1,heads[arm])
            info = read(pending/'input.json')
            require(info==roster(state,plan,heads[arm]),'Wrong input roster')
            child = read(pending/'candidate.json')
            report = None
            if child:
                side,foe = info['side'],info['foe']
                loaded = deepcopy(state)
                loaded['models'][side][sha(child)] = child
                actors = [player(loaded,side,k) for k in (info['incumbent'],sha(child))]
                opp = [player(state,foe,info[k]) for k in ROLES]
                indices = paired(pool,plan['batches'][i-1],side,actors,opp)
                l.write(pending,'evaluation.json',indices)
                report = compare(pool.games,indices,side,ROLES,0,1,plan['bootstrap'][i-1])
                report['gates'] = l.gates(report)
            out,decision = b.transition(state,info,child,report)
            l.write(pending,'decision.json',decision)
            heads[arm] = commit(line,out,heads[arm])
        if i==1:
            for name in ('evaluation.json','search.json'):
                paths = [folder/arm/'1'/name for arm in ARMS]
                require(all(not p.exists() for p in paths) or paths[0].read_bytes()==paths[1].read_bytes(),
                        'First step indices differ')
    states = {arm:restore(folder/arm,4,head) for arm,head in heads.items()}
    final = dict(heads=heads,pointers={arm:st['pointers'] for arm,st in states.items()})
    l.write(folder,'final.json',final)
    test = {}
    for side,foe in (SIDES,SIDES[::-1]):
        actors = [player(states['D'],side,plan['zero'][side])]
        actors += [player(states[arm],side,final['pointers'][arm][side]) for arm in ARMS]
        rivals = [player({'models':bank},foe,k) for k in plan['source']['external'][side]]
        test[side] = paired(pool,plan['batches'][4],side,actors,rivals)
    l.write(folder,'external.json',test)
    current = ledgers['retired']
    unused = ledgers['unused'].copy()
    for job in plan['batches']:
        used = sum(g['name'] in pool.used for g in job)
        require(used in (0,32),'Partial graph exposure')
        if used:
            current = l.extend(current,job)
        else:
            unused = l.extend(unused,job)
    for name,obj in [('delta',pool.used),('retired',current),('reserved',ledgers['reserved']),('unused',unused)]:
        l.write(folder,name+'.json',obj)
    l.write(folder,'budget.json',dict(logical=pool.logical,opened=len(pool.games),
                                     reused=pool.logical-len(pool.games)))


def aggregate(folder,plan):
    games = [t['game'] for t in d.log_rows(folder/'matches.jsonl')]
    activated = []
    for i in range(1,5):
        D,F = [read(folder/arm/str(i)/'input.json') for arm in ARMS]
        foe = D['foe']
        zero = plan['zero'][foe]
        require(D['train']==D['active'] and F['train']==zero,'Wrong training treatment')
        prior = read(folder/'D'/str(i-1)/'current.json')
        if content(foe,prior['models'][foe][D['train']])!=content(foe,b.zero(foe)):
            require(zero in prior['former'][foe],
                    'No real promotion')
            activated.append(i)
    indices = read(folder/'external.json')
    seed = plan['bootstrap'][-1]
    out = {}
    for name,left,right in [('D-F',2,1),('D-Z',2,0),('F-Z',1,0)]:
        by = {s:compare(games,indices[s],s,plan['source']['external'][s],left,right,seed) for s in SIDES}
        sums = [sum(v['blocks'][j] for v in by.values()) for j in range(32)]
        changes = [sum(v['changes'][j] for v in by.values()) for j in range(32)]
        out[name] = dict(sides=by,blocks=sums,delta=sum(sums)/256,interval=interval(sums,256,seed),
                         changed_graphs=sum(n>0 for n in changes),nonzero_graphs=sum(x!=0 for x in sums))
    target = out['D-F']
    gates = dict(activated=bool(activated),interval=target['interval'][0]>0)
    for side,report in target['sides'].items():
        total = report['scores']['total']
        gates[side+'_net'] = total['delta']>=0
        gates[side+'_success'] = total['success_delta']>=0
    return dict(activated=activated,contrasts=out,gates=gates,support=all(gates.values()))


def materials(folder):
    return {str(p.relative_to(folder)):digest(p.read_bytes()) for p in folder.rglob('*') if p.is_file()}


def run(root,path,key,make):
    plan,bank,ledgers = inputs(root,path,key)
    dest = root/'experiment'
    if make:
        dest.mkdir()
    main,replay = [dest/t for t in ('main','replay')]
    for folder in (main,replay):
        if make:
            folder.mkdir()
            pool = Pool(folder,plan)
            try:
                contest(folder,plan,bank,ledgers,pool)
            finally:
                pool.close()
    files = materials(main)
    require(files==materials(replay) and all((main/k).read_bytes()==(replay/k).read_bytes() for k in files),
            'Replica differs')
    b.artifact(dest,'report.json',aggregate(main,plan),make)
    proof = json.loads(subprocess.check_output([sys.executable,'-B','-m','harness.follow_audit',
                                               str(root),str(path),key]))
    require(proof['pid']!=os.getpid() and proof['main']==proof['replay'] and
            proof['main']['materials']==sha(files) and proof['main']['report']==sha(read(dest/'report.json')),
            'Invalid independent verification')
    if make:
        l.write(dest,'processes.json',dict(producer=os.getpid(),auditor=proof['pid']))
    b.artifact(dest,'audit.json',proof['main'],make)
    print('Verified two separate lines, paired reuse, terminal decisions, exposure and external comparisons')


if __name__=='__main__':
    mode,root,path = sys.argv[1],Path(sys.argv[2]),Path(sys.argv[3])
    require(mode in ('prepare','run','check'),'Invalid mode')
    if mode!='run':
        previous.forbid_games()
    if mode=='prepare':
        prepare(root,path)
    else:
        run(root,path,sys.argv[4],mode=='run')
