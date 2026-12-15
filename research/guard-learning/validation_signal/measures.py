"""Read-only statistics for logged two-slot policies. No optimizer, rollout or new checkpoint."""
from collections import Counter
import math
from statistics import median

EPS = 2e-12
NEAR = 1e-6
SEATS = ('h0', 'h1')


def need(ok, why):
    if not ok:
        raise ValueError(why)


def mean(xs):
    xs = list(xs)
    return math.fsum(xs)/len(xs) if xs else None


def ratio(x, y):
    return x/y if y else None


def dot(a, b):
    return math.fsum(x*y for x,y in zip(a, b))


def linear(a, b):
    # Match 110 binary64 addition order even at an exact tie.
    val=0.
    for x,y in zip(a,b):
        val+=x*y
    return val


def norm(a):
    return math.sqrt(dot(a, a))


def combine(a, b):
    """Compare vectors on this one parameter update only."""
    x, y = norm(a), norm(b)
    resultant = norm([u+v for u,v in zip(a,b)])
    return dict(left=x, right=y, combined=resultant, cosine=ratio(dot(a,b), x*y),
                cancel=1-resultant/(x+y) if x+y else None)


def forward(model, rows):
    # No rank, ID or label as input.
    w = model['theta']
    h = [[math.tanh(linear(w[j:j+6],x)+w[j+6])
          for j in range(0,56,7)] for x in rows]
    scores = [linear(model['base'], x)+linear(w[56:], a) for x,a in zip(rows,h)]
    return scores, probabilities(scores), h


def probabilities(scores):
    mx=max(scores)
    mass=[math.exp(x-mx) for x in scores]
    z = math.fsum(mass)
    return [v/z for v in mass]


def log_gradient(model, rows, hidden, p, chosen):
    """Jacobian of selected score minus its expectation under the logged parent."""
    grad = [0.]*64
    for i in range(8):
        col = [h[i] for h in hidden]
        grad[56+i] = col[chosen]-dot(p,col)
        back = [(1-v*v)*model['theta'][56+i] for v in col]
        for j in range(7):
            c = [v*(r[j] if j<6 else 1.) for v,r in zip(back,rows)]
            grad[i*7+j] = c[chosen]-dot(p,c)
    return grad


def sample(p, u):
    need(0 < u < 1, 'uniform range')
    for j in range(len(p)-1):
        if math.fsum(p[:j+1]) > u:
            return j
    return len(p)-1


def entropy(p):
    return -math.fsum(x*math.log(x) for x in p)


def drift(s,p,t,q,draw):
    # Intersect corresponding inverse-CDF intervals. This differs from TV.
    overlap=math.fsum(max(0.,min(math.fsum(p[:j+1]),math.fsum(q[:j+1])) -
                            max(math.fsum(p[:j]),math.fsum(q[:j]))) for j in range(len(p)))
    return dict(greedyChange=s.index(max(s))!=t.index(max(t)),
                drawChange=sample(p,draw)!=sample(q,draw),
                tv=math.fsum(abs(u-v) for u,v in zip(p,q))/2,
                expectedDrawChange=max(0.,1-overlap))


def endpoint_drift(first,final,probes):
    """Only the original rows and draws. IDs are used for counts, never in scores."""
    changes,base_only=[],[]
    for owner,rows,u in probes:
        s,p,_=forward(first,rows)
        t,q,_=forward(final,rows)
        base=[linear(final['base'],x) for x in rows]
        changes.append(dict(owner=owner,**drift(s,p,t,q,u)))
        base_only.append(dict(owner=owner,**drift(base,probabilities(base),t,q,u)))

    def table(results):
        return dict(multi=len(results),greedyChange=sum(x['greedyChange'] for x in results),
                    drawChange=sum(x['drawChange'] for x in results),
                    gamesGreedy=len({x['owner'] for x in results if x['greedyChange']}),
                    gamesDraw=len({x['owner'] for x in results if x['drawChange']}),
                    meanTV=mean(x['tv'] for x in results),
                    meanExpectedChange=mean(x['expectedDrawChange'] for x in results))
    return table(changes),table(base_only)


