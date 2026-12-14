"""Independent visible labels, fit arithmetic, reverse induction and runner scoring."""
from collections import Counter,defaultdict
from math import exp,fsum,log,isfinite
from random import Random
from harness import horizon as x
from harness.horizon import (a,duel,l,r,old,pre,sha,read,encode,digest,require,Book,Panel,Slot,Column,Entry,
                             Evidence,SEEK,RUN)


def distribution(w,rows):
    logits = [fsum(u*v for u,v in zip(w,z)) for z in rows]
    e = [exp(z-max(logits)) for z in logits]
    return [v/fsum(e) for v in e]


def features(b,goal,s,u):
    return tuple((b.distance[u][j],b.distance[goal][j],len(b.links[j]),int(u==j)) for j in b.links[s])


def labels(b,goal,trace):
    for t in range(1,len(trace)):
        s,u = trace[t-1]
        if b.distance[u][s]<=2:
            yield t,features(b,goal,s,u),b.links[s].index(trace[t][0])


def loss(rows,theta):
    return dict(visible=len(rows),choices=sum(len(z)>1 for z,_ in rows),
        model=fsum(-log(distribution(theta,z)[y]) for z,y in rows)/len(rows) if rows else None,
        uniform=fsum(log(len(z)) for z,_ in rows)/len(rows) if rows else None)


def arithmetic(rows,fit,stored):
    counts = Counter(rows)
    n = len(rows)
    smooth = fsum(c*sum((max(d)-min(d))**2 for d in zip(*z))/4 for (z,y),c in counts.items())
    step = 1/(smooth/n+.01)
    require(fit['step']==step and fit['examples']==sha(rows) and len(fit['objective'])==81,'Fit parameters')
    path = [[0.]*4] if stored is None else stored
    require(path[0]==[0.]*4,'Initialization')
    for it in range(81):
        w = path[it]
        losses,grad = [],[[] for _ in range(4)]
        for (z,y),c in counts.items():
            p = distribution(w,z)
            losses.append(-c*log(p[y]))
            for j in range(4):
                grad[j].append(c*(fsum(prob*row[j] for prob,row in zip(p,z))-z[y][j]))
        obj = fsum(losses)/n+.005*fsum(u*u for u in w)
        require(isfinite(obj) and obj==fit['objective'][it],'Objective')
        if it<80:
            updated = [v-step*(fsum(g)/n+.01*v) for v,g in zip(w,grad)]
            if stored is None:
                path.append(updated)
            require(path[it+1]==updated,'Gradient certificate')
    require(len(path)==81 and path[-1]==fit['theta'],'Final parameters')
    return path


def directory(src,model):
    ptr = src['state']['pointers'][RUN]
    m = src['state']['models'][RUN][ptr]
    require(sha(m)==ptr==model['incumbent'] and model['api']=='room-duel/1:visible-tail/1' and
            m['weights'][2]==0 and src['roles']==r.h.opponents(src['state'],RUN)[0],'Incumbent or seats')
    return [[RUN,'I',ptr,sha([RUN,'room-duel/1',m['weights']])]]+[
        [RUN,k,sha([sha(model),k]),sha([model['api'],k,ptr,model['fit']['theta']])] for k in ('M','R')]


def train(folder,src,plan,stored=None):
    logs = old.log_rows(folder/'games.jsonl')
    base = l.policy(src['state'],RUN,src['I'])
    refs,rows,covered = [],[],set()
    actions = 0
    n = 0
    for g in plan['train']:
        b = a.sg.board(g['n'],g['edges'])
        start, = g['starts']
        for key in src['roles'][:2]:
            actor = l.policy(src['state'],SEEK,key)
            for stream in g['streams']:
                name,foe,seed,game = logs[n]
                n += 1
                require((name,foe,seed)==(g['name'],key,stream),'Training slot')
                actions += old.audit_game(game,b,start,RUN,base,actor,seed,plan['literal'])[1]
                for t,z,y in labels(b,start[2],game[1]):
                    refs.append([n,t,z,y])
                    rows.append((z,y))
                    covered.add(name)
    count = sum(len(z)>1 for z,y in rows)
    require(len(logs)==n==128 and encode(refs)==(folder/'visible.json').read_bytes() and
            read(folder/'counts.json')==dict(graphs=len(covered),visible=len(rows),choices=count),'Labels')
    if not count:
        require(not (folder/'model.json').exists(),'No useful sample')
        return dict(games=n,actions=actions,model=None)
    m = read(folder/'model.json')
    require(m['samples']==sha(refs) and m['plan']==sha(plan) and
            m['training']==digest((folder/'games.jsonl').read_bytes()),'Fit source')
    path = arithmetic(rows,m['fit'],stored)
    return dict(games=n,actions=actions,model=sha(m),directory=directory(src,m),weights=path,
                loss=loss(rows,path[-1]),graphs=len(covered))


