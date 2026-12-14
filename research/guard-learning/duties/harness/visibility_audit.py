"""Read recorded paths and verify the normal equations, cache, reports and visibility transitions."""
from collections import Counter, defaultdict
from fractions import Fraction as F
from math import fsum,isfinite
from random import Random
from harness import horizon_audit as prev,visibility as v
from harness.horizon import (a,duel,l,old,pre,sha,read,encode,require,Book,Panel,Slot,Column,Entry,
                             Evidence,SEEK,RUN)


def public(b,goal,u,left):
    d = b.distance[goal][u]
    neighbors = b.links[u]
    k = len(neighbors)
    return [1,left/12,d/12,k/(1+k),len([j for j in neighbors if b.distance[goal][j]<d])/k]


def estimate(model,z):
    val = fsum(q*r for q,r in zip(z,model['L']))
    return min(max(val,-1.),1.)


def directory(src,m):
    key = src['state']['pointers'][RUN]
    pred = src['predictor']
    require(key==src['I']==m['incumbent'] and sha(pred)==v.PREDICTOR==m['predictor'] and
            m['api']=='room-duel/1:invisible-value/1','Execution')
    return [[name,k,c] for _,name,k,c in prev.directory(src,pred) if name in ('M','I')]+[
        [n,sha([sha(m),n]),sha([m['api'],n,key,sha(pred),m[n]])] for n in ('L','K')]


def results(ys):
    c = Counter(ys)
    return dict(escape=c[1],intercept=c[-1],draw=c[0])


