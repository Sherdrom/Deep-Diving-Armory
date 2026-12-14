"""Round 63. Learn one visible-opponent logit per seed, then compare risk costs."""
from collections import Counter, defaultdict
import json
from math import exp, fsum, isfinite, log
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from harness import margin as m, reinforce as r, reward as t
from harness.reward import SEEDS, ROLES, a, d, h, l, digest, encode, read, require, sha

ARCHIVE = 'a7f52efc3928c53028c84a0601fd1c99ffb4816c699334ff7626fd30a212e610'
PRIOR = '773d23a7a99fdf8d30a7c25e6802a2adae5c869ce5e9ecf474e6304ed1d63be9'
GRID = (0,1,2,4)
TRIALS = ('W',)+tuple(k+str(c) for k in 'UL' for c in GRID[1:])
ZERO = (0.0,)*4


def features(b,v):
    here = v.trail[-1]
    return tuple((b.distance[j][here],b.distance[j][v.exit],len(b.links[j]),int(j==here))
                 for j in b.links[v.visible])


def samples(b,goal,trace):
    trail = ()
    for k,(opp,here) in enumerate(trace[:-1]):
        trail += (here,)
        v = a.duel.observe(b,trail,opp,goal)
        if v.visible is not None:
            yield features(b,v),b.links[v.visible].index(trace[k+1][0])