def oracle(book,data):
    pairs,_ = pre.adjudicated(book,data)
    ids = list(data.graphs)
    require(len(ids)==32 and len(pairs)==192 and {slot.side for slot in pairs}=={RUN},'Panel size')
    out = {}
    for label in ('M-R','M-I','R-I'):
        t,ref = label[0],label[2]
        bins = defaultdict(list)
        wins,points = Counter(),Counter()
        for slot,z in pairs.items():
            before,after = z[ref],z[t]
            for k in ('total',slot.family,slot.opponent):
                bins[k].append((before,after))
            wins[slot.graph] += (after[0]>0)-(before[0]>0)
            points[slot.graph] += after[0]-before[0]
        scores,moves = {},{}
        outcome = ('draw','win','loss')
        for k,group in bins.items():
            n = len(group)
            require(n==(192 if k=='total' else 96 if k in a.sg.FAMILIES else 64),'Group size')
            def count(i):
                c = Counter(z[i][0] for z in group)
                return dict(wins=c[1],losses=c[-1],draws=c[0],net=c[1]-c[-1],success=c[1]/n)
            x,y = count(0),count(1)
            scores[k] = dict(before=x,after=y,changed=sum(u[1]!=v[1] for u,v in group),
                    outcomes=sum(u[0]!=v[0] for u,v in group),delta=(y['net']-x['net'])/n,
                    success_delta=(y['wins']-x['wins'])/n)
            moves[k] = Counter(outcome[u[0]]+'>'+outcome[v[0]] for u,v in group)
        w,q = [wins[k] for k in ids],[points[k] for k in ids]
        out[label] = dict(scores=scores,strata=moves,blocks=q,wins=w,interval=pre.ci(tuple(q),192,81030),
                          win_ci=pre.ci(tuple(w),192,81030))
    return out


def reverse(b,goal,theta,weights,records,cost):
    table,needed = {},set()
    for t,s,u,qr,qm,vr,vm in reversed(records):
        key = (t,s,u)
        require(key not in table and 1<=t<=12 and 0<b.distance[u][s]<=2 and u!=goal,'Cache key')
        actual = (qr,qm,vr,vm)
        p = distribution(theta,features(b,goal,s,u))
        choices = b.links[u]
        R,M = [],[]
        for i in choices:
            left,right = [],[]
            for j,prob in zip(b.links[s],p):
                cost['computed'] += 1
                require(cost['computed']<=8_000_000,'Audit cap')
                if j==i or (u==j and s==i):
                    name = 'meet' if j==i else 'swap'
                    z = w = -1
                elif i==goal:
                    name,z,w = 'escape',1,1
                elif t==12 or b.distance[i][j]>2:
                    name = 'timeout' if t==12 else 'hidden'
                    z = w = 0
                else:
                    name = 'next'
                    needed.add((t+1,j,i))
                    z,w = table[t+1,j,i][2:]
                cost[name] += 1
                left.append(z*prob)
                right.append(w*prob)
            R.append(fsum(left))
            M.append(fsum(right))
        v = duel.View((u,),choices,goal,s)
        costs = [sum(w*f for w,f in zip(weights,z)) for z in old.visible_rows(b,v,RUN)]
        ties = [R[i] for i,c in enumerate(costs) if c==min(costs)]
        predicted = (R,M,fsum(ties)/len(ties),max(M))
        require(predicted==actual,'Backward induction mismatch')
        table[key] = predicted
        cost['states'] += 1
        cost['unique'] += len(choices)*len(b.links[s])
    return table,needed


