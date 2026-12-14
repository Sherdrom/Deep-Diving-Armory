"""Matched terminal-feedback and shuffled-feedback arms. Offline only."""
import json
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from harness import deviation as h
from harness.deviation import d, digest, encode, read, require, write

a, duel = d.a, h.duel
SEEDS = (55001,55002,55003,55004)
ARMS = ('T','P')
ZERO = (0,)*7
ORDER = list(range(5))
PRIOR = '1aeb12f285fcea1434bb728aebf6edf1be0da11bb5acb82967d823abf1ba9f72'
ARCHIVES = [d.c.ARCHIVE, 'cd7deda2aee2eb03bd49de9187fb477f04fed16c9ff21d7b0d238a181b539fe1',
            'd7091cefaef8bd4983b18e4b7a3b54974b96fc87981b0eed81e50e235cbd5b83',
            'b9a32dad24aef82ff38bfff8d1ae38ac514ef03e86f976064a426088d30fc031']


def sha(obj):
    return digest(encode(obj))


def origin(paths):
    require([digest(path.read_bytes()) for path in paths] == ARCHIVES, 'Archive mismatch')
    league,cross,dist,dev = paths
    ids,blocked,actors = d.c.load(league)
    with TemporaryDirectory() as tmp, ZipFile(cross) as z:
        d.c.sources(z.read('source.sha256'))
        z.extractall(tmp,['plan.json','protocol.md','retired.json','delta.json'])
        blocked = d.c.exclusions(Path(tmp),blocked)
    for path,key in ((dist,d.PLAN),(dev,h.PLAN)):
        with ZipFile(path) as z:
            d.c.sources(z.read('source.sha256'))
            raw = z.read('plan.json')
            p = json.loads(raw)
            require(digest(raw) == key and sha(blocked) == p['prior'], 'Broken ledger chain')
            blocked = d.reserve(p,blocked,True) if path == dist else d.l.extend(blocked,p['test'])
            require(encode(blocked) == z.read('experiment/main/retired.json'), 'Invalid exclusions')
    require(len(blocked) == len(set(blocked.values())) == 416 and sha(blocked) == PRIOR, 'Wrong exclusions')
    with ZipFile(league) as z:
        starts = json.loads(z.read('plan.json'))['jobs'][0]['dev']
    openings = {m:starts[m][:8] for m in duel.MAPS}
    for m in duel.MAPS:
        require(duel.openings(duel.Board.load(m),'41001/'+m,8) == list(map(tuple,openings[m])), 'Dev mismatch')
    def roles(data):
        s = data['seekers']
        return dict(active=s['active'],fixed=s['fixed'],history=s['control'])
    meta = dict(archives=ARCHIVES,head=d.c.HEAD,prior=PRIOR,dev=openings,seekers=roles(ids),
                incumbent=ids['runners']['current'])
    return meta,blocked,roles(actors),actors['runners']['current']


def design(seed):
    rng = Random(seed)
    batches = []
    for k in range(2):
        deltas = []
        for _ in range(2):
            v = [rng.randint(-8,8) for _ in ZERO]
            deltas.extend([v,[-x for x in v]])
        perm = ORDER.copy()
        Random(f'55005/{seed}/{k}').shuffle(perm)
        batches.append(dict(deltas=deltas,permutation=perm))
    return dict(seed=seed,batches=batches)


PLAN = '9ce33b34c03c1bc982fedd864af14310bc72ce1798c5de1e980fac3da3af7932'
PROTOCOL = '998c4dfc140e8e5695e269183273eba01c92a25c07c9805147763244bba5d59a'


def inputs(paths,root):
    raw = (root/'plan.json').read_bytes()
    require(digest(raw) == PLAN and digest((root/'protocol.md').read_bytes()) == PROTOCOL, 'Plan changed')
    plan = json.loads(raw)
    meta,prior,foes,incumbent = origin(paths)
    require(meta == plan['source'] and [design(s) for s in SEEDS] == plan['design'], 'Pairing changed')
    ledger = d.l.extend(prior,plan['graphs'])
    require(len(ledger) == 448 and sha(ledger) == plan['ledger'], 'Contaminated evaluation')
    return plan,foes,incumbent,ledger,{k:v for k,v in ledger.items() if k not in prior}


def descriptor(weights):
    return dict(side='runners',rules=duel.RULES,version=a.rg.policy(weights).version,weights=list(weights))


def policy(model):
    w = model['weights']
    require(model == descriptor(w), 'Model mismatch')
    player = a.rg.policy(w)
    if tuple(w) != ZERO:
        return player

    def uniform(b,v,draw):
        y = player.choose(b,v,draw)
        require(y == v.legal[int(draw*len(v.legal))], 'Zero policy is not uniform')
        return y
    return duel.Policy(player.version,uniform)


def assign(totals,order):
    """The selector sees only the assigned vector. Equal maxima keep the earliest index."""
    require(len(totals) == 5 and sorted(order) == ORDER, 'Invalid assignment')
    assigned = [totals[j] for j in order]
    return assigned,assigned.index(max(assigned))


