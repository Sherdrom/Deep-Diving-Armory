"""Fixed-budget runner REINFORCE versus one selection from nine proposals."""
import json
from math import exp, fsum, isfinite
from pathlib import Path
from random import Random
import sys
from zipfile import ZipFile

from harness import seat_swap as s
from harness.seat_swap import a, d, h, l, digest, encode, read, require, sha, write

ARCHIVE = 'a17ec573e1ba54189694239b292ffa47f5d79ac206d49ead53aba42ef965375c'
PRIOR = '5f1859e676eaa24badc1a41f303bf878009ffca2b845acbeb915864587c23539'
SEEDS = (59001,59002,59003,59004)
ROLES = ('active','fixed','history')
ZERO = [0]*7


def origin(paths):
    require(digest(paths[-1].read_bytes())==ARCHIVE, 'Wrong seat-swap ZIP')
    src,_,prior,blocked,models = s.origin(paths[:-1])
    with ZipFile(paths[-1]) as z:
        d.c.sources(z.read('source.sha256'))
        old = json.loads(z.read('plan.json'))
        require(sha(old)==s.PLAN and old['source']==src, 'Invalid source')
        prior = l.extend(prior,old['graphs'])
        blocked = l.extend(blocked,old['graphs'])
        require(sha(prior)==PRIOR and encode(prior)==z.read('experiment/main/retired.json'), 'Bad ledger')
    reserved = {k:v for k,v in blocked.items() if k not in prior}
    require(len(prior)==640 and len(reserved)==32, 'Wrong reserved set')
    ext = src['external'][s.RUN]
    foes = dict(active=ext['active'],fixed=src['steps']['1']['input']['fixed'],history=ext['rejected'])
    incumbent = src['external'][s.SEEK]['active']
    require(foes['history'].startswith('05887088') and incumbent.startswith('de4238d0') and
            len(set(foes.values()))==3, 'External identity mismatch')
    bank = {'models':models}
    actors = {k:l.policy(bank,s.SEEK,key) for k,key in foes.items()}
    require([actors[k].version for k in ROLES[:2]]==['intercept/1','scan/1'], 'Wrong training opponents')
    dev = [[m,list(v)] for m in a.duel.MAPS for v in a.duel.openings(a.duel.Board.load(m),'41001/'+m,8)]
    require(dev==src['starts'] and len(dev)==16, 'Dev drift')
    source = dict(archive=ARCHIVE,prior=PRIOR,head=d.c.HEAD,blocked=sha(blocked),reserved=reserved,
                  starts=dev,foes=foes,incumbent=incumbent)
    return source,prior,blocked,actors,l.policy(bank,s.RUN,incumbent)


def design(seed):
    rng = Random(seed)
    proposals = [ZERO]
    for _ in range(4):
        v = [rng.randint(-8,8) for _ in range(7)]
        proposals.extend([v,[-x for x in v]])
    streams = [[f'59006/{seed}/{b}/{j}/{role}' for j in range(16) for role in ROLES[:2]] for b in range(9)]
    return dict(seed=seed,proposals=proposals,streams=streams)


PLAN = 'd7a36a5ee7512c5c1a02ded1c523c751e0e072f218314ef57dd9f2b7f70938d2'
PROTOCOL = 'a10f40e12b91239dc4153cae7e5c2b9383625e2fb5f6a70daa4cc88d969f3e1b'


def features(b,v):
    # Match runner_generation.policy without changing its integer-only interface.
    other,here = v.visible,v.trail[-1]
    possible = () if other is None else b.links[other]
    nearest = min((b.distance[j][here] for j in possible),default=None)
    rows = []
    for i in v.legal:
        hits = [j for j in possible if i==j or (i==other and j==here)]
        rows.append([len(hits),b.distance[i][v.exit],v.trail.count(i),-len(b.links[i]),
                     -b.distance[i].get(other,0),-int(i==v.exit),
                     sum(b.distance[j][here]==nearest for j in hits)])
    return rows


def valid(w):
    require(len(w)==7 and all(type(t) in (int,float) and isfinite(t) for t in w), 'Invalid weights')
    return w


def cost(w,x):
    value = fsum(t*f for t,f in zip(w,x))
    require(isfinite(value), 'Nonfinite cost')
    return value


def probabilities(w,x):
    logits = [-cost(w,row) for row in x]
    peak = max(logits)
    weights = [exp(q-peak) for q in logits]
    norm = fsum(weights)
    require(isfinite(norm) and norm>0, 'Invalid softmax')
    return [q/norm for q in weights]


def gradient(x,p,i):
    return [fsum(q*r[k] for q,r in zip(p,x))-x[i][k] for k in range(7)]


