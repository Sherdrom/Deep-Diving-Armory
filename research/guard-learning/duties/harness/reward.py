"""One training-reward ablation. Frozen originals and fresh on-policy W rollouts."""
from collections import Counter
import json
from math import fsum
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from harness import reinforce as r
from harness.reinforce import SEEDS, ROLES, a, d, h, l, digest, encode, read, require, sha

ARCHIVE = 'e128211991868e0fd90ebbf033963fa7bbee805a405aca5f1ab9ac4e6c798545'
PRIOR = 'b4211d392415dd53b2edbb1c8656b1f496bbf6a191b4c17f10fa1ab7dbe49904'
ARMS = 'WGSF'
OUTCOMES = {-1:'escape',1:'caught',0:'draw'}  # q stored in seeker coordinates


def vector_sum(rows):
    return r.valid([fsum(col) for col in zip(*rows)])


def check_sum(rows,target):
    actual = vector_sum(rows)
    require(max(abs(u-v) for u,v in zip(actual,r.valid(target)))<=1e-12, 'Gradient sum mismatch')


def decompose(rows):
    batches = []
    for row in rows:
        parts = {name:[] for name in OUTCOMES.values()}
        for item in row['games']:
            q = item['G'][0]
            parts[OUTCOMES[q]].append(r.contribution(q,item['events']))
        increments = {k:vector_sum([[t/128 for t in v] for v in vs] or [r.ZERO])
                      for k,vs in parts.items()}
        check_sum([row['before'],*increments.values()],row['after'])
        batches.append(dict(parts=increments,after=row['after'],stats=row['stats']['G'],
                            unchanged=row['before']==row['after']))
    total = {name:vector_sum([b['parts'][name] for b in batches]) for name in OUTCOMES.values()}
    check_sum(total.values(),rows[-1]['after'])
    return dict(batches=batches,total=total)


def origin(paths):
    require(digest(paths[-1].read_bytes())==ARCHIVE, 'Wrong REINFORCE archive')
    src,prior,blocked,actors,_ = r.origin(paths[:-1])
    with TemporaryDirectory() as tmp, ZipFile(paths[-1]) as z:
        d.c.sources(z.read('source.sha256'))
        old = json.loads(z.read('plan.json'))
        require(sha(old)==r.PLAN and src==old['source'] and old['training']==[r.design(i) for i in SEEDS],
                'Mismatched training schedule')
        prior = l.extend(prior,old['graphs'])
        blocked = l.extend(blocked,old['graphs'])
        base = 'experiment/main/'
        require(len(prior)==672 and len(blocked)==704 and sha(prior)==PRIOR and
                encode(prior)==z.read(base+'retired.json') and
                encode(src['reserved'])==z.read(base+'reserved.json'), 'Ledger drift')
        path = Path(z.extract(base+'training.jsonl',tmp))
        frozen = json.loads(z.read(base+'frozen.json'))
        recovered = r.train(path,src['starts'],old['training'],{k:actors[k] for k in ROLES[:2]},False)
        require(encode(recovered)==encode(frozen), 'Archived winners or updates changed')
        rows = d.log_rows(path)
    first,parts = {},{}
    for i,seed in enumerate(SEEDS):
        segment = rows[9*i:9*i+9]
        first[str(seed)] = [dict(game=u['G'],events=u['events']) for u in segment[0]['games']]
        parts[str(seed)] = decompose(segment)
    versions = frozen['versions']
    for entry in versions.values():
        r.reload_player(entry)
    source = dict(archive=ARCHIVE,old_plan=r.PLAN,training=frozen['training'],retired=PRIOR,
                  reserved=src['reserved'],blocked=sha(blocked),starts=src['starts'],foes=src['foes'],
                  versions={k:v['id'] for k,v in versions.items()},first=sha(first),gradient=sha(parts),
                  streams={str(t['seed']):t['streams'] for t in old['training']})
    return source,prior,blocked,actors,versions,first,parts


PLAN = '8ff3c0a4acb13b734df31cc2caf6af2675c5ddfea4cde1c562d816b150914bb2'
PROTOCOL = '750cef791b6635b71788d7f9e12e98edfb3181db945b2277741f11d07dc7f919'


