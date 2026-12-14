"""Select one frozen historical seat on development outcomes only."""
from collections import Counter
from itertools import combinations
import json
from pathlib import Path
from random import Random
import sys
from zipfile import ZipFile

from harness import reward as t
from harness.reward import a, d, h, l, digest, encode, read, require, sha

ARCHIVE = 'aac582cdab451537c54798ffc4b72d47aa9618de4761b8d236c7e6b8dc9a98bb'
PRIOR = 'aaa6ce6b4e44ad9d6bbe2a0d92012e5706d3599b783e63e0d19baa878714bfde'
RUN, SEEK = h.RUN,h.SEEK
POOL = ('H','492d41d7','ac7a11c1','b3537c9b','f9e87982','5715f27c')
DEV = ('direct','avoid','previous','current')
TEST = tuple(k+str(seed) for seed in t.SEEDS for k in 'WGF')
SEATS = ('A','B',*POOL)
FINAL = ('A','B','H','C')


def content(side,model):
    # Compare numeric coefficients independently of receipt, provenance and int/float spelling.
    body = list(map(float,model['weights'])) if model.get('weights') is not None else model['version']
    return sha([side,model['rules'],body])


def roles(paths,versions):
    require(digest(paths[0].read_bytes())==d.c.ARCHIVE and
            digest(paths[6].read_bytes())==t.r.s.ARCHIVE, 'Archive mismatch')
    with ZipFile(paths[0]) as z:
        prefix = 'experiment/continuous/00000004/'
        require(digest(z.read(prefix+'seal.json'))==d.c.HEAD, 'League seal')
        old = json.loads(z.read(prefix+'current.json'))
        dev = json.loads(z.read('plan.json'))['jobs'][0]['dev']
    starts = [[m,p] for m in a.duel.MAPS for p in dev[m]]
    require(starts==[[m,list(v)] for m in a.duel.MAPS for v in a.duel.openings(
        a.duel.Board.load(m),'41001/'+m,16)], 'Wrong dev order')
    with ZipFile(paths[6]) as z:
        def field(step,file):
            return json.loads(z.read(f'experiment/main/line/{step}/{file}.json'))
        require(sha(field(4,'seal'))==t.r.s.HEAD, 'Isolated seal')
        line = field(4,'current')
        second,last = (field(i,'decision') for i in (2,4))
    active = old['pointers'][SEEK]
    current = old['pointers'][RUN]
    previous = old['models'][RUN][current]['parent']
    probes = [old['fixed'][RUN],old['models'][RUN][previous]['parent'],previous,current]
    require(previous==old['former'][RUN] and [k[:8] for k in probes[1:]]==
            ['640f6554','26528c14','de4238d0'], 'Runner lineage')
    history = []
    for short in ('05887088',*POOL[1:4]):
        key, = (k for k in old['rejected'][SEEK] if k.startswith(short))
        require(old['models'][SEEK][key]['parent']==active, 'Not an archived rejection')
        history.append(key)
    champ,rejected = second['candidate'],last['candidate']
    bank = line['models'][SEEK]
    require(second['action']=='promote' and champ==line['pointers'][SEEK] and last['action']=='retain'
            and rejected in line['rejected'][SEEK] and bank[rejected]['parent']==champ
            and bank[champ]['parent']==sha(h.zero(SEEK)) and [champ[:8],rejected[:8]]==list(POOL[-2:]),
            'Invalid isolated history')
    manifest,actors = {},{}
    def load(label,state,side,key,status):
        model = state['models'][side][key]
        actors[label] = h.reload_player(state,side,key)
        manifest[label] = dict(id=key,content=content(side,model),status=status,parent=model.get('parent'))
    for label,key in zip(DEV,probes):
        load(label,old,RUN,key,'probe48')
    load('A',old,SEEK,active,'current48')
    load('B',old,SEEK,old['fixed'][SEEK],'fixed48')
    require([actors[k].version for k in ('A','B','direct','avoid')]==
            ['intercept/1','scan/1','direct/1','avoid/1'], 'Baseline mismatch')
    for label,key in zip(POOL,history):
        load(label,old,SEEK,key,'rejected48')
    load(POOL[4],line,SEEK,champ,'promoted57')
    load(POOL[5],line,SEEK,rejected,'rejected57')
    require(set(versions)==set(TEST), 'Unexpected test arm')
    for label in TEST:
        key,_ = t.player(versions,label)
        manifest[label] = dict(id=key,content=content(RUN,versions[label]['model']),status='greedy60')
    require(not {manifest[k]['content'] for k in DEV}.intersection(manifest[k]['content'] for k in TEST)
            and len({manifest[k]['content'] for k in SEATS})==8, 'Overlapping strategies')
    return starts,manifest,actors