def policy(w,events=None):
    """Only training G gets a list, local to this episode. No hidden state enters the chooser."""
    valid(w)
    original = a.rg.policy(w) if all(type(t) is int for t in w) else None

    def choose(b,v,draw):
        x = features(b,v)
        if events is None:
            costs = dict(zip(v.legal,[cost(w,row) for row in x]))
            action = a.duel._best(v.legal,draw,costs.__getitem__)
            if original:
                require(action==original.choose(b,v,draw), 'Integer feature drift')
        else:
            p = probabilities(w,x)
            i = (next((j for j in range(len(p)) if draw<fsum(p[:j+1])),len(p)-1)
                 if any(w) else int(draw*len(p)))
            action = v.legal[i]
            events.append(dict(x=x,p=p,i=i))
        if not any(w):
            require(action==v.legal[int(draw*len(v.legal))], 'Zero draw mismatch')
        return action
    return a.duel.Policy('reinforce/1' if events is not None else 'greedy/1',choose)


def contribution(score,events):
    require(type(score) is int and score in (-1,0,1) and events, 'Bad episode')
    terms = [gradient(**e) for e in events]
    return [-score*fsum(col) for col in zip(*terms)]  # Raw verdict is in seeker coordinates.


def update(w,contributions):
    require(len(contributions)==32, 'Incomplete batch')
    return valid([x+(0.25/32)*fsum(col) for x,col in zip(w,zip(*contributions))])


def train(path,dev,draws,foes,make):
    require(set(foes)==set(ROLES[:2]), 'Training leak')
    boards = {m:a.duel.Board.load(m) for m in a.duel.MAPS}
    slots = [(boards[m],tuple(start),foes[role]) for m,start in dev for role in ROLES[:2]]
    stored = None if make else d.log_rows(path)
    logs,final = [],{}
    for trial in draws:
        seed = trial['seed']
        w,scores = [0.0]*7,[]
        for b,streams in enumerate(trial['streams']):
            fw = trial['proposals'][b]
            challenger = policy(fw)
            cached = None if make else stored[len(logs)]['games']
            games,terms = [],[]
            for j,(board,start,opp) in enumerate(slots):
                stream = streams[j]
                if make:
                    g = a.gen.game(board,start,opp,policy(w,[]),stream)
                    f = a.gen.game(board,start,opp,challenger,stream) if b else g
                else:
                    g = cached[j]['G']
                    f = cached[j]['F'] if b else g
                events = []
                d.verify(g,board,start,opp,policy(w,events),stream)
                d.verify(f,board,start,opp,challenger,stream)
                terms.append(contribution(g[0],events))
                games.append(dict(G=g,F=f if b else None,events=events))
            nxt = update(w,terms)
            stats = {arm:h.r.f.totals([-(row[arm] or row['G'])[0] for row in games]) for arm in ('G','F')}
            scores.append(stats['F']['net'])
            logs.append(dict(seed=seed,batch=b,before=w,after=nxt,proposal=fw,stats=stats,games=games))
            w = nxt
        pick = h.r.winner(scores)
        for arm,weights,index in [('G',w,9),('F',trial['proposals'][pick],pick)]:
            model = dict(arm=arm,seed=seed,index=index,weights=weights,rules=a.duel.RULES,
                         side=s.RUN,plan=PLAN,training=sha(logs[-9:]))
            final[arm+str(seed)] = dict(model=model,id=sha(model))
    raw = b''.join(map(encode,logs))
    require(len(logs)==36 and len(final)==8 and len(slots)==32, 'Training schedule')
    if make:
        with path.open('xb') as f:
            f.write(raw)
    require(raw==path.read_bytes(), 'Training action, update or selection drift')
    return dict(training=digest(raw),versions=final)


def reload_player(entry):
    m = entry['model']
    require(sha(m)==entry['id'] and m['plan']==PLAN and m['rules']==a.duel.RULES and m['side']==s.RUN
            and m['arm'] in ('G','F') and all(type(x) is (float if m['arm']=='G' else int)
                                               for x in m['weights']), 'Broken frozen model')
    return policy(m['weights'])


