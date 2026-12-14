"""Three independent training-seat substitutions. No league transitions."""
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from harness import bilateral as h
from harness.bilateral import RUN, SEEK, a, d, l, digest, encode, read, require, sha, write

ARCHIVE = '6f698dc0161d7fe80c7fb55b410f269d465f327a56d4509819a64658efe43a85'
HEAD = '1e36156466e713bf90ec6324b19767214144907c38d47670f6ec5527008740a2'
PRIOR = '2d9172d3565c6854f45c3d605cd0bf54fd559fb12002f7f285ccbb166243b529'
PLAN = 'fd48910533d54f5e1e5c43e5b832cfbd8813b53d2b086bec695163090e85c622'
PROTOCOL = 'ab44a56b53b33dc1de8d15f7a3334bd1f81e4e8a62bad106b4e19cbcc0a23992'
STEPS = ('2','3','4')


def content(side, weights):
    require(side in a.SIDES and len(weights)==7 and all(type(w) is int for w in weights), 'Bad weights')
    return dict(side=side, rules=a.duel.RULES, weights=weights)


def parent(state, info, zeros):
    foe, key = info['foe'], info['active']
    bank = state['models'][foe]
    z = zeros[foe]
    require(state['pointers'][foe]==key and sha(bank[key])==key and bank[key]['side']==foe and
            bank[key]['parent']==z==state['former'][foe][0] and bank[z]==h.zero(foe) and
            sha(bank[z])==z and z!=key, 'Not the original zero parent')
    return z


def origin(paths):
    """Only read sealed states, training data, graph occupancy and opponent identities."""
    require(digest(paths[-1].read_bytes())==ARCHIVE, 'Wrong bilateral ZIP')
    with TemporaryDirectory() as tmp, ZipFile(paths[-1]) as z:
        d.c.sources(z.read('source.sha256'))
        root = Path(tmp)
        names = {'input.json','training.jsonl','candidate.json','search.json','current.json','seal.json'}
        z.extractall(root,[n for n in z.namelist() if n in ('plan.json','protocol.md') or
                          (n.startswith('experiment/main/line/') and Path(n).name in names) or
                          n in ['experiment/main/final/'+k+'.json' for k in ('used','unused','retired','frozen')]])
        old,prior,models = h.inputs(paths[:-1],root)
        final = root/'experiment/main/final'
        for i in read(final/'used.json'):
            prior = l.extend(prior,old['batches'][i-1])
        require(len(prior)==608 and sha(prior)==PRIOR and encode(prior)==(final/'retired.json').read_bytes(),
                'Incomplete retirement list')
        extra = [g for batch in old['batches'] for g in batch if g['name'] not in prior]
        require([g['name'] for g in extra]==read(final/'unused.json'), 'Unused graph drift')
        blocked = l.extend(prior,extra)
        starts = [[m,s] for m in a.duel.MAPS for s in old['source']['dev'][m]]
        source = dict(archive=ARCHIVE,head=HEAD,retired=PRIOR,blocked=sha(blocked),starts=starts,
                      external=old['source']['external'],steps={})
        logs,head = {},h.PLAN
        for i in range(5):
            folder = final.parent/'line'/str(i)
            seal = read(folder/'seal.json')
            after = read(folder/'current.json')
            require(seal['previous']==head and seal['step']==after['step']==i and
                    all(digest(f.read_bytes())==seal['files'][f.name] for f in folder.iterdir()
                        if f.name!='seal.json'), 'Broken commit')
            if i:
                info = h.roster(state,old,head)
                require(encode(info)==(folder/'input.json').read_bytes(), 'Wrong training seats')
                child,actions = h.train(folder,state,old,info,False)
                side = info['side']
                search = read(folder/'search.json')
                winner = sha(child) if child else info['incumbent']
                require(after['models'][side][winner]==(child or state['models'][side][winner]),
                        'Missing original winner')
                zero = old['zero'][info['foe']] if i==1 else parent(state,info,old['zero'])
                require(i!=1 or info['active']==zero, 'First step was not against zero')
                path = folder/'training.jsonl'
                rows = d.log_rows(path)
                require(b''.join(map(encode,rows))==path.read_bytes(), 'Noncanonical old rows')
                logs[str(i)] = rows
                source['steps'][str(i)] = dict(input=info,zero=zero,original=winner,selected=search['selected'],
                    options=[content(side,w) for w in search['weights']],actions=actions,
                    training=seal['files']['training.jsonl'],row_sha256=list(map(sha,rows)))
            else:
                require(after==h.initial(old,models), 'Wrong initial bank')
            head,state = sha(seal),after
        require(head==HEAD and read(final/'frozen.json')==dict(head=head,pointers=state['pointers'],
                zero=old['zero'],external=source['external']), 'Wrong head or external seats')
    return source,logs,prior,blocked,models