def fitting(folder,src,plan):
    bygame = defaultdict(list)
    for index,(graph,foe,stream,game) in enumerate(src['logs']):
        g = src['train'][index//4]
        b = a.sg.board(g['n'],g['edges'])
        start, = g['starts']
        outcome,path = game
        role = pre.terminal(b.links,start,path)
        y = {'runners':1,'seekers':-1,'draw':0}[role]
        require(outcome==-y and graph==g['name'] and foe==src['roles'][(index//2)%2]
                and stream==g['streams'][index%2],'Training label')
        visible = [b.distance[u][s]<3 for s,u in path[:-1]]
        for r,yes in enumerate(visible):
            if yes:
                continue
            kind = ('opening' if not r else 'lost' if visible[r-1] else
                    'after' if any(visible[:r]) else 'still')
            bygame[index+1].append([index+1,r+1,kind,public(b,start[2],path[r][1],12-r),y])
    rows = [z+[1/(len(bygame)*len(batch))] for batch in bygame.values() for z in batch]
    m = read(folder/'model.json')
    require(encode(rows)==(folder/'samples.json').read_bytes() and m['samples']==sha(rows) and
            m['source']==sha(src) and m['plan']==sha(plan) and len(m['L'])==5 and
            all(map(isfinite,m['L'])),'Invisible sample or fit metadata')
    def stats(kinds):
        subset = [z for z in rows if z[2] in kinds]
        games = {z[0]:z[4] for z in subset}
        return dict(graphs=len({(i-1)//4 for i in games}),games=len(games),ticks=len(subset),
                    weight=fsum(z[-1] for z in subset),**results(games.values()))
    coverage = {key:stats([key]) for key in ('opening','still','after','lost')}
    coverage.update(seen=stats(['lost','after']),unseen=stats(['opening','still']),all=stats(coverage))
    tot = coverage['all']
    if not plan['literal']:
        require(tot==dict(graphs=27,games=106,ticks=207,weight=1.,escape=66,intercept=28,draw=12)
                and [coverage['lost'][k] for k in ('graphs','games','ticks','escape')]==[7,13,15,0],'Coverage')
    # Differentiate the objective over the original rational features, without fitting again.
    root = [F.from_float(z) for z in m['L']]
    residual = [F(0)]+[c/100 for c in root[1:]]
    for i,t,k,z,y,w in rows:
        row = [F(u).limit_denominator(100000) for u in z]
        error = (sum(c*u for c,u in zip(root,row))-y)/(len(bygame)*len(bygame[i]))
        for j,val in enumerate(row):
            residual[j] += val*error
    # Eliminate intercept by centering. The slope block has eigenvalues >= 0.01.
    # ||mean(x)|| <= 4 on these graphs, so this also bounds the intercept error.
    r = [float(abs(e)) for e in residual]
    bound = r[0]+400*(sum(r[1:])+4*r[0])
    k = (tot['escape']-tot['intercept'])/tot['games']
    require(abs(m['K']-k)<1e-14 and bound<1e-9 and
            all(fsum(x*x for x in z[3][1:])<=16 for z in rows),'K or slope certificate')
    return dict(coverage=coverage,directory=directory(src,m),model=sha(m),residual=r,error_bound=bound,
                objective=fsum(w*(fsum(a*b for a,b in zip(z,m['L']))-y)**2 for _,_,_,z,y,w in rows)
                            +.01*fsum(c*c for c in m['L'][1:]))


def oracle(book,data):
    pairs,_ = pre.adjudicated(book,data)
    ids = list(data.graphs)
    require(len(ids)==32 and len(pairs)==192 and {slot.side for slot in pairs}=={RUN},'Panel size')
    out = {}
    for t,ref in ((book.first,book.second),(book.first,book.reference),(book.second,book.reference)):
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
        out[t+'-'+ref] = dict(scores=scores,strata=moves,blocks=q,wins=w,interval=pre.ci(tuple(q),192,82030),
                              win_ci=pre.ci(tuple(w),192,82030))
    return out


def reverse(b,goal,theta,m,records,cost):
    table,needed = {},set()
    for t,s,u,qs,values in reversed(records):
        key = t,s,u
        require(key not in table and 1<=t<=12 and 0<b.distance[s][u]<=2 and u!=goal,'Memo key')
        p = prev.distribution(theta,prev.features(b,goal,s,u))
        rows = []
        for i in b.links[u]:
            parts = []
            for j,prob in zip(b.links[s],p):
                cost['computed'] += 1
                require(cost['computed']<=8_000_000,'Audit cap')
                if j==i or (u==j and s==i):
                    name,w = ('meet' if j==i else 'swap'),[-1]*3
                elif i==goal:
                    name,w = 'escape',[1]*3
                elif t==12:
                    name,w = 'timeout',[0]*3
                elif b.distance[i][j]>=3:
                    name,w = 'hidden',[0,m['K'],estimate(m,public(b,goal,i,12-t))]
                else:
                    name = 'next'
                    needed.add((t+1,j,i))
                    w = table[t+1,j,i][1]
                cost[name] += 1
                parts.append([prob*r for r in w])
            rows.append(list(map(fsum,zip(*parts))))
        cols = list(map(list,zip(*rows)))
        require(cols==qs and list(map(max,cols))==values,'Wrong expectation or maximum')
        table[key] = cols,values
        cost['states'] += 1
        cost['unique'] += len(b.links[u])*len(b.links[s])
    return table,needed


def visibility(records,roles):
    def stats(group,tag):
        batch = [z for z in records if tag==z['arm'] and group in ('total',z['family'],z['opponent'])]
        n = len(batch)
        d = dict(graphs=len({z['graph'] for z in batch}),games=n,**results(z['label'] for z in batch))
        if tag=='I':
            d['true'] = sum(z['label'] for z in batch)/n if n else None
            d['estimates'] = {k:dict(mean=fsum(z[k] for z in batch)/n,
                bias=fsum(z[k]-z['label'] for z in batch)/n,
                mse=fsum((z[k]-z['label'])**2 for z in batch)/n) if n else None for k in ('zero','K','L')}
        return d
    return {tag:{g:stats(g,tag) for g in ('total',*a.sg.FAMILIES,*roles)} for tag in 'IMKL'}


def test(folder,src,plan,m):
    roster = directory(src,m)
    columns = {tag:Column(tag,k,c) for tag,k,c in roster}
    base = l.policy(src['state'],RUN,src['I'])
    games = old.log_rows(folder/'games.jsonl')
    logs = {(g,f,z,tag):(k,row) for g,f,z,tag,k,row in games}
    require(len(logs)==len(games)==768,'Test duplicates or omissions')
    rows,graphs,cost,events = [],{},Counter(),[]
    actions = 0
    with (folder/'values.jsonl').open('rb') as f:
        for g in plan['test']:
            name,raw = v.json.loads(f.readline())
            require(name==g['name'],'Cache identity')
            graphs[name] = g
            b = a.sg.board(g['n'],g['edges'])
            start, = g['starts']
            table,needed = reverse(b,start[2],src['predictor']['fit']['theta'],m,raw,cost)
            for foe in src['roles']:
                opponent = l.policy(src['state'],SEEK,foe)
                for stream in g['streams']:
                    slot = Slot(RUN,g['family'],name,tuple(start),stream,foe)
                    entries = {}
                    for tag,col in columns.items():
                        identity,game = logs[name,foe,stream,tag]
                        require(identity==col.source,'Policy mixup')
                        raw_score,path = game
                        winner = pre.terminal(b.links,start,path)
                        require(raw_score=={'seekers':1,'runners':-1,'draw':0}[winner]
                                ==a.gen.NET[duel.referee(b,tuple(start),path)],'Terminal')
                        left,right = Random(stream+'/s'),Random(stream+'/r')
                        sh,rh = (),()
                        first = None
                        for t,((s,u),(j,i)) in enumerate(zip(path,path[1:]),1):
                            actions += 2
                            sh,rh = sh+(s,),rh+(u,)
                            sv,rv = duel.observe(b,sh,u,start[2]),duel.observe(b,rh,s,start[2])
                            their,mine = left.random(),right.random()
                            move = base.choose(b,rv,mine)
                            if tag!='I' and rv.visible is not None:
                                needed.add((t,s,u))
                                q = table[t,s,u][0]['MKL'.index(tag)]
                                tied = [z for z,val in zip(rv.legal,q) if abs(val-max(q))<=1e-12]
                                if move not in tied:
                                    move = tied[int(len(tied)*mine)]
                            if not plan['literal']:
                                require((j,i)==(opponent.choose(b,sv,their),move),'Actual draw or move mismatch')
                            if first is None and t<len(path)-1 and rv.visible is not None and b.distance[i][j]>2:
                                first = t
                                e = dict(arm=tag,graph=name,family=g['family'],stream=stream,opponent=foe,
                                         turn=t,room=i,label=-raw_score)
                                if tag=='I':
                                    e.update(zero=0,K=m['K'],L=estimate(m,public(b,start[2],i,12-t)))
                                events.append(e)
                        flags = [b.distance[a1][a2]<=2 for a1,a2 in path[:-1]]
                        require(first==next((t for t in range(1,len(flags)) if flags[t-1] and not flags[t]),None),
                                'First nonterminal loss of sight')
                        entries[tag] = Entry(identity,col.content,str(len(rows))+tag,game)
                    rows.append((slot,entries))
            require(needed==set(table),'Missing or disconnected planning states')
        require(not f.readline(),'Unused table')
    result = {}
    for order in ('LMI','LKM'):
        panel = Panel(RUN,tuple(columns[k] for k in order),tuple(src['roles']))
        book = Book('contrasts',order[-1],order[0],order[1],(panel,),82030)
        ev = Evidence(graphs,tuple(s for s,_ in rows),tuple((s,tuple(z[k] for k in order)) for s,z in rows))
        block = oracle(book,ev)
        require(not result or result['L-M']==block['L-M'],'Overlap')
        result.update(block)
    require(encode(result)==(folder/'report.json').read_bytes() and
            encode(cost)==(folder/'enumeration.json').read_bytes(),'Arithmetic or accounting drift')
    checks = {}
    for pair in ('L-M','L-K','L-I'):
        v1 = result[pair]
        dif = {k:z['after']['net']-z['before']['net'] for k,z in v1['scores'].items()}
        checks[pair] = dict(interval=v1['interval'][0]>0,success=sum(v1['wins'])>=0,
                            families=all(dif[k]>=0 for k in a.sg.FAMILIES))
        if pair=='L-I':
            checks[pair]['opponents'] = all(dif[k]*10>=-64 for k in src['roles'])
    return dict(games=768,actions=actions,checks=checks,roster=roster,planning=cost,
                first_loss=events,coverage=visibility(events,src['roles']))