def origin(paths):
    # Earlier holdouts are validated upstream. Only receipts, identities and exclusions cross over.
    require(len(paths)==12 and digest(paths[-1].read_bytes())==ARCHIVE, 'Wrong margin archive')
    src,prior,blocked,*_ = m.origin(paths[:-1])
    base = 'experiment/main/'
    with ZipFile(paths[-1]) as z:
        d.c.sources(z.read('source.sha256'))
        old = json.loads(z.read('plan.json'))
        require(sha(old)==m.PLAN and old['source']==src, 'Wrong parent plan')
        prior,blocked = (l.extend(x,old['graphs']) for x in (prior,blocked))
        require(len(prior)==768 and sha(prior)==PRIOR and len(blocked)==800 and
                blocked=={**prior,**src['reserved']} and len(src['reserved'])==32 and
                encode(prior)==z.read(base+'retired.json') and encode(src['reserved'])==z.read(base+'reserved.json'),
                'Ledger mismatch')
    with ZipFile(paths[0]) as z:
        state = json.loads(z.read('experiment/continuous/00000004/current.json'))
        dev = json.loads(z.read('plan.json'))['jobs'][0]['dev']
    ids = {role:src['actors'][key]['id'] for role,key in zip(ROLES,'ABH')}
    foes = {k:l.policy(state,h.SEEK,v) for k,v in ids.items()}
    starts = [[name,p] for name in a.duel.MAPS for p in dev[name]]
    with ZipFile(paths[8]) as g, ZipFile(paths[9]) as w, TemporaryDirectory() as tmp:
        gp,wp = (json.loads(z.read('plan.json')) for z in (g,w))
        source = wp['source']
        require(sha(gp)==r.PLAN and sha(wp)==t.PLAN and gp['source']['foes']==ids==source['foes']
                and gp['source']['starts']==source['starts'] and len(starts)==32 and
                source['streams']=={str(s):r.design(s)['streams'] for s in SEEDS}, 'Training schedule drift')
        logs = [z.read(base+'training.jsonl') for z in (g,w)]
        grows,wrows = ([json.loads(line) for line in raw.splitlines()] for raw in logs)
        first = {str(s):[dict(game=u['G'],events=u['events']) for u in grows[i*9]['games']]
                 for i,s in enumerate(SEEDS)}
        # Read-only action, referee and update replay. The G archive was checked by m.origin.
        frozen = t.train(Path(w.extract(base+'training.jsonl',tmp)),source['starts'],source['streams'],
                         {k:foes[k] for k in ROLES[:2]},first,False)
        archived = json.loads(w.read(base+'frozen.json'))
        require(sha(first)==source['first'] and all(frozen[k]==archived[k] and
                frozen[k]['id']==src['actors'][k]['id'] for k in frozen), 'Wrong W or shared batch')
    boards = {k:a.duel.Board.load(k) for k in a.duel.MAPS}
    data,receipts = {},{}
    for i,seed in enumerate(SEEDS):
        rows = []
        same = retained = 0
        for j in range(9):
            g,w = grows[9*i+j],wrows[9*i+j]
            require(all((u['seed'],u['batch'],len(u['games']))==(seed,j,32) for u in (g,w)), 'Wrong batch')
            for slot,(x,y) in enumerate(zip(g['games'],w['games'])):
                name,start = source['starts'][slot//2]
                games = [x['G']]
                if j:
                    games.append(y['game'])
                    same += x['G']==y['game']
                for game in games:
                    rows.extend(samples(boards[name],start[2],game[1]))
                    retained += 1
        require(retained==544 and rows, 'Empty or incomplete seed')
        data[str(seed)] = rows
        receipts[str(seed)] = dict(games=retained,same_after_first=same,visible=len(rows),
                                   examples=sha(rows),W=frozen['W'+str(seed)]['id'])
    meta = dict(archive=ARCHIVE,parent=m.PLAN,retired=PRIOR,blocked=sha(blocked),reserved=src['reserved'],
                training_archives=[t.ARCHIVE,m.h.ARCHIVE],logs=list(map(digest,logs)),seeds=receipts,
                training_starts=source['starts'],training_streams=source['streams'],dev=starts,foes=ids)
    return meta,prior,blocked,foes,frozen,data


def probabilities(theta,x):
    require(len(theta)==4 and all(map(isfinite,theta)), 'Invalid logit')
    logits = [r.cost(theta,row) for row in x]
    top = max(logits)
    weights = [exp(v-top) for v in logits]
    total = fsum(weights)
    require(min(weights)>0 and isfinite(total), 'Invalid probability')
    return [v/total for v in weights]


def fit(rows):
    counts = Counter(rows)
    n = len(rows)
    bound = fsum(c*sum((max(col)-min(col))**2 for col in zip(*x))/4 for (x,_),c in counts.items())
    step = 1/(0.01+bound/n)
    w,history = ZERO,[]
    for iteration in range(81):
        terms,loss = [],[]
        for (x,y),count in counts.items():
            p = probabilities(w,x)
            loss.append(-count*log(p[y]))
            terms.append([count*(fsum(q*f for q,f in zip(p,col))-x[y][k]) for k,col in enumerate(zip(*x))])
        history.append(fsum(loss)/n+0.005*fsum(t*t for t in w))
        if iteration<80:
            w = [t-step*(fsum(col)/n+0.01*t) for t,col in zip(w,zip(*terms))]
    require(all(map(isfinite,history)), 'Invalid objective')
    return dict(theta=w,step=step,objective=history,examples=sha(rows))


def risks(b,v,theta):
    if v.visible is None:
        return [0.0]*len(v.legal)
    nodes = b.links[v.visible]
    p = probabilities(theta,features(b,v)) if theta is not None else [1/len(nodes)]*len(nodes)
    return [fsum(q for j,q in zip(nodes,p) if j==i or (i==v.visible and j==v.trail[-1])) for i in v.legal]


def policy(weights,theta,scale):
    r.valid(weights)
    require(scale in GRID, 'Invalid risk scale')
    def choose(b,v,draw):
        cost = {i:r.cost(weights,x)+scale*p for i,x,p in zip(v.legal,r.features(b,v),risks(b,v,theta))}
        return a.duel._best(v.legal,draw,cost.__getitem__)
    return a.duel.Policy('motion/1',choose)


def players(frozen,seed,model):
    key = 'W'+seed
    _,original = t.player(frozen,key)
    weights = frozen[key]['model']['weights']
    options = {k+str(c):policy(weights,theta,c) for k,theta in [('U',None),('L',model['theta'])] for c in GRID}
    def zero(b,v,draw):
        i = original.choose(b,v,draw)
        require(all(options[k].choose(b,v,draw)==i for k in ('L0','U0')), 'Zero policy drift')
        return i
    return dict(W=a.duel.Policy('W/checked',zero),**options)


PLAN = '4b99a5a67410bad85775dd15a1271a29447e422b053a97426c79cbbc4227b2db'
PROTOCOL = '68e4fdad2c503149228b2c924ecdaf124668cb8f0152217b6a611937d1e2c014'


def totals(games):
    q = Counter(game[0] for game in games)
    return dict(escape=q[-1],caught=q[1],draw=q[0],net=q[-1]-q[1])


def choose(table,arm):
    options = [(c,table[arm+str(c) if c else 'W']) for c in GRID]
    return max((item for item in options if item[1]['escape']>=table['W']['escape']),
               key=lambda item:item[1]['net'])[0]


def matches(folder,plan,foes,frozen,models,make,selection=None):
    dev = selection is None
    if dev:
        boards = {k:a.duel.Board.load(k) for k in a.duel.MAPS}
        slots = [(j,boards[name],tuple(start),role,plan['dev_streams'][j][i])
                 for j,(name,start) in enumerate(plan['source']['dev']) for i,role in enumerate(ROLES[:2])]
    else:
        slots = [(j//2,b,start,role,stream) for j,(_,stream,b,start) in enumerate(m.conditions(plan,'63'))
                 for role in ROLES]

    def cases():
        for s in map(str,SEEDS):
            pool = players(frozen,s,models[s])
            for j,b,start,role,stream in slots:
                for arm in TRIALS if dev else 'WUL':
                    key = arm if dev or arm=='W' else arm+str(selection[s]['choice'][arm])
                    info = dict(seed=s,j=j,stream=stream,role=role,arm=arm,player=key)
                    yield info,(b,start,foes[role],pool[key],stream)
    return h.records(folder/('dev.jsonl' if dev else 'test.jsonl'),cases,1792 if dev else 2304,make)


def batch(paths,root,folder,make,expected=None):
    meta,prior,blocked,foes,frozen,data = origin(paths)
    plan = read(root/'plan.json')
    require(sha(plan)==PLAN and plan['source']==meta and plan['attempts']<=128 and
            plan['protocol']==PROTOCOL==digest((root/'protocol.md').read_bytes()) and
            plan['draws']==sha(m.draws(plan['bootstrap'])) and tuple(plan['grid'])==GRID, 'Seal mismatch')
    l.extend(blocked,plan['graphs'])
    m.conditions(plan,'63')
    if make:
        folder.mkdir()
    def save(name,obj):
        return h.artifact(folder,name+'.json',obj,make)
    frozen = save('baseline',frozen)
    models = save('models',{s:fit(rows) for s,rows in data.items()})
    if expected:
        require(models==read(expected/'models.json'), 'Fit mismatch')
    dev,actions = matches(folder,plan,foes,frozen,models,make)
    picks = {}
    for s,model in models.items():
        table = {k:totals(u['game'] for u in dev if u['seed']==s and u['arm']==k) for k in TRIALS}
        choice = {k:choose(table,k) for k in 'UL'}
        picks[s] = dict(plan=PLAN,baseline=frozen['W'+s]['id'],predictor=sha(model),table=table,choice=choice)
    selection = save('selection',picks)
    if expected:
        require(selection==read(expected/'selection.json') and
                (folder/'dev.jsonl').read_bytes()==(expected/'dev.jsonl').read_bytes(), 'Development drift')
    used = any(any(p['choice'].values()) for p in selection.values())
    test_actions = 0
    if used:
        _,test_actions = matches(folder,plan,foes,read(folder/'baseline.json'),read(folder/'models.json'),
                                 make,read(folder/'selection.json'))
    retired = l.extend(prior,plan['graphs']) if used else prior
    save('actions',dict(dev=actions,test=test_actions))
    save('retired',retired)
    save('delta',{k:v for k,v in retired.items() if k not in prior})
    save('reserved',meta['reserved'])
    return used


def assess(pairs):
    out = {}
    for k in 'WUL':
        counts = totals(p[k] for p in pairs)
        goal = sum(p[k][0]==1 and p[k][1][-1][1]==p['goal'] for p in pairs)
        out[k] = dict(**counts,at_exit=goal,other=counts['caught']-goal)
    for x,y in ('LU','LW','UW'):
        out[x+y] = dict(delta=(out[x]['net']-out[y]['net'])/len(pairs),
                        diverted=sum(a.rg.diverged(p[x][1],p[y][1],1) for p in pairs),
                        changed=sum(p[x][0]!=p[y][0] for p in pairs))
    return out


def losses(events):
    return dict(n=len(events),L=fsum(z[1] for z in events)/len(events) if events else None,
                U=fsum(z[2] for z in events)/len(events) if events else None)


def analyze(folder,plan):
    models = read(folder/'models.json')
    graphs = plan['graphs']
    boards = [a.sg.board(g['n'],g['edges']) for g in graphs]
    groups,events = defaultdict(list),defaultdict(list)
    gains,coverage = [0]*32,Counter()
    log_rows = d.log_rows(folder/'test.jsonl')
    for i in range(0,len(log_rows),3):
        trio = log_rows[i:i+3]
        s,j,role,stream = (trio[0][k] for k in ('seed','j','role','stream'))
        require([u['arm'] for u in trio]==list('WUL') and all(
            (u['seed'],u['j'],u['role'],u['stream'])==(s,j,role,stream) for u in trio), 'Unpaired test')
        goal = graphs[j]['start'][2]
        p = dict(goal=goal,**{u['arm']:u['game'] for u in trio})
        gains[j] += p['U'][0]-p['L'][0]
        trace = p['W'][1]
        visible = [(len(x),-log(probabilities(models[s]['theta'],x)[y]),log(len(x)))
                   for x,y in samples(boards[j],goal,trace)]
        coverage['moves'] += len(trace)-1
        coverage['games_visible'] += bool(visible)
        for k in ('total',s,role,graphs[j]['family']):
            groups[k].append(p)
            events[k].extend(visible)
    scores = {k:assess(v) for k,v in groups.items()}
    diagnostics = {k:dict(all=losses(v),multi=losses([z for z in v if z[0]>1])) for k,v in events.items()}
    total = scores['total']
    require(len(groups['total'])==768 and sum(gains)/768==total['LU']['delta'], 'Bad denominator')
    boot = [sum(gains[j] for j in sample) for sample in m.draws(plan['bootstrap'])]
    ordered = sorted(boot)
    checks = dict(lower=ordered[99]>0,families=all(scores[k]['LU']['delta']>=0 for k in a.sg.FAMILIES),
                  caught=total['L']['caught']<total['W']['caught'],escape=total['L']['escape']>=total['W']['escape'])
    return dict(scores=scores,loss=diagnostics,coverage=coverage,graphs=gains,
                interval=[ordered[j]/768 for j in (99,3899)],gates=checks,supported=all(checks.values())),boot


def run(root,paths,make):
    d.c.sources((root/'source.sha256').read_bytes())
    for line in (root/'sealed.sha256').read_text().splitlines():
        key,name = line.split()
        require(digest((root/name).read_bytes())==key, 'Broken seal: '+name)
    dest = root/'experiment'
    if make:
        dest.mkdir()
    main,replay = dest/'main',dest/'replay'
    used = batch(paths,root,main,make)
    again = batch(paths,root,replay,make,main)
    require(used==again and l.files(main)==l.files(replay) and
            all(p.read_bytes()==(replay/p.name).read_bytes() for p in main.iterdir()), 'Replica mismatch')
    if used:
        report,boot = analyze(main,read(root/'plan.json'))
        h.artifact(dest,'bootstrap.json',boot,make)
    else:
        report = dict(stop='All selected scales are zero')
    h.artifact(dest,'report.json',report,make)


if __name__=='__main__':
    require(len(sys.argv)==15 and sys.argv[1] in ('run','check'), 'run|check ROOT ZIP48 49 52 53 55 56 57 58 59 60 61 62')
    if sys.argv[1]=='check':
        def forbidden(*args):
            raise RuntimeError('No new games in audit')
        a.gen.game = a.duel.play = forbidden
    run(Path(sys.argv[2]),list(map(Path,sys.argv[3:])),sys.argv[1]=='run')
    print('Verified inputs, fits, frozen policies, independent verdicts, selection, ledgers and exact replica')
