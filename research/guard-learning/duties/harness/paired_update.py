"""One frozen batch of signed perturbations, two readouts. No league state is written."""
from itertools import combinations
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json
import subprocess
import sys

from harness import bilateral as b, verified_step as trusted, report_preflight as pre
from harness.bilateral import a, d, l, digest, encode, read, require, sha
from harness.named_report import Book, Panel, Column, Entry, Slot, Evidence, bounds

STORE = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
ZIP = {69:('verified-step-20261214-EAhZnJdE','6b062921022b429d569c4d1a4eb90bf7e0eda8763d8f1b7bce83da6fb6e7706c'),
       70:('following-20261214-nBIRRU9U','0015719dfae928dbc9af478e48e5936b122471bccf9d17882a5e8550e958392d'),
       71:('preflight-20261214-F6q7dqEw','30dbb39fb9dfe2b98cf29d79473595e63513677d049317e9f4dd0dd76ace5345')}
HEAD = '84380f2aea9749961396a0679a45d2609910cf4e71a1cd836071f3bbbc5f4882'
STATE = '73ae8634996c07315fca4071b9e4d20071e84c00ea31e8fd3c133ca676454454'
EXCLUDE = '9a788238d5c594529ad1eaf7019a24f1419acabc6a2f61e49b90d9a71dd92a0c'
RUN, SEEK = SIDES = a.SIDES
OTHER = {RUN:SEEK, SEEK:RUN}
SEEDS = ('72001','72002','72003','72004')
ORDER = {RUN:('B','Z','G'), SEEK:('G','Z','B')}
PAIRS = ('G-B','G-Z','B-Z')
TRACKS = ('main','replay')
BOOT = 72030


def archive(n):
    name,key = ZIP[n]
    path = STORE/(name+'.zip')
    require(digest(path.read_bytes())==key,'Bad source ZIP')
    return ZipFile(path)


def execution(side,m):
    require(m['rules']=='room-duel/1' and m.get('side',side)==side and 'interface' not in m,'Actor')
    policy = ['linear',m['weights']] if m.get('weights') is not None else ['script',m['version']]
    return sha([side,m['rules'],policy])


def origin():
    with archive(71) as z:
        for manifest in ('SHA256SUMS','fixture.sha256','preflight.sha256','sealed.sha256'):
            for line in z.read(manifest).decode().splitlines():
                key,name = line.split()
                require(key==digest(z.read(name)),'Changed preflight archive')
        d.c.sources(z.read('source.sha256'))
    with archive(69) as z, TemporaryDirectory() as tmp:
        z.extractall(tmp)
        seal = digest(z.read('sealed.sha256'))
        rec = trusted.reenter(Path(tmp),seal,HEAD)
        state = json.loads(z.read('experiment/commit/main/current.json'))
        require(sha(state)==rec['state']==STATE and rec['step']==3,'Untrusted state')
        dev = json.loads(z.read('experiment/base/dev.json'))
    # Consume the exclusion tables alone. No R70 model, score or pointer is deserialized.
    with archive(70) as z:
        tables = {k:json.loads(z.read('experiment/main/'+k+'.json')) for k in ('retired','reserved','unused')}
    union = {k:v for t in tables.values() for k,v in t.items()}
    require([len(t) for t in tables.values()]==[1248,32,64] and len(union)==len(set(union.values()))==1344
            and sha(union)==EXCLUDE,'Exclusion ledger')
    sel = {RUN:('b3537c9b','492d41d7'), SEEK:('26528c14','640f6554')}
    bank,train,test = {},{},{}
    for side,foe in OTHER.items():
        pool = state['models'][foe]
        train[side] = [state['pointers'][foe],state['fixed'][foe]]
        test[side] = []
        for prefix in sel[side]:
            key, = [k for k in pool if k.startswith(prefix)]
            test[side].append(key)
        keys = train[side]+test[side]
        bank[foe] = {k:pool[k] for k in keys}
        require(len(set(keys))==len({execution(foe,pool[k]) for k in keys})==4,'Overlap')
        for key in keys:
            l.policy(state,foe,key)
    require([state['models'][SEEK][k]['version'] for k in train[RUN]]==['intercept/1','scan/1']
            and train[SEEK][0].startswith('de4238d0') and bank[RUN][train[SEEK][1]]['version']=='direct/1'
            and bank[RUN][test[SEEK][1]]['version']=='avoid/1','Opponent drift')
    slots = [[m,s] for m in a.duel.MAPS for s in dev[m][:8]]
    return dict(receipt=HEAD,current=STATE,excluded=EXCLUDE,seal=seal,models=bank,dev=slots,
                train=train,test=test),tables,union