def ticket(parent, child, req, sign):
    rows, selected, draw = req['rows'], req['index'], req['draw']
    need(len(rows)>1 and sign in (-1,1), 'multi/reward')
    s,p,h = forward(parent, rows)
    t,q,k = forward(child, rows)
    err = max(abs(x-y) for old,new in ((req['scores'],s),(req['probabilities'],p))
              for x,y in zip(old,new))
    need(err<=EPS and sample(p,draw)==selected, 'parent policy or draw')
    g = log_gradient(parent,rows,h,p,selected)
    before = s.index(max(s))
    sampled = sample(q,draw)
    lp = math.log(q[selected])-math.log(p[selected])
    delta = q[selected]-p[selected]
    ent, ent2 = entropy(p), entropy(q)
    residual=[linear(parent['theta'][56:],a) for a in h]
    base=[linear(parent['base'],x) for x in rows]
    # Decompose existing scores; no different checkpoint or alternate trajectory.
    contrast=drift(base,probabilities(base),s,p,draw)
    result = dict(counter=req['counter'],seat=req['seat'],k=len(rows),gradNorm=norm(g),
                  oldSelected=p[selected],newSelected=q[selected],delta=delta,logDelta=lp,
                  signedLogDelta=sign*lp,up=delta>EPS,down=delta < -EPS,tie=abs(delta)<=EPS,
                  oldTop=max(p),newTop=max(q),oldBestAfter=q[before],sampledAfter=q[sampled],
                  residualSpan=max(residual)-min(residual),baseSpan=max(base)-min(base),
                  baseGreedyDiff=contrast['greedyChange'],baseDrawDiff=contrast['drawChange'],
                  baseTV=contrast['tv'],baseDrawMass=contrast['expectedDrawChange'],
                  **drift(s,p,t,q,draw),
                  greedyTie=s.count(max(s))>1,childGreedyTie=t.count(max(t))>1,
                  h=ent/math.log(len(p)),childH=ent2/math.log(len(q)),effectiveK=math.exp(ent),
                  hiddenFlat=sum(1-y*y<=.01 for a in h for y in a),
                  childHiddenFlat=sum(1-y*y<=.01 for a in k for y in a),
                  scoreError=err)
    return g,result


def policy_summary(rows):
    n = len(rows)
    keys = ('oldSelected','newSelected','delta','logDelta','signedLogDelta','oldTop','newTop',
            'oldBestAfter','sampledAfter','tv','expectedDrawChange','h','childH','effectiveK','gradNorm',
            'baseSpan','residualSpan','baseTV','baseDrawMass')
    fields = ('up','down','tie','greedyChange','drawChange','greedyTie','childGreedyTie',
              'baseGreedyDiff','baseDrawDiff')
    sums = {k:sum(t[k] for t in rows) for k in fields}
    need(sums['up']+sums['down']+sums['tie']==n,'probability partition')
    avgs = {k:mean(t[k] for t in rows) for k in keys}
    units = 8*sum(t['k'] for t in rows)
    return dict(multi=n, candidates=units//8, **sums, means=avgs,
                old95=sum(t['oldTop']>=.95 for t in rows),old99=sum(t['oldTop']>=.99 for t in rows),
                new95=sum(t['newTop']>=.95 for t in rows),new99=sum(t['newTop']>=.99 for t in rows),
                flatHiddenShare=ratio(sum(t['hiddenFlat'] for t in rows),units),
                childFlatHiddenShare=ratio(sum(t['childHiddenFlat'] for t in rows),units),
                nearZero=sum(t['gradNorm']<=NEAR for t in rows),
                maxScoreError=max((t['scoreError'] for t in rows),default=0.))


def coverage(T, intervals):
    """Union over task time [0,T). Zero-duration executions are retained elsewhere."""
    need(T>0, 'clock')
    merged=[]
    for start,end in sorted(intervals):
        need(0<=start<=end<=T, 'interval domain')
        if start==end:
            continue
        if not merged or merged[-1][1]<start:
            merged.append([start,end])
        else:
            merged[-1][1]=max(merged[-1][1],end)
    gaps=[]
    cursor=0
    for a,b in merged:
        if a>cursor:
            gaps.append([cursor,a])
        cursor=b
    if cursor<T:
        gaps.append([cursor,T])
    covered=sum(t-s for s,t in merged)
    need(covered+sum(t-s for s,t in gaps)==T,'partition')
    longest=max(gaps,key=lambda p:p[1]-p[0],default=None)
    length=longest[1]-longest[0] if longest else 0
    return dict(covered=covered,uncovered=T-covered,tail=T-cursor,longest=length,gap=longest,
                last600=sum(max(0,b-max(a,T-600)) for a,b in merged))


