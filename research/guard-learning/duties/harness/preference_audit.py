"""Check comparison source, sign, conditioning, fitted gradients and evaluation from raw paths."""
from collections import Counter,defaultdict
from fractions import Fraction
from itertools import combinations
from math import exp,fsum,isfinite,log
from random import Random

from harness import preference as m, imitation as im, imitation_audit as old
from harness.imitation import a,l,read,encode,sha,require,pre,Book,Panel,Column,Slot,Entry,Evidence


def reconstruct(data):
    graphs = {g['name']:g for g in data['dev']}
    boards = {n:a.sg.board(g['n'],g['edges']) for n,g in graphs.items()}
    result = {'seekers':[],'runners':[]}
    require(len(data['rows'])==len(data['jobs']),'Missing conditions')
    for idx,job in enumerate(data['jobs']):
        row = data['rows'][idx]
        s = job['side']
        seat = int(s=='runners')
        key = data['source']['roles'][s][job['seat']]
        require((idx,key,8)==(row['condition'],row['opponent'],len(row['games'])),'Mismatched records')
        board = boards[job['graph']]
        start = graphs[job['graph']]['starts'][job['opening']]
        paths,scores = [],[]
        for raw,path in row['games']:
            winner = pre.terminal(board.links,start,path)
            value = 0 if winner=='draw' else (1 if winner==s else -1)
            require(value==(-raw if seat else raw),'Wrong terminal sign')
            paths.append(path)
            scores.append(value)
        original = 1 in scores
        candidates = []
        for i,j in combinations(range(8),2):
            if scores[i]==scores[j] or (original and 1 not in (scores[i],scores[j])):
                continue
            if scores[j]>scores[i]:
                i,j = j,i
            require((scores[i]==1 and original) or (not original and (scores[i],scores[j])==(0,-1)),'Inclusion')
            high,low = paths[i],paths[j]
            t = next((t for t in range(1,min(len(high),len(low))) if high[t][seat]!=low[t][seat]),None)
            require(t and high[:t]==low[:t] and high[t][1-seat]==low[t][1-seat],'Common prefix or rival')
            def observe(path):
                return a.duel.observe(board,tuple(u[seat] for u in path[:t]),path[t-1][1-seat],start[2])
            obs = observe(high)
            require(obs==observe(low),'Different information')
            x,y = high[t][seat],low[t][seat]
            rows = old.visible_rows(board,obs,s)
            u,v = rows[obs.legal.index(x)],rows[obs.legal.index(y)]
            candidates.append([i,j,t,x,y,sha(high[:t]),[u[z]-v[z] for z in range(7)]])
        if candidates:
            result[s].append(dict(kind='V' if original else 'extra',condition=idx,pairs=sorted(candidates)))
    return result


def verify_fit(groups,trace):
    require(trace['conditions']==[[q['condition'],len(q['pairs'])] for q in groups],'Group weights')
    mass = Counter()
    for group in groups:
        w = Fraction(1,len(groups)*len(group['pairs']))
        for row in group['pairs']:
            mass[tuple(row[-1])] += w
    require(sum(mass.values())==1,'Total weight')
    r = 1/(.01+float(sum(w*sum(v*v for v in z) for z,w in mass.items()))/4)
    seq = trace['path']
    require(len(seq)==81 and seq[0]==[0.]*7 and len(trace['loss'])==80
            and abs(trace['rate']-r)<1e-12,'Rate or initialization')
    obs = [(x,float(w)) for x,w in mass.items()]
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
        require(len(nxt)==7 and all(map(isfinite,nxt)) and isfinite(trace['loss'][k]),'Nonfinite value')
        err = max(err,abs(value-trace['loss'][k]),max(abs(nxt[j]-theta[j]+r*grad[j]) for j in range(7)))
    require(err<2e-10,'Incorrect gradient or objective')
    return err


