"""Read-only checks of sampling, signed terminal outcomes, training gradients and paired success."""
from collections import Counter,defaultdict
from math import exp,fsum,isclose,isfinite,log
from random import Random
import json
import sys

from harness import imitation as m
from harness.imitation import a,d,l,read,encode,digest,sha,require,pre,Book,Panel,Column,Slot,Entry,Evidence


def guard(literal=False):
    # Preserve old implementations. Deny calls by code identity in audit and literal-fixture workers.
    forbidden = {fn.__code__ for fn in (a.gen.game,a.duel.play,a.duel.openings,a.rg.play,l.play,l.train,m.batch)}
    if not literal:
        forbidden.update(fn.__code__ for fn in (m.fit,m.train,m.evaluate,m.collect))
    def deny(frame,event,arg):
        if event=='call' and frame.f_code in forbidden:
            raise RuntimeError('No simulation or training in read-only audit')
    sys.setprofile(deny)


def log_rows(path):
    return list(map(json.loads,path.read_bytes().splitlines()))


def audit_game(game,board,start,side,actor,opponent,stream,fixture):
    raw,path = game
    winner = pre.terminal(board.links,start,path)
    require(raw=={'draw':0,'seekers':1,'runners':-1}[winner] and
            a.gen.NET[a.duel.referee(board,tuple(start),path)]==raw,'Unexpected score')
    if not fixture:
        players = (actor,opponent) if side=='seekers' else (opponent,actor)
        d.verify(game,board,start,*players,stream)
    return (0 if winner=='draw' else 1 if winner==side else -1),2*(len(path)-1)


def visible_rows(board,v,side):
    pos,enemy,goal = v.trail[-1],v.visible,v.exit
    moves = board.links[enemy] if enemy is not None else ()
    dist = board.distance
    def meet(i,j):
        return j==i or (i==enemy and j==pos)
    out = []
    for i in v.legal:
        hits = [j for j in moves if meet(i,j)]
        if side=='runners':
            gap = min((dist[pos][j] for j in moves),default=None)
            x = [len(hits),dist[goal][i],sum(t==i for t in v.trail),-len(board.links[i]),
                 0 if enemy is None else -dist[enemy][i],-int(i==goal),sum(dist[pos][j]==gap for j in hits)]
        else:
            risks = [(sum(meet(k,j) for k in v.legal),dist[goal][j]) for j in moves]
            x = [sum(dist[goal][j]<dist[goal][enemy] for j in hits),len(hits),
                 sum(meet(i,j) and risk==min(risks) for j,risk in zip(moves,risks)),
                 -dist[goal][i],0 if enemy is None else -dist[enemy][i],len(board.links[i]),int(v.trail.count(i)>0)]
        out.append(x)
    return out


def check_gradients(trace,records,arm,side):
    selections = []
    obs = Counter()
    effective = 0
    for condition,board,goal,slots in records:
        chosen = [i for i,(value,_) in enumerate(slots) if value==1 or arm=='U']
        for i in chosen:
            path = slots[i][1]
            count = len(path)-1
            den = count*len(chosen)*len(records)
            selections.append([condition,i,count,den])
            player = int(side=='runners')
            for turn in range(1,count+1):
                v = a.duel.observe(board,tuple(t[player] for t in path[:turn]),path[turn-1][1-player],goal)
                x = visible_rows(board,v,side)
                require(x==m.features(side,board,v),'Seven-feature drift')
                selected = x[v.legal.index(path[turn][player])]
                # A different origin: subtract the chosen action, so its logit is always zero.
                matrix = tuple(tuple(t-z for t,z in zip(row,selected)) for row in x)
                effective += int(len(set(matrix))>1)
                obs[matrix,den] += 1
    if trace is None:
        return bool(effective)
    require(effective>0,'No effective training decisions')
    require(trace['chosen']==selections and trace['rows']==sum(obs.values()) and trace['effective']==effective
            and trace['arm']==arm and trace['side']==side,'Wrong inclusion or weights')
    mass = defaultdict(float)
    for (x,den),n in obs.items():
        mass[x] += n/den
    require(abs(fsum(mass.values())-1)<1e-12,'Incorrect normalized mass')
    rate = 1/(.01+fsum(w*sum((max(c)-min(c))**2 for c in zip(*x)) for x,w in mass.items())/4)
    path = trace['path']
    require(len(path)==81 and path[0]==[0.]*7 and len(trace['loss_before'])==80
            and isclose(rate,trace['rate'],rel_tol=1e-12),'Wrong starting state')
    cases = [(x,list(zip(*x)),w) for x,w in mass.items()]
    error = 0.
    for k,theta in enumerate(path[:-1]):
        grad = [.01*t for t in theta]
        loss = .005*sum(t*t for t in theta)
        for x,cols,weight in cases:
            scores = [sum(f*t for f,t in zip(row,theta)) for row in x]
            top = max(scores)
            prob = [exp(s-top) for s in scores]
            scale = sum(prob)
            loss += weight*(log(scale)+top)
            for j,col in enumerate(cols):
                grad[j] += (weight/scale)*sum(f*p for f,p in zip(col,prob))
        after = path[k+1]
        require(len(after)==7 and all(map(isfinite,after)) and isfinite(trace['loss_before'][k]),'Nonfinite checkpoint')
        error = max(error,abs(loss-trace['loss_before'][k]),max(abs(z-t+rate*g) for t,z,g in zip(theta,after,grad)))
    require(error<2e-10,'Loss or gradient disagreement')
    return dict(rows=sum(obs.values()),effective=effective,games=len(selections),max_error=error)


