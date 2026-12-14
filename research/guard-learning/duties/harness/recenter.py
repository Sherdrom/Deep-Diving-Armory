"""Compare winner-centered and zero-centered proposals using archived training games only."""
import json
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from harness import feedback as f
from harness.feedback import d, digest, encode, read, require, sha, write

PLAN = '330024fc2fe7669ad83e8a7bc80ddd0b3afacbf8f73497deba50f57d7d72e677'
PROTOCOL = 'ee484b4e985615e50f5849ca67896521d743cabaf7f201cc8fbb336db7d2b9b5'
LABELS = ('T','F','W')


def winner(scores):
    return scores.index(max(scores))


def proposals(center,deltas):
    return [[x+y for x,y in zip(center,v)] for v in deltas]


def slots(plan,foes,seed):
    opponents = {k:foes[k] for k in ('active','fixed')}
    cases = f.cases(plan['source']['dev'],opponents)
    return [(b,start,foe,f'55006/{seed}/{i//2}') for i,(b,start,foe) in enumerate(cases)]


def verify_row(row,weights,seed,cases):
    model = f.descriptor(weights)
    require(row['seed'] == seed and row['model'] == model and row['key'] == sha(model) and
            len(row['games']) == len(cases) == 32, 'Wrong training identity or budget')
    player = f.policy(model)
    return sum(d.verify(g,b,start,foe,player,stream)
               for g,(b,start,foe,stream) in zip(row['games'],cases))


def score(row):
    return -sum(g[0] for g in row['games'])


def archived(plan,foes,files):
    """Validate T's original two decisions and their equivalence to one nine-way choice."""
    rows = list(map(json.loads,files['training.jsonl'].splitlines()))
    frozen = json.loads(files['frozen.json'])
    require(frozen['training'] == digest(files['training.jsonl']), 'Unbound training log')
    steps = json.loads(files['search.json'])
    runs,actions = {},0
    for spec in plan['paired']:
        seed,(first,second) = spec['seed'],spec['deltas']
        label = 'T'+str(seed)
        cases = slots(plan,foes,seed)
        old = steps[label]
        center,refs,w = list(f.ZERO),[],None
        for k,vectors in enumerate((first,second)):
            options = [center]+proposals(center,vectors)
            indices = old[k]['refs']
            require(len(indices) == 5 and (not k or indices[0] == refs[w]), 'Center not reused')
            for pos,(j,wts) in enumerate(zip(indices,options)):
                require(type(j) is int and 0 <= j < len(rows), 'Invalid archived reference')
                if not k or pos:
                    actions += verify_row(rows[j],wts,seed,cases)
                    refs.append(j)
            raw = [score(rows[j]) for j in indices]
            pick = winner(raw)
            require(old[k] == dict(refs=indices,raw=raw,order=f.ORDER,assigned=raw,pick=pick), 'Wrong T score')
            if k == 0:
                w = pick
            center = options[pick]
        t = winner([score(rows[j]) for j in refs])
        require(len(refs) == 9 and t == (w if pick == 0 else 4+pick), 'Nine-way tie rule mismatch')
        model = f.descriptor(center)
        receipt = dict(seed=seed,arm='T',key=sha(model),model=model,steps=sha(old),plan=f.PLAN,protocol=f.PROTOCOL)
        require(frozen['versions'][label] == dict(id=sha(receipt),receipt=receipt) and
                rows[refs[t]]['key'] == receipt['key'], 'Wrong T final version')
        runs[seed] = dict(rows=[rows[j] for j in refs],lines=refs,T=t,W=w,source=sha(receipt))
    return runs,actions


def inputs(paths,root):
    plan = read(root/'plan.json')
    require(sha(plan) == PLAN == digest((root/'plan.json').read_bytes()) and
            digest((root/'protocol.md').read_bytes()) == PROTOCOL, 'Unsealed inputs')
    require(digest(paths[-1].read_bytes()) == plan['archive'], 'Wrong feedback archive')
    with TemporaryDirectory() as tmp, ZipFile(paths[-1]) as z:
        d.c.sources(z.read('source.sha256'))
        z.extractall(tmp,['plan.json','protocol.md'])
        old,foes,_,prior,_ = f.inputs(paths[:-1],Path(tmp))
        require(encode(prior) == z.read('experiment/main/retired.json') and
                sha(prior) == plan['prior'] and len(prior) == 448, 'Wrong exclusion union')
        files = {name:z.read('experiment/main/'+name) for name in plan['training_source']}
        for name,raw in files.items():
            require(raw == z.read('experiment/replay/'+name) and
                    digest(raw) == plan['training_source'][name], 'Training source mismatch')
    design = [dict(seed=r['seed'],deltas=[b['deltas'] for b in r['batches']]) for r in old['design']]
    require(plan['source'] == old['source'] and plan['paired'] == design, 'Changed paired design')
    require(sha(d.l.extend(prior,plan['graphs'])) == plan['ledger'], 'Changed reservation')
    runs,actions = archived(plan,foes,files)
    return plan,foes,prior,runs,actions


