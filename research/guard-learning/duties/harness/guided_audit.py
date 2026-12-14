"""No new simulation or fitting. Check closed trajectories, both half-masses and all updates."""
from collections import Counter,defaultdict
from fractions import Fraction
from math import exp,fsum,isclose,isfinite,log,sqrt
from random import Random

from harness import imitation as im, imitation_audit as old
from harness.imitation import a,l,read,encode,digest,sha,require,pre,Book,Panel,Column,Slot,Entry,Evidence


def prior_samples(data,side):
    graphs = {g['name']:g for g in data['dev']}
    records = []
    for job,row,ids in data['winners'][side]:
        g = graphs[job['graph']]
        board = a.sg.board(g['n'],g['edges'])
        start = g['starts'][job['opening']]
        require(ids==[i for i,t in enumerate(row['games']) if t is not None] and 0<len(ids)<8,'Prior subset')
        games = {}
        for i in ids:
            raw,path = row['games'][i]
            require(pre.terminal(board.links,start,path)==side and raw==(1 if side=='seekers' else -1),'Prior label')
            games[i] = path
        records.append((row['condition'],board,start[2],games))
    return records


def observations(records,side):
    labels,weights = [],Counter()
    effective = 0
    p = int(side=='runners')
    for index,board,goal,games in records:
        for i,path in games.items():
            length = len(path)-1
            den = 2*length*len(records)*len(games)
            labels.append([index,i,length,den])
            for t in range(1,length+1):
                v = a.duel.observe(board,tuple(z[p] for z in path[:t]),path[t-1][1-p],goal)
                rows = old.visible_rows(board,v,side)
                require(rows==im.features(side,board,v),'Feature drift')
                ref = rows[v.legal.index(path[t][p])]
                # Center at the action actually taken. Forced steps keep their mass.
                x = tuple(tuple(f-r for f,r in zip(row,ref)) for row in rows)
                weights[x,den] += 1
                effective += int(len(set(x))>1)
    if records:
        require(sum(Fraction(n,d) for _,_,n,d in labels)==Fraction(1,2),'Batch weight')
    return labels,weights,effective


def gradients(trace,prior,new):
    labels = [batch[0] for batch in (prior,new)]
    mass = defaultdict(float)
    for batch in (prior,new):
        for (x,den),n in batch[1].items():
            mass[x] += n/den
    require(trace['chosen']==labels and trace['rows']==sum(n for group in labels for _,_,n,_ in group)
            and trace['effective']==prior[2]+new[2] and new[2]>0 and abs(fsum(mass.values())-1)<1e-12,'Weights')
    rate = 1/(.01+fsum(w*sum((max(c)-min(c))**2 for c in zip(*x)) for x,w in mass.items())/4)
    path = trace['path']
    require(len(path)==81 and path[0]==[0.]*7 and len(trace['loss_before'])==80
            and isclose(rate,trace['rate'],rel_tol=1e-12),'Gradient schedule')
    cases = [(x,list(zip(*x)),w) for x,w in mass.items()]
    error = 0.
    for k,theta in enumerate(path[:-1]):
        grad = [.01*t for t in theta]
        loss = .005*sum(t*t for t in theta)
        for x,cols,w in cases:
            z = [sum(f*t for f,t in zip(row,theta)) for row in x]
            top = max(z)
            expz = [exp(t-top) for t in z]
            scale = sum(expz)
            loss += w*(log(scale)+top)
            for j,col in enumerate(cols):
                grad[j] += (w/scale)*sum(f*p for f,p in zip(col,expz))
        nxt = path[k+1]
        require(len(nxt)==7 and all(map(isfinite,nxt)) and isfinite(trace['loss_before'][k]),'Nonfinite step')
        error = max(error,abs(loss-trace['loss_before'][k]),max(abs(z-t+rate*g) for t,z,g in zip(theta,nxt,grad)))
    require(error<2e-10,'Gradient disagreement')
    return dict(new_games=len(new[0]),new_steps=sum(new[1].values()),new_effective=new[2],
                prior_games=len(prior[0]),prior_steps=sum(prior[1].values()),max_error=error)


