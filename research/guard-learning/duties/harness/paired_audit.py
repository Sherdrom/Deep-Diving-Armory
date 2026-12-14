"""Read only saved paths. Reconstruct both training readouts and recompute the three contrasts."""
from collections import Counter, defaultdict
from pathlib import Path
from random import Random
import json
import sys

from harness import paired_update as u, report_preflight as pre
from harness.paired_update import a,b,d,l,read,require,sha,encode,SEEDS,SIDES,OTHER,TRACKS
from harness.named_report import Evidence,Slot,Entry


def disable():
    def fail(*args,**kw):
        raise ValueError('Simulation and training disabled')
    u.trusted.forbid_games()
    u.train = u.external = u.prepare = u.update = u.run = a.duel.openings = fail


def rows(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def verify(game,board,start,side,actor,other,stream):
    winner = pre.terminal(board.links,start,game[1])
    players = (other,actor) if side=='runners' else (actor,other)
    turns = d.verify(game,board,tuple(start),*players,stream)
    require(game[0]=={'seekers':1,'runners':-1,'draw':0}[winner],'Rejudgment')
    return (0 if winner=='draw' else 1 if winner==side else -1),turns


def identity(side,model):
    if model.get('weights') is not None:
        return sha([side,'room-duel/1',['linear',model['weights']]])
    return sha([side,'room-duel/1',['script',model['version']]])


def training(plan,folder):
    src = plan['source']
    records = rows(folder/'training.jsonl')
    fit_log = read(folder/'fits.json')
    require(len(records)==72 and len(src['dev'])==16 and set(fit_log)==set(SEEDS),'Training denominator')
    boards = {m:a.duel.Board.load(m) for m in a.duel.MAPS}
    directory,expected = {},{}
    actions = cursor = 0
    for seed in SEEDS:
        directory[seed] = []
        for side in ('runners','seekers'):
            other = OTHER[side]
            foes = [l.policy(src,other,x) for x in src['train'][side]]
            gen = Random(seed+'/'+side)
            vectors = [[0]*7]
            for _ in range(4):
                v = [gen.randrange(-8,9) for _ in range(7)]
                vectors += [v,list(map(int.__neg__,v))]
            require(vectors==plan['trials'][seed][side],'Perturbation order')
            scores,provenance = [],[]
            for k,w in enumerate(vectors):
                row = records[cursor]
                cursor += 1
                require((row['seed'],row['side'],row['trial'],row['weights'])==(seed,side,k,w)
                        and len(row['games'])==32,'Trial drift')
                model = dict(weights=w,rules='room-duel/1',side=side)
                actor = b.actor(model,sha(model))
                net = 0
                for j,game in enumerate(row['games']):
                    m,start = src['dev'][j//2]
                    value,n = verify(game,boards[m],start,side,actor,foes[j%2],f'72012/{seed}/{j//2}')
                    net += value
                    actions += n
                scores.append(net)
                provenance.append(sha(row))
            # Sum all signed trials directly, independently of the paired training implementation.
            g = [sum(row[k]*score for row,score in zip(vectors,scores)) for k in range(7)]
            best = scores.index(max(scores))
            parts = []
            for i in (1,3,5,7):
                parts.append(dict(gap=scores[i]-scores[i+1],vector=[scores[i]*x+scores[i+1]*y
                            for x,y in zip(vectors[i],vectors[i+1])]))
            fit = dict(scores=scores,best=best,records=provenance,plan=sha(plan),parts=parts)
            require(fit==fit_log[seed][side],'Feedback provenance or arithmetic')
            for method,w in [('Z',[0]*7),('G',g),('B',vectors[best])]:
                model = dict(side=side,seed=seed,method=method,weights=w,fit=sha(fit),rules='room-duel/1')
                key = sha(model)
                expected[key] = model
                directory[seed].append([side,method,key,identity(side,model)])
    require(encode(expected)==(folder/'models.json').read_bytes() and len(expected)==24,'Version mapping')
    require(read(folder/'preflight.json')=={'G-B':144,'G-Z':128,'B-Z':-16},'Training preflight missing')
    return directory,actions


def tests(plan,folder,directory):
    src = plan['source']
    require(read(folder/'bindings.json')==directory,'Wrong real directory')
    versions = read(folder/'models.json')
    refs,games = [rows(folder/(k+'.jsonl')) for k in ('references','external')]
    require(len(refs)==1024 and len(games)<=2304,'External exposure')
    graphs = {g['name']:g for g in plan['graphs']}
    boards = {name:a.sg.board(g['n'],g['edges']) for name,g in graphs.items()}
    known,actual,unique = {},{},{}
    winners = {}
    actions = 0
    for i,row in enumerate(games):
        name,side = row['graph'],row['side']
        foe = OTHER[side]
        token = (name,row['stream'],side,row['content'],row['rival'])
        require(token not in unique and row['start']==graphs[name]['start'],'Extra play or start')
        unique[token] = i
        rivals = [k for k in src['test'][side] if identity(foe,src['models'][foe][k])==row['rival']]
        rival, = rivals
        require(rival not in src['train'][side],'Train/test overlap')
        key = next(k for k,m in versions.items() if m['side']==side and identity(side,m)==row['content'])
        winners[i],n = verify(row['game'],boards[name],row['start'],side,b.actor(versions[key],key),
                              l.policy(src,foe,rival),row['stream'])
        actions += n
    for row in refs:
        slot = (row['seed'],row['side'],row['graph'],row['stream'],row['foe'])
        require(slot not in actual and set(row['ids'])=={'Z','B','G'},'Repeated or incomplete pair')
        actual[slot] = row['ids']
    used,zeros = set(),set()
    matrices = {}
    for seed in SEEDS:
        evidence = []
        for side in SIDES:
            foe = OTHER[side]
            roster = {tag:(key,content) for s,tag,key,content in directory[seed] if s==side}
            for g in plan['graphs']:
                for stream in g['streams']:
                    for rival in src['test'][side]:
                        slot = Slot(side,g['family'],g['name'],tuple(g['start']),stream,rival)
                        ids = actual[seed,side,g['name'],stream,rival]
                        entries = []
                        cells = {}
                        for tag in ('Z','G','B'):
                            i = ids[tag]
                            key,content = roster[tag]
                            token = (g['name'],stream,side,content,identity(foe,src['models'][foe][rival]))
                            require(type(i) is int and i==unique[token],'Reuse identity')
                            used.add(i)
                            if tag=='Z':
                                zeros.add(i)
                            entries.append(Entry(key,content,str(i),games[i]['game']))
                            cells[tag] = (winners[i],games[i]['game'][1])
                        evidence.append((slot,tuple(entries)))
                        known[seed,slot] = cells
        matrices[seed] = Evidence(graphs,tuple(slot for slot,_ in evidence),tuple(evidence))
    require(len(used)==len(games) and len(zeros)==256 and len(known)==1024,'Wrong schedule or reuse')
    return matrices,known,actions,len(games)


def independent(known):
    # One draw includes both sides, both rival seats, every seed and stream of each graph.
    r = Random(72030)
    draws = [[r.randint(low,low+15) for low in (0,16) for _ in range(16)] for _ in range(4000)]
    def interval(xs,count):
        totals = sorted(sum(xs[j] for j in draw) for draw in draws)
        return [totals[99]/count,totals[3899]/count]
    result = {}
    for name,after,before in [('G-B','G','B'),('G-Z','G','Z'),('B-Z','B','Z')]:
        blocks = [0]*32
        seeds = Counter()
        sides = {}
        for side in SIDES:
            points = [0]*32
            groups = defaultdict(list)
            for (seed,slot),games in known.items():
                if slot.side!=side:
                    continue
                graph_id = int(slot.graph.rsplit('/',1)[1])-32+(16 if slot.family=='many_cycles' else 0)
                x,y = games[before],games[after]
                points[graph_id] += y[0]-x[0]
                blocks[graph_id] += y[0]-x[0]
                seeds[seed] += y[0]-x[0]
                for group in ('total',slot.family,slot.opponent):
                    groups[group].append((x,y))
            def tally(values):
                c = Counter(p[0] for p in values)
                return dict(wins=c[1],losses=c[-1],draws=c[0],net=c[1]-c[-1])
            strata = {}
            for group,pairs in groups.items():
                require(len(pairs)==(512 if group=='total' else 256),'Unbalanced side')
                left,right = zip(*pairs)
                strata[group] = dict(base=tally(left),target=tally(right),
                                     changed=sum(x[1]!=y[1] for x,y in pairs),
                                     outcomes=sum(x[0]!=y[0] for x,y in pairs))
            sides[side] = dict(strata=strata,interval=interval(points,512),net=sum(points))
        result[name] = dict(sides=sides,blocks=blocks,net=sum(blocks),delta=sum(blocks)/1024,
                            interval=interval(blocks,1024),positive=sum(x>0 for x in seeds.values()))
    return result


def inspect(plan,folder,tables,directory,train_actions):
    matrices,known,test_actions,physical = tests(plan,folder,directory)
    delta = [[g['name'],g['signature']] for g in plan['graphs']]
    require(rows(folder/'opened.jsonl')==delta,'Consumed graphs')
    for name,table in tables.items():
        expected = {**table,**dict(delta)} if name=='retired' else table
        require(expected==read(folder/(name+'.json')),'Ledger mismatch')
    # Build reference results before reading what the experiment reported.
    combined = independent(known)
    seed_reports,identical = {},{}
    for seed in SEEDS:
        panels = []
        identical[seed] = {}
        for side in SIDES:
            entries = tuple(pre.Column(k,key,c) for s,k,key,c in directory[seed] if s==side)
            panels.append(pre.Panel(side,entries,tuple(plan['source']['test'][side])))
            ids = {e.name:e.content for e in entries}
            identical[seed][side] = {k:ids[k[0]]==ids[k[2]] for k in ('G-B','B-Z','G-Z')}
        book = pre.Book('contrasts','Z','G','B',tuple(panels),72030)
        seed_reports[seed] = pre.independent(book,matrices[seed])['contrasts']
    gates = dict(interval=combined['G-B']['interval'][0]>0,
                 seeds=sum(sum(x['G-B']['blocks'])>0 for x in seed_reports.values())>=3)
    for s in SIDES:
        g = combined['G-B']['sides'][s]['strata']['total']['target']
        z = combined['G-Z']['sides'][s]['strata']['total']['base']
        best = combined['G-B']['sides'][s]['strata']['total']['base']
        gates.update({s+'_net':g['net']>=best['net'],s+'_wins':g['wins']>=best['wins'],s+'_zero':g['net']>z['net']})
    checked = dict(combined=combined,by_seed=seed_reports,identical=identical,gates=gates,
                   support=all(gates.values()),budget=dict(train=2304,external=3072,played=2304+physical,reused=3072-physical))
    require(encode(checked)==(folder/'report.json').read_bytes(),'Unexplained report disagreement')
    return sha(dict(training=train_actions,external=test_actions,report=sha(checked),materials=a.hashes(folder)))


def verify(root,key):
    disable()
    plan,tables = u.sealed(root,key)
    require(u.synthetic()==read(root/'experiment/main/preflight.json'),'Preflight')
    receipt = read(root/'experiment/receipt.json')
    for track in TRACKS:
        folder = root/'experiment'/track
        directory,actions = training(plan,folder)
        proof = inspect(plan,folder,tables,directory,actions)
        require(receipt==dict(plan=key,freeze=u.frozen(folder),proof=proof,files=a.hashes(folder)),'Bad receipt')
    print('Verified both stored tracks and all three contrasts. Training and simulation disabled.')


if __name__=='__main__':
    verify(Path(sys.argv[1]),sys.argv[2])