def test(folder,src,plan,model):
    roster = directory(src,model)
    panel = Panel(RUN,tuple(Column(name,k,c) for _,name,k,c in roster),tuple(src['roles']))
    book = Book('contrasts','I','M','R',(panel,),81030)
    theta = model['fit']['theta']
    weights = src['state']['models'][RUN][src['I']]['weights']
    base = l.policy(src['state'],RUN,src['I'])
    games = old.log_rows(folder/'games.jsonl')
    logs = {(g,f,z,tag):(k,row) for g,f,z,tag,k,row in games}
    require(len(logs)==len(games)==576,'Test duplicates or omissions')
    rows,graphs,cost,diag = [],{},Counter(),defaultdict(Counter)
    held = defaultdict(list)
    actions = 0
    with (folder/'values.jsonl').open('rb') as f:
        for g in plan['test']:
            name,raw = x.json.loads(f.readline())
            require(name==g['name'],'Cache identity')
            graphs[name] = g
            b = a.sg.board(g['n'],g['edges'])
            start, = g['starts']
            table,needed = reverse(b,start[2],theta,weights,raw,cost)
            for foe in src['roles']:
                opponent = l.policy(src['state'],SEEK,foe)
                for stream in g['streams']:
                    slot = Slot(RUN,g['family'],name,tuple(start),stream,foe)
                    entries = []
                    for col in panel.columns:
                        tag = col.name
                        identity,game = logs[name,foe,stream,tag]
                        require(identity==col.source,'Policy mixup')
                        raw_score,path = game
                        winner = pre.terminal(b.links,start,path)
                        require(raw_score=={'seekers':1,'runners':-1,'draw':0}[winner]
                                ==a.gen.NET[duel.referee(b,tuple(start),path)],'Terminal')
                        if tag=='I':
                            for t,z,y in labels(b,start[2],path):
                                for group in ('total',foe,g['family']):
                                    held[group].append((z,y))
                        left,right = Random(stream+'/s'),Random(stream+'/r')
                        sh,rh = (),()
                        changed = False
                        hidden = False
                        for t,((s,u),(j,i)) in enumerate(zip(path,path[1:]),1):
                            actions += 2
                            sh,rh = sh+(s,),rh+(u,)
                            sv,rv = duel.observe(b,sh,u,start[2]),duel.observe(b,rh,s,start[2])
                            their,mine = left.random(),right.random()
                            orig = base.choose(b,rv,mine)
                            move = orig
                            if tag!='I' and rv.visible is not None:
                                needed.add((t,s,u))
                                q = table[t,s,u][0 if tag=='R' else 1]
                                tied = [v for v,val in zip(rv.legal,q) if abs(val-max(q))<=1e-12]
                                if orig not in tied:
                                    move = tied[int(len(tied)*mine)]
                                diag[tag]['visible'] += 1
                                diag[tag]['revisible'] += int(hidden)
                            if not plan['literal']:
                                require((j,i)==(opponent.choose(b,sv,their),move),'Actual draw or move mismatch')
                            hidden = rv.visible is None
                            diag[tag]['hidden'] += int(hidden)
                            diag[tag]['deviations'] += int(i!=orig)
                            changed |= i!=orig
                        diag[tag]['changed_games'] += int(changed)
                        entries.append(Entry(identity,col.content,str(len(rows))+tag,game))
                    rows.append((slot,tuple(entries)))
            require(needed==set(table),'Missing or disconnected planning states')
        require(not f.readline(),'Unused table')
    result = oracle(book,Evidence(graphs,tuple(s for s,_ in rows),tuple(rows)))
    require(encode(result)==(folder/'report.json').read_bytes() and
            encode(cost)==(folder/'enumeration.json').read_bytes(),'Arithmetic or accounting drift')
    if not plan['literal']:
        for tag in ('M','R'):
            require(diag[tag]['changed_games']==result[tag+'-I']['scores']['total']['changed'],'Deviation count')
    checks = {}
    for pair in ('M-R','M-I'):
        v = result[pair]
        dif = {k:m['after']['net']-m['before']['net'] for k,m in v['scores'].items()}
        checks[pair] = dict(interval=v['interval'][0]>0,success=sum(v['wins'])>=0,
                            families=all(dif[k]>=0 for k in a.sg.FAMILIES))
        if pair=='M-I':
            checks[pair]['opponents'] = all(dif[k]*10>=-64 for k in src['roles'])
    return dict(games=576,actions=actions,checks=checks,roster=roster,planning=cost,diag=diag,
                losses={k:loss(v,theta) for k,v in held.items()})