def check_fit(plan,data,folder):
    logs = old.log_rows(folder/'development.jsonl')
    require(len(logs)==len(plan['conditions'])==len(plan['dev'])*4,'Incomplete development')
    if not plan['fixture']:
        require(old.log_rows(folder/'opened-dev.jsonl')==[[g['name'],g['signature']] for g in plan['dev']],'Dev ledger')
    models,directory,details,expected = {},[],{},{}
    cursor = actions = 0
    no_signal = False
    for s,foe in [('runners','seekers'),('seekers','runners')]:
        parent = data['parent'][s]['model']
        pk = sha(parent)
        require(parent['method']=='W' and parent['side']==s and pk==plan['parents'][s],'Parent')
        models[pk] = parent
        directory.append([s,'P',pk,sha([s,im.API,parent['theta']])])
        norm = sqrt(fsum(t*t for t in parent['theta']))
        prior = observations(prior_samples(data,s),s)
        groups = defaultdict(list)
        mixed = defaultdict(list)
        for j,g in enumerate(plan['dev']):
            b = a.sg.board(g['n'],g['edges'])
            start, = g['starts']
            for k,op in enumerate(data['source']['roles'][s][:2]):
                rng = Random(f'75001/{s}/{j}/{k}')
                v = [[rng.randrange(-8,9) for _ in range(7)] for _ in range(8)]
                stream = f'75012/{s}/{j}/{k}'
                require(plan['conditions'][cursor]==dict(side=s,graph=g['name'],seat=k,opening=0,vectors=v,stream=stream),
                        'Sampling schedule')
                row = logs[cursor]
                require((row['condition'],row['opponent'],set(row['games']))==(cursor,op,{'T','C'}),'Development binding')
                rival = l.policy(data['source'],foe,op)
                for arm in ('T','C'):
                    wins = {}
                    scores = []
                    require(len(row['games'][arm])==8,'Missing trial')
                    for i,game in enumerate(row['games'][arm]):
                        radius = sqrt(sum(x*x for x in v[i])) or 1
                        theta = [x/radius+(z/norm if arm=='T' else 0.) for x,z in zip(v[i],parent['theta'])]
                        y,n = old.audit_game(game,b,start,s,old.greedy(s,theta),rival,stream,plan['fixture'])
                        actions += n
                        scores.append(y)
                        if y==1:
                            wins[i] = game[1]
                    if 0<len(wins)<8:
                        mixed[arm].append((cursor,b,start[2],wins))
                    for name in ('total',op,g['family']):
                        groups[arm,name].append((j,scores,sum(len(path)-1 for path in wins.values())))
                cursor += 1
        expected[s] = {'T':{},'C':{}}
        for (arm,name),items in groups.items():
            outcomes = Counter(z for _,scores,_ in items for z in scores)
            selected = [(j,r,n) for j,r,n in items if 0<r.count(1)<8]
            expected[s][arm][name] = dict(wins=outcomes[1],losses=outcomes[-1],draws=outcomes[0],
                     all=sum(min(r)==1 for _,r,_ in items),none=sum(max(r)<1 for _,r,_ in items),
                     mixed=len(selected),graphs=len({j for j,_,_ in selected}),
                     mixed_wins=sum(r.count(1) for _,r,_ in selected),turns=sum(n for _,_,n in selected))
        for arm in ('T','C'):
            new = observations(mixed[arm],s)
            no_signal |= not new[2]
            file = folder/(s+'-'+arm+'.json')
            if not file.exists():
                continue
            trace = read(file)
            require(trace['prior']==data['training'] and trace['plan']==sha(plan) and trace['side']==s and trace['arm']==arm
                    and trace['games']==digest((folder/'development.jsonl').read_bytes()),'Provenance')
            details[s+'-'+arm] = gradients(trace,prior,new)
            model = dict(api=im.API,side=s,method=arm,theta=trace['path'][-1],provenance=sha(trace),parent=pk)
            models[sha(model)] = model
            directory.append([s,arm,sha(model),sha([s,im.API,model['theta']])])
    require(expected==read(folder/'coverage.json'),'Coverage mismatch')
    if no_signal:
        require(not details and not (folder/'models.json').exists(),'Unusable data accepted')
        return dict(plan=sha(plan),models='no-signal',files=im.train_material(folder))
    require(len(models)==6 and encode(models)==(folder/'models.json').read_bytes(),'Bad frozen roles')
    return dict(files=im.train_material(folder),models=sha(models),directory=directory,actions=actions,
                details=details,plan=sha(plan))