def cases(dev,foes):
    require(set(foes) == {'active','fixed'}, 'Unexpected training opponent')
    for m in duel.MAPS:
        b = duel.Board.load(m)
        for start in dev[m]:
            for role in ('active','fixed'):
                yield b,tuple(start),foes[role]


def train(dev,draws,foes,stored=None):
    """Cache only a full set of games for identical weights within one paired seed."""
    slots = list(cases(dev,foes))
    require(len(slots) == 32, 'Wrong training slots')
    rows,search,final = [],{},{}
    actions = 0

    def record(weights):
        nonlocal actions
        if weights not in cache:
            model = descriptor(weights)
            player = policy(model)
            games = []
            for j,(b,start,foe) in enumerate(slots):
                args = b,start,foe,player,f'55006/{seed}/{j//2}'
                if stored is None:
                    result = a.gen.game(*args)
                else:
                    result = stored[len(rows)]['games'][j]
                    actions += d.verify(result,*args)
                games.append(result)
            row = dict(seed=seed,model=model,key=sha(model),games=games)
            if stored is not None:
                require(row == stored[len(rows)], 'Training row drift')
            cache[weights] = len(rows)
            rows.append(row)
        return cache[weights]

    for experiment in draws:
        seed,cache = experiment['seed'],{}
        for arm in ARMS:
            label = arm+str(seed)
            center,steps = ZERO,[]
            for batch in experiment['batches']:
                proposals = [center]+[tuple(x+y for x,y in zip(center,v)) for v in batch['deltas']]
                refs = [record(w) for w in proposals]
                raw = [-sum(g[0] for g in rows[j]['games']) for j in refs]
                order = ORDER if arm == 'T' else batch['permutation']
                assigned,pick = assign(raw,order)
                steps.append(dict(refs=refs,raw=raw,order=order,assigned=assigned,pick=pick))
                center = proposals[pick]
            if arm == 'P':
                first = search['T'+str(seed)][0]
                require(first['refs'] == steps[0]['refs'] and first['raw'] == steps[0]['raw'], 'First batch drift')
            search[label] = steps
            model = descriptor(center)
            receipt = dict(seed=seed,arm=arm,key=sha(model),model=model,steps=sha(steps),plan=PLAN,protocol=PROTOCOL)
            final[label] = dict(id=sha(receipt),receipt=receipt)
    require(len(final) == 8 and len(rows) <= 72 and (stored is None or len(rows) == len(stored)), 'Training budget')
    logs = b''.join(map(encode,rows))
    return logs,search,dict(training=digest(logs),versions=final),actions


def roster(frozen,incumbent,key):
    """Map 10 logical seats to unique content hashes and fresh policy instances."""
    zero = descriptor(ZERO)
    labels = dict(Z=sha(zero),I=key)
    actors = {labels['Z']:policy(zero),key:incumbent}
    for s in SEEDS:
        for arm in ARMS:
            label = arm+str(s)
            version = frozen['versions'][label]
            r = version['receipt']
            require(version['id'] == sha(r) and (r['seed'],r['arm']) == (s,arm)
                    and sha(r['model']) == r['key'] and r['key'] != key, 'Invalid frozen seat')
            labels[label] = r['key']
            actors[r['key']] = policy(r['model'])
    keys = list(actors)
    return dict(keys=keys,refs={k:keys.index(v) for k,v in labels.items()}),actors


def fixtures(graphs):
    for j,g in enumerate(graphs):
        b = a.sg.board(g['n'],g['edges'])
        start, = duel.openings(b,'55008/'+g['name'],1)
        require(list(start) == g['start'], 'Changed test opening')
        for rep in range(2):
            for role in a.ROLES:
                yield b,start,dict(graph=g['name'],family=g['family'],role=role,seed=f'55009/{j}/{rep}')