def check_fit(plan,data,folder):
    groups = reconstruct(data)
    require(encode(groups)==(folder/'pairs.json').read_bytes(),'Pair binding, first action or feature sign')
    coverage = read(folder/'coverage.json')
    directory,bank,errors = [],{},{}
    stop = False
    for s in ('runners','seekers'):
        src = data['parents'][s]
        k,model = src['key'],src['model']
        require(k==sha(model)==plan['parents'][s] and model['side']==s and model['method']=='W','Bad parent')
        directory.append([s,'P',k,sha([s,im.API,model['theta']])])
        bank[k] = model
        for arm in ('extra','V','D'):
            subset = [row for row in groups[s] if arm=='D' or row['kind']==arm]
            require(m.coverage(subset)==coverage[s][arm],'Coverage changed')
            stop |= not any(any(p[-1]) for q in subset for p in q['pairs'])
            path = folder/(s+'-'+arm+'.json')
            if arm=='extra' or not path.exists():
                continue
            trace = read(path)
            require(trace['side']==s and trace['arm']==arm and trace['records']==data['records']
                    and trace['plan']==sha(plan) and trace['pairs']==sha(subset),'Wrong fitting provenance')
            errors[s+'-'+arm] = verify_fit(subset,trace)
            m0 = dict(api=im.API,side=s,method=arm,theta=trace['path'][-1],provenance=sha(trace))
            bank[sha(m0)] = m0
            directory.append([s,arm,sha(m0),sha([s,im.API,m0['theta']])])
    if stop:
        require(not errors and not (folder/'models.json').exists(),'Unsupported fit')
        return dict(plan=sha(plan),models='no-signal',files=m.manifest(folder))
    require(len(bank)==6 and encode(bank)==(folder/'models.json').read_bytes(),'Frozen identity')
    return dict(plan=sha(plan),models=sha(bank),files=m.manifest(folder),errors=errors,directory=directory)


def rates(cells,ref,target):
    blocks = {'success':[0]*32,'nonloss':[0]*32}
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
                blocks['success'][i] += success[i]
                blocks['nonloss'][i] += nonloss[i]
        strata.setdefault(side,{})[k] = dict(n=len(rows),wins=sum(success.values()),net=net,transitions=transitions,
            changed_graphs=len(changed),gained=sum(v>0 for v in success.values()),lost=sum(v<0 for v in success.values()),
            saved=sum(nonloss.values()),less_loss=sum(v>0 for v in nonloss.values()),more_loss=sum(v<0 for v in nonloss.values()))
    wins,saved = blocks['success'],blocks['nonloss']
    return dict(strata=strata,wins=wins,saved=saved,win_delta=sum(wins)/384,reduction=sum(saved)/384,
                win_ci=pre.ci(tuple(wins),384,76030),loss_reduction_ci=pre.ci(tuple(saved),384,76030))


def check_test(plan,data,folder,proof):
    src,bank = data['source'],read(folder/'models.json')
    require(sha(bank)==proof['models'] and proof['files']==m.manifest(folder),'Modified evidence')
    roles = {(s,tag):(key,c) for s,tag,key,c in proof['directory']}
    require(len(roles)==6,'Missing identity')
    actors,panels = {},[]
    tags = ('P','V','D')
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
    expected = pre.independent(Book('contrasts','P','D','V',tuple(panels),76030),
                               Evidence(graphs,tuple(s for s,_ in rows),tuple(rows)))
    expected['effects'] = {k:rates(cells,k[2],k[0]) for k in ('D-P','V-P','D-V')}
    main = expected['effects']['D-V']
    gates = {'interval':main['loss_reduction_ci'][0]>0}
    for s in ('runners','seekers'):
        summary = expected['contrasts']['D-V']['sides'][s]['scores']
        prior,new = summary['total']['before'],summary['total']['after']
        gates[s+'_loss'] = new['losses']<=prior['losses']
        gates[s+'_win'] = new['wins']>=prior['wins']
        gates[s+'_history'] = summary[src['roles'][s][2]]['delta']>=0
    expected.update(gates=gates,support=all(gates.values()))
    require(encode(expected)==(folder/'report.json').read_bytes(),'Rate, net, pairing or verdict mismatch')
    if not plan['fixture']:
        require(old.log_rows(folder/'opened.jsonl')==[[x['name'],x['signature']] for x in plan['test']],'Test ledger')
    for name,base in data['ledgers'].items():
        if name=='retired' and not plan['fixture']:
            base = l.extend(base,plan['test'])
        require(read(folder/(name+'.json'))==base,'Ledger changed')
    return dict(files=a.hashes(folder),actions=actions)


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