def select(spec,old,new):
    side = spec['input']['side']
    table = []
    for t,m in enumerate(spec['options']):
        active = old[32*t:32*(t+1):2]
        fixed = old[32*t+1:32*(t+1):2]
        zero = new[16*t:16*(t+1)]
        require(len(active)==len(fixed)==len(zero)==16, 'Missing training pair')
        x,y,z = [sum(d.own(side,row['game'])[0] for row in group) for group in (active,zero,fixed)]
        table.append(dict(trial=t,content=sha(m),active=x,zero=y,fixed=z,A=x+z,B=y+z,delta=x-y,
                          changed=sum(a.rg.diverged(u['game'][1],v['game'][1],int(side==SEEK))
                                      for u,v in zip(active,zero)),
                          outcomes=sum(u['game'][0]!=v['game'][0] for u,v in zip(active,zero))))
    picks = {}
    for arm in ('A','B'):
        t = h.r.winner([row[arm] for row in table])
        picks[arm] = dict(trial=t,model=spec['options'][t],key=table[t]['content'],
                          gain=table[t][arm]-table[0][arm],original_player=old[t*32]['player'])
    require(picks['A']['trial']==spec['selected'], 'A winner mismatch')
    return dict(table=table,picks=picks,changed=picks['A']['model']!=picks['B']['model'])


def substitute(step,plan,old,folder,make):
    spec = plan['source']['steps'][step]
    info = spec['input']
    side,foe = info['side'],info['foe']
    boards = {m:a.duel.Board.load(m) for m in a.duel.MAPS}
    def cases():
        zero = h.actor(h.zero(foe),spec['zero'])
        for t,m in enumerate(spec['options']):
            player = h.actor(m,sha(m))
            for j,(name,start) in enumerate(plan['source']['starts']):
                k = 32*t+2*j
                u,v = old[k:k+2]
                require([sha(u),sha(v)]==spec['row_sha256'][k:k+2] and u['seed']==v['seed'] and
                        u['opponent']==info['active'] and v['opponent']==info['fixed'], 'Unpaired old rows')
                yield (dict(trial=t,old_active=k,shared_fixed=k+1,player=sha(m),opponent=spec['zero'],seed=u['seed']),
                       (boards[name],tuple(start),*d.matchup(side,player,zero),u['seed']))
    rows,actions = h.records(folder/(step+'.jsonl'),cases,144,make)
    return dict(**select(spec,old,rows),actions=actions,training=sha(rows))


def panel(frozen,side):
    return {pick['key']:pick['model'] for step in STEPS for pick in frozen[step]['picks'].values()
            if pick['model']['side']==side}


def external(plan,frozen,models,side,folder,make):
    bank = panel(frozen,side)
    foes = plan['source']['external'][side]
    foe = SEEK if side==RUN else RUN
    require(len(set(foes.values()))==2 and 1<=len(bank)<=(2 if side==RUN else 4), 'Invalid panel')
    def cases():
        players = {k:h.actor(m,k) for k,m in bank.items()}
        opp = {role:l.policy({'models':models},foe,key) for role,key in foes.items()}
        for j,g in enumerate(plan['graphs']):
            board = a.sg.board(g['n'],g['edges'])
            for seed in plan['streams'][j]:
                for role,p in opp.items():
                    for key,player in players.items():
                        yield (dict(graph=g['name'],seed=seed,role=role,opponent=foes[role],player=key),
                               (board,tuple(g['start']),*d.matchup(side,player,p),seed))
    rows,actions = h.records(folder/(side+'.jsonl'),cases,128*len(bank),make)
    return dict(rows=len(rows),actions=actions,players=list(bank))


def batch(paths,root,folder,make,expected=None):
    source,logs,prior,blocked,models = origin(paths)
    plan = read(root/'plan.json')
    require(plan['source']==source and sha(plan)==PLAN and digest((root/'protocol.md').read_bytes())==PROTOCOL,
            'Broken design or old row mapping')
    l.extend(blocked,plan['graphs'])
    for j,g in enumerate(plan['graphs']):
        start, = a.duel.openings(a.sg.board(g['n'],g['edges']),'58011/'+g['name'],1)
        require(list(start)==g['start'] and plan['streams'][j]==[f'58013/{j}/{rep}' for rep in range(2)],
                'Opening or stream drift')
    if make:
        folder.mkdir()
    picks = {k:substitute(k,plan,logs[k],folder,make) for k in STEPS}
    frozen = h.artifact(folder,'frozen.json',picks,make)
    if expected:
        require(frozen==read(expected/'frozen.json'), 'Replay selections changed')
    used = any(v['changed'] for v in frozen.values())
    tests = {}
    retired = prior
    if used:
        retired = l.extend(prior,plan['graphs'])
        for side in a.SIDES:
            tests[side] = external(plan,frozen,models,side,folder,make)
    else:
        require(not any((folder/(s+'.jsonl')).exists() for s in a.SIDES), 'Unexpected tests')
    h.artifact(folder,'tests.json',tests,make)
    h.artifact(folder,'retired.json',retired,make)
    h.artifact(folder,'delta.json',{k:v for k,v in retired.items() if k not in prior},make)
    h.artifact(folder,'unused.json',[] if used else [g['name'] for g in plan['graphs']],make)