def check_fit(plan,folder):
    src = plan['source']
    logs = log_rows(folder/'development.jsonl')
    proof = read(folder/'coverage.json')
    require(len(logs)==len(plan['conditions'])==len(plan['dev'])*8,'Incomplete development')
    if not plan['fixture']:
        require(log_rows(folder/'opened-dev.jsonl')==[[g['name'],g['signature']] for g in plan['dev']],'Dev ledger')
    models,directory,details = {},[],{}
    actions = cursor = 0
    lacking = False
    for side,foe in [('runners','seekers'),('seekers','runners')]:
        mixed = []
        tally = defaultdict(Counter)
        effective_graphs = defaultdict(set)
        for j,g in enumerate(plan['dev']):
            board = a.sg.board(g['n'],g['edges'])
            for i,start in enumerate(g['starts']):
                for k,op in enumerate(src['roles'][side][:2]):
                    rng = Random(f'74001/{side}/{j}/{i}/{k}')
                    vectors = [[rng.randrange(-8,9) for _ in range(7)] for _ in range(8)]
                    stream = f'74012/{side}/{j}/{i}/{k}'
                    require(plan['conditions'][cursor]==dict(side=side,graph=g['name'],opening=i,seat=k,stream=stream,
                                                             vectors=vectors),'Development stream or draw')
                    row = logs[cursor]
                    require((row['condition'],row['opponent'],len(row['games']))==(cursor,op,8),'Wrong development role')
                    games = []
                    for vector,game in zip(vectors,row['games']):
                        actor = (a.gen if side=='seekers' else a.rg).policy(vector)
                        point,n = audit_game(game,board,start,side,actor,l.policy(src,foe,op),stream,plan['fixture'])
                        games.append((point,game[1]))
                        actions += n
                    wins = sum(t==1 for t,_ in games)
                    bucket = 'none' if not wins else 'all' if wins==8 else 'mixed'
                    for key in ('total',op,g['family']):
                        tally[key][bucket] += 1
                        tally[key]['wins'] += wins
                        if bucket=='mixed':
                            tally[key]['mixed_wins'] += wins
                            effective_graphs[key].add(j)
                    if bucket=='mixed':
                        mixed.append((cursor,board,start[2],games))
                    cursor += 1
        for key,counts in tally.items():
            expected = {k:counts[k] for k in ('all','none','mixed','mixed_wins','wins')}
            require(proof[side][key]==dict(expected,graphs=len(effective_graphs[key])),'Coverage mismatch')
        incumbent = src['roles'][foe][0]
        bank = src['models'][side][incumbent]
        directory.append([side,'I',incumbent,sha([side,'room-duel/1',bank.get('weights') if bank.get('weights') is not None else bank['version']])])
        for arm in ('U','W'):
            path = folder/(side+'-'+arm+'.json')
            trace = read(path) if path.exists() else None
            result = check_gradients(trace,mixed,arm,side)
            if trace is None:
                lacking |= not result
                continue
            require(result and trace['games']==digest((folder/'development.jsonl').read_bytes())
                    and trace['plan']==sha(plan),'Training provenance')
            details[side+'-'+arm] = result
            model = dict(api=m.API,side=side,method=arm,theta=trace['path'][-1],provenance=sha(trace))
            models[sha(model)] = model
            directory.append([side,arm,sha(model),sha([side,m.API,model['theta']])])
    if lacking:
        require(not models and not (folder/'models.json').exists(),'Unexpected training override')
        return dict(plan=sha(plan),models='no-signal',files=m.train_material(folder))
    require(len(models)==4 and encode(models)==(folder/'models.json').read_bytes(),'Bad frozen strategies')
    return dict(plan=sha(plan),files=m.train_material(folder),models=sha(models),directory=directory,
                details=details,actions=actions)


def greedy(side,theta):
    def act(board,v,draw):
        scores = [fsum(t*x for t,x in zip(theta,row)) for row in visible_rows(board,v,side)]
        best = max(scores)
        tied = [i for i,z in zip(v.legal,scores) if z==best]
        return tied[int(draw*len(tied))]
    return a.duel.Policy('audit',act)


