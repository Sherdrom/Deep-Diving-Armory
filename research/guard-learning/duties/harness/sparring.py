"""Train one complementary seeker, then compare it with a frozen historical seeker."""
from argparse import ArgumentParser
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from harness import cross_generation as c
from harness.duel_generation import digest, encode
from harness.seeker_generation import read

a, l = c.a, c.l
PLAN = '18459116bf1bbbd63bca397d21826607b8d60b08c028c90cf139b72e40f04362'
PROTOCOL = '2f42d55422bb3ab6c9018c43a97f00486c681bc6622ab363eb936468bd490fb1'
TRAIN = ('current', 'first')
WIDTH = (10, 4, 8, 2, 6, 1, 3, 10)


def inputs(league, cross, folder):
    raw = (folder/'plan.json').read_bytes()
    if digest(raw) != PLAN or digest((folder/'protocol.md').read_bytes()) != PROTOCOL:
        raise ValueError('Unsealed experiment')
    plan = json.loads(raw)
    ids, prior, actors = c.load(league)
    if (ids != plan['ids'] or c.HEAD != plan['head'] or c.ARCHIVE != plan['league']
            or digest(cross.read_bytes()) != plan['cross']):
        raise ValueError('Mismatched archive or roster')
    with ZipFile(cross) as z, TemporaryDirectory() as tmp:
        c.sources(z.read('source.sha256'))
        z.extractall(tmp, ['plan.json', 'protocol.md', 'delta.json', 'retired.json'])
        blocked = c.exclusions(Path(tmp), prior)
    full = l.extend(blocked, plan['graphs'])
    if digest(encode(blocked)) != plan['prior'] or digest(encode(full)) != plan['used']:
        raise ValueError('Contaminated holdout')
    return plan, actors, blocked


def policy(w):
    if len(w) != len(WIDTH) or any(type(v) is not int for v in w):
        raise ValueError('Invalid seeker parameters')
    variants = []
    for repeats in range(3):
        weights = list(w[:-1])
        weights[4] += repeats*w[-1]
        variants.append(a.gen.policy(weights))

    def choose(board, view, draw):
        repeats = min(2, view.trail.count(view.trail[-1])-1)
        return variants[repeats].choose(board, view, draw)
    return a.duel.Policy('revisit-linear/1', choose)


def paired(pairs):
    scores = [(x[0], y[0]) for x,y in pairs]
    order = (1, -1, 0)
    matrix = [[scores.count((i,j)) for j in order] for i in order]
    return dict(**a.compare(scores), matrix=matrix, added=matrix[1][0]+matrix[2][0],
                lost=sum(matrix[0][1:]), changed=sum(a.rg.diverged(x[1], y[1], 0) for x,y in pairs))


def nominate(trials):
    return max((i for i,t in enumerate(trials) if i and t['added'] and t['delta'] >= -.10),
               key=lambda i: (trials[i]['added'], trials[i]['after']['net']), default=None)


