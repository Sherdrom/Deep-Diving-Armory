"""Single-deviation feedback on frozen room-duel records. No league writes."""
from collections import Counter, defaultdict
from fractions import Fraction
import json
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from harness import distribution as d
from harness.distribution import digest, encode, read, require

duel, game, write = d.a.duel, d.a.gen.game, d.l.write
PLAN = '8f4e8796012bab29742ea4ce961ffe2647bc66525a6a41cce20a2eadb158cb1e'
PROTOCOL = '8d3462b910a21898daf68b355522d97018d07510d053a6cc5534f7e06fdbefa6'
VERSION = 'single-deviation/1'
NAMES = ('incumbent', 'seventh', 'learned')


def inputs(league, cross, archive, root):
    require(digest((root/'plan.json').read_bytes()) == PLAN and
            digest((root/'protocol.md').read_bytes()) == PROTOCOL, 'Unsealed plan')
    plan = read(root/'plan.json')
    require(digest(archive.read_bytes()) == plan['archive'], 'Wrong distribution archive')
    with TemporaryDirectory() as tmp, ZipFile(archive) as z:
        d.c.sources(z.read('source.sha256'))
        z.extractall(tmp, ['plan.json', 'protocol.md'])
        old, actors, prior = d.inputs(league, cross, Path(tmp))
        blocked = d.reserve(old, prior, True)
        require(encode(blocked) == z.read('experiment/main/retired.json') and
                digest(encode(blocked)) == plan['prior'] and len(blocked) == 384, 'Wrong exclusion set')
        picks = json.loads(z.read('experiment/main/selection.json'))['picks']['runners']
        raw = z.read('experiment/main/training.jsonl').splitlines(keepends=True)[9]
    row = json.loads(raw)
    require(digest(raw) == plan['baseline'] and len(row['games']) == 64 and
            (row['side'], row['arm'], row['trial']) == ('runners','B',0), 'Not the B baseline')
    require(plan['source'] == d.PLAN and digest(encode(old['train'])) == plan['train'] and
            plan['incumbent'] == row['key'] == picks['incumbent'] == old['roles']['runners']['active'] and
            plan['seventh'] == picks['B'] == old['pool']['runners'][6]['key'] and
            plan['seekers'] == old['roles']['seekers'], 'Source identity drift')
    require(digest(encode(d.l.extend(blocked,plan['test']))) == plan['ledger'], 'Invalid reservation')
    foes = {role:actors[key] for role,key in plan['seekers'].items()}
    return plan,blocked,raw,list(d.boards(old,'B')),actors[plan['incumbent']],actors[plan['seventh']],foes


def features(board, v, base, alt):
    """Only differences and public distances. No identifiers or opponent policies."""
    other = v.visible
    dist = board.distance[v.exit]

    def sign(x):
        return (x > 0) - (x < 0)

    def contacts(move):
        hits = [] if other is None else [j for j in board.links[other]
                if j == move or (move == other and j == v.trail[-1])]
        return len(hits), sum(dist[j]+1 == dist[other] for j in hits)

    n, near = contacts(base)
    m, closer = contacts(alt)
    return (0 if other is None else board.distance[v.trail[-1]][other],
            sign(dist[base]-dist[alt]), sign(m-n), sign(closer-near),
            int(alt in v.trail)-int(base in v.trail))


def once(parent, table=None, force=None):
    """Allocate a new single-use decision and an audit log for each game."""
    event = []

    def choose(board, v, draw):
        base = parent.choose(board,v,draw)
        turn = len(v.trail)
        if event:
            return base
        if force is not None:
            if turn != force[0]:
                return base
            alt = force[1]
            require(alt in v.legal and alt != base, 'Invalid intervention')
        else:
            scores = {i:table.get(features(board,v,base,i),0) for i in v.legal if i != base}
            best = max(scores.values(), default=0)
            if best <= Fraction(1,10):
                return base
            tied = [i for i,value in scores.items() if value == best]
            alt = tied[int(draw*len(tied))]
        event.extend([turn,base,alt,list(features(board,v,base,alt))])
        return alt
    return duel.Policy(VERSION,choose),event


def check_pair(original, changed, event):
    if not event:
        require(original == changed, 'Untriggered trace diverged')
        return
    t,base,alt,_ = event
    left,right = original[1],changed[1]
    require(left[:t] == right[:t] and left[t][0] == right[t][0] and base != alt and
            left[t][1] == base and right[t][1] == alt, 'Bad intervention prefix or simultaneous action')


