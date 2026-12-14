"""Recompute branch identities, both action streams, soft targets and paired decisions from records."""
from collections import Counter,defaultdict
from fractions import Fraction
from math import exp,isfinite,log
from random import Random

from harness import unified_suffix as u
from harness.unified_suffix import a,l,read,encode,sha,digest,require,pre,im,old,pa,Book,Panel,Column,Slot,Entry,Evidence


def check_branches(folder,plan,data):
    logs = old.log_rows(folder/'branches.jsonl')
    require(len(logs)==981 if not plan['fixture'] else 0<len(logs)<981,'Branch count')
    graphs = {g['name']:g for g in data['dev']}
    boards = {n:a.sg.board(g['n'],g['edges']) for n,g in graphs.items()}
    parents = {s:old.greedy(s,p['model']['theta']) for s,p in data['parents'].items()}
    cache = {}
    actions = 0
    for idx,row in enumerate(logs):
        n,prefix,move = row['key']
        key = (n,tuple(map(tuple,prefix)),move)
        require(key not in cache,'Duplicate branch')
        job = data['jobs'][n]
        s,b = job['side'],boards[job['graph']]
        start = graphs[job['graph']]['starts'][job['opening']]
        k,p = len(prefix),int(s=='runners')
        path = row['game'][1]
        require(path[:k]==prefix and len(path)>k and path[k][p]==move,'Wrong branch path')
        def choose(board,obs,draw):
            turn = len(obs.trail)
            if turn<k:
                return prefix[turn][p]
            if turn==k:
                return move
            return parents[s].choose(board,obs,draw)
        if plan['fixture']:
            script = [3,7] if p else [5,9]
            opponent = a.duel.Policy('fixture',lambda b,v,r:script[len(v.trail)-1])
        else:
            rival = data['source']['roles'][s][job['seat']]
            require(rival==data['rows'][n]['opponent'],'Wrong original opponent')
            opponent = l.policy(data['source'],'seekers' if p else 'runners',rival)
        y,count = old.audit_game(row['game'],b,start,s,a.duel.Policy('independent',choose),opponent,job['stream'],False)
        actions += count
        cache[key] = (idx,y,path[k])
    groups = pa.reconstruct(data)
    require(groups==data['groups'],'Original preference mismatch')
    used,labels = set(),{}
    for s,items in groups.items():
        p = int(s=='runners')
        labels[s] = []
        for group in items:
            n = group['condition']
            games = data['rows'][n]['games']
            targets = []
            for i,j,t,x,y,_,_ in group['pairs']:
                pair = []
                for sample,action in ((i,x),(j,y)):
                    path = games[sample][1]
                    key = (n,tuple(map(tuple,path[:t])),action)
                    require(key in cache and path[t][p]==action,'Cache miss')
                    index,value,joint = cache[key]
                    require(path[t]==joint,'Opponent action drift at divergence')
                    used.add(index)
                    pair.append((index,value))
                (left,lval),(right,rval) = pair
                require(left!=right,'Branch alias')
                targets.append([left,right,.5 if lval==rval else int(lval>rval)])
            labels[s].append(dict(condition=n,items=targets))
    require(used==set(range(len(logs))) and encode(labels)==(folder/'labels.json').read_bytes(),'Branch reference or sign')
    return labels,actions