def opportunity(T, times, enter, callbacks, runs):
    # times may include simultaneous independent fresh choices.
    last=max(times,default=None)
    tail=min(600,T)
    span=coverage(T,runs)
    return dict(last=last,lag=T-last if last is not None else None,
                multiFrames=len(set(times)),outerFrames=len(enter),callbackFrames=len(callbacks),
                last600New=sum(t>T-tail for t in times),last600Enter=sum(t>T-tail for t in enter),
                last600Callback=sum(t>T-tail for t in callbacks),flight=span,
                afterLast=coverage(T,[(max(last,a),b) for a,b in runs if b>last])['covered']
                if last is not None else None)


def timing(T, records, episode, verified):
    """Second pass on the authenticated runtime rows. No inferred movement from positions."""
    times, frames, goals, active, closed, resumed = [], {}, {}, {}, {}, set()
    issued, answered, received = Counter(),Counter(),set()
    seats = {s:dict(enter=set(),callback=set(),fresh=[],multi=[],runs=[],direct=[]) for s in SEATS}
    traces=[]
    actions=Counter()
    for ordinal,t,ch,d in records:
        need(1<=t<=T, 'event frame')
        s=d.get('actor',d.get('seat'))
        seat=seats[s]
        if ch=='enter':
            seat['enter'].add(t)
            actions['enter']+=1
        elif ch=='before' and d['previous'] is not None:
            k=(s,d['previous']['seq'])
            need(k in closed and closed[k]==d['previous'] and k not in received, 'feedback origin')
            received.add(k)
        elif ch=='ranks':
            req=episode['requests'][len(traces)]
            size=len(req['rows'])
            need(req['seat']==s and size==len(d['legal']) and d['pick']['actual']==(
                d['legal'][req['index']] if size else 0), 'ticket target')
            k=(s,d['seq'])
            if size:
                need(k not in frames, 'reused ticket')
                goals[s]=(k,d['pick']['actual'])
                frames[k]=t
            else:
                goals.pop(s,None)
            seat['fresh'].append(t)
            if size>1:
                seat['multi'].append(t)
                times.append(t)
            traces.append((t,s,d['seq'],size,ordinal))
        elif ch=='execution':
            k=(s,d['seq'])
            source,goal=goals[s]
            need(d['goal']==goal and k not in active and k not in closed,'execution origin')
            if d['legal'] is None:
                need(source in closed and source!=k,'unbound cache')
                resumed.add(k)
            else:
                need(k==source and frames[k]==t,'fresh sequence')
            active[k]=[t,None,goal,source]
        elif ch in ('callback','callback_return'):
            k=(s,d['seq'])
            a=active[k]
            need(d['goal']==a[2],'callback target')
            if ch=='callback':
                if a[1] is None:
                    a[1]=t
                issued[k,t]+=1
            else:
                answered[k,t]+=1
                seat['callback'].add(t)
        elif ch=='actions':
            k=(s,d['seq'])
            start,first,goal,source=active.pop(k)
            need((d['start'],d['issued'],d['target'],d['end'])==(start,first,goal,t)
                 and (k in resumed)==(d['legal'] is None), 'closure identity')
            closed[k]=d
            if first is not None:
                seat['runs'].append((first,t))
                if k not in resumed:
                    seat['direct'].append((first,t))
                actions['delayed']+=int(first>start)
                actions['zeroDuration']+=int(first==t)
            if d['outcome']=='censored':
                actions['censored']+=1
                actions['freshCensored']+=int(k not in resumed)
        elif ch=='switches':
            actions['switches']+=1
    need(not active and issued==answered and len(traces)==len(episode['requests']), 'timeline completeness')
    valid=sum(d['issued'] is not None and len(d['legal'])>1 and d['outcome']!='censored'
              for k,d in closed.items() if k not in resumed)
    for name,value in dict(choose=actions['enter'],new=len(traces),valid=valid,closed=len(closed),
                           cache=actions['enter']-len(traces),callbackRows=sum(issued.values()),
                           freshIssued=sum(d['issued'] is not None for k,d in closed.items() if k not in resumed),
                           dispatched=sum(d['issued'] is not None for d in closed.values()),
                           resumed=len(resumed),feedback=len(received),freshFeedback=len(received-resumed)).items():
        need(verified[name]==value,'diagnostic count '+name)
    per_seat={}
    for s,a in seats.items():
        per_seat[s]=dict(draws=len(a['fresh']),multi=len(a['multi']),
                         **opportunity(T,a['multi'],a['enter'],a['callback'],a['runs']))
    union=lambda field: seats['h0'][field] | seats['h1'][field]
    all_runs=seats['h0']['runs']+seats['h1']['runs']
    both=opportunity(T,times,union('enter'),union('callback'),all_runs)
    both['bothActive']=sum(a['flight']['covered'] for a in per_seat.values())-both['flight']['covered']
    direct=coverage(T,seats['h0']['direct']+seats['h1']['direct'])['covered']
    need(0<=both['bothActive']<=both['flight']['covered'] and direct<=both['flight']['covered'],
         'execution coverage')
    last=max((t for t,*_ in traces),default=None)
    return dict(**both,lastFresh=last,lagFresh=T-last if last is not None else None,seats=per_seat,
                directFrames=direct,restoredExtra=both['flight']['covered']-direct,
                delayed=actions['delayed'],zeroDuration=actions['zeroDuration'],switches=actions['switches'],
                censored=actions['censored'],freshCensored=actions['freshCensored'],
                lastRankOrdinal=traces[-1][-1] if traces else None,
                lastMultiOrdinal=next((r[-1] for r in reversed(traces) if r[3]>1),None))


