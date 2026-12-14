"""Isolated two-turn relay. No writes to any input archive or existing league."""
from copy import deepcopy
import json
from math import isfinite
import os
from pathlib import Path
from random import Random
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from harness import coefficient as c
from harness.coefficient import a, d, h, l, m, u, digest, encode, read, require, sha

ARCHIVE = '5694cfd06aa9ab2530de81ab7330b6c40e14cda75b2a73414e24bc97f0108219'
SEAL = '4fa8be32b522afc8733b0a1dfca32bbfce29994abd8506c0c197be0376364681'
PRIOR = '580fc28f624d8dd5a1a1ca6264ecb88d37234f62b3641da724ffbadfafe2d76a'
SEED = 65001
RUN,SEEK = l.RUN,l.SEEK
API = 'room-duel/1:motion.policy/1'
ROLES = a.ROLES
r = u.r


def origin(paths):
    hashes = [digest(path.read_bytes()) for path in paths]
    require(len(paths)==14 and hashes[0]==d.c.ARCHIVE and hashes[6]==r.s.ARCHIVE and
            hashes[-2:]==[c.ARCHIVE,ARCHIVE], 'Archive mismatch')
    with ZipFile(paths[0]) as z, TemporaryDirectory() as tmp:
        prefix = 'experiment/continuous/'
        z.extractall(tmp,[k for k in z.namelist() if k.startswith(prefix)])
        state,ledger,head = l.restore(Path(tmp)/prefix)
        require(head==d.c.HEAD and state['step']==4 and state['pointers'][RUN].startswith('de4238d0')
                and state['pointers'][SEEK].startswith('8f356ce1'), 'Wrong league head')
        state['step'] = 0
        dev = json.loads(z.read('plan.json'))['jobs'][0]['dev']
    base = 'experiment/main/'
    with ZipFile(paths[-1]) as z, ZipFile(paths[-2]) as prev:
        seal = z.read('sealed.sha256')
        require(digest(seal)==SEAL, 'Invalid coefficient seal')
        for line in seal.decode().splitlines():
            key,name = line.split()
            require(digest(z.read(name))==key, 'Invalid sealed input')
        d.c.sources(z.read('source.sha256'))
        plan = json.loads(z.read('plan.json'))
        old = json.loads(prev.read(base+'retired.json'))
        prior = l.extend(old,plan['graphs'])
        reserved = json.loads(z.read(base+'reserved.json'))
        require(sha(plan)==c.PLAN and sha(old)==c.PRIOR and len(prior)==832 and sha(prior)==PRIOR
                and encode(prior)==z.read(base+'retired.json') and len(reserved)==32
                and reserved==plan['source']['reserved'] and ledger.items()<=prior.items()
                and len(set(prior.values())|set(reserved.values()))==864, 'Retirement drift')
    require(l.roster(state)['history'].startswith('05887088') and
            [l.policy(state,k,state['fixed'][k]).version for k in (SEEK,RUN)]==['scan/1','direct/1'],
            'Unexpected seats')
    for name in a.duel.MAPS:
        require(list(map(tuple,dev[name]))==a.duel.openings(a.duel.Board.load(name),'41001/'+name,16),
                'Wrong dev order')
    meta = dict(archives=hashes,head=head,state=sha(state),prior=PRIOR,reserved=reserved,
                external={k:plan['source']['opponents'][k] for k in c.FOES})
    return meta,state,prior,dev


def panel(paths,state,meta):
    with ZipFile(paths[6]) as z:
        prefix = 'experiment/main/line/4/'
        require(digest(z.read(prefix+'seal.json'))==r.s.HEAD, 'R57 head')
        isolated = json.loads(z.read(prefix+'current.json'))
    bank = {}
    for label,item in meta['external'].items():
        key = item['id']
        src = state if item['status']=='rejected48' else isolated
        model = src['models'][SEEK][key]
        require(key.startswith(label) and sha(model)==key and m.h.content(SEEK,model)==item['content']
                and key==(src['pointers'][SEEK] if item['status']=='promoted57' else
                           next(k for k in src['rejected'][SEEK] if k==key)), 'Panel mismatch')
        bank[key] = model
    return bank