def batch(root,paths,folder,make,expected=None):
    source,prior,blocked,actors,incumbent = origin(paths)
    plan = read(root/'plan.json')
    require(sha(plan)==PLAN and plan['protocol']==PROTOCOL==digest((root/'protocol.md').read_bytes())
            and plan['source']==source and plan['training']==[design(seed) for seed in SEEDS], 'Design drift')
    l.extend(blocked,plan['graphs'])
    retired = l.extend(prior,plan['graphs'])
    require(len(retired)==672 and plan['attempts']<=128, 'Graph budget')
    for j,g in enumerate(plan['graphs']):
        start, = a.duel.openings(a.sg.board(g['n'],g['edges']),'59011/'+g['name'],1)
        require(list(start)==g['start'] and plan['streams'][j]==[f'59013/{j}/{k}' for k in range(2)],
                'Opening or stream drift')
    if make:
        folder.mkdir()
    args = (folder/'training.jsonl',source['starts'],plan['training'],{k:actors[k] for k in ROLES[:2]})
    frozen = h.artifact(folder,'frozen.json',train(*args,make),make)
    if make:
        require(frozen==train(*args,False), 'Training replay mismatch')
    if expected:
        require(frozen==read(expected/'frozen.json'), 'Replica drift before test')

    def cases():
        players = {key:reload_player(entry) for key,entry in frozen['versions'].items()}
        players.update(Z=policy(ZERO),I=incumbent)
        ids = {key:entry['id'] for key,entry in frozen['versions'].items()}
        ids.update(Z=sha(s.content(s.RUN,ZERO)),I=source['incumbent'])
        for j,g in enumerate(plan['graphs']):
            board = a.sg.board(g['n'],g['edges'])
            for stream in plan['streams'][j]:
                for role in ROLES:
                    for tag,player in players.items():
                        yield (dict(graph=g['name'],stream=stream,role=role,opponent=source['foes'][role],
                                    tag=tag,player=ids[tag]),(board,tuple(g['start']),actors[role],player,stream))
    _,actions = h.records(folder/'test.jsonl',cases,1920,make)
    for name,item in [('retired',retired),('reserved',source['reserved']),('test_actions',actions),
                      ('delta',{k:v for k,v in retired.items() if k not in prior})]:
        h.artifact(folder,name+'.json',item,make)


def assess(rows,plan):
    groups,graph = {},[]
    ix = 0
    for j,g in enumerate(plan['graphs']):
        diff = 0
        for stream in plan['streams'][j]:
            for role in ROLES:
                paired = rows[ix:ix+10]
                ix += 10
                require(all((r['graph'],r['stream'],r['role'])==(g['name'],stream,role)
                            for r in paired), 'Unpaired external schedule')
                values = {r['tag']:-r['game'][0] for r in paired}
                require(len(values)==10, 'Missing test seat')
                for seed in SEEDS:
                    gv,fv = [values[k+str(seed)] for k in 'GF']
                    diff += gv-fv
                    for tag in ('total',g['family'],role,str(seed),g['family']+'/'+role):
                        group = groups.setdefault(tag,{k:[] for k in 'GFZI'})
                        group['G'].append(gv)
                        group['F'].append(fv)
                        if seed==SEEDS[0] or tag==str(seed):
                            for k in 'ZI':
                                group[k].append(values[k])
        graph.append(diff)
    stats = {key:{k:h.r.f.totals(v) for k,v in panel.items()} for key,panel in groups.items()}
    rng = Random(plan['bootstrap'])
    samples = sorted(sum(graph[base+rng.randrange(16)] for base in (0,16) for _ in range(16))
                     for _ in range(4000))
    interval = [samples[k]/768 for k in (99,3899)]
    g,f,z,inc = [stats['total'][k] for k in 'GFZI']
    require(ix==len(rows)==1920 and [g['n'],f['n'],z['n'],inc['n']]==[768,768,192,192]
            and g['net']-f['net']==sum(graph), 'Incorrect weighting')
    net = [stats[str(seed)]['G']['net']-stats[str(seed)]['F']['net'] for seed in SEEDS]
    checks = gates(interval,net,g,f,z)
    return dict(groups=stats,graph=graph,interval=interval,seed_delta=net,mean=sum(graph)/768,
                gates=checks,supported=all(checks.values()))


def gates(interval,net,g,f,z):
    return dict(lower=interval[0]>0,seeds=sum(x>0 for x in net)>=3,escape_F=g['wins']>=f['wins'],
                net_Z=g['net']>4*z['net'],escape_Z=g['wins']>=4*z['wins'])


def run(root,paths,make):
    d.c.sources((root/'source.sha256').read_bytes())
    for line in (root/'sealed.sha256').read_text().splitlines():
        expected,name = line.split()
        require(digest((root/name).read_bytes())==expected, 'Broken seal: '+name)
    out = root/'experiment'
    if make:
        out.mkdir()
    main,replay = out/'main',out/'replay'
    batch(root,paths,main,make)
    batch(root,paths,replay,make,main)
    require(l.files(main)==l.files(replay) and
            all(p.read_bytes()==(replay/p.name).read_bytes() for p in main.iterdir()), 'Replica mismatch')
    h.artifact(out,'report.json',assess(d.log_rows(main/'test.jsonl'),read(root/'plan.json')),make)


if __name__=='__main__':
    require(len(sys.argv)==11 and sys.argv[1] in ('run','check'), 'run|check ROOT ZIP48 49 52 53 55 56 57 58')
    if sys.argv[1]=='check':
        def forbidden(*args):
            raise RuntimeError('No new games during audit')
        a.gen.game = a.duel.play = forbidden
    run(Path(sys.argv[2]),list(map(Path,sys.argv[3:])),sys.argv[1]=='run')
    print('Verified training actions and updates, paired tests, decisions and identical replica')