def game(parent, child, episode, verified, rows):
    sign=episode['reward']
    need(sign in (-1,1) and sign==verified['reward'] and episode['game']==verified['game'], 'reward/episode')
    time=timing(verified['frames'],rows,episode,verified)
    # Compare both distributions on the very same logged options, never a new execution.
    gradients=[]
    stats=[]
    for req in episode['requests']:
        if len(req['rows'])>1:
            g,metric=ticket(parent,child,req,sign)
            gradients.append(g)
            stats.append(metric)
    total=[sign*math.fsum(g[i] for g in gradients) for i in range(64)]
    magnitude=norm(total)
    bound=math.fsum(norm(g) for g in gradients)
    need(len(stats)==time['seats']['h0']['multi']+time['seats']['h1']['multi'], 'ticket count')
    keys=('draws','choose','cache','resumed','dispatched','freshIssued','valid','freshFeedback',
          'feedback','callbackRows','closed','worker','endpointLine','slot','game','reward','frames')
    report={key:verified[key] for key in keys}
    report.update(timing=time,gradientNorm=magnitude,withinCancel=1-magnitude/bound if bound else None,
                  changedDrawCounters=[r['counter'] for r in stats if r['drawChange']],
                  changedGreedyCounters=[r['counter'] for r in stats if r['greedyChange']],
                  policy=policy_summary(stats))
    return report,total,stats


def decompose(cp, child, grad0, grad1):
    opt=cp['optimizer']
    m=[opt['momentum']*x for x in cp['velocity']]
    g=[(x+y)/2 for x,y in zip(grad0,grad1)]
    v=[a+b for a,b in zip(m,g)]
    actual=[b-a for a,b in zip(cp['model']['theta'],child['model']['theta'])]
    ve=max(abs(x-y) for x,y in zip(v,child['velocity']))
    we=max(abs(x-opt['rate']*y) for x,y in zip(actual,v))
    need(ve<=1e-11 and we<=1e-11, 'independent update check')
    pair=combine(grad0,grad1)
    combo=combine(m,g)
    return dict(pair=pair,inertia=combo,stepLength=norm(actual),momentumLength=norm(m)*opt['rate'],
                feedbackLength=norm(g)*opt['rate'],projectedFeedback=ratio(dot(g,v),dot(v,v)),
                maxVelocityError=ve,maxWeightError=we,
                largestAbsWeight=max(map(abs,child['model']['theta'])))