def offsets():
    rng = Random(SEED)
    return [[rng.randint(-w,w) for w in (a.gen.WIDTH if i<4 else [max(1,x//2) for x in a.gen.WIDTH])]
            for i in range(8)]


PLAN = '3b126cf22ef19edb0c64c49199282834763af965c9cf348a6896ca1266e70da9'
CODE = digest(Path(__file__).read_bytes())


def player(state,side,key):
    model = state['models'][side][key]
    if 'interface' not in model:
        return l.policy(state,side,key)
    require(sha(model)==key and model['interface']==API and model['rules']==a.duel.RULES
            and model['side']==side==RUN and model['parent'] is None and model['init']=='zero'
            and model['seed']==SEED and model['plan']==PLAN and model['source']==CODE
            and type(model['scale']) is int and model['scale'] in u.GRID, 'Bad composite identity')
    w,theta = model['base'],model['theta']
    require(len(w)==7 and len(theta)==4 and all(type(t) is float and isfinite(t) for t in w+theta),
            'Invalid full-precision parameters')
    return u.policy(w,theta,model['scale'])


def slots(state,info,plan,n):
    foes = [(info[k],player(state,info['foe'],info[k])) for k in ROLES[:2]]
    for name in a.duel.MAPS:
        b = a.duel.Board.load(name)
        for start in plan['dev'][name][:n]:
            for key,opp in foes:
                yield b,tuple(start),key,opp


def generate(folder,state,info,plan,make):
    cases = list(slots(state,info,plan,8))
    w = {k:[0.0]*7 for k in 'GW'}
    path = folder/'training.jsonl'
    saved = None if make else d.log_rows(path)
    steps,examples = [],[]
    for b,streams in enumerate(plan['generation']):
        games = {}
        before = w.copy()
        for arm in 'GW':
            terms,episodes = [],[]
            for j,(board,start,_,opp) in enumerate(cases):
                seed = streams[j]
                if arm=='W' and b==0:
                    game = games['G'][j]
                elif make:
                    game = a.gen.game(board,start,opp,r.policy(w[arm],[]),seed)
                else:
                    game = saved[b]['games'][arm][j]
                events = []
                d.verify(game,board,start,opp,r.policy(w[arm],events),seed)
                terms.append((r.contribution if arm=='G' else u.t.win_term)(game[0],events))
                if b or arm=='G':
                    examples.extend(u.samples(board,start[2],game[1]))
                episodes.append(game)
            games[arm] = episodes
            w[arm] = r.update(w[arm],terms)
        steps.append(dict(batch=b,before=before,after=w.copy(),games=games if b else {'G':games['G']},
                          scores={k:u.totals(v) for k,v in games.items()}))
    require(len(steps)==9 and len(cases)==32 and examples, 'Generation budget')
    raw = b''.join(map(encode,steps))
    if make:
        with path.open('xb') as log:
            log.write(raw)
    require(path.read_bytes()==raw, 'Training replay mismatch')
    predictor = h.artifact(folder,'fit.json',u.fit(examples),make)
    return w['W'],predictor,len(examples)


def runner(folder,state,info,plan,make):
    w,fit,count = generate(folder,state,info,plan,make)
    def schedule():
        for scale in u.GRID:
            actor = u.policy(w,fit['theta'],scale)
            for j,(b,start,key,opp) in enumerate(slots(state,info,plan,16)):
                stream = plan['development'][j]
                yield dict(scale=scale,j=j,foe=key,stream=stream),(b,start,opp,actor,stream)
    rows,_ = h.records(folder/'dev.jsonl',schedule,256,make)
    table = {'L'+str(k) if k else 'W':u.totals(t['game'] for t in rows if t['scale']==k) for k in u.GRID}
    scale = u.choose(table,'L')
    h.artifact(folder,'search.json',dict(table=table,scale=scale,examples=count,base=w,fit=sha(fit),
               dev=digest((folder/'dev.jsonl').read_bytes())),make)
    return dict(parent=None,challenged=info['incumbent'],interface=API,init='zero',seed=SEED,
                base=w,theta=fit['theta'],scale=scale,predictor=sha(fit))


def seeker(folder,state,info,plan,make):
    center = state['models'][SEEK][info['incumbent']].get('weights') or a.gen.START
    trials = []
    for i in range(9):
        weights = [x+y for x,y in zip(center,plan['offsets'][i-1])] if i else None
        actor = a.gen.policy(weights) if i else player(state,SEEK,info['incumbent'])
        def schedule():
            for j,(b,start,key,opp) in enumerate(slots(state,info,plan,16)):
                stream = plan['search'][j//2]
                meta = dict(trial=i,j=j,stream=stream,foe=key,previous=info['previous'])
                yield meta,(b,start,actor,opp,stream)
        path = folder/f'trial{i}.jsonl'
        rows,_ = h.records(path,schedule,64,make)
        games = [t['game'] for t in rows]
        if not i:
            baseline = games
        stats = l.compare(list(zip(baseline,games)),SEEK)
        trials.append(dict(weights=weights,net=stats['after']['net'],log=digest(path.read_bytes()),**stats))
        if i==4:
            best = a.rg.nominate(trials)
            if best is not None:
                center = trials[best]['weights']
    best = a.rg.nominate(trials)
    h.artifact(folder,'search.json',dict(selected=best,trials=trials),make)
    if best is not None:
        return dict(parent=info['incumbent'],trial=best,weights=trials[best]['weights'])


def candidate(folder,info,body):
    if body is None:
        return None
    return dict(**body,side=info['side'],rules=a.duel.RULES,plan=PLAN,source=CODE,input=sha(info),
                search=digest((folder/'search.json').read_bytes()),
                training=(digest((folder/'training.jsonl').read_bytes()) if info['side']==RUN else
                          sha([digest((folder/f'trial{i}.jsonl').read_bytes()) for i in range(9)])))


def verify_candidate(folder,info,child):
    search = read(folder/'search.json')
    if info['side']==RUN:
        fit = read(folder/'fit.json')
        scale = u.choose(search['table'],'L')
        require(search['scale']==scale and sha(fit)==search['fit'] and
                search['dev']==digest((folder/'dev.jsonl').read_bytes()), 'Development receipt')
        body = dict(parent=None,challenged=info['incumbent'],interface=API,init='zero',seed=SEED,
                    base=search['base'],theta=fit['theta'],scale=scale,predictor=sha(fit))
    else:
        best = a.rg.nominate(search['trials'])
        require(best==search['selected'], 'Nomination mismatch')
        body = None if best is None else dict(parent=info['incumbent'],trial=best,
                                             weights=search['trials'][best]['weights'])
    require(encode(child)==encode(candidate(folder,info,body)), 'Unbound candidate')


def conditions(job,i):
    for j,g in enumerate(job['graphs']):
        board = a.sg.board(g['n'],g['edges'])
        start, = a.duel.openings(board,'65011/'+g['name'],1)
        require(list(start)==g['start'] and job['streams'][j]==[f'65013/{i}/{j}/{k}' for k in range(2)],
                'Opening or stream mismatch')
        for stream in job['streams'][j]:
            yield j,board,start,stream


def evaluate(folder,state,info,child,job,make,external=None):
    side,foe,i = info['side'],info['foe'],info['step']
    bank = deepcopy(state)
    if external is not None:
        bank['models'][SEEK].update(external)
    roles = ROLES if external is None else c.FOES
    key = sha(child)
    bank['models'][side][key] = child
    def schedule():
        seats = {k:player(bank,foe,info[k]) for k in roles}
        actors = {k:player(bank,side,k) for k in (info['incumbent'],key)}
        for j,b,start,stream in conditions(job,i):
            for k,opp in seats.items():
                for identity,actor in actors.items():
                    pair = (opp,actor) if side==RUN else (actor,opp)
                    meta = dict(j=j,stream=stream,role=k,foe=info[k],version=identity)
                    yield meta,(b,start,*pair,stream)
    n = 64*len(roles)
    rows,_ = h.records(folder/'evaluation.jsonl',schedule,2*n,make)
    groups = {k:[] for k in ('total',*a.sg.FAMILIES,*roles)}
    blocks = [0]*32
    for x,y in zip(rows[::2],rows[1::2]):
        j = x['j']
        require((x['version'],y['version'])==(info['incumbent'],key) and
                all(x[k]==y[k] for k in ('j','stream','role','foe')), 'Unpaired game')
        pair = [(v['game'][0]*(-1 if side==RUN else 1),v['game'][1]) for v in (x,y)]
        blocks[j] += pair[1][0]-pair[0][0]
        for k in ('total',job['graphs'][j]['family'],x['role']):
            groups[k].append(pair)
    scores = {k:l.compare(pairs,side) for k,pairs in groups.items()}
    boot = sorted(sum(blocks[j] for j in ix) for ix in m.draws(job['bootstrap']))
    require(scores['total']['delta']==sum(blocks)/n, 'Score orientation')
    report = dict(scores=scores,blocks=blocks,interval=[boot[k]/n for k in (99,3899)])
    if external is None:
        report['gates'] = l.gates(report)
    return report


def transition(state,decision,child):
    info = l.roster(state)
    i,side = info['step'],info['side']
    require(i in (1,2) and all(decision[k]==info[k] for k in ('step','side','incumbent')),
            'Wrong or repeated turn')
    out = deepcopy(state)
    out['step'] = i
    report = decision['report']
    if child is None:
        require(i==2 and decision['action']=='retain' and decision['candidate'] is None and report is None,
                'Missing candidate')
        return out
    key = sha(child)
    require(child['side']==side and key==decision['candidate'] and key not in out['models'][side] and
            child['challenged' if side==RUN else 'parent']==info['incumbent'] and
            report['gates']==l.gates(report) and
            decision['action']==('promote' if all(report['gates'].values()) else 'retain'), 'Invalid verdict')
    out['models'][side][key] = child
    player(out,side,key)
    if decision['action']=='promote':
        out['former'][side],out['pointers'][side] = info['incumbent'],key
    else:
        out['rejected'][side].insert(0,key)
    return out


def receipt(folder,index,previous):
    return dict(index=index,previous=previous,plan=PLAN,files=l.files(folder))


def restore(line,plan,n,expected):
    require(n in (0,1,2) and all((line/str(i)).is_dir() for i in range(n+1)), 'Missing commit')
    head = None
    for i in range(n+1):
        folder = line/str(i)
        seal = receipt(folder,i,head)
        require((folder/'seal.json').read_bytes()==encode(seal), 'Damaged commit')
        if i==0:
            state,ledger = read(folder/'current.json'),read(folder/'retired.json')
            require(sha(state)==plan['source']['state'] and sha(ledger)==PRIOR, 'Bad root')
        else:
            info = dict(**l.roster(state),previous=head,plan=PLAN)
            require(info==read(folder/'input.json'), 'Wrong handoff')
            child = read(folder/'candidate.json')
            verify_candidate(folder,info,child)
            state = transition(state,read(folder/'decision.json'),child)
            if child is not None:
                ledger = l.extend(ledger,plan['jobs'][i-1]['graphs'])
            require(encode(state)==(folder/'current.json').read_bytes() and
                    encode(ledger)==(folder/'retired.json').read_bytes(), 'Pointer or ledger mismatch')
        head = sha(seal)
    require(head==expected, 'Wrong predecessor')
    return state,ledger


def publish(line,folder,i,previous,make):
    seal = receipt(folder,i,previous)
    if make:
        require(not (line/str(i)).exists() and len(list(line.iterdir()))==i, 'Repeated commit')
        l.write(folder,'seal.json',seal)
        folder.rename(line/str(i))
    else:
        require((folder/'seal.json').read_bytes()==encode(seal), 'Seal drift')
    return sha(seal)


def step(line,plan,i,previous,make):
    require(i in (1,2) and (not make or len(list(line.iterdir()))==i), 'Hard stop or duplicate')
    state,ledger = restore(line,plan,i-1,previous)
    info = dict(**l.roster(state),previous=previous,plan=PLAN)
    require(info['step']==i and not set(info.values()).intersection(
            entry['id'] for entry in plan['source']['external'].values()), 'External seat leak')
    folder = line.parent/'pending' if make else line/str(i)
    if make:
        folder.mkdir()
    h.artifact(folder,'input.json',info,make)
    body = (runner if i==1 else seeker)(folder,state,info,plan,make)
    child = h.artifact(folder,'candidate.json',candidate(folder,info,body),make)
    verify_candidate(folder,info,child)
    report,key = None,None
    if child is not None:
        key = sha(child)
        job = plan['jobs'][i-1]
        ledger = l.extend(ledger,job['graphs'])
        report = evaluate(folder,state,info,child,job,make)
    promote = report is not None and all(report['gates'].values())
    decision = dict(side=info['side'],step=i,incumbent=info['incumbent'],candidate=key,
                    action='promote' if promote else 'retain',report=report)
    after = transition(state,decision,child)
    for name,value in [('decision',decision),('current',after),('retired',ledger)]:
        h.artifact(folder,name+'.json',value,make)
    return publish(line,folder,i,previous,make)


def sealed(root):
    d.c.sources((root/'source.sha256').read_bytes())
    for line in (root/'sealed.sha256').read_text().splitlines():
        key,name = line.split()
        require(digest((root/name).read_bytes())==key, 'Seal drift: '+name)
    plan = read(root/'plan.json')
    require(sha(plan)==PLAN and plan['attempts']<=384 and plan['offsets']==offsets()
            and plan['seed']==SEED and plan['interface']==API and tuple(plan['grid'])==u.GRID,
            'Invalid parameters')
    return plan


def track(root,plan,state,prior,name,make):
    folder = root/'experiment'/name
    line = folder/'line'
    if make:
        line.mkdir(parents=True)
    zero = folder/'pending' if make else line/'0'
    if make:
        zero.mkdir()
    h.artifact(zero,'current.json',state,make)
    h.artifact(zero,'retired.json',prior,make)
    start = publish(line,zero,0,None,make)
    first = step(line,plan,1,start,make)
    # A fresh interpreter receives no source archives, actors or decision in its arguments.
    response = subprocess.check_output([sys.executable,'-B','-m','harness.relay',
        'next' if make else 'audit-next',str(root),name,first],text=True)
    pid,second = response.split()
    require(int(pid)!=os.getpid() and len(list(line.iterdir()))==3, 'Invalid stop or worker')
    if make:
        l.write(root/'experiment',name+'-process.json',dict(parent=os.getpid(),worker=int(pid)))
    final,ledger = restore(line,plan,2,second)
    h.artifact(folder,'stop.json',dict(heads=[start,first,second],pointers=final['pointers'],step=2),make)
    return final,ledger


def finish(folder,plan,bank,state,ledger,make):
    line = folder/'line'
    first = read(line/'1'/'decision.json')
    child = read(line/'1'/'candidate.json')
    require(sha(child)==first['candidate'] and state['models'][RUN][sha(child)]==child,
            'Lost runner challenger')
    info = dict(step=3,side=RUN,foe=SEEK,incumbent=first['incumbent'],
                **{k:v['id'] for k,v in plan['source']['external'].items()})
    job = plan['jobs'][2]
    if make:
        (folder/'external').mkdir()
    h.artifact(folder/'external','input.json',dict(**info,candidate=sha(child)),make)
    report = evaluate(folder/'external',state,info,child,job,make,bank)
    retired = l.extend(ledger,job['graphs'])
    graphs = [g for job in plan['jobs'] for g in job['graphs']]
    unused = {g['name']:g['signature'] for g in graphs if g['name'] not in retired}
    for k,obj in [('retired',retired),('reserved',plan['source']['reserved']),('unused',unused),
                  ('delta',{g['name']:g['signature'] for g in graphs if g['name'] in retired})]:
        h.artifact(folder,k+'.json',obj,make)
    return report


def snapshot(folder):
    return {str(p.relative_to(folder)):digest(p.read_bytes()) for p in folder.rglob('*') if p.is_file()}


def run(root,paths,make):
    plan = sealed(root)
    src,state,prior,dev = origin(paths)
    require(plan['source']==src and plan['dev']==dev, 'Origin mismatch')
    block = {**prior,**src['reserved']}
    streams = sum(plan['generation'],[])+plan['development']+plan['search']
    for i,job in enumerate(plan['jobs'],1):
        block = l.extend(block,job['graphs'])
        streams.extend(s[-1] for s in conditions(job,i))
        require(sha(m.draws(job['bootstrap']))==job['draws'], 'Sampling drift')
    require(len(block)==960 and len(set(streams))==576, 'Overlap or incomplete plan')
    dest = root/'experiment'
    if make:
        dest.mkdir()
    names = ('main','replay')
    tracks = [track(root,plan,state,prior,name,make) for name in names]
    require(snapshot(dest/'main'/'line')==snapshot(dest/'replay'/'line') and tracks[0]==tracks[1],
            'Commit disagreement before external evaluation')
    bank = read(root/'external.json')
    require(sha(bank)==plan['panel'] and bank==panel(paths,state,src), 'Bad external panel')
    reports = [finish(dest/name,plan,bank,*result,make) for name,result in zip(names,tracks)]
    require(snapshot(dest/'main')==snapshot(dest/'replay') and reports[0]==reports[1], 'Replica mismatch')
    line = dest/'main'/'line'
    first,second = (read(line/str(i)/'decision.json') for i in (1,2))
    active = read(line/'2'/'input.json')['active']
    require(active==(first['candidate'] if first['action']=='promote' else first['incumbent']),
            'Wrong seat handed off')
    report = reports[0]
    checks = dict(promoted=first['action']=='promote',lower=report['interval'][0]>0,
                  families=all(report['scores'][k]['delta']>=0 for k in a.sg.FAMILIES),
                  escape=report['scores']['total']['success_delta']>=0)
    actual = 2272+384*int(second['candidate'] is not None)
    out = dict(flow=True,active=active,external=report,gates=checks,supported=all(checks.values()),
               actual=actual,logical=actual+32)
    h.artifact(dest,'report.json',out,make)


if __name__=='__main__':
    mode,root = sys.argv[1],Path(sys.argv[2])
    require(mode in ('run','check','next','audit-next'), 'Invalid mode')
    if mode in ('check','audit-next'):
        def forbidden(*args):
            raise RuntimeError('No games in audit')
        a.gen.game = a.duel.play = forbidden
    else:
        play = a.gen.game
        limit = 960 if mode=='next' else 2*(544+256+384+512)
        count = 0
        def bounded(*args):
            global count
            require(count<limit, 'Game limit')
            count += 1
            return play(*args)
        a.gen.game = bounded
    if mode in ('next','audit-next'):
        name,head = sys.argv[3:]
        require(name in ('main','replay'), 'Unknown track')
        line = root/'experiment'/name/'line'
        final = step(line,sealed(root),2,head,mode=='next')
        if mode=='next':
            require(count==576+384*int(read(line/'2/candidate.json') is not None), 'Worker volume')
        print(os.getpid(),final)
    else:
        run(root,list(map(Path,sys.argv[3:])),mode=='run')
        if mode=='run':
            require(count==limit, 'Parent volume')
        print('Verified two commits, process boundary, gates, frozen panel and replica')