def weights(trials, rng, approach):
    k = len(trials)
    center = (*a.gen.START, 0)
    width = WIDTH
    if k > 8:
        group = trials[:9]
        best = nominate(group) or max(range(1,9), key=lambda i: (group[i]['after']['net'], group[i]['added']))
        center = group[best]['weights']
        width = [max(1, h//2) for h in WIDTH]
    return [approach[k-1] if k <= 8 and i == 4 else x+rng.randint(-h,h)
            for i,(x,h) in enumerate(zip(center, width))]


def cases(plan):
    for m in a.duel.MAPS:
        b = a.duel.Board.load(m)
        starts = a.duel.openings(b, '41001/'+m, 32)
        if list(map(tuple, plan['dev'][m])) != starts:
            raise ValueError('Invalid dev starts')
        for j, start in enumerate(starts):
            for role in TRAIN:
                yield b, start, role, f'50004/{m}/{j}/0'


def descriptor(folder, plan):
    search = read(folder/'search.json')
    k = nominate(search['trials'])
    if k != search['selected'] or len(search['trials']) != 17:
        raise ValueError('Nomination changed')
    if k is None:
        return None
    ids = plan['ids']
    return dict(weights=search['trials'][k]['weights'], trial=k, version='revisit-linear/1',
                parent=ids[l.SEEK]['active'], opponents=[ids[l.RUN][r] for r in TRAIN],
                training=digest((folder/'training.jsonl').read_bytes()), search=digest((folder/'search.json').read_bytes()),
                rules=a.duel.RULES, plan=PLAN, protocol=PROTOCOL, source=digest(Path(__file__).read_bytes()))


def reload_candidate(folder, plan, key):
    model = descriptor(folder, plan)
    if model is None or digest(encode(model)) != key or (folder/key).read_bytes() != encode(model):
        raise ValueError('Invalid content address or training source')
    return policy(model['weights'])


def train(folder, plan, active, runners):
    rng, approach = Random(50003), [-3, 0, 1, 2, 3, 5, 7, 9]
    rng.shuffle(approach)
    schedule, trials = list(cases(plan)), []
    with (folder/'training.jsonl').open('xb') as log:
        for k in range(17):
            w = weights(trials, rng, approach) if k else None
            actor = policy(w) if k else active
            games = [a.gen.game(b, start, actor, runners[r], s) for b,start,r,s in schedule]
            if not k:
                before = games
            trial = dict(weights=w, **paired(list(zip(before, games))))
            trials.append(trial)
            log.write(encode(dict(trial=k, games=games)))
    l.write(folder, 'search.json', dict(trials=trials, selected=nominate(trials)))
    model = descriptor(folder, plan)
    return a.rg.store(folder, encode(model)) if model else None


def fixtures(plan):
    for j,g in enumerate(plan['graphs']):
        b = a.sg.board(g['n'], g['edges'])
        start, = a.duel.openings(b, '50002/'+g['name'], 1)
        if list(start) != g['start']:
            raise ValueError('Opening changed')
        for rep in range(2):
            seed = f"50005/{g['family']}/{j%16}/{rep}"
            for r in c.GENERATIONS:
                yield b, start, dict(graph=g['name'], family=g['family'], runner=r, seed=seed)


def batch(folder, source):
    plan, actors, blocked = inputs(*source)
    key = train(folder, plan, actors[l.SEEK]['active'], {r:actors[l.RUN][r] for r in TRAIN})
    retired = l.extend(blocked, plan['graphs']) if key else blocked
    l.write(folder, 'retired.json', retired)
    l.write(folder, 'delta.json', {k:v for k,v in retired.items() if k not in blocked})
    if key:
        _, actors, _ = inputs(*source)
        seekers = [actors[l.SEEK]['active'], actors[l.SEEK]['history'], reload_candidate(folder, plan, key)]
        with (folder/'evaluation.jsonl').open('xb') as log:
            for b,start,info in fixtures(plan):
                games = [a.gen.game(b, start, p, actors[l.RUN][info['runner']], info['seed']) for p in seekers]
                log.write(encode(dict(**info, games=games)))
    return key


def verify(game, b, start, seeker, runner, seed):
    score, trace = game
    if type(score) is not int or score != a.gen.NET[a.duel.referee(b, start, trace)]:
        raise ValueError('Independent referee mismatch')
    left, right = Random(seed+'/s'), Random(seed+'/r')
    u, v = (), ()
    for (s,r), (x,y) in zip(trace,trace[1:]):
        u, v = u+(s,), v+(r,)
        sv, rv = a.duel.observe(b,u,r,start[2]), a.duel.observe(b,v,s,start[2])
        if seeker.choose(b,sv,left.random()) != x or runner.choose(b,rv,right.random()) != y:
            raise ValueError('Reloaded action mismatch')
    return 2*(len(trace)-1)


def validate(folder, source, key):
    plan, actors, blocked = inputs(*source)
    full = l.extend(blocked, plan['graphs']) if key else blocked
    if read(folder/'retired.json') != full or read(folder/'delta.json') != {k:v for k,v in full.items() if k not in blocked}:
        raise ValueError('Incorrect retirement delta')
    active = actors[l.SEEK]['active']
    schedule, actions = list(cases(plan)), 0
    train_rows = list(map(json.loads, (folder/'training.jsonl').read_bytes().splitlines()))
    trials = read(folder/'search.json')['trials']
    if len(train_rows) != 17 or nominate(trials) != read(folder/'search.json')['selected']:
        raise ValueError('Invalid search log')
    for i,t in enumerate(train_rows):
        seeker = policy(trials[i]['weights']) if i else active
        if t['trial'] != i or len(t['games']) != 128:
            raise ValueError('Unpaired training trial')
        for game,(b,start,r,seed) in zip(t['games'],schedule):
            actions += verify(game, b, start, seeker, actors[l.RUN][r], seed)
    if not key:
        if nominate(trials) is not None or (folder/'evaluation.jsonl').exists():
            raise ValueError('Invalid early stop')
        return actions, []
    seekers = [active, actors[l.SEEK]['history'], reload_candidate(folder, plan, key)]
    rows = list(map(json.loads, (folder/'evaluation.jsonl').read_bytes().splitlines()))
    if len(rows) != 192:
        raise ValueError('Incomplete evaluation')
    for row,(b,start,info) in zip(rows,fixtures(plan)):
        if row != dict(**info, games=row['games']) or len(row['games']) != 3:
            raise ValueError('Wrong opponent or shared stream')
        for actor,game in zip(seekers,row['games']):
            actions += verify(game, b, start, actor, actors[l.RUN][info['runner']], info['seed'])
    return actions, rows


def summarize(rows):
    results, blocks = {}, {}
    for row in rows:
        base, h, trial = [g[0] for g in row['games']]
        block = blocks.setdefault(row['graph'], [0,0,0])
        block[0] += base != 1 and h == 1
        block[1] += base != 1 and trial == 1
        block[2] += base != 1 and h == trial == 1
    for k, label in enumerate(('H','C'), 1):
        data = paired([(r['games'][0], r['games'][k]) for r in rows])
        data['added_graphs'] = sum(b[k-1] > 0 for b in blocks.values())
        data['lost_graphs'] = len({r['graph'] for r in rows if r['games'][0][0] == 1 and r['games'][k][0] != 1})
        results[label] = data
    diff = [trial-h for h,trial,_ in blocks.values()]
    return dict(**results, overlap=sum(b[2] for b in blocks.values()), delta=sum(diff)/len(rows),
                better=sum(d>0 for d in diff), worse=sum(d<0 for d in diff), graphs=len(diff))


def assess(rows):
    groups = {}
    for r in rows:
        f, runner = r['family'], r['runner']
        for label in ('total', f, runner, f+'/'+runner):
            groups.setdefault(label, []).append(r)
    stats = {k:summarize(v) for k,v in groups.items()}
    families = {}
    for f in a.sg.FAMILIES:
        graphs = {}
        for r in groups[f]:
            graphs.setdefault(r['graph'], []).append(r)
        if len(graphs) != 16 or any(len(v) != 6 for v in graphs.values()):
            raise ValueError('Incomplete resampling block')
        families[f] = [sum((x[0]!=1)*((z[0]==1)-(y[0]==1)) for x,y,z in (r['games'] for r in v))
                       for v in graphs.values()]
    rng = Random(50006)
    boot = sorted(sum(rng.choice(families[f]) for f in a.sg.FAMILIES for _ in range(16)) for _ in range(4000))
    candidate = stats['total']['C']
    gates = dict(interval=boot[99] > 0, net=candidate['delta'] >= -.10, catches=candidate['success_delta'] >= -.05,
                 families=all(stats[f]['delta'] >= 0 for f in a.sg.FAMILIES))
    return dict(stats=stats, blocks=families, interval=[boot[i]/192 for i in (99,3899)],
                gates=gates, recommend=all(gates.values()))


def run(source, output):
    c.sources((source[-1]/'source.sha256').read_bytes())
    output.mkdir()
    main, replay = output/'main', output/'replay'
    main.mkdir()
    key = batch(main, source)
    replay.mkdir()
    if batch(replay, source) != key or l.files(main) != l.files(replay):
        raise ValueError('Deterministic verification failed')
    actions, rows = validate(main, source, key)
    decision = assess(rows) if rows else None
    l.write(output, 'report.json', dict(candidate=key, files=l.files(main), decision=decision,
                                       actions=actions, training=2176, evaluation=3*len(rows)))
    return 'no nominee' if not rows else 'recommend' if decision['recommend'] else 'reject'


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    for name in ('league', 'cross', 'folder', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(run((args.league, args.cross, args.folder), args.output))