def batch(paths,root,folder,*,generate=False):
    if generate:
        folder.mkdir()
        plan,foes,_,_,_ = inputs(paths,root)
        logs,steps,frozen,_ = train(plan['source']['dev'],plan['design'],{k:foes[k] for k in ('active','fixed')})
        (folder/'training.jsonl').write_bytes(logs)
        write(folder,'search.json',steps)
        write(folder,'frozen.json',frozen)
    plan,foes,incumbent,ledger,delta = inputs(paths,root)
    training = d.log_rows(folder/'training.jsonl')
    logs,steps,expected,checks = train(plan['source']['dev'],plan['design'],
                                      {k:foes[k] for k in ('active','fixed')},training)
    frozen = read(folder/'frozen.json')
    require(logs == (folder/'training.jsonl').read_bytes() and expected == frozen and
            steps == read(folder/'search.json'), 'Selection or provenance drift')
    grid,actors = roster(frozen,incumbent,plan['source']['incumbent'])
    for name,obj in [('grid.json',grid),('retired.json',ledger),('delta.json',delta)]:
        if generate:
            write(folder,name,obj)
        require((folder/name).read_bytes() == encode(obj), 'Broken grid or ledger')
    path = folder/'evaluation.jsonl'
    if generate:
        with path.open('xb') as log:
            for b,start,meta in fixtures(plan['graphs']):
                games = [a.gen.game(b,start,foes[meta['role']],actors[k],meta['seed']) for k in grid['keys']]
                log.write(encode(dict(**meta,games=games)))
    rows = d.log_rows(path)
    require(len(rows) == 192, 'Missing conditions')
    grid,actors = roster(read(folder/'frozen.json'),incumbent,plan['source']['incumbent'])
    test_checks = 0
    for row,(b,start,meta) in zip(rows,fixtures(plan['graphs'])):
        games = row['games']
        require(len(games) == len(actors) and row == dict(**meta,games=games), 'Unpaired condition')
        for key,result in zip(grid['keys'],games):
            test_checks += d.verify(result,b,start,foes[meta['role']],actors[key],meta['seed'])
    return training,steps,grid,rows,dict(training=checks,test=test_checks)


def totals(values):
    return dict(n=len(values),wins=values.count(1),losses=values.count(-1),draws=values.count(0),
                net=sum(values),mean=sum(values)/len(values),escape=values.count(1)/len(values))


def panel(scores):
    result = {name:totals(v) for name,v in scores.items()}
    for other in scores:
        if other != 'T':
            result['T-'+other] = dict(net=result['T']['mean']-result[other]['mean'],
                                      escape=result['T']['escape']-result[other]['escape'])
    return result


def learning(rows,search):
    groups = {}
    for seed in SEEDS:
        refs = {'Z':search['T'+str(seed)][0]['refs'][0]}
        for arm in ARMS:
            step = search[arm+str(seed)][1]
            refs[arm] = step['refs'][step['pick']]
        for i in range(32):
            for name in ('total',str(seed),duel.MAPS[i//16],('active','fixed')[i%2]):
                block = groups.setdefault(name,{k:[] for k in refs})
                for k,j in refs.items():
                    block[k].append(-rows[j]['games'][i][0])
    return {k:panel(v) for k,v in groups.items()}


def assess(grid,rows):
    groups = {}
    graph = [0]*32
    for i,row in enumerate(rows):
        values = {k:-row['games'][j][0] for k,j in grid['refs'].items()}
        strata = ('total',row['family'],row['role'],row['family']+'/'+row['role'])
        for seed in SEEDS:
            t,p = values['T'+str(seed)],values['P'+str(seed)]
            graph[i//6] += t-p
            for name in (*strata,str(seed)):
                block = groups.setdefault(name,{k:[] for k in ('T','P','Z','I')})
                block['T'].append(t)
                block['P'].append(p)
                if name == str(seed) or seed == SEEDS[0]:
                    for k in ('Z','I'):
                        block[k].append(values[k])
    stats = {k:panel(v) for k,v in groups.items()}
    rng = Random(55010)
    boot = sorted(sum(graph[f*16+rng.randrange(16)] for f in range(2) for _ in range(16))
                  for _ in range(4000))
    interval = [boot[99]/768,boot[3899]/768]
    t,p,z = [stats['total'][k] for k in ('T','P','Z')]
    require((t['n'],p['n'],z['n']) == (768,768,192) and sum(graph) == t['net']-p['net'], 'Weighting mismatch')
    positive = sum(stats[str(s)]['T']['net'] > stats[str(s)]['P']['net'] for s in SEEDS)
    gates = dict(lower=interval[0]>0,seeds=positive>=3,above_zero=t['net']>4*z['net'],
                 escape_P=t['wins']>=p['wins'],escape_Z=t['wins']>=4*z['wins'])
    return dict(groups=stats,graph_net=graph,delta=sum(graph)/768,interval=interval,positive=positive,
                gates=gates,transfer=all(gates.values()))


def report(folder,training,steps,grid,rows,checks):
    return dict(plan=PLAN,protocol=PROTOCOL,files=d.l.files(folder),actions=checks,
                physical=dict(training=len(training)*32,test=len(rows)*len(grid['keys'])),
                logical=dict(training=2304,test=1920),learning=learning(training,steps),test=assess(grid,rows))


def run(paths,root,out):
    d.c.sources((root/'source.sha256').read_bytes())
    out.mkdir()
    main,replay = out/'main',out/'replay'
    first = batch(paths,root,main,generate=True)
    second = batch(paths,root,replay,generate=True)
    require(first == second and d.l.files(main) == d.l.files(replay) and
            all((main/f).read_bytes() == (replay/f).read_bytes() for f in d.l.files(main)), 'Replay drift')
    write(out,'report.json',report(main,*first))
    print('Identical records and reloaded actions in both batches')


if __name__ == '__main__':
    *archives,root,out = map(Path,sys.argv[1:])
    run(archives,root,out)