def conditions(data):
    plan,_,raw,boards,parent,_,foes = data
    games = json.loads(raw)['games']
    require(len(boards) == 32 and len(plan['samples']) == 64, 'Incomplete conditions')
    for i,original in enumerate(games):
        board,start = boards[i//2]
        args = board,start,foes[('active','fixed')[i%2]],parent,f'52004/{i//2}/0'
        trace = original[1]
        options = [[t,y] for t in range(1,len(trace))
                   for y in board.links[trace[t-1][1]] if y != trace[t][1]]
        chosen = sorted(Random(f'53001/{i}').sample(options,min(8,len(options))))
        require(chosen == plan['samples'][i], 'Changed sampling')
        yield i,args,original,chosen


def branches(data, path):
    with path.open('xb') as log:
        for i,args,original,samples in conditions(data):
            d.verify(original,*args)
            b,start,foe,parent,seed = args
            for t,y in samples:
                player,event = once(parent,force=(t,y))
                result = game(b,start,foe,player,seed)
                require(event, 'Missing intervention')
                log.write(encode(dict(i=i,event=event,game=result,y=original[0]-result[0])))


def evidence(data, folder):
    """Check recorded pairs and collect sufficient statistics. Never simulate a game."""
    raw = (folder/'training.jsonl').read_bytes()
    rows = list(map(json.loads,raw.splitlines()))
    cells = defaultdict(list)
    counts, actions, k = [], 0, 0
    for i,args,original,samples in conditions(data):
        actions += d.verify(original,*args)
        b,start,foe,parent,seed = args
        signs = [0,0,0]  # positive, negative, zero
        for t,alt in samples:
            player,event = once(parent,force=(t,alt))
            result = rows[k]['game']
            actions += d.verify(result,b,start,foe,player,seed)
            require(event and event[0] == t and event[2] == alt, 'Missing forced action')
            check_pair(original,result,event)
            diff = original[0]-result[0]  # stored score is from the seeker's perspective
            require(rows[k] == dict(i=i,event=event,game=result,y=diff), 'Wrong paired observation')
            cells[tuple(event[3])].append(diff)
            signs[0 if diff>0 else 1 if diff<0 else 2] += 1
            k += 1
        counts.append(signs)
    require(k == len(rows) <= 512, 'Training budget or record mismatch')
    params = [[list(x),len(v),sum(v)] for x,v in sorted(cells.items())]
    model = dict(version=VERSION,rules=duel.RULES,plan=PLAN,protocol=PROTOCOL,parent=data[0]['incumbent'],
                 baseline=data[0]['baseline'],feedback=digest(raw),params=params)
    return model,counts,actions


def decode(frozen, model):
    require(frozen == dict(key=digest(encode(model)),model=model), 'Model or source mismatch')
    return {tuple(x):Fraction(s,n+2) for x,n,s in frozen['model']['params']}


def preview(data, table):
    """Stop reading each old trajectory at the first changed action. No continuation."""
    events = {}
    for i,(b,start,_,parent,seed),original,_ in conditions(data):
        player,event = once(parent,table)
        rng,trail = Random(seed+'/r'), ()
        for (s,r),(_,y) in zip(original[1],original[1][1:]):
            trail += (r,)
            chosen = player.choose(b,duel.observe(b,trail,s,start[2]),rng.random())
            if chosen != y:
                require(event and event[1] == y, 'Baseline drift on prefix')
                events[str(i)] = event
                break
    return events


def fixtures(plan):
    for j,g in enumerate(plan['test']):
        b = d.a.sg.board(g['n'],g['edges'])
        start, = duel.openings(b,'53003/'+g['name'],1)
        require(list(start) == g['start'], 'Wrong test opening')
        for k in range(2):
            for role in d.a.ROLES:
                yield b,start,dict(j=j,role=role,seed=f'53004/{j}/{k}')


def evaluate(data, table, path):
    plan,_,_,_,parent,seventh,foes = data
    with path.open('xb') as log:
        for b,start,meta in fixtures(plan):
            player,event = once(parent,table)
            games = [game(b,start,foes[meta['role']],p,meta['seed']) for p in (parent,seventh,player)]
            check_pair(games[0],games[2],event)
            log.write(encode(dict(**meta,games=games,event=event)))


def batch(source, folder, *, generate=False):
    """Default mode is read-only. Only the two exclusive output folders allow play."""
    if generate:
        folder.mkdir()
        initial = inputs(*source)
        (folder/'baseline.json').write_bytes(initial[2])
        branches(initial,folder/'training.jsonl')
    data = inputs(*source)
    plan,blocked,raw,_,parent,seventh,foes = data
    require((folder/'baseline.json').read_bytes() == raw, 'Changed original games')
    model,counts,actions = evidence(data,folder)
    totals = list(map(sum,zip(*counts)))
    table,events = {},{}
    if totals[0]:
        if generate:
            write(folder,'model.json',dict(key=digest(encode(model)),model=model))
        table = decode(read(folder/'model.json'),model)
        events = preview(data,table)
    else:
        require(not (folder/'model.json').exists(), 'Fit without evidence')
    status = 'test' if events else 'no_change' if totals[0] else 'no_positive'
    train = dict(status=status,by_condition=counts,totals=totals,preview=events,actions=actions,
                 by_graph=[[x+y for x,y in zip(a,b)] for a,b in zip(counts[::2],counts[1::2])])
    ledger = d.l.extend(blocked,plan['test']) if events else blocked
    for name,obj in [('training.json',train),('retired.json',ledger),
                     ('delta.json',{k:v for k,v in ledger.items() if k not in blocked})]:
        if generate:
            write(folder,name,obj)
        require((folder/name).read_bytes() == encode(obj), 'Invalid metadata or exclusion ledger')
    path = folder/'evaluation.jsonl'
    if not events:
        require(not path.exists(), 'Unexpected holdout use')
        return train,[],0
    if generate:
        evaluate(data,table,path)
    rows = d.log_rows(path)
    require(len(rows) == 192, 'Unpaired test set')
    table = decode(read(folder/'model.json'),model)
    checks = 0
    for row,(b,start,meta) in zip(rows,fixtures(plan)):
        player,event = once(parent,table)
        games = row['games']
        require(len(games) == 3, 'Incomplete triple')
        for result,p in zip(games,(parent,seventh,player)):
            checks += d.verify(result,b,start,foes[meta['role']],p,meta['seed'])
        require(row == dict(**meta,games=games,event=event), 'Wrong pair or trigger')
        check_pair(games[0],games[2],event)
    return train,rows,checks


def summarize(group):
    comparisons = {x+'-'+y:d.contrast(group,d.l.RUN,y,x) for x,y in
                   [('learned','incumbent'),('learned','seventh'),('seventh','incumbent')]}
    triggered = [(j,m) for j,m in group if m['trigger']]
    labels = {-1:'loss',0:'draw',1:'win'}
    moves = Counter(labels[m['incumbent'][0]]+'-'+labels[m['learned'][0]] for _,m in triggered)
    return dict(comparisons=comparisons,n=len(group),triggered=len(triggered),
                trigger_graphs=len({j for j,_ in triggered}),transitions=dict(moves))


def assess(rows):
    groups = defaultdict(list)
    effects = {k:[0]*32 for k in NAMES[:2]}
    for row in rows:
        j = row['j']
        family = d.a.sg.FAMILIES[j//16]
        m = {name:d.own(d.l.RUN,g) for name,g in zip(NAMES,row['games'])}
        m['trigger'] = bool(row['event'])
        for k in effects:
            effects[k][j] += m['learned'][0]-m[k][0]
        for g in ('total',family,row['role'],family+'/'+row['role']):
            groups[g].append((j,m))
    stats = {k:summarize(v) for k,v in groups.items()}
    rng = Random(53005)
    samples = {k:[] for k in effects}
    for _ in range(4000):
        indices = [16*f+rng.randrange(16) for f in range(2) for _ in range(16)]
        for k,sums in effects.items():
            samples[k].append(sum(sums[j] for j in indices)/192)
    intervals = {k:[v[99],v[3899]] for k,v in ((key,sorted(s)) for key,s in samples.items())}

    def main(k):
        return stats[k]['comparisons']['learned-incumbent']
    gates = dict(lower=intervals['incumbent'][0]>0,escape=main('total')['success_delta']>=0)
    gates.update({k:main(k)['delta']>=0 for k in d.a.sg.FAMILIES})
    gates.update({k:main(k)['delta']>=-0.10 for k in d.a.ROLES})
    return dict(groups=stats,graph_deltas=effects,intervals=intervals,gates=gates,effective=all(gates.values()))


def report(folder, train, rows, checks):
    n = sum(train['totals'])
    return dict(plan=PLAN,files=d.l.files(folder),status=train['status'],reused=64,branches=n,
                test=3*len(rows),charged=64+n+3*len(rows),new=n+3*len(rows),test_actions=checks,
                decision=assess(rows) if rows else None)


def run(source, out):
    d.c.sources((source[-1]/'source.sha256').read_bytes())
    out.mkdir()
    main,replay = out/'main',out/'replay'
    first = batch(source,main,generate=True)
    second = batch(source,replay,generate=True)
    require(first == second and d.l.files(main) == d.l.files(replay) and
            all((main/f).read_bytes() == (replay/f).read_bytes() for f in d.l.files(main)), 'Replication drift')
    write(out,'report.json',report(main,*first))
    print('identical records, checked both batches')


if __name__ == '__main__':
    league,cross,archive,root,output = map(Path,sys.argv[1:])
    run((league,cross,archive,root),output)
