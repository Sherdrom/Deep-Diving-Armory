"""One frozen runner distribution, two public-state planning horizons."""
from collections import Counter
import json
from math import fsum, isfinite
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from harness import crossover as f
from harness.crossover import RUN, SEEK, ROLES, a, d, h, l, m, q, digest, encode, read, require, sha

ARCHIVE = '3c9c3a0ee4240dcaf3d08c0d0ef3e349b855105db597e6397d27d6c74a87f03c'
SEAL = '7ffedb006ca4186246913b777118c6cf7e879990886ed318e57035dc71215f07'
HEAD = '1db6e68b363634a644440b145a6bb279470706642850929673000b8da07fc38b'
PRIOR = '47ba8a664acec82f3f47ad61b1f1f2a50e1864bdd6486280f2c464125f2bb46c'
ARMS = ('A','Q1','Q2')
API = 'room-duel/1:visible-expectation/1'
TOL = 1e-12
CODE = digest(Path(__file__).read_bytes())


def hit(s,r,i,j):
    return i==j or (i==r and j==s)


def features(b,v):
    s,r = v.trail[-1],v.visible
    return tuple((sum(hit(s,r,i,j) for i in v.legal),b.distance[j][v.exit],len(b.links[j]),int(j==v.exit))
                 for j in b.links[r])


def samples(b,goal,trace):
    trail = ()
    for k,(s,r) in enumerate(trace[:-1]):
        trail += (s,)
        v = a.duel.observe(b,trail,r,goal)
        if v.visible is not None:
            yield features(b,v),b.links[v.visible].index(trace[k+1][1])


def validate_ledger(prior,reserved,unused):
    union = {**prior,**reserved,**unused}
    require(sha(prior)==PRIOR and (len(prior),len(reserved),len(unused))==(960,32,64)
            and len(union)==len(set(union.values()))==1056, 'Wrong topology union')
    return union


def origin(paths):
    require(len(paths)==16 and digest(paths[-1].read_bytes())==ARCHIVE, 'Wrong fork archive')
    src,state,prior = f.origin(paths[:-1])
    base = 'experiment/main/'
    with ZipFile(paths[-1]) as z, TemporaryDirectory() as tmp:
        seal = z.read('sealed.sha256')
        require(digest(seal)==SEAL, 'Broken fork seal')
        for line in seal.decode().splitlines():
            key,name = line.split()
            require(digest(z.read(name))==key, 'Bad parent input')
        d.c.sources(z.read('source.sha256'))
        old = json.loads(z.read('plan.json'))
        require(sha(old)==f.PLAN and old['source']==src, 'Changed source')
        z.extractall(tmp,[base+k for k in ('start.json','candidate.json','head.json','commit/current.json',
                                           'commit/decision.json','commit/seal.json')])
        folder = Path(tmp)/base
        require(read(folder/'head.json')==HEAD and f.restore(folder,old,HEAD)['action']=='stop' and
                read(folder/'commit/current.json')==state, 'Expected unchanged fork')
        prior = l.extend(prior,old['jobs'][0]['graphs'])
        unused = {g['name']:g['signature'] for job in old['jobs'][1:] for g in job['graphs']}
        reserved = src['reserved']
        for k,v in [('retired',prior),('reserved',reserved),('unused',unused)]:
            require(encode(v)==z.read(base+k+'.json'), 'Ledger drift')
        blocked = validate_ledger(prior,reserved,unused)
        # Each pair is P then R. Parse only P bytes, never decode an R record.
        raw = z.read(base+'parents.jsonl').splitlines()
        require(len(raw)==512, 'Bad pair count')
        rows = list(map(json.loads,raw[::2]))
    p = state['pointers'][RUN]
    ids = dict(active=p,fixed=state['fixed'][RUN],history=state['former'][RUN])
    seeker = state['pointers'][SEEK]
    require(p.startswith('de4238d0') and ids['history'].startswith('26528c14') and
            state['models'][RUN][p]['parent']==ids['history'] and
            q.player(state,RUN,ids['fixed']).version=='direct/1' and
            q.player(state,SEEK,seeker).version=='intercept/1', 'Unexpected actors')
    bank = dict(models={RUN:{k:state['models'][RUN][k] for k in ids.values()},
                        SEEK:{seeker:state['models'][SEEK][seeker]}})
    runner = q.player(state,RUN,p)
    training = {k:q.player(state,SEEK,src['roster'][k]) for k in ROLES[:2]}
    examples,counts = [],Counter()
    for j,b,start,stream in f.slots(old['jobs'][0],1):
        for role,actor in training.items():
            row = rows[sum(counts[k] for k in training)]
            game = row['game']
            require(row==dict(j=j,stream=stream,role=role,foe=src['roster'][role],runner='P',game=game),
                    'Non-P record or wrong pairing')
            counts[role] += 1
            counts['actions'] += d.verify(game,b,start,actor,runner,stream)
            data = list(samples(b,start[2],game[1]))
            examples.extend(data)
            counts[role+'_visible'] += len(data)
            if role=='active' and game[0]!=1:
                counts['missed'] += 1
                counts['instant'] += sum(any(hit(s,r,i,y) for i in b.links[s])
                                         for (s,r),(_,y) in zip(game[1],game[1][1:]))
    require(counts['active']==counts['fixed']==128 and examples, 'Incomplete training')
    meta = dict(archive=ARCHIVE,seal=SEAL,head=HEAD,relay=f.HEAD,state=sha(state),prior=PRIOR,
                reserved=reserved,unused=unused,blocked=sha(blocked),ids=ids,A=seeker,bank=sha(bank),
                records=sha(rows),examples=sha(examples),counts=dict(counts))
    return meta,prior,blocked,bank,examples