def training(plan,foes,runs,stored=None):
    """The only new training options are the unshifted second perturbations."""
    new,records,chosen,checks = [],{},{},0
    for spec in plan['paired']:
        s = spec['seed']
        run = runs[s]
        cases = slots(plan,foes,s)
        t = run['rows']
        flat = t[:5]
        refs = ['old/'+str(j) for j in run['lines']]
        flat_refs = refs[:5]
        cache = {r['key']:(r,k) for r,k in zip(t,refs)}
        for weights in proposals(f.ZERO,spec['deltas'][1]):
            model = f.descriptor(weights)
            key = sha(model)
            if key not in cache:
                require(len(new) < 16, 'Training cap')
                if stored is None:
                    player = f.policy(model)
                    games = [f.a.gen.game(b,start,foe,player,stream) for b,start,foe,stream in cases]
                    row = dict(model=model,key=key,games=games,seed=s)
                else:
                    row = stored[len(new)]
                    checks += verify_row(row,weights,s,cases)
                cache[key] = row,'new/'+str(len(new))
                new.append(row)
            row,ref = cache[key]
            flat.append(row)
            flat_refs.append(ref)
        picks = dict(T=run['T'],F=winner(list(map(score,flat))),W=run['W'])
        require(len(flat) == len(t) == 9 and flat[:5] == t[:5], 'Unmatched first batch')
        models = {}
        for arm,i in picks.items():
            row = (flat if arm=='F' else t)[i]
            chosen[arm+str(s)] = row['games']
            models[arm] = dict(key=row['key'],model=row['model'])
        records[str(s)] = dict(T=refs,F=flat_refs,scores=dict(T=list(map(score,t)),F=list(map(score,flat))),
                               picks=picks,models=models,archived_T=run['source'])
    require(stored is None or len(stored)==len(new), 'Extra training records')
    log = b''.join(map(encode,new))
    return log,dict(seeds=records,plan=PLAN,protocol=PROTOCOL,extra=digest(log)),chosen,checks


def roster(frozen):
    refs,actors = {},{}
    for seed in f.SEEDS:
        for arm in LABELS:
            entry = frozen['seeds'][str(seed)]['models'][arm]
            key = entry['key']
            require(sha(entry['model']) == key, 'Corrupt policy')
            actors[key] = f.policy(entry['model'])
            refs[arm+str(seed)] = list(actors).index(key)
    test = any(refs['T'+str(s)] != refs['F'+str(s)] for s in f.SEEDS)
    return dict(keys=list(actors),refs=refs,test=test),list(actors.values())


def fixtures(plan):
    for j,g in enumerate(plan['graphs']):
        b = f.a.sg.board(g['n'],g['edges'])
        start, = f.duel.openings(b,'56002/'+g['name'],1)
        require(list(start) == g['start'], 'Invalid opening')
        for rep in range(2):
            for role in f.a.ROLES:
                yield b,start,dict(graph=g['name'],family=g['family'],role=role,seed=f'56003/{j}/{rep}')