def check_test(plan,tables,folder,proof):
    src,bank = plan['source'],read(folder/'models.json')
    require(sha(bank)==proof['models'] and proof['files']==m.train_material(folder),'Changed fit artifacts')
    roster = {(s,tag):(key,c) for s,tag,key,c in proof['directory']}
    require(len(roster)==6,'Missing identity')
    actors,panels = {},[]
    for s in ('runners','seekers'):
        columns = []
        for tag in ('I','W','U'):
            k,c = roster[s,tag]
            actors[s,tag] = l.policy(src,s,k) if tag=='I' else greedy(s,bank[k]['theta'])
            columns.append(Column(tag,k,c))
        panels.append(Panel(s,tuple(columns),tuple(src['roles'][s])))
    raw = log_rows(folder/'test.jsonl')
    require(len(raw)==1152,'Incomplete test')
    by_key = {(t['graph'],t['side'],t['stream'],t['opponent'],t['tag']):t for t in raw}
    require(len(by_key)==1152,'Duplicate test row')
    rows,graphs,points = [],{},defaultdict(list)
    wins = [0]*32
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
                    for tag in ('I','W','U'):
                        t = by_key[g['name'],s,stream,key,tag]
                        model,c = roster[s,tag]
                        require(t['id']==model,'Wrong test identity')
                        result[tag],n = audit_game(t['game'],board,start,s,actors[s,tag],other,stream,plan['fixture'])
                        entries.append(Entry(model,c,f'{len(rows)}/{tag}',t['game']))
                        actions += n
                    rows.append((slot,tuple(entries)))
                    wins[j] += int(result['W']==1)-int(result['U']==1)
                    for k in ('total',key,g['family']):
                        points[s,k].append((j,result['U'],result['W']))
    require(len(rows)==384,'Test denominator')
    expected = pre.independent(Book('contrasts','I','W','U',tuple(panels),74030),
                               Evidence(graphs,tuple(s for s,_ in rows),tuple(rows)))
    stats,gates = {},{}
    for (side,group),records in points.items():
        require(len(records)==(192 if group=='total' else 96 if group in a.sg.FAMILIES else 64),'Stratum denominator')
        change = Counter()
        for j,x,y in records:
            if x==1:
                change[j] -= 1
            if y==1:
                change[j] += 1
        name = ('draw','win','loss')
        stats.setdefault(side,{})[group] = dict(n=len(records),wins=sum(change.values()),
           net=sum(y for j,x,y in records)-sum(x for j,x,y in records),
           transitions=Counter(name[x]+'>'+name[y] for _,x,y in records),
           changed_graphs=len({j for j,x,y in records if x!=y}),
           gained=sum(x>0 for x in change.values()),lost=sum(x<0 for x in change.values()))
    for side in ('runners','seekers'):
        history = src['roles'][side][-1]
        gates[side+'_history'] = stats[side][history]['wins']>=0
        gates[side+'_success'] = stats[side]['total']['wins']>0
        gates[side+'_net'] = stats[side]['total']['net']>=0
    rng = Random(74030)
    totals = sorted(sum(wins[rng.randint(start,start+15)] for start in (0,16) for _ in range(16)) for _ in range(4000))
    interval = [totals[i]/384 for i in (99,3899)]
    gates['interval'] = totals[99]>0
    expected.update(win_interval=interval,win_blocks=wins,win_delta=sum(wins)/384,strata=stats,gates=gates,
                    support=all(gates.values()))
    require(encode(expected)==(folder/'report.json').read_bytes(),'Victory, net or pairing mismatch')
    if not plan['fixture']:
        require(log_rows(folder/'opened-test.jsonl')==[[g['name'],g['signature']] for g in plan['test']],'Test ledger')
    for name,base in tables.items():
        if name=='retired' and not plan['fixture']:
            base = l.extend(l.extend(base,plan['dev']),plan['test'])
        require(read(folder/(name+'.json'))==base,'Ledger changed')
    return dict(files=a.hashes(folder),train_actions=proof['actions'],test_actions=actions)


def match(dest,proofs):
    require(len(proofs)==2 and proofs[0]==proofs[1],'Independent proofs differ')
    first,second = dest/'main',dest/'replay'
    require({f.name for f in first.iterdir()}=={f.name for f in second.iterdir()} and
            all(f.read_bytes()==(second/f.name).read_bytes() for f in first.iterdir()),'Bytes differ')
    return proofs[0]


def verify_bundle(dest,seal,plan,tables):
    proofs = []
    for t in ('main','replay'):
        folder = dest/t
        proof = check_fit(plan,folder)
        require(read(folder/'training-audit.json')==proof,'Training evidence differs')
        if proof['models']=='no-signal':
            require(read(dest/'stop.json')==dict(reason='no-signal',track=t,seal=seal)
                    and not (folder/'test.jsonl').exists(),'Bad no-signal stop')
            return 'no-signal'
        proofs.append(check_test(plan,tables,folder,proof))
    rec = dict(seal=seal,plan=sha(plan),proof=match(dest,proofs))
    require(read(dest/'receipt.json')==rec,'Receipt differs')
    return sha(rec)