def success(cells,target,reference,roles):
    blocks = [0]*32
    stats = {}
    for (s,k),records in cells.items():
        require(len(records)==(192 if k=='total' else 96 if k in a.sg.FAMILIES else 64),'Stratum size')
        diffs = Counter()
        moves = Counter()
        net = 0
        changed = set()
        names = ('draw','win','loss')
        for i,game in records:
            x,y = game[reference],game[target]
            net += y-x
            if x!=y:
                changed.add(i)
            if y==1:
                diffs[i] += 1
            if x==1:
                diffs[i] -= 1
            moves[names[x]+'>'+names[y]] += 1
        if k=='total':
            for i,n in diffs.items():
                blocks[i] += n
        stats.setdefault(s,{})[k] = dict(n=len(records),wins=sum(diffs.values()),net=net,transitions=moves,
            changed_graphs=len(changed),gained=sum(v>0 for v in diffs.values()),lost=sum(v<0 for v in diffs.values()))
    rng = Random(75030)
    ordered = sorted(sum(blocks[rng.randint(i,i+15)] for i in (0,16) for _ in range(16)) for _ in range(4000))
    out = dict(blocks=blocks,delta=sum(blocks)/384,interval=[ordered[i]/384 for i in (99,3899)],strata=stats)
    if target=='T':
        gates = {'interval':ordered[99]>0}
        for s,values in stats.items():
            w = values['total']['wins']
            gates[s+'_net'] = values['total']['net']>=0
            gates[s+'_success'] = w>0 if reference=='P' else w>=0
            if reference=='P':
                gates[s+'_history'] = values[roles[s][-1]]['wins']>=0
        out.update(gates=gates,support=all(gates.values()))
    return out


def check_test(plan,data,folder,proof):
    src,bank = data['source'],read(folder/'models.json')
    require(sha(bank)==proof['models'] and proof['files']==im.train_material(folder),'Changed fit artifacts')
    roster = {(s,tag):(key,c) for s,tag,key,c in proof['directory']}
    require(len(roster)==6,'Missing identity')
    actors,panels = {},[]
    tags = ('P','C','T')
    for s in ('runners','seekers'):
        columns = []
        for tag in tags:
            k,c = roster[s,tag]
            actors[s,tag] = old.greedy(s,bank[k]['theta'])
            columns.append(Column(tag,k,c))
        panels.append(Panel(s,tuple(columns),tuple(src['roles'][s])))
    raw = old.log_rows(folder/'test.jsonl')
    require(len(raw)==1152,'Incomplete test')
    by_key = {(t['graph'],t['side'],t['stream'],t['opponent'],t['tag']):t for t in raw}
    require(len(by_key)==1152,'Duplicate test row')
    rows,graphs,cells = [],{},defaultdict(list)
    actions = 0
    for j,g in enumerate(plan['test']):
        graphs[g['name']] = g
        board = a.sg.board(g['n'],g['edges'])
        start, = g['starts']
        for s,foe in [('runners','seekers'),('seekers','runners')]:
            for key in src['roles'][s]:
                other = l.policy(src,foe,key)
                for stream in g['streams']:
                    slot = Slot(s,g['family'],g['name'],tuple(start),stream,key)
                    result,entries = {},[]
                    for tag in tags:
                        t = by_key[g['name'],s,stream,key,tag]
                        model,c = roster[s,tag]
                        require(t['id']==model,'Wrong test identity')
                        result[tag],n = old.audit_game(t['game'],board,start,s,actors[s,tag],other,stream,plan['fixture'])
                        entries.append(Entry(model,c,f'{len(rows)}/{tag}',t['game']))
                        actions += n
                    rows.append((slot,tuple(entries)))
                    for k in ('total',key,g['family']):
                        cells[s,k].append((j,result))
    require(len(rows)==384,'Test denominator')
    expected = pre.independent(Book('contrasts','P','T','C',tuple(panels),75030),
                               Evidence(graphs,tuple(s for s,_ in rows),tuple(rows)))
    expected['wins'] = {k:success(cells,k[0],k[2],src['roles']) for k in ('T-P','C-P','T-C')}
    require(encode(expected)==(folder/'report.json').read_bytes(),'Victory, net or pairing mismatch')
    if not plan['fixture']:
        require(old.log_rows(folder/'opened-test.jsonl')==[[g['name'],g['signature']] for g in plan['test']],'Test ledger')
    for name,base in data['ledgers'].items():
        if name=='retired' and not plan['fixture']:
            base = l.extend(l.extend(base,plan['dev']),plan['test'])
        require(read(folder/(name+'.json'))==base,'Ledger changed')
    return dict(files=a.hashes(folder),train_actions=proof['actions'],test_actions=actions)


def verify_bundle(dest,seal,plan,data):
    proofs = []
    for t in ('main','replay'):
        folder = dest/t
        proof = check_fit(plan,data,folder)
        require(read(folder/'training-audit.json')==proof,'Training evidence differs')
        if proof['models']=='no-signal':
            require(read(dest/'stop.json')==dict(reason='no-signal',track=t,seal=seal)
                    and not (folder/'test.jsonl').exists(),'Bad no-signal stop')
            return 'no-signal'
        proofs.append(check_test(plan,data,folder,proof))
    rec = dict(seal=seal,plan=sha(plan),proof=old.match(dest,proofs))
    require(read(dest/'receipt.json')==rec,'Receipt differs')
    return sha(rec)