def origin(paths):
    require(digest(paths[-1].read_bytes())==ARCHIVE, 'Wrong reward archive')
    src,prior,blocked,*_ = t.origin(paths[:-1])
    with ZipFile(paths[-1]) as z:
        d.c.sources(z.read('source.sha256'))
        old = json.loads(z.read('plan.json'))
        require(sha(old)==t.PLAN and old['source']==src, 'Invalid source')
        prior = l.extend(prior,old['graphs'])
        blocked = l.extend(blocked,old['graphs'])
        base = 'experiment/main/'
        require(len(prior)==704 and sha(prior)==PRIOR and len(blocked)==736 and
                encode(prior)==z.read(base+'retired.json') and
                encode(src['reserved'])==z.read(base+'reserved.json'), 'Wrong exclusions')
        versions = json.loads(z.read(base+'frozen.json'))
    starts,manifest,actors = roles(paths,versions)
    source = dict(archive=ARCHIVE,head48=d.c.HEAD,head57=t.r.s.HEAD,retired=PRIOR,blocked=sha(blocked),
                  reserved=src['reserved'],starts=starts,manifest=manifest)
    return source,prior,blocked,actors,versions


PLAN = 'b39271c1d443207378e21bd420f83dcff28e614b26bf8728aa6d376aee15745d'
PROTOCOL = 'cd4b83010543ab0c23d297d09c93c4a21d97e4e2ed191219f7d4a73d191d5fdb'


def score_grid(rows,streams,movers,seats):
    grid = {s:{m:{} for m in movers} for s in streams}
    for row in rows:
        stream,m,k = row['stream'],row['runner'],row['seat']
        q = row['game'][0]
        require(stream in grid and m in movers and k in seats and type(q) is int and q in (-1,0,1),
                'Unexpected cross-play cell')
        cell = grid[stream][m]
        require(k not in cell, 'Duplicate cell')
        cell[k] = q
    require(len(grid)==len(streams) and all(len(c)==len(seats) for g in grid.values() for c in g.values()),
            'Incomplete schedule')
    return grid


def hits(x,y,pool):
    blind = x['A']==y['A'] and x['B']==y['B']
    return dict(blind=int(blind),**{k:int(blind and x[k]!=y[k]) for k in pool})


def strength(grid,seats):
    table = {}
    for k in seats:
        scores = [cell[k] for g in grid.values() for cell in g.values()]
        table[k] = dict(n=len(scores),wins=scores.count(1),losses=scores.count(-1),draws=scores.count(0),
                        net=sum(scores),mean=sum(scores)/len(scores))
    low = min(table[k]['net'] for k in ('A','B'))
    for item in table.values():
        item['eligible'] = 10*(item['net']-low)>=-item['n']
    return table


def choose(grid):
    """The only inputs are the 1,024 development terminal scores and their cell labels."""
    require(set(grid)=={f'61006/{j}' for j in range(32)} and
            all(set(g)==set(DEV) and all(set(c)==set(SEATS) for c in g.values()) for g in grid.values()),
            'Invalid selection split')
    scores = strength(grid,SEATS)
    counts = Counter()
    for g in grid.values():
        for u,v in combinations(DEV,2):
            counts.update(hits(g[u],g[v],POOL))
            counts['n'] += 1
    require(counts['n']==192, 'Development denominator')
    eligible = [k for k in POOL if scores[k]['eligible']]
    best = max(eligible,key=counts.get,default=None)
    chosen = best if best and counts[best]>counts['H'] else None
    return dict(scores=scores,counts=counts,eligible=eligible,best=best,chosen=chosen)


def matches(folder,name,conditions,movers,seats,actors,manifest,make):
    def cases():
        for graph,stream,board,start in conditions:
            for m in movers:
                for label,key in seats.items():
                    yield (dict(graph=graph,stream=stream,runner=m,runner_id=manifest[m]['id'],
                                seat=label,seeker_id=manifest[key]['id']),
                           (board,start,actors[key],actors[m],stream))
    return h.records(folder/name,cases,len(conditions)*len(movers)*len(seats),make)


def batch(paths,root,folder,make,expected=None):
    src,prior,blocked,actors,versions = origin(paths)
    plan = read(root/'plan.json')
    require(sha(plan)==PLAN and plan['source']==src and plan['attempts']<=128 and
            plan['protocol']==PROTOCOL==digest((root/'protocol.md').read_bytes()), 'Design drift')
    l.extend(blocked,plan['graphs'])
    if make:
        folder.mkdir()
    manifest = src['manifest']
    boards = {m:a.duel.Board.load(m) for m in a.duel.MAPS}
    conditions = [(m,stream,boards[m],tuple(start)) for (m,start),stream in zip(src['starts'],plan['dev_streams'])]
    dev,checks = matches(folder,'dev.jsonl',conditions,DEV,{k:k for k in SEATS},actors,manifest,make)
    choice = choose(score_grid(dev,plan['dev_streams'],DEV,SEATS))
    label = choice['chosen']
    choice.update(plan=PLAN,log=digest((folder/'dev.jsonl').read_bytes()),
                  frozen=manifest[label] if label else None)
    receipt = h.artifact(folder,'selection.json',choice,make)
    if expected:
        require(receipt==read(expected/'selection.json'), 'Replay choice mismatch')
    label = receipt['chosen']
    used = label is not None
    test_checks = 0
    retired = prior
    if used:
        require(label in POOL[1:] and receipt['frozen']==manifest[label], 'Invalid frozen C')
        retired = l.extend(prior,plan['graphs'])
        seats = dict(A='A',B='B',H='H',C=label)
        # Reload from the archived versions after freezing the development decision.
        _,fresh,actors = roles(paths,versions)
        require(fresh==manifest, 'Reloaded lineup mismatch')
        lineup = {k:actors[k] for k in seats.values()}
        for m in TEST:
            key,lineup[m] = t.player(versions,m)
            require(key==manifest[m]['id'], 'Runner reload drift')
        conditions = []
        for j,g in enumerate(plan['graphs']):
            b = a.sg.board(g['n'],g['edges'])
            start, = a.duel.openings(b,'61011/'+g['name'],1)
            require(list(start)==g['start'], 'Test opening drift')
            conditions.extend((g['name'],stream,b,start) for stream in plan['streams'][j])
        _,test_checks = matches(folder,'test.jsonl',conditions,TEST,seats,lineup,manifest,make)
    else:
        require(not (folder/'test.jsonl').exists(), 'Unplanned test')
    for name,value in [('retired',retired),('reserved',src['reserved']),('actions',[checks,test_checks]),
                       ('delta',{k:v for k,v in retired.items() if k not in prior}),
                       ('unused',[] if used else plan['graphs'])]:
        h.artifact(folder,name+'.json',value,make)