def batch(paths,root,folder,*,generate=False):
    plan,foes,prior,runs,old_actions = inputs(paths,root)
    if generate:
        folder.mkdir()
        log,versions,_,_ = training(plan,foes,runs)
        (folder/'extra.jsonl').write_bytes(log)
        write(folder,'frozen.json',versions)
    extra = d.log_rows(folder/'extra.jsonl')
    data,expected,selected,checks = training(plan,foes,runs,extra)
    frozen = read(folder/'frozen.json')
    require(data == (folder/'extra.jsonl').read_bytes() and frozen == expected, 'Reload mismatch')
    grid,players = roster(frozen)
    ledger = d.l.extend(prior,plan['graphs']) if grid['test'] else prior
    for name,obj in [('grid.json',grid),('retired.json',ledger),
                     ('delta.json',{k:v for k,v in ledger.items() if k not in prior})]:
        if generate:
            write(folder,name,obj)
        require((folder/name).read_bytes() == encode(obj), 'Invalid pairing or ledger')
    actions = dict(archived=old_actions,extra=checks,test=0)
    path = folder/'evaluation.jsonl'
    if not grid['test']:
        require(not path.exists(), 'Identical selections must stop')
        return selected,grid,[],actions,len(extra)*32
    if generate:
        with path.open('xb') as log:
            for b,start,meta in fixtures(plan):
                games = [f.a.gen.game(b,start,foes[meta['role']],actor,meta['seed']) for actor in players]
                log.write(encode(dict(**meta,games=games)))
    rows = d.log_rows(path)
    require(len(rows) == 192, 'Incomplete evaluation')
    grid,players = roster(read(folder/'frozen.json'))
    for row,(b,start,meta) in zip(rows,fixtures(plan)):
        games = row['games']
        require(len(games) == len(players) and row == dict(**meta,games=games), 'Unpaired test')
        for result,actor in zip(games,players):
            actions['test'] += d.verify(result,b,start,foes[meta['role']],actor,meta['seed'])
    return selected,grid,rows,actions,len(extra)*32


def panels(selected,rows=None):
    groups = {}
    for seed in f.SEEDS:
        for i in range(len(rows) if rows else 32):
            games = {k:d.own(d.l.RUN,selected[k+str(seed)][i]) for k in LABELS}
            strata = ((rows[i]['family'],rows[i]['role']) if rows else
                      (f.duel.MAPS[i//16],('active','fixed')[i%2]))
            for name in ('total',str(seed),*strata):
                groups.setdefault(name,[]).append(games)
    result = {}
    for name,group in groups.items():
        scores = {k:f.totals([v[k][0] for v in group]) for k in LABELS}
        for before,after in [('F','T'),('W','T'),('W','F')]:
            diff = d.l.compare([(v[before],v[after]) for v in group],d.l.RUN)
            scores[after+'-'+before] = {k:diff[k] for k in ('changed','outcomes','delta','success_delta')}
        result[name] = scores
    return result


def decide(graph,net_by_seed,escapes):
    require(len(graph)==32 and len(net_by_seed)==4 and sum(graph)==sum(net_by_seed), 'Weighting mismatch')
    rng = Random(56004)
    sample = sorted(sum(graph[16*j+rng.randrange(16)] for j in range(2) for _ in range(16))
                    for _ in range(4000))
    interval = [sample[99]/768,sample[3899]/768]
    gates = dict(lower=interval[0]>0,seeds=sum(x>0 for x in net_by_seed)>=3,escape=escapes>=0)
    return dict(delta=sum(graph)/768,interval=interval,graph=graph,seed_net=net_by_seed,
                escapes=escapes,gates=gates,support=all(gates.values()))


def report(folder,training_sets,grid,rows,actions,added):
    refs = grid['refs']
    changes = {x+'-'+y:sum(refs[x+str(s)]!=refs[y+str(s)] for s in f.SEEDS)
               for x,y in [('T','W'),('F','W'),('T','F')]}
    result = dict(plan=PLAN,protocol=PROTOCOL,files=d.l.files(folder),actions=actions,changes=changes,
                  logical=dict(train=2304,test=12*len(rows)),new=dict(train=added,test=len(grid['keys'])*len(rows)),
                  training=panels(training_sets),decision=None)
    if rows:
        selected = {label:[r['games'][i] for r in rows] for label,i in refs.items()}
        stats = result['test'] = panels(selected,rows)
        graph = [0]*32
        for s in f.SEEDS:
            for i,(t,b) in enumerate(zip(selected['T'+str(s)],selected['F'+str(s)])):
                graph[i//6] += b[0]-t[0]  # recorded scores are from the seeker's perspective
        net = [stats[str(s)]['T']['net']-stats[str(s)]['F']['net'] for s in f.SEEDS]
        result['decision'] = decide(graph,net,stats['total']['T']['wins']-stats['total']['F']['wins'])
    return result


def run(paths,root,out):
    d.c.sources((root/'source.sha256').read_bytes())
    out.mkdir()
    main,replay = out/'main',out/'replay'
    first = batch(paths,root,main,generate=True)
    second = batch(paths,root,replay,generate=True)
    require(first == second and d.l.files(main) == d.l.files(replay) and
            all((main/p).read_bytes() == (replay/p).read_bytes() for p in d.l.files(main)), 'Replay mismatch')
    write(out,'report.json',report(main,*first))
    print('Verified both batches, including all reloaded actions')


if __name__ == '__main__':
    *archives,root,out = map(Path,sys.argv[1:])
    run(archives,root,out)
