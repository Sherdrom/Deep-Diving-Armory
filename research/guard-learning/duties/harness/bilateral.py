"""Isolated four-turn, two-seat experiment. No main-league updates."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from harness import recenter as r
from harness.recenter import d, digest, encode, read, require, sha, write

l, a = d.l, d.a
RUN, SEEK = a.SIDES
ARCHIVE = '18416a96e697cec330c1dae3d307157b01ae84c267c6b79796a584fa8f579940'
PRIOR = '1b58270cce46ab98e6b3a4d81e16a76ba6b2d85d3d6110f1c73073da483f3775'


def origin(paths):
    require(digest(paths[-1].read_bytes()) == ARCHIVE, 'Wrong origin')
    with TemporaryDirectory() as tmp, ZipFile(paths[-1]) as z:
        d.c.sources(z.read('source.sha256'))
        z.extractall(tmp,['plan.json','protocol.md'])
        old,_,prior,_,_ = r.inputs(paths[:-1],Path(tmp))
        prior = l.extend(prior,old['graphs'])
        require(encode(prior) == z.read('experiment/main/retired.json') and
                len(prior) == 480 and sha(prior) == PRIOR, 'Wrong exclusions')
    # The upstream restore checks the archived head, promotions, parents and rejections.
    with ZipFile(paths[0]) as z:
        root = 'experiment/continuous/00000004/'
        state = json.loads(z.read(root+'current.json'))
        last = json.loads(z.read(root+'decision.json'))
        require(digest(z.read(root+'seal.json')) == d.c.HEAD, 'Wrong archive head')
    models = state['models']
    current = state['pointers']
    previous = models[RUN][current[RUN]]['parent']
    history = {RUN:models[RUN][previous]['parent'],
               SEEK:next(k for k in state['rejected'][SEEK] if k.startswith('492d41d7'))}
    external = {RUN:dict(active=current[SEEK],rejected=last['candidate']),
                SEEK:dict(active=current[RUN],previous=previous)}
    require(previous == state['former'][RUN] and last['action'] == 'retain' and
            last['candidate'] in state['rejected'][SEEK] and last['candidate'] == old['source']['seekers']['history']
            and models[RUN][history[RUN]]['version'] == 'avoid/1', 'Wrong genealogy')
    for side,foe in ((RUN,SEEK),(SEEK,RUN)):
        keys = [state['fixed'][foe],history[foe],*external[side].values()]
        require(len(set(keys)) == 4, 'Holdout overlap')
        for key in keys:
            l.policy(state,foe,key)
    meta = dict(archive=ARCHIVE,head=d.c.HEAD,prior=PRIOR,dev=old['source']['dev'],fixed=state['fixed'],
                fallback=history,external=external)
    return meta,prior,models


def offsets(step):
    rng = Random(57000+step)
    out = []
    for _ in range(4):
        v = [rng.randint(-8,8) for _ in range(7)]
        out.extend([v,[-w for w in v]])
    return out


def zero(side):
    return dict(side=side,weights=[0]*7,rules=a.duel.RULES,origin='bilateral/1')


PLAN = 'd570c225a720b30ae680f80e47a2e2b17a659adaf66b5c708d4ae3642f9136bf'
PROTOCOL = 'de3492493f842b95d2af3f52e43aab7f59b53f3fe232dfd06243729c48e9bcb3'


def inputs(paths,root):
    raw = (root/'plan.json').read_bytes()
    require(digest(raw) == PLAN and digest((root/'protocol.md').read_bytes()) == PROTOCOL, 'Unsealed plan')
    plan = json.loads(raw)
    src,prior,models = origin(paths)
    require(plan['source'] == src and plan['zero'] == {s:sha(zero(s)) for s in a.SIDES} and
            plan['offsets'] == [offsets(i) for i in range(1,5)], 'Identity or design drift')
    full = prior
    for batch in plan['batches']:
        full = l.extend(full,batch)
    require(len(full) == 640 and sha(full) == plan['all_reserved'], 'Contaminated reservation')
    return plan,prior,models


def initial(plan,models):
    src = plan['source']
    bank = {}
    for s in a.SIDES:
        bank[s] = {src[k][s]:models[s][src[k][s]] for k in ('fixed','fallback')}
        bank[s][plan['zero'][s]] = zero(s)
    return dict(step=0,pointers=plan['zero'],models=bank,former={s:[] for s in a.SIDES},
                rejected={s:[] for s in a.SIDES},plan=PLAN,protocol=PROTOCOL)


def roster(state,plan,head):
    i = state['step']+1
    require(1 <= i <= 4, 'Hard training limit')
    side,foe = (RUN,SEEK) if i%2 else (SEEK,RUN)
    src = plan['source']
    banned = {key for pair in src['external'].values() for key in pair.values()}
    require(not any(banned.intersection(catalog) for catalog in state['models'].values()), 'External in line')
    active,fixed = state['pointers'][foe],src['fixed'][foe]
    choices = [(role,k) for role in ('former','rejected') for k in state[role][foe]]
    choices.append(('fallback',src['fallback'][foe]))
    role,history = next((tag,k) for tag,k in choices if k not in (active,fixed) and k not in banned)
    require(active != fixed and history in state['models'][foe], 'Invalid opponent')
    return dict(step=i,previous=head,side=side,foe=foe,incumbent=state['pointers'][side],
                active=active,fixed=fixed,history=history,history_role=role,plan=PLAN)


def actor(model,key):
    require(sha(model) == key and model['rules'] == a.duel.RULES, 'Invalid content')
    side = model['side']
    player = (a.rg if side==RUN else a.gen).policy(model['weights'])
    if any(model['weights']):
        return player

    def uniform(b,v,draw):
        y = player.choose(b,v,draw)
        require(y == v.legal[int(draw*len(v.legal))], 'Nonuniform zero policy')
        return y
    return a.duel.Policy(player.version,uniform)


def reload_player(state,side,key):
    m = state['models'][side][key]
    if m.get('side') == side and 'weights' in m:
        return actor(m,key)
    return l.policy(state,side,key)


def artifact(folder,name,obj,make):
    if make:
        write(folder,name,obj)
    require((folder/name).read_bytes() == encode(obj), 'Broken evidence: '+name)
    return read(folder/name)


def records(path,cases,count,make):
    """Only generation can call play. Reload every action against the two private streams."""
    if make:
        with path.open('xb') as log:
            for j,(info,args) in enumerate(cases()):
                require(j<count, 'Over budget')
                log.write(encode(dict(**info,game=a.gen.game(*args))))
    rows = d.log_rows(path)
    require(len(rows)==count, 'Wrong game count')
    actions = seen = 0
    for row,(info,args) in zip(rows,cases()):
        require(row == dict(**info,game=row['game']), 'Actor or pairing drift')
        actions += d.verify(row['game'],*args)
        seen += 1
    require(seen==count, 'Incomplete schedule')
    return rows,actions


def train(folder,state,plan,info,make):
    i,side,foe = info['step'],info['side'],info['foe']
    center = state['models'][side][info['incumbent']]
    weights = [center['weights']]+r.proposals(center['weights'],plan['offsets'][i-1])
    starts = []
    for m in a.duel.MAPS:
        b = a.duel.Board.load(m)
        starts.extend((b,tuple(v)) for v in plan['source']['dev'][m])

    def cases():
        opp = {k:reload_player(state,foe,info[k]) for k in ('active','fixed')}
        for trial,w in enumerate(weights):
            m = dict(side=side,rules=a.duel.RULES,weights=w) if trial else center
            key = sha(m) if trial else info['incumbent']
            player = actor(m,key)
            for j,(b,start) in enumerate(starts):
                seed = f'57012/{i}/{j}'
                for k,p in opp.items():
                    yield (dict(trial=trial,player=key,role=k,opponent=info[k],seed=seed),
                           (b,start,*d.matchup(side,player,p),seed))
    rows,actions = records(folder/'training.jsonl',cases,288,make)
    scores = [r.f.totals([d.own(side,x['game'])[0] for x in rows[j:j+32]]) for j in range(0,288,32)]
    pick = r.winner([s['net'] for s in scores])
    search = artifact(folder,'search.json',dict(scores=scores,weights=weights,selected=pick),make)
    candidate = None
    if pick:
        require(scores[pick]['net']>scores[0]['net'], 'No strict gain')
        candidate = dict(side=side,parent=info['incumbent'],rules=a.duel.RULES,weights=weights[pick],
                         trial=pick,input=sha(info),training=digest((folder/'training.jsonl').read_bytes()),
                         search=sha(search),policy=rows[pick*32]['player'])
    return artifact(folder,'candidate.json',candidate,make),actions


def paired(folder,plan,state,side,batch,players,opponents,make):
    """Each graph keeps both streams for every seat. Identical final and zero share one record."""
    foe = SEEK if side == RUN else RUN
    graphs = plan['batches'][batch-1]
    keys = list(dict.fromkeys(players))
    require(len(opponents) == len(set(opponents.values())) == (2 if batch==5 else 3), 'Opponent overlap')
    def cases():
        ours = {k:reload_player(state,side,k) for k in keys}
        theirs = {role:reload_player(state,foe,k) for role,k in opponents.items()}
        for j,g in enumerate(graphs):
            b = a.sg.board(g['n'],g['edges'])
            start, = a.duel.openings(b,'57011/'+g['name'],1)
            require(list(start)==g['start'], 'Wrong opening')
            for rep in range(2):
                seed = f'57013/{batch}/{j}/{rep}'
                for role,opp in theirs.items():
                    for key,p in ours.items():
                        yield (dict(graph=g['name'],seed=seed,role=role,opponent=opponents[role],player=key),
                               (b,start,*d.matchup(side,p,opp),seed))
    return records(folder/(side+'.jsonl'),cases,64*len(keys)*len(opponents),make)


def assess(rows,side,roles,batch):
    per = len(roles)*2
    size = len(rows)//(32*per)
    require(size in (1,2) and len(rows)==32*per*size, 'Unpaired scores')
    groups = {k:[] for k in ('total',*a.sg.FAMILIES,*roles)}
    sums = [0]*32
    for j in range(32*per):
        x,y = [d.own(side,rows[idx]['game']) for idx in (j*size,j*size+size-1)]
        sums[j//per] += y[0]-x[0]
        for group in ('total',a.sg.FAMILIES[j//(16*per)],rows[j*size]['role']):
            groups[group].append((x,y))
    rng = Random(57020+batch)
    samples = sorted(sum(sums[k*16+rng.randrange(16)] for k in range(2) for _ in range(16))
                     for _ in range(4000))
    report = dict(scores={k:l.compare(p,side) for k,p in groups.items()},graph=sums,
                  interval=[samples[k]/(32*per) for k in (99,3899)])
    if batch != 5:
        report['gates'] = l.gates(report)
    return report


def commit(root,i,previous,state,retired,make,expected):
    dest = root/str(i)
    folder = root/'pending' if make else dest
    artifact(folder,'current.json',state,make)
    artifact(folder,'retired.json',retired,make)
    seal = artifact(folder,'seal.json',dict(step=i,previous=previous,files=l.files(folder)),make)
    head = sha(seal)
    require(not expected or head == expected[i], 'Reproduction drift')
    if make:
        folder.rename(dest)
    return head


def restore(root,i,head):
    folder = root/str(i)
    seal = read(folder/'seal.json')
    state = read(folder/'current.json')
    require(sha(seal) == head and seal['step'] == state['step'] == i and l.files(folder) == seal['files']
            and state['plan']==PLAN and state['protocol']==PROTOCOL, 'Corrupt or stale commit')
    return state,read(folder/'retired.json')


def transition(state,info,child,report):
    side,i = info['side'],info['step']
    require(i == state['step']+1 <= 4 and state['pointers'][side] == info['incumbent']
            and (child is None)==(report is None), 'Invalid transition')
    out = deepcopy(state)
    out['step'] = i
    key,action = None,'retain'
    if child:
        key = sha(child)
        require(child['parent']==info['incumbent'] and child['side']==side and
                key not in out['models'][side] and report['gates']==l.gates(report), 'Invalid candidate')
        out['models'][side][key] = child
        if all(report['gates'].values()):
            action = 'promote'
            out['former'][side].insert(0,info['incumbent'])
            out['pointers'][side] = key
        else:
            out['rejected'][side].insert(0,key)
    decision = dict(step=i,side=side,action=action,candidate=key,report=report,pointers=out['pointers'])
    return out,decision


def step(root,i,head,plan,make,expected):
    # Across steps only the digest is carried forward. Both policies come from the committed directory.
    state,retired = restore(root,i-1,head)
    folder = root/'pending' if make else root/str(i)
    if make:
        folder.mkdir()
    info = artifact(folder,'input.json',roster(state,plan,head),make)
    child,checked = train(folder,state,plan,info,make)
    report = None
    if child:
        state,_ = restore(root,i-1,head)
        graphs = artifact(folder,'graphs.json',plan['batches'][i-1],make)
        retired = l.extend(retired,graphs)
        bank = deepcopy(state)
        key,side = sha(child),info['side']
        bank['models'][side][key] = child
        rows,count = paired(folder,plan,bank,side,i,[info['incumbent'],key],
                            {k:info[k] for k in a.ROLES},make)
        checked += count
        report = assess(rows,side,a.ROLES,i)
    else:
        require(not (folder/'graphs.json').exists() and not (folder/(info['side']+'.jsonl')).exists(),
                'Unexpected evaluation')
    out,decision = transition(state,info,child,report)
    artifact(folder,'decision.json',decision,make)
    artifact(folder,'actions.json',checked,make)
    return commit(root,i,head,out,retired,make,expected)


def batch(paths,root,dest,*,make=False,expected=None):
    plan,prior,models = inputs(paths,root)
    line,final = dest/'line',dest/'final'
    if make:
        (line/'pending').mkdir(parents=True)
    heads = [commit(line,0,PLAN,initial(plan,models),prior,make,expected)]
    for i in range(1,5):
        heads.append(step(line,i,heads[-1],plan,make,expected))
    state,retired = restore(line,4,heads[-1])
    require(set(p.name for p in line.iterdir()) == set('01234'), 'Unexpected training step')
    if make:
        final.mkdir()
    schedule = artifact(final,'frozen.json',dict(head=heads[-1],pointers=state['pointers'],
                        zero=plan['zero'],external=plan['source']['external']),make)
    used = [i for i in range(1,5) if read(line/str(i)/'candidate.json')]
    actions = {}
    if schedule['pointers'] != plan['zero']:
        used.append(5)
        retired = l.extend(retired,plan['batches'][4])
        # Only this read-only evaluation bank can access the four reserved opponents.
        for side,foe in ((RUN,SEEK),(SEEK,RUN)):
            bank = deepcopy(state)
            opponents = schedule['external'][side]
            for key in opponents.values():
                require(key not in bank['models'][foe], 'External opponent leaked')
                bank['models'][foe][key] = models[foe][key]
            players = [plan['zero'][side],schedule['pointers'][side]]
            _,actions[side] = paired(final,plan,bank,side,5,players,opponents,make)
    else:
        require(not list(final.glob('*.jsonl')), 'Unexpected final')
    require(restore(line,4,heads[-1])[0] == state, 'Final wrote back to line')
    unused = [g['name'] for i,graphs in enumerate(plan['batches'],1) if i not in used for g in graphs]
    for name,obj in [('used.json',used),('unused.json',unused),('actions.json',actions),
                     ('retired.json',retired),('delta.json',{k:v for k,v in retired.items() if k not in prior})]:
        artifact(final,name,obj,make)
    return heads


def system_gates(connected,promoted,results):
    gates = dict(connected=connected)
    for side in a.SIDES:
        gates[side+'_promoted'] = bool(promoted[side])
        gates[side+'_interval'] = bool(results) and results[side]['interval'][0]>0
        gates[side+'_success'] = bool(results) and results[side]['scores']['total']['success_delta']>=0
    return gates


def report(root,heads):
    line,final = root/'line',root/'final'
    schedule = read(final/'frozen.json')
    used = read(final/'used.json')
    promotions = {s:[] for s in a.SIDES}
    steps,results = [],{}
    connected = len(heads)==5
    for i in range(1,5):
        folder = line/str(i)
        before,_ = restore(line,i-1,heads[i-1])
        after,_ = restore(line,i,heads[i])
        info,decision = read(folder/'input.json'),read(folder/'decision.json')
        rows = d.log_rows(folder/'training.jsonl')
        side,foe = info['side'],info['foe']
        active = [row for row in rows if row['role']=='active']
        connected &= (info['previous']==heads[i-1] and info['incumbent']==before['pointers'][side] and
                      decision['pointers']==after['pointers'] and len(active)==144 and
                      all(row['opponent']==before['pointers'][foe] for row in active) and
                      all(row['player']==info['incumbent'] for row in rows if row['trial']==0))
        if decision['action']=='promote':
            promotions[side].append(decision['candidate'])
        steps.append(dict(input=info,head=heads[i],decision=decision,search=read(folder/'search.json')))
    require(connected and schedule['head']==heads[-1], 'Handoff failed')
    physical = 0
    if 5 in used:
        for side in a.SIDES:
            rows = d.log_rows(final/(side+'.jsonl'))
            physical += len(rows)
            results[side] = assess(rows,side,schedule['external'][side],5)
    events = {}
    for s in steps:
        if s['decision']['action']!='promote':
            continue
        key = s['decision']['candidate']
        later = {}
        for j in range(s['input']['step']+1,5):
            for name in ('training',RUN,SEEK):
                path = line/str(j)/(name+'.jsonl')
                if path.exists():
                    n = sum(key in (x['player'],x['opponent']) for x in d.log_rows(path))
                    if n:
                        later[f'{j}/{name}'] = n
        path = final/(s['input']['side']+'.jsonl')
        if path.exists():
            later['final'] = sum(row['player']==key for row in d.log_rows(path))
        events[key] = later
    gates = system_gates(connected,promotions,results)
    return dict(plan=PLAN,heads=heads,steps=steps,promotions=promotions,appearances=events,final=results,
                gates=gates,both=all(gates.values()),used=used,ledger=digest((final/'retired.json').read_bytes()),
                training=1152,holdout=384*sum(i<=4 for i in used),test_logical=512 if results else 0,
                test_physical=physical,final_files=l.files(final))


def run(paths,root,out):
    d.c.sources((root/'source.sha256').read_bytes())
    out.mkdir()
    main,replay = out/'main',out/'replay'
    heads = batch(paths,root,main,make=True)
    again = batch(paths,root,replay,make=True,expected=heads)
    def files(folder):
        return {p.relative_to(folder):p.read_bytes() for p in folder.rglob('*') if p.is_file()}
    require(heads==again and files(main)==files(replay), 'Non-identical replay')
    write(out,'report.json',report(main,heads))
    print('Four committed decisions, verified records and identical replication')


if __name__ == '__main__':
    *paths,root,out = map(Path,sys.argv[1:])
    run(paths,root,out)