def win_term(q,events):
    require(type(q) is int and q in OUTCOMES, 'Invalid verdict')
    return r.contribution(-1 if q==-1 else 0,events)


def train(path,starts,streams,foes,first,make):
    require(set(foes)==set(ROLES[:2]), 'Holdout opponent in training')
    boards = {m:a.duel.Board.load(m) for m in a.duel.MAPS}
    slots = [(boards[m],tuple(v),foes[k]) for m,v in starts for k in ROLES[:2]]
    require(len(slots)==32, 'Invalid training slots')
    saved = None if make else d.log_rows(path)
    rows,versions = [],{}
    for seed in SEEDS:
        w = [0.0]*7
        for b in range(9):
            games,terms = [],[]
            for j,(board,start,opp) in enumerate(slots):
                stream = streams[str(seed)][b][j]
                if b==0:
                    game = first[str(seed)][j]['game']
                elif make:
                    game = a.gen.game(board,start,opp,r.policy(w,[]),stream)
                else:
                    game = saved[len(rows)]['games'][j]['game']
                events = []
                d.verify(game,board,start,opp,r.policy(w,events),stream)
                games.append(dict(game=game,events=events))
                terms.append(win_term(game[0],events))
            if not b:
                require(encode(games)==encode(first[str(seed)]), 'First batch draw or action mismatch')
            nxt = r.update(w,terms)
            stats = h.r.f.totals([-g['game'][0] for g in games])
            rows.append(dict(seed=seed,batch=b,before=w,after=nxt,unchanged=w==nxt,stats=stats,games=games))
            w = nxt
        m = dict(arm='W',seed=seed,index=9,weights=w,plan=PLAN,rules=a.duel.RULES,
                 side=r.s.RUN,training=sha(rows[-9:]))
        versions['W'+str(seed)] = dict(model=m,id=sha(m))
    raw = b''.join(map(encode,rows))
    if make:
        with path.open('xb') as log:
            log.write(raw)
    require(path.read_bytes()==raw, 'On-policy update drift')
    return versions


def player(versions,tag):
    arm,seed = tag[0],int(tag[1:])
    key = 'G'+str(seed) if arm=='S' else tag
    entry = versions[key]
    model = entry['model']
    require(model['arm']==key[0] and model['seed']==seed and entry['id']==sha(model), 'Seat mismatch')
    if arm=='W':
        require(model['plan']==PLAN and model['side']==r.s.RUN and model['index']==9 and
                model['rules']==a.duel.RULES and all(type(x) is float for x in model['weights']), 'Invalid W')
        policy = r.policy(model['weights'])
    else:
        policy = r.reload_player(entry)
        if arm=='S':
            policy = r.policy(model['weights'],[])
    return entry['id'],policy


def batch(root,paths,folder,make,expected=None):
    source,prior,blocked,actors,originals,first,parts = origin(paths)
    plan = read(root/'plan.json')
    require(sha(plan)==PLAN and plan['source']==source and plan['attempts']<=128 and
            plan['protocol']==PROTOCOL==digest((root/'protocol.md').read_bytes()), 'Unsealed experiment')
    l.extend(blocked,plan['graphs'])
    retired = l.extend(prior,plan['graphs'])
    require(len(retired)==704, 'Incomplete ledger')
    for j,g in enumerate(plan['graphs']):
        start, = a.duel.openings(a.sg.board(g['n'],g['edges']),'60011/'+g['name'],1)
        require(list(start)==g['start'] and plan['streams'][j]==[f'60013/{j}/{k}' for k in range(2)],
                'Test pairing drift')
    if make:
        folder.mkdir()
    h.artifact(folder,'decomposition.json',parts,make)
    args = folder/'training.jsonl',source['starts'],source['streams'],{k:actors[k] for k in ROLES[:2]},first
    learned = train(*args,make)
    if make:
        require(encode(learned)==encode(train(*args,False)), 'W replay mismatch')
    versions = h.artifact(folder,'frozen.json',{**originals,**learned},make)
    if expected:
        require(versions==read(expected/'frozen.json'), 'Different replica versions')

    def cases():
        for j,g in enumerate(plan['graphs']):
            board = a.sg.board(g['n'],g['edges'])
            for stream in plan['streams'][j]:
                for role in plan['roles']:
                    for tag in plan['seats']:
                        key,runner = player(versions,tag)
                        yield (dict(graph=g['name'],stream=stream,role=role,opponent=source['foes'][role],
                                    tag=tag,player=key),(board,tuple(g['start']),actors[role],runner,stream))
    _,actions = h.records(folder/'test.jsonl',cases,3072,make)
    for name,value in [('test_actions',actions),('retired',retired),('reserved',source['reserved']),
                       ('delta',{k:v for k,v in retired.items() if k not in prior})]:
        h.artifact(folder,name+'.json',value,make)