def gradients(groups,labels,trace):
    # Independently decompose each tie into two opposite, half-mass hard preferences.
    require(trace['conditions']==[[g['condition'],len(g['pairs'])] for g in groups],'Wrong conditions')
    mass = Counter()
    for group,rel in zip(groups,labels):
        require(len(group['pairs'])==len(rel['items']),'Missing target')
        unit = Fraction(1,len(groups)*len(group['pairs']))
        for item,target in zip(group['pairs'],rel['items']):
            z = tuple(item[-1])
            y = Fraction(target[-1])
            mass[z] += unit*y
            mass[tuple(-q for q in z)] += unit*(1-y)
    require(sum(mass.values())==1,'Pair weights')
    r = 1/(.01+float(sum(w*sum(v*v for v in z) for z,w in mass.items()))/4)
    seq = trace['path']
    require(len(seq)==81 and seq[0]==[0.]*7 and len(trace['loss'])==80
            and abs(trace['rate']-r)<1e-12,'Rate or initialization')
    obs = [(x,float(w)) for x,w in mass.items() if w]
    err = 0.
    for k,theta in enumerate(seq[:-1]):
        value = .005*sum(t*t for t in theta)
        grad = [.01*t for t in theta]
        for x,w in obs:
            margin = sum(x[j]*theta[j] for j in range(7))
            top = max(0.,-margin)
            other = exp(-margin-top)
            total = exp(-top)+other
            value += w*(log(total)+top)
            for j in range(7):
                grad[j] -= w*other/total*x[j]
        nxt = seq[k+1]
        require(len(nxt)==7 and all(map(isfinite,nxt)) and isfinite(trace['loss'][k]),'Nonfinite update')
        err = max(err,abs(value-trace['loss'][k]),max(abs(nxt[j]-theta[j]+r*grad[j]) for j in range(7)))
    require(err<2e-10,'Soft-label gradient disagreement')
    return err


def check_fit(plan,data,folder):
    labels,actions = check_branches(folder,plan,data)
    counts = {s:Counter(t for row in records for i,j,t in row['items']) for s,records in labels.items()}
    if any(v[0]+v[1]==0 for v in counts.values()) or sum(v[.5]+v[0] for v in counts.values())==0:
        require(not (folder/'models.json').exists() and not (folder/'test.jsonl').exists(),'Stop required')
        return dict(plan=sha(plan),actions=actions,models='no-signal',files=u.manifest(folder))
    directory,bank,errors = [],data['bank'].copy(),{}
    for s in ('runners','seekers'):
        trace = read(folder/(s+'-C.json'))
        require(trace['side']==s and trace['plan']==sha(plan) and trace['source']==u.SOURCE
                and trace['pairs']==sha(data['groups'][s]) and trace['labels']==sha(labels[s])
                and trace['parent']==data['parents'][s]['key']
                and trace['branches']==digest((folder/'branches.jsonl').read_bytes()),'Wrong fitting provenance')
        errors[s] = gradients(data['groups'][s],labels[s],trace)
        model = dict(api=im.API,side=s,method='C',theta=trace['path'][-1],provenance=sha(trace))
        bank[sha(model)] = model
        for tag in ('C','D','V'):
            (k,v), = [(k,v) for k,v in bank.items() if v['side']==s and v['method']==tag]
            require(sha(v)==k and v['api']==im.API,'Invalid deployment')
            directory.append([s,tag,k,sha([s,im.API,v['theta']])])
    require(len(bank)==8 and encode(bank)==(folder/'models.json').read_bytes(),'Frozen identity')
    return dict(plan=sha(plan),models=sha(bank),files=u.manifest(folder),errors=errors,directory=directory,actions=actions)


def rates(cells,ref,target):
    wins = [0]*32
    strata = {}
    for (side,k),rows in cells.items():
        require(len(rows)==(192 if k=='total' else 96 if k in a.sg.FAMILIES else 64),'Stratum size')
        transitions,success,nonloss = Counter(),Counter(),Counter()
        changed = set()
        name = ('draw','win','loss')
        net = 0
        for i,points in rows:
            x,y = points[ref],points[target]
            net += y-x
            success[i] += (y>0)-(x>0)
            nonloss[i] += (y>=0)-(x>=0)
            transitions[name[x]+'>'+name[y]] += 1
            if x!=y:
                changed.add(i)
        if k=='total':
            for i in range(32):
                wins[i] += success[i]
        strata.setdefault(side,{})[k] = dict(n=len(rows),wins=sum(success.values()),net=net,transitions=transitions,
            changed_graphs=len(changed),gained=sum(v>0 for v in success.values()),lost=sum(v<0 for v in success.values()),
            saved=sum(nonloss.values()),less_loss=sum(v>0 for v in nonloss.values()),more_loss=sum(v<0 for v in nonloss.values()))
    rng = Random(77030)
    ordered = sorted(sum(wins[rng.randint(base,base+15)] for base in (0,16) for _ in range(16)) for _ in range(4000))
    return dict(strata=strata,wins=wins,win_delta=sum(wins)/384,win_ci=[ordered[i]/384 for i in (99,3899)])