def candidates(seed,side):
    rng = Random(seed+'/'+side)
    weights = [[0]*7]
    for _ in range(4):
        v = [rng.randint(-8,8) for _ in range(7)]
        weights.extend([v,[-x for x in v]])
    return weights


def design(root):
    return dict(protocol=digest((root/'protocol.md').read_bytes()),design=digest((root/'design.sha256').read_bytes()),
                bootstrap=BOOT,order={k:list(v) for k,v in ORDER.items()},comparisons=list(PAIRS),
                streams={s:[f'72012/{s}/{j}' for j in range(16)] for s in SEEDS},
                trials={s:{side:candidates(s,side) for side in SIDES} for s in SEEDS})


def prepare(root):
    require(not (root/'plan.json').exists(),'Plan already exists')
    src,_,exclusions = origin()
    seen,graphs = set(exclusions.values()),[]
    for family in a.sg.FAMILIES:
        for n in range(32,48):
            name = f'r72/{family}/{n}'
            for attempt in range(4):
                rng = Random(f'72010/{name}/{attempt}')
                tree = {(rng.randrange(1,j),j) for j in range(2,n+1)}
                pool = sorted(set(combinations(range(1,n+1),2))-tree)
                edges = sorted(tree.union(rng.sample(pool,2 if family=='two_cycles' else n//2)))
                graph = dict(name=name,family=family,n=n,edges=edges,attempt=attempt)
                sig = a.prev.invariant(graph)
                if sig not in seen:
                    seen.add(sig)
                    break
            else:
                raise ValueError('No unused structure')
            start, = a.duel.openings(a.sg.board(n,edges),'72011/'+name,1)
            graphs.append(dict(**graph,signature=sig,start=start,streams=[f'72013/{len(graphs)}/{r}' for r in range(2)]))
    blocked = l.extend(exclusions,graphs)
    l.write(root,'plan.json',dict(**design(root),source=src,graphs=graphs,blocked=sha(blocked),
                                 attempts=sum(g['attempt']+1 for g in graphs)))


def sealed(root,key):
    require(key==digest((root/'sealed.sha256').read_bytes()),'Unexpected precommitment')
    for file in ('sealed.sha256','design.sha256'):
        for line in (root/file).read_text().splitlines():
            checksum,path = line.split()
            require(checksum==digest((root/path).read_bytes()),'Changed '+path)
    d.c.sources((root/'source.sha256').read_bytes())
    plan = read(root/'plan.json')
    src,tables,blocked = origin()
    require(a.duel.TURNS==12 and plan['source']==src and all(plan[k]==v for k,v in design(root).items()),'Identity drift')
    require(plan['blocked']==sha(l.extend(blocked,plan['graphs'])) and
            plan['attempts']==sum(g['attempt']+1 for g in plan['graphs'])<=128,'Graphs')
    for j,g in enumerate(plan['graphs']):
        require(g['n']==32+j%16 and g['attempt'] in range(4) and g['streams']==[f'72013/{j}/{i}' for i in range(2)]
                and g['name']==f"r72/{g['family']}/{g['n']}",'Invalid cell')
    return plan,tables


def update(weights,scores):
    best = max(range(9),key=scores.__getitem__)
    parts = []
    for i in range(1,9,2):
        gap = scores[i]-scores[i+1]
        parts.append(dict(gap=gap,vector=[gap*x for x in weights[i]]))
    combined = [sum(xs) for xs in zip(*(p['vector'] for p in parts))]
    return dict(scores=scores,best=best,parts=parts),dict(Z=weights[0],G=combined,B=weights[best])


def synthetic():
    roles = [(s,k,s+'/'+k,s+'/'+k) for s in SIDES for k in ('Z','G','B')]
    book = Book('contrasts','Z','G','B',tuple(Panel(s,tuple(Column(k,s+'/'+k,s+'/'+k)
                for k in ORDER[s]),('first','second')) for s in SIDES),BOOT)
    def ready(checked):
        result = checked(pre.probe(book))['contrasts']
        sums = {k:sum(result[k]['blocks']) for k in PAIRS}
        require(sums=={'G-B':144,'G-Z':128,'B-Z':-16},'Direction preflight')
        return sums
    return pre.before(book,ready,sources=roles)


def train(folder,plan):
    l.write(folder,'preflight.json',synthetic())
    src = plan['source']
    boards = {m:a.duel.Board.load(m) for m in a.duel.MAPS}
    fits,versions = {},{}
    count = 0
    with (folder/'training.jsonl').open('xb') as log:
        for seed in SEEDS:
            fits[seed] = {}
            for side,foe in OTHER.items():
                options = plan['trials'][seed][side]
                rivals = [l.policy(src,foe,k) for k in src['train'][side]]
                scores,lines = [],[]
                for i,w in enumerate(options):
                    m = dict(side=side,rules=a.duel.RULES,weights=w)
                    actor = b.actor(m,sha(m))
                    games = []
                    for j,(name,start) in enumerate(src['dev']):
                        for rival in rivals:
                            require(count<2304,'Training cap')
                            players = d.matchup(side,actor,rival)
                            games.append(a.gen.game(boards[name],tuple(start),*players,plan['streams'][seed][j]))
                            count += 1
                    row = dict(seed=seed,side=side,trial=i,weights=w,games=games)
                    log.write(encode(row))
                    lines.append(sha(row))
                    scores.append(sum(d.own(side,x)[0] for x in games))
                fit,models = update(options,scores)
                fit.update(records=lines,plan=sha(plan))
                fits[seed][side] = fit
                for method,w in models.items():
                    model = dict(seed=seed,side=side,method=method,rules=a.duel.RULES,fit=sha(fit),weights=w)
                    versions[sha(model)] = model
    require(count==2304 and len(versions)==24,'Missing frozen version')
    l.write(folder,'fits.json',fits)
    l.write(folder,'models.json',versions)


def frozen(folder):
    return sha({name:digest((folder/name).read_bytes()) for name in
                ('training.jsonl','fits.json','models.json','preflight.json')})


def bound(plan,versions,directory,callback):
    # Check all four actual rosters before the first external game. Keep those objects for reporting.
    readers = {}
    def enter(index):
        if index==len(SEEDS):
            return callback(readers)
        seed = SEEDS[index]
        panels = []
        for side in SIDES:
            columns = []
            for method in ORDER[side]:
                (key,m), = [(k,x) for k,x in versions.items()
                            if (x['seed'],x['side'],x['method'])==(seed,side,method)]
                require(sha(m)==key,'Frozen identity')
                columns.append(Column(method,key,execution(side,m)))
            panels.append(Panel(side,tuple(columns),tuple(plan['source']['test'][side])))
        book = Book('contrasts','Z','G','B',tuple(panels),BOOT)
        def ready(checked):
            readers[seed] = checked
            return enter(index+1)
        return pre.before(book,ready,sources=directory[seed])
    return enter(0)


def external(folder,plan,tables,directory):
    versions = read(folder/'models.json')
    src = plan['source']
    def ready(readers):
        require(len(readers)==4 and all(c.engine.book.seed==BOOT for c in readers.values()),'Preflight incomplete')
        check = {s:c(pre.probe(c.engine.book))['contrasts'] for s,c in readers.items()}
        combined = summarize(check,versions,2304)['combined']
        require({k:v['net'] for k,v in combined.items()}=={'G-B':576,'G-Z':512,'B-Z':-64},
                'Combined direction before external')
        l.write(folder,'bindings.json',directory)
        cache,rows,expected = {},{s:[] for s in SEEDS},{s:[] for s in SEEDS}
        graphs = {g['name']:g for g in plan['graphs']}
        total = 0
        with (folder/'external.jsonl').open('xb') as log, (folder/'references.jsonl').open('xb') as refs, \
             (folder/'opened.jsonl').open('xb') as opened:
            for g in plan['graphs']:
                board = a.sg.board(g['n'],g['edges'])
                opened.write(encode([g['name'],g['signature']]))
                opened.flush()
                for seed in SEEDS:
                    for panel in readers[seed].engine.book.panels:
                        side,foe = panel.side,OTHER[panel.side]
                        for stream in g['streams']:
                            for key in panel.opponents:
                                rival = l.policy(src,foe,key)
                                slot = Slot(side,g['family'],g['name'],tuple(g['start']),stream,key)
                                ids,entries = {},[]
                                for col in panel.columns:
                                    require(total<3072,'Logical cap')
                                    total += 1
                                    spec = dict(side=side,content=col.content,rival=execution(foe,src['models'][foe][key]),
                                                graph=g['name'],start=g['start'],stream=stream)
                                    token = sha(spec)
                                    if token not in cache:
                                        require(len(cache)<2304,'External cap')
                                        ours = b.actor(versions[col.source],col.source)
                                        game = a.gen.game(board,slot.start,*d.matchup(side,ours,rival),stream)
                                        log.write(encode(dict(**spec,game=game)))
                                        cache[token] = (len(cache),game)
                                    idx,game = cache[token]
                                    ids[col.name] = idx
                                    entries.append(Entry(col.source,col.content,str(idx),game))
                                refs.write(encode(dict(seed=seed,side=side,graph=g['name'],stream=stream,foe=key,ids=ids)))
                                rows[seed].append((slot,tuple(entries)))
                                expected[seed].append(slot)
        require(total==3072,'Incomplete matrix')
        for name,data in tables.items():
            l.write(folder,name+'.json',l.extend(data,plan['graphs']) if name=='retired' else data)
        reports = {s:readers[s](Evidence(graphs,tuple(expected[s]),tuple(rows[s])))['contrasts'] for s in SEEDS}
        return summarize(reports,versions,len(cache))
    return bound(plan,versions,directory,ready)


def summarize(reports,versions,physical):
    def collapse(parts):
        def stats(label):
            totals = {k:sum(p[label][k] for p in parts) for k in ('wins','losses','draws','net')}
            return totals
        return dict(base=stats('before'),target=stats('after'),changed=sum(p['changed'] for p in parts),
                    outcomes=sum(p['outcomes'] for p in parts))
    overall = {}
    for pair in PAIRS:
        by_seed = {s:reports[s][pair] for s in SEEDS}
        blocks = list(map(sum,zip(*(r['blocks'] for r in by_seed.values()))))
        sides = {}
        for side in SIDES:
            parts = [r['sides'][side] for r in by_seed.values()]
            strata = {k:collapse([p['scores'][k] for p in parts]) for k in parts[0]['scores']}
            xs = list(map(sum,zip(*(p['blocks'] for p in parts))))
            sides[side] = dict(strata=strata,interval=bounds(xs,512,BOOT),net=sum(xs))
        overall[pair] = dict(blocks=blocks,net=sum(blocks),delta=sum(blocks)/1024,
                             interval=bounds(blocks,1024,BOOT),sides=sides,
                             positive=sum(r['delta']>0 for r in by_seed.values()))
    main = overall['G-B']
    gates = dict(interval=main['interval'][0]>0,seeds=main['positive']>=3)
    for side,row in main['sides'].items():
        total = row['strata']['total']
        gates[side+'_net'] = row['net']>=0
        gates[side+'_wins'] = total['target']['wins']>=total['base']['wins']
        gates[side+'_zero'] = overall['G-Z']['sides'][side]['net']>0
    equal = {}
    for s in SEEDS:
        equal[s] = {}
        for side in SIDES:
            weights = {m['method']:m['weights'] for m in versions.values() if m['seed']==s and m['side']==side}
            equal[s][side] = {pair:weights[pair[0]]==weights[pair[2]] for pair in PAIRS}
    return dict(by_seed=reports,combined=overall,identical=equal,gates=gates,support=all(gates.values()),
                budget=dict(train=2304,external=3072,played=2304+physical,reused=3072-physical))


def process(root,key,mode,track,version=''):
    return subprocess.check_output([sys.executable,'-B','-m','harness.paired_update',str(root),key,
                                    mode,track,version]).decode().strip()


def run(root,key):
    trusted.forbid_games()
    sealed(root,key)
    dest = root/'experiment'
    dest.mkdir()
    signatures = []
    for track in TRACKS:
        folder = dest/track
        folder.mkdir()
        version = process(root,key,'train',track)
        require(frozen(folder)==version,'Training handoff')
        process(root,key,'external',track,version)
        signatures.append(process(root,key,'audit',track,version))
    require(signatures[0]==signatures[1] and a.hashes(dest/'main')==a.hashes(dest/'replay'),
            'Deterministic reproduction mismatch')
    files = {p.name for p in (dest/'main').iterdir()}
    require(all((dest/'main'/n).read_bytes()==(dest/'replay'/n).read_bytes() for n in files),'Byte mismatch')
    l.write(dest,'receipt.json',dict(plan=key,freeze=version,proof=signatures[0],files=a.hashes(dest/'main')))
    print('Verified two tracks. One release:',sha(read(dest/'receipt.json')))


def worker(root,key,mode,track,version):
    from harness import paired_audit as audit
    require(track in TRACKS and mode in ('train','external','audit'),'Bad phase')
    folder = root/'experiment'/track
    if mode=='audit':
        audit.disable()
    plan,tables = sealed(root,key)
    if mode=='train':
        train(folder,plan)
        print(frozen(folder))
        return
    require(version==frozen(folder),'Changed training evidence')
    directory,actions = audit.training(plan,folder)
    if mode=='external':
        report = external(folder,plan,tables,directory)
        l.write(folder,'report.json',report)
    else:
        print(audit.inspect(plan,folder,tables,directory,actions))


if __name__=='__main__':
    dest = Path(sys.argv[1])
    if sys.argv[2]=='prepare':
        trusted.forbid_games()
        prepare(dest)
    elif sys.argv[3]=='run':
        run(dest,sys.argv[2])
    else:
        worker(dest,*sys.argv[2:])