def adjacency(board,goal,game):
    q,trace = game
    count = sum(goal in board.links[y] for _,y in trace[:-1])
    chosen = int(trace[-1][1]==goal)
    require(chosen<=count and (q!=-1 or chosen), 'Exit count mismatch')
    return dict(steps=count,episodes=int(count>0),chosen=chosen,blocked=int(chosen and q==1))


def gates(interval,seed_gains,net):
    return dict(lower=interval[0]>0,seeds=sum(x>0 for x in seed_gains)>=3,net=net>=0)


def assess(rows,plan):
    groups,visits = {},{}
    contrasts = ('WG','SG','WF')
    changes = {k:Counter() for k in contrasts}
    graph = {k:[] for k in contrasts}
    pos = 0
    for j,g in enumerate(plan['graphs']):
        board = a.sg.board(g['n'],g['edges'])
        per = {k:[] for k in contrasts}
        for stream in plan['streams'][j]:
            for role in ROLES:
                for seed in SEEDS:
                    values = {}
                    for arm in ARMS:
                        row = rows[pos]
                        pos += 1
                        require((row['graph'],row['stream'],row['role'],row['tag'])==
                                (g['name'],stream,role,arm+str(seed)), 'Unpaired test record')
                        values[arm] = -row['game'][0]
                        counts = adjacency(board,g['start'][2],row['game'])
                        for tag in ('total',str(seed),g['family'],role):
                            groups.setdefault(tag,{k:[] for k in ARMS})[arm].append(values[arm])
                            visits.setdefault(tag,{k:Counter() for k in ARMS})[arm].update(counts)
                    for contrast in contrasts:
                        x,y = [values[k] for k in contrast]
                        per[contrast].append((int(x==1)-int(y==1),x-y))
                        changes[contrast][OUTCOMES[-y]+'->'+OUTCOMES[-x]] += 1
        for k,pairs in per.items():
            graph[k].append([sum(col) for col in zip(*pairs)])
    require(pos==len(rows)==3072, 'Test budget drift')
    stats = {tag:{k:h.r.f.totals(v) for k,v in panels.items()} for tag,panels in groups.items()}
    rng = Random(plan['bootstrap'])
    samples = [[base+rng.randrange(16) for base in (0,16) for _ in range(16)] for _ in range(4000)]
    results = {}
    for contrast,sums in graph.items():
        result = {}
        for i,name in enumerate(('escape','net')):
            vals = [v[i] for v in sums]
            boot = sorted(sum(vals[j] for j in indices) for indices in samples)
            result[name] = dict(sum=sum(vals),mean=sum(vals)/768,interval=[boot[k]/768 for k in (99,3899)])
        results[contrast] = dict(**result,graph=sums,transitions=changes[contrast])
    gains = [stats[str(t)]['W']['wins']-stats[str(t)]['G']['wins'] for t in SEEDS]
    primary = results['WG']
    checks = gates(primary['escape']['interval'],gains,primary['net']['sum'])
    return dict(groups=stats,adjacent=visits,contrasts=results,gains=gains,gates=checks,
                supported=all(checks.values()))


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
    require(len(sys.argv)==12 and sys.argv[1] in ('run','check'), 'run|check ROOT ZIP48 49 52 53 55 56 57 58 59')
    if sys.argv[1]=='check':
        def forbidden(*args):
            raise RuntimeError('No games in audit')
        a.gen.game = a.duel.play = forbidden
    run(Path(sys.argv[2]),list(map(Path,sys.argv[3:])),sys.argv[1]=='run')
    print('Verified G decomposition, W updates, four test seats per seed and identical replica')