def repeats(rows,seats):
    cells = {}
    for row in rows:
        cells.setdefault((row['stream'],row['runner']),{})[row['seat']] = row['game']
    results = {}
    for x,y in combinations(seats,2):
        same = sum(c[x][1]==c[y][1] for c in cells.values())
        score = sum(c[x][0]==c[y][0] for c in cells.values())
        n = len(cells)
        results[x+'/'+y] = dict(n=n,trace=same,outcome=score,trace_rate=same/n,outcome_rate=score/n)
    return results


def assess(rows,plan):
    grid = score_grid(rows,[s for two in plan['streams'] for s in two],TEST,FINAL)
    table = strength(grid,FINAL)
    groups,graphs = {},[]
    for j,g in enumerate(plan['graphs']):
        local = {}
        for stream in plan['streams'][j]:
            for seed in map(str,t.SEEDS):
                for u,v in combinations('WGF',2):
                    event = hits(grid[stream][u+seed],grid[stream][v+seed],('H','C'))
                    x,y = event['C'],event['H']
                    event.update(n=1,C_only=int(x>y),H_only=int(x<y),both=x*y)
                    for group in ('total',g['family'],u+'-'+v,seed):
                        local.setdefault(group,Counter()).update(event)
        for group,count in local.items():
            summary = groups.setdefault(group,Counter())
            summary.update(count)
            summary.update({'graphs_'+k:int(v>0) for k,v in count.items()})
        graphs.append(dict(name=g['name'],family=g['family'],**local['total']))
    require(groups['total']['n']==768 and all(g['n']==24 for g in graphs), 'Wrong denominator')
    diffs = [g['C']-g['H'] for g in graphs]
    rng = Random(plan['bootstrap'])
    boot = sorted(sum(diffs[base+rng.randrange(16)] for base in (0,16) for _ in range(16))
                  for _ in range(4000))
    interval = [boot[i]/768 for i in (99,3899)]
    families = {k:(groups[k]['C']-groups[k]['H'])/groups[k]['n'] for k in a.sg.FAMILIES}
    gates = dict(lower=interval[0]>0,families=min(families.values())>=0,strength=table['C']['eligible'])
    return dict(scores=table,groups=groups,graphs=graphs,delta=sum(diffs)/768,interval=interval,
                families=families,gates=gates,supported=all(gates.values()),repeat=repeats(rows,FINAL))


def run(root,paths,make):
    d.c.sources((root/'source.sha256').read_bytes())
    for line in (root/'sealed.sha256').read_text().splitlines():
        expected,name = line.split()
        require(digest((root/name).read_bytes())==expected, 'Broken seal: '+name)
    out = root/'experiment'
    if make:
        out.mkdir()
    main,replay = out/'main',out/'replay'
    batch(paths,root,main,make)
    batch(paths,root,replay,make,main)
    require(l.files(main)==l.files(replay) and
            all(p.read_bytes()==(replay/p.name).read_bytes() for p in main.iterdir()), 'Replica mismatch')
    choice = read(main/'selection.json')
    result = assess(d.log_rows(main/'test.jsonl'),read(root/'plan.json')) if choice['chosen'] else None
    report = dict(selection=choice,dev_repeat=repeats(d.log_rows(main/'dev.jsonl'),SEATS),test=result,
                  games=4096 if result else 1024,training=0)
    h.artifact(out,'report.json',report,make)


if __name__=='__main__':
    require(len(sys.argv)==13 and sys.argv[1] in ('run','check'), 'run|check ROOT ZIP48 49 52 53 55 56 57 58 59 60')
    if sys.argv[1]=='check':
        def forbidden(*args):
            raise RuntimeError('No games in verification')
        a.gen.game = a.duel.play = forbidden
    run(Path(sys.argv[2]),list(map(Path,sys.argv[3:])),sys.argv[1]=='run')
    print('Verified frozen roles, scores, selection, conditional test and identical replica')