def bootstrap(by_step,seed):
    sums = [x+2*y+z for x,y,z in zip(*(by_step[k] for k in STEPS))]
    require(len(sums)==32, 'Incomplete pairing')
    rng = Random(seed)
    samples = sorted(sum(sums[base+rng.randrange(16)] for base in (0,16) for _ in range(16))
                     for _ in range(4000))
    return dict(graph_numerators=sums,mean=sum(sums)/512,interval=[samples[i]/512 for i in (99,3899)],
                families={fam:sum(sums[16*i:16*i+16])/256 for i,fam in enumerate(a.sg.FAMILIES)})


def gates(primary,sides):
    ok = dict(lower_positive=primary['interval'][0]>0)
    for side in a.SIDES:
        total = sides[side]['total']
        ok[side+'_net'] = total['delta']>=0
        ok[side+'_wins'] = total['success_delta']>=0
    return ok


def report(folder,plan):
    frozen,tests = read(folder/'frozen.json'),read(folder/'tests.json')
    changes = [k for k in STEPS if frozen[k]['changed']]
    actual = sum(t['rows'] for t in tests.values())
    require(bool(actual)==bool(changes) and actual<=768, 'External budget')
    result = dict(changes=changes,train_logical=1728,train_new=432,test_logical=768 if changes else 0,
                  test_new=actual,retired=digest((folder/'retired.json').read_bytes()),supported=False)
    if not changes:
        return dict(**result,external=None,mean=0,reason='identical policies')
    by_step,steps,sides = {},{},{}
    for side in a.SIDES:
        roles = plan['source']['external'][side]
        rows = d.log_rows(folder/(side+'.jsonl'))
        games = {(x['graph'],x['seed'],x['role'],x['player']):d.own(side,x['game']) for x in rows}
        require(len(games)==len(rows)==tests[side]['rows'], 'Duplicate test row')
        def groups():
            return {k:[] for k in ('total',*a.sg.FAMILIES,*roles)}
        combined = groups()
        for k in STEPS:
            picks = frozen[k]['picks']
            if picks['A']['model']['side']!=side:
                continue
            step = groups()
            sums = []
            for j,g in enumerate(plan['graphs']):
                delta = 0
                for seed in plan['streams'][j]:
                    for role in roles:
                        # league.compare uses after minus before. B is always before.
                        pair = [games[g['name'],seed,role,picks[arm]['key']] for arm in ('B','A')]
                        delta += pair[1][0]-pair[0][0]
                        for group in ('total',g['family'],role):
                            step[group].append(pair)
                            combined[group].append(pair)
                sums.append(delta)
            by_step[k] = sums
            steps[k] = {tag:l.compare(pairs,side) for tag,pairs in step.items()}
        sides[side] = {tag:l.compare(pairs,side) for tag,pairs in combined.items()}
    primary = bootstrap(by_step,plan['bootstrap'])
    require(primary['mean']==sum(v['total']['delta'] for v in sides.values())/2, 'Wrong seat weights')
    checks = gates(primary,sides)
    result.update(external=dict(steps=steps,sides=sides,graph_sums=by_step),primary=primary,
                  gates=checks,supported=all(checks.values()))
    return result


def run(paths,root,make):
    d.c.sources((root/'source.sha256').read_bytes())
    for line in (root/'sealed.sha256').read_text().splitlines():
        expected,name = line.split()
        require(digest((root/name).read_bytes())==expected,'Broken seal: '+name)
    dest = root/'experiment'
    if make:
        dest.mkdir()
    main,replay = dest/'main',dest/'replay'
    batch(paths,root,main,make)
    batch(paths,root,replay,make,main)
    require(l.files(main)==l.files(replay) and
            all(p.read_bytes()==(replay/p.name).read_bytes() for p in main.iterdir()), 'Non-identical batches')
    h.artifact(dest,'report.json',report(main,read(root/'plan.json')),make)


if __name__=='__main__':
    require(len(sys.argv)==10 and sys.argv[1] in ('run','check'), 'run|check ROOT ZIP48 49 52 53 55 56 57')
    if sys.argv[1]=='check':
        def forbidden(*args):
            raise RuntimeError('No new games in verification')
        a.gen.game = a.duel.play = forbidden
    run(list(map(Path,sys.argv[3:])),Path(sys.argv[2]),sys.argv[1]=='run')
    print('Verified original training, selected content, paired records and identical replica')