def check_test(plan,data,folder,proof):
    src,bank = data['source'],read(folder/'models.json')
    require(sha(bank)==proof['models'] and proof['files']==u.manifest(folder),'Modified evidence')
    roles = {(s,tag):(key,c) for s,tag,key,c in proof['directory']}
    require(len(roles)==6,'Missing identity')
    actors,panels = {},[]
    tags = ('V','D','C')
    for s in ('runners','seekers'):
        columns = []
        for tag in tags:
            k,c = roles[s,tag]
            actors[s,tag] = old.greedy(s,bank[k]['theta'])
            columns.append(Column(tag,k,c))
        panels.append(Panel(s,tuple(columns),tuple(src['roles'][s])))
    raw = old.log_rows(folder/'test.jsonl')
    index = {(t['graph'],t['side'],t['stream'],t['opponent'],t['tag']):t for t in raw}
    require(len(index)==len(raw)==1152,'Missing or duplicate test row')
    rows,graphs,cells = [],{},defaultdict(list)
    actions = 0
    for j,x in enumerate(plan['test']):
        graphs[x['name']] = x
        board = a.sg.board(x['n'],x['edges'])
        start, = x['starts']
        for s,foe in [('runners','seekers'),('seekers','runners')]:
            for key in src['roles'][s]:
                other = l.policy(src,foe,key)
                for stream in x['streams']:
                    slot = Slot(s,x['family'],x['name'],tuple(start),stream,key)
                    points,entries = {},[]
                    for tag in tags:
                        t = index[x['name'],s,stream,key,tag]
                        model,c = roles[s,tag]
                        require(t['id']==model,'Wrong test identity')
                        points[tag],n = old.audit_game(t['game'],board,start,s,actors[s,tag],other,stream,plan['fixture'])
                        entries.append(Entry(model,c,f'{len(rows)}/{tag}',t['game']))
                        actions += n
                    rows.append((slot,tuple(entries)))
                    for k in ('total',key,x['family']):
                        cells[s,k].append((j,points))
    require(len(rows)==384,'Test denominator')
    expected = pre.independent(Book('contrasts','V','C','D',tuple(panels),77030),
                               Evidence(graphs,tuple(s for s,_ in rows),tuple(rows)))
    expected['effects'] = {k:rates(cells,k[2],k[0]) for k in ('C-D','C-V','D-V')}
    gates = {'interval':expected['effects']['C-D']['win_ci'][0]>0}
    loss_gap = 0
    for s in ('runners','seekers'):
        pair = expected['contrasts']['C-V']['sides'][s]['scores']['total']
        prior,new = pair['before'],pair['after']
        gates[s+'_loss'] = new['losses']<=prior['losses']
        gates[s+'_win'] = new['wins']>=prior['wins']
        loss_gap += new['losses']-prior['losses']
    gates['combined_loss'] = loss_gap<0
    expected.update(gates=gates,support=all(gates.values()))
    require(encode(expected)==(folder/'report.json').read_bytes(),'Rate, net, pairing or verdict mismatch')
    if not plan['fixture']:
        require(old.log_rows(folder/'opened.jsonl')==[[x['name'],x['signature']] for x in plan['test']],'Test ledger')
    for name,base in data['ledgers'].items():
        if name=='retired' and not plan['fixture']:
            base = l.extend(base,plan['test'])
        require(read(folder/(name+'.json'))==base,'Ledger changed')
    return dict(files=a.hashes(folder),actions=actions,branch_actions=proof['actions'])


def verify_bundle(dest,seal,plan,data):
    proofs = []
    for t in ('main','replay'):
        folder = dest/t
        proof = check_fit(plan,data,folder)
        require(read(folder/'fit-proof.json')==proof,'Training evidence differs')
        if proof['models']=='no-signal':
            require(read(dest/'stop.json')==dict(reason='no-signal',track=t,seal=seal)
                    and not (folder/'test.jsonl').exists(),'Bad no-signal stop')
            return 'no-signal'
        proofs.append(check_test(plan,data,folder,proof))
    rec = dict(seal=seal,plan=sha(plan),proof=old.match(dest,proofs))
    require(read(dest/'receipt.json')==rec,'Receipt differs')
    return sha(rec)