PLAN = '60195ad5aa1c307964e05620384c41e14c3632d1d3e3f4773c414e74c7d811bb'


def values(b,v,theta,depth,count,future=False):
    """Each row fixes our action before averaging over the runner's next move."""
    s,r = v.trail[-1],v.visible
    moves = b.links[r]
    probs = q.u.probabilities(theta,features(b,v))
    count['future_pairs' if future else 'root_pairs'] += len(v.legal)*len(moves)

    def branch(i,j):
        if hit(s,r,i,j):
            return 1
        if j==v.exit:
            return -1
        if depth==2 and len(v.trail)<a.duel.TURNS:
            nxt = a.duel.observe(b,v.trail+(i,),j,v.exit)
            if nxt.visible is not None:
                count['continuations'] += 1
                return max(values(b,nxt,theta,1,count,True))
        return 0

    return [fsum(prob*branch(i,j) for prob,j in zip(probs,moves)) for i in v.legal]


def tie(legal,scores,original,draw):
    require(all(map(isfinite,scores)) and len(legal)==len(scores), 'Invalid expectation')
    top = max(scores)
    options = [i for i,value in zip(legal,scores) if top-value<=TOL]
    return original if original in options else options[int(draw*len(options))]


def planner(baseline,theta,depth,count):
    require(depth in (1,2) and len(theta)==4 and all(type(x) is float and isfinite(x) for x in theta),
            'Invalid planner')
    def choose(b,v,draw):
        count['moves'] += 1
        original = baseline.choose(b,v,draw)
        if v.visible is None:
            count['hidden'] += 1
            return original
        count['visible'] += 1
        scores = values(b,v,theta,depth,count)
        chosen = tie(v.legal,scores,original,draw)
        count['changed_from_A'] += chosen!=original
        return chosen
    return a.duel.Policy(API+'/Q'+str(depth),choose)


def sealed(root):
    d.c.sources((root/'source.sha256').read_bytes())
    for line in (root/'sealed.sha256').read_text().splitlines():
        key,name = line.split()
        require(digest((root/name).read_bytes())==key, 'Broken seal')
    plan = read(root/'plan.json')
    require(sha(plan)==PLAN and plan['attempts']<=128 and tuple(plan['arms'])==ARMS and
            plan['interface']==API and plan['tolerance']==TOL and plan['bootstrap']==67025 and
            plan['draws']==sha(m.draws(67025)), 'Wrong design')
    return plan


def freeze(model,src):
    require(model['examples']==src['examples'] and len(model['objective'])==81 and
            all(map(isfinite,model['objective'])), 'Model provenance')
    obj = dict(fit=model,plan=PLAN,source=CODE,records=src['records'],rules=a.duel.RULES,
               api=API,base=src['A'],depths={'Q1':1,'Q2':2},tolerance=TOL)
    return dict(model=obj,id=sha(obj))


def reload_model(receipt,src,expected):
    model = receipt['model']
    require(receipt['id']==expected and encode(freeze(model['fit'],src))==encode(receipt),
            'Broken frozen planner')
    return model['fit']['theta']


def slots(plan):
    for j,g in enumerate(plan['graphs']):
        b = a.sg.board(g['n'],g['edges'])
        starts = a.duel.openings(b,'67011/'+g['name'],2)
        require(g['starts']==list(map(list,starts)) and len({tuple(sorted(s[:2])) for s in starts})==2,
                'Invalid openings')
        for i,start in enumerate(starts):
            for k in range(2):
                stream = g['streams'][i][k]
                require(stream==f'67013/{j}/{i}/{k}', 'Wrong private stream')
                yield j,b,start,stream


def worker(root,folder,expected,make):
    plan = sealed(root)
    src = plan['source']
    bank = read(folder/'seats.json')
    require(sha(bank)==src['bank'], 'Seat identity')
    theta = reload_model(read(folder/'frozen.json'),src,expected)
    base = q.player(bank,SEEK,src['A'])
    foes = {k:q.player(bank,RUN,src['ids'][k]) for k in ROLES}
    counts = {}
    def schedule():
        # Counts reflect the complete verification pass only, not both execution and replay.
        counts.clear()
        policies = {'A':base}
        for depth in (1,2):
            tag = 'Q'+str(depth)
            counts[tag] = Counter()
            policies[tag] = planner(base,theta,depth,counts[tag])
        for j,b,start,stream in slots(plan):
            for role,opp in foes.items():
                for tag in ARMS:
                    info = dict(j=j,stream=stream,role=role,foe=src['ids'][role],arm=tag)
                    yield info,(b,start,policies[tag],opp,stream)
    _,actions = h.records(folder/'test.jsonl',schedule,1152,make)
    h.artifact(folder,'counts.json',dict(actions=actions,work=counts),make)