def defined(values):
    return [x for x in values if x is not None]


def distribution(values):
    xs=sorted(defined(values))
    if not xs:
        return dict(n=0)
    return dict(n=len(xs),mean=mean(xs),median=median(xs),min=xs[0],max=xs[-1])


def aggregate(records):
    """Records are pairs of per-game data and the ticket scalars, never raw data."""
    games=[r[0] for r in records]
    times=[r['timing'] for r in games]
    totals={k:sum(r[k] for r in games) for k in
            ('draws','choose','cache','resumed','dispatched','freshIssued','valid','freshFeedback',
             'feedback','callbackRows','closed','frames')}
    for k in ('multiFrames','callbackFrames','outerFrames','bothActive','directFrames','restoredExtra',
              'censored','freshCensored','zeroDuration','switches','delayed','last600New','last600Callback'):
        totals[k]=sum(r[k] for r in times)
    for k in ('covered','uncovered','last600'):
        totals[k]=sum(r['flight'][k] for r in times)
    totals['endWindowFrames']=sum(min(r['frames'],600) for r in games)
    policy=policy_summary([t for _,tickets in records for t in tickets])
    seats={}
    for seat in SEATS:
        st=[r['seats'][seat] for r in times]
        seats[seat]=dict(multi=sum(s['multi'] for s in st),lag=distribution(s['lag'] for s in st),
                         flight=sum(s['flight']['covered'] for s in st),
                         callbacks=sum(s['callbackFrames'] for s in st),
                         noMulti=sum(s['last'] is None for s in st))
    need(sum(r['multi'] for r in seats.values())==policy['multi'] and
         sum(r['flight'] for r in seats.values())-totals['bothActive']==totals['covered'] and
         totals['covered']+totals['uncovered']==totals['frames'], 'seat coverage')
    return dict(games=len(games),positive=sum(r['reward']==1 for r in games),totals=totals,seats=seats,
                lag=distribution(t['lag'] for t in times),
                lagFresh=distribution(t['lagFresh'] for t in times),
                longestNoFlight=distribution(t['flight']['longest'] for t in times),
                tailNoFlight=distribution(t['flight']['tail'] for t in times),
                noMulti=sum(t['last'] is None for t in times),
                noValid=sum(r['valid']==0 for r in games),
                last600NoMulti=sum(t['last600New']==0 for t in times),
                last600NoFlight=sum(t['flight']['last600']==0 for t in times),
                last600NoCallback=sum(t['last600Callback']==0 for t in times),
                last600NoEnter=sum(t['last600Enter']==0 for t in times),
                multiPerGame=distribution(r['policy']['multi'] for r in games),
                atMostFive=sum(r['policy']['multi']<=5 for r in games),
                multiPerThousand=ratio(1000*policy['multi'],totals['frames']),
                flightShare=ratio(totals['covered'],totals['frames']),
                callbackShare=ratio(totals['callbackFrames'],totals['frames']),
                meanGameCoverage=mean(t['flight']['covered']/r['frames'] for r,t in zip(games,times)),
                policy=policy,gradientNorm=distribution(r['gradientNorm'] for r in games),
                withinCancel=distribution(r['withinCancel'] for r in games),
                gameMeanSignedLog=distribution(r['policy']['means']['signedLogDelta'] for r in games),
                alignedGames=sum((r['policy']['means']['signedLogDelta'] or 0)>EPS for r in games),
                alignedTickets=sum(t['signedLogDelta']>EPS for _,ts in records for t in ts))


def batch_summary(batches):
    res=dict(batches=len(batches),retired=sum(b['retired'] for b in batches))
    for which in ('pair','inertia'):
        vals=[b[which] for b in batches]
        res[which]=dict(cosine=distribution(m['cosine'] for m in vals),
                        cancel=distribution(m['cancel'] for m in vals),
                        opposed=sum(m['cosine'] is not None and m['cosine']<0 for m in vals),
                        leftLarger=sum(m['left']>m['right'] for m in vals))
    for k in ('stepLength','momentumLength','feedbackLength','projectedFeedback','largestAbsWeight',
              'maxVelocityError','maxWeightError'):
        res[k]=distribution(b[k] for b in batches)
    return res