OUTCOME = {-1:'escape',0:'draw',1:'intercept'}


def compare(pairs):
    scores = l.compare([(x,y) for _,x,y in pairs],SEEK)
    graphs = Counter()
    transitions = Counter()
    for j,x,y in pairs:
        graphs[j] += y[0]-x[0]
        transitions[OUTCOME[x[0]]+'>'+OUTCOME[y[0]]] += 1
    return dict(**scores,transitions=transitions,positive=sum(v>0 for v in graphs.values()),
                negative=sum(v<0 for v in graphs.values()),flat=sum(v==0 for v in graphs.values()))


def assess(rows,plan):
    require(len(rows)==1152, 'Wrong volume')
    data = []
    for i in range(0,len(rows),3):
        trio = rows[i:i+3]
        require(tuple(t['arm'] for t in trio)==ARMS and all(len({t[k] for t in trio})==1
                for k in ('j','stream','role','foe')), 'Broken pairing')
        data.append((trio[0]['j'],trio[0]['role'],{t['arm']:t['game'] for t in trio}))
    reports = {}
    draws = m.draws(plan['bootstrap'])
    for before,after in (('A','Q2'),('Q1','Q2'),('A','Q1')):
        groups = {k:[] for k in ('total',*a.sg.FAMILIES,*ROLES)}
        blocks = [0]*32
        for j,role,games in data:
            x,y = games[before],games[after]
            blocks[j] += y[0]-x[0]
            for k in ('total',plan['graphs'][j]['family'],role):
                groups[k].append((j,x,y))
        require([len(v) for v in groups.values()]==[384,192,192,128,128,128], 'Bad denominator')
        scores = {k:compare(v) for k,v in groups.items()}
        boot = sorted(sum(blocks[j] for j in ix) for ix in draws)
        reports[after+'-'+before] = dict(scores=scores,blocks=blocks,interval=[boot[k]/384 for k in (99,3899)])
    gates = l.gates(reports['Q2-A'])
    support = all(gates.values())
    extra = reports['Q2-Q1']['interval'][0]>0
    return dict(contrasts=reports,gates=gates,challenge=support,extra_step=extra,attributable=support and extra)


def run(root,paths,make):
    plan = sealed(root)
    src,prior,blocked,bank,examples = origin(paths)
    require(src==plan['source'] and len({s[-1] for s in slots(plan)})==128, 'Bad source or streams')
    l.extend(blocked,plan['graphs'])
    retired = l.extend(prior,plan['graphs'])
    dest = root/'experiment'
    if make:
        dest.mkdir()
    main,replay = tracks = [dest/k for k in ('main','replay')]
    for folder in tracks:
        if make:
            folder.mkdir()
        h.artifact(folder,'seats.json',bank,make)
        frozen = freeze(q.u.fit(examples),src)
        h.artifact(folder,'frozen.json',frozen,make)
    require(l.files(main)==l.files(replay), 'Frozen versions disagree')
    for folder in tracks:
        mode = 'evaluate' if make else 'audit'
        pid = subprocess.check_output([sys.executable,'-B','-m','harness.lookahead',
                                       mode,str(root),folder.name,frozen['id']],text=True)
        require(int(pid)!=os.getpid(), 'Planner not reloaded')
        if make:
            l.write(dest,folder.name+'-process.json',dict(parent=os.getpid(),worker=int(pid)))
        for k,v in [('retired',retired),('reserved',src['reserved']),('unused',src['unused']),
                    ('delta',{k:v for k,v in retired.items() if k not in prior})]:
            h.artifact(folder,k+'.json',v,make)
    require(l.files(main)==l.files(replay) and all(
        path.read_bytes()==(replay/path.name).read_bytes() for path in main.iterdir()), 'Replica mismatch')
    h.artifact(dest,'report.json',assess(d.log_rows(main/'test.jsonl'),plan),make)


if __name__=='__main__':
    mode,root = sys.argv[1],Path(sys.argv[2])
    require(mode in ('run','check','evaluate','audit'), 'Bad mode')
    if mode!='evaluate':
        def forbidden(*args):
            raise RuntimeError('New game forbidden')
        a.gen.game = a.duel.play = forbidden
    if mode in ('evaluate','audit'):
        name,key = sys.argv[3:]
        require(name in ('main','replay'), 'Bad batch')
        worker(root,root/'experiment'/name,key,mode=='evaluate')
        print(os.getpid())
    else:
        run(root,list(map(Path,sys.argv[3:])),mode=='run')
        print('Verified P-only training, cross-process reload, action replay, adjudication, graph draws and replica')
