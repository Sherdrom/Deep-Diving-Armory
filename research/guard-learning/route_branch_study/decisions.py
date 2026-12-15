"""Second reader for the two fixed windows. Does not load code from the submitted ZIP."""
import hashlib
import math
from pathlib import Path
import sys
import zipfile
from itertools import combinations

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT / p) for p in ('route_context', 'validation_context', 'probe113')]
import alignment as aln
import audit
import branch
import life
from alignment import decode, encode, fields, key, need, number, same, sha

DESIGN = '4017dba76dc0861216688850b91468288a7e4691885d0d1424d88e2cd63d6623'
LIB = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'


def read(path, pin):
    p = Path(path)
    need(p.is_file() and p.absolute() == p.resolve(), 'not a regular direct path')
    data = p.read_bytes()
    need(sha(data) == audit.pin(pin), 'file digest '+p.name)
    v = decode(data)
    need(encode(v) == data, 'noncanonical '+p.name)
    return v


D = read(HERE/'design.json', DESIGN)
P = D['parent']
Z = '2914c7f72a2c97c3c8145ca641afcb71ce0bc7880fdbfc5ac96b28e04f356659'


def published():
    f = read(LIB/P['file'], P['pin'])
    fields(f, 'published', schema='resident-finished/1', status='PASS', lastBatch=348)
    same(f['head'], {k:P[k] for k in ('state', 'model', 'step', 'cursor')}, 'head')
    path = LIB/f['archive']['file']
    need(path.is_file() and path.resolve() == path, 'parent wave path')
    with path.open('rb') as stream:
        need(audit.digest(stream) == f['archive']['sha256'], 'parent wave')
        with zipfile.ZipFile(stream) as z:
            def member(name, pin):
                need(z.namelist().count(name) == 1, 'ambiguous parent')
                data = z.read(name)
                v = decode(data)
                need(sha(data) == pin and data == encode(v), 'parent record')
                return v
            cp = member(f['member'], P['state'])
            receipt = member('evidence/receipt.json', f['receipt'])
    fields(receipt, 'wave proof', status='PASS_RESIDENT_TRAINING', request=f['request'],
           authorization=f['authorization'], parent=f['previous']['state'], officialUpdates=2,
           privateHead=P['state'])
    same(receipt['training']['parent'], f['head'], 'published head')
    fields(cp, 'parent state', policy=P['model'], seed=D['seed'], step=P['step'], cursor=P['cursor'])
    need(key(cp['model']) == P['model'] and key(branch.attach(cp, P['state'], 8)) == Z, 'initial state')
    return cp


def uniform(mode, game, counter):
    domain = D[mode]['domain']
    raw = hashlib.sha256(f"{domain}/{game}/{D['seed']}/{counter}".encode()).digest()
    return math.ldexp((int.from_bytes(raw[:7], 'big') >> 4)+.5, -52)


def forward(cp, model, rows, reach, u):
    """Direct six-column base and optional second tanh layer in parallel, all candidates legal."""
    scores, prob = aln.distribution(cp['model'], rows)
    if model is not None:
        w = model['theta']
        for i,(x,v) in enumerate(zip(rows, reach)):
            hidden = [math.tanh(aln.dot(w[j:j+7], x+[v])+w[j+7]) for j in range(0,64,8)]
            scores[i] += aln.dot(w[64:], hidden)
        mass = [math.exp(y-max(scores)) for y in scores]
        total = math.fsum(mass)
        prob = [m/total for m in mass]
    best = max(range(len(rows)), key=scores.__getitem__, default=-1)
    pick = next((i for i in range(len(rows)) if u < math.fsum(prob[:i+1])), len(rows)-1)
    return dict(scores=scores, probabilities=prob, greedy=best, index=pick)


def contrast(first, second):
    x,y = first['probabilities'], second['probabilities']
    return dict(tv=.5*math.fsum(abs(i-j) for i,j in zip(x,y)),
                greedy=first['greedy'] != second['greedy'], draw=first['index'] != second['index'])


def predict(mode, lane, cp, snapshots, ticket, sample):
    rows, reach, u = ticket['rows'], ticket['reach'], ticket['draw']
    chosen = D[mode]['slots'][lane]
    variants = {'parent': forward(cp, None, rows, reach, u)}
    extra = {}
    if mode == 'check':
        for role in ('R','C'):
            col = reach if role == 'R' else [.25]*len(rows)
            variants[role] = forward(cp, snapshots[role], rows, col, u)
        extra['differences'] = {x+'-'+y:contrast(variants[x], variants[y])
                                for x,y in (('R','parent'), ('C','parent'), ('R','C'))}
        ties = [(i,j) for i,j in combinations(range(len(rows)),2) if rows[i]==rows[j]]
        split = [(i,j) for i,j in ties if reach[i] != reach[j]]
        need(all(variants[name]['scores'][i]==variants[name]['scores'][j]
                 for i,j in ties for name in ('parent','C')), 'spurious tie break')
        gaps = [abs(variants['R']['scores'][i]-variants['R']['scores'][j]) for i,j in split]
        extra.update(ties=len(ties), separatedFeatures=len(split),
                     separatedScores=sum(g>D['maxError'] for g in gaps),
                     maxGap=max(gaps, default=0.), largestPair=split[gaps.index(max(gaps))] if gaps else None)
    actual = variants[chosen]
    fields(sample, 'counter or choice', counter=ticket['counter'], draw=u, index=actual['index'])
    errors = {}
    for name in ('scores','probabilities'):
        values = sample[name]
        need(type(values) is list and len(values)==len(rows) and all(map(number, values)), 'sample shape')
        errors[name] = max((abs(a-b) for a,b in zip(values, actual[name])), default=0.)
        need(errors[name] <= D['maxError'], 'native '+name)
    need(actual['greedy'] == max(range(len(rows)), key=sample['scores'].__getitem__, default=-1),
         'greedy from native scores')
    return dict(errors=errors, indices={name:[v['greedy'],v['index']] for name,v in variants.items()}, **extra)


def host(mode, game, events, pid):
    """Adapt the two event spellings only after checking the real policy and event type."""
    source = 'frozen-six/1' if mode=='fit' else 'frozen-branch/1'
    need(all(e['kind']!='neural' for e in events), 'mixed proposal types')
    for e in events:
        if e['kind']=='choice':
            same(e['data']['source'], source, 'wrong native selector')
    bound = [dict(e, data=dict(e['data'], source='frozen-six/1')) if e['kind']=='choice' else e
             for e in events]
    ids, graph, calls, end, seal = aln.host(game, bound)
    stream = [dict(e, kind='neural') if e['kind']=='proposal' else e for e in events]
    terminal = life.inspect(stream, game, pid, ids, 'n8-single-life/1')
    v = terminal['verdict']
    fields(v, 'first outcome', ticks=end, complete=True, source='107/at90-single-life/1')
    same(terminal['requests'], [dict(seat=c['seat'], seq=c['seq'], frame=c['frame'],
                                     neural=c['proposal'], choice=c['choice']) for c in calls], 'decision history')
    return ids, graph, calls, v, seal


def closures(raw):
    """An unissued choice still consumes one sample. An unranked resumption does not."""
    pending, closed = {}, {}
    for n,ev in enumerate(raw,1):
        kind, d = ev['channel'],ev['data']
        if kind=='execution':
            k = (d['seat'],d['seq'])
            need(k not in pending and k not in closed, 'duplicate execution')
            pending[k] = (d,ev['frame'],n)
        elif kind=='actions':
            k = (d['actor'],d['seq'])
            need(k in pending, 'orphan close')
            x,start,line = pending.pop(k)
            fields(d, 'action identity', start=start, target=x['goal'], origin=x['origin'], legal=x['legal'])
            need(d['end']==ev['frame'] and start<=d['end'] and
                 (d['issued'] is None or type(d['issued']) is int and start<=d['issued']<=d['end']),
                 'action timing')
            closed[k] = dict(execution=line, close=n, issued=d['issued'], target=x['goal'], legal=x['legal'])
    need(not pending, 'unclosed action')
    return closed

def game_records(mode, lane, cp, snapshots, job, events, raw, side, digest, result, api):
    game, i = job['episode'], job['ordinal']
    analysis = result['evaluation']
    ids, graph, calls, verdict, seal = host(mode, game, events, analysis['pid'])
    same(analysis['verdict'], verdict, 'independent single-life result')
    end = verdict['ticks']
    fields(result, 'first endpoint', firstEndpoint=end, job=game, index=i)
    fields(analysis, 'analysis', episode=game, policy=job['source'], trainingDraws=0,
           trainable=False, updates=0)
    fields(events[-1]['data'], 'end', episode=game, index=i, requests=len(calls),
           cursor=len(calls), updates=0, authorized=False)
    same(seal, dict(index=i, episode=game, rows=len(calls), name=f'reach{i}.jsonl',
                    sha=digest, api=api, job=key(job), detached=True), 'sealed sidecar')
    layout = aln.Graph(graph)
    observed = {s:aln.counters() for s in aln.SEATS}
    ranks = aln.runtime(game, ids, raw, end, observed)
    need(len(calls)==len(ranks)==len(side), 'missing tickets')
    actions = closures(raw)
    joins, trace, tickets = [], [], []
    for n,(rank,call,row) in enumerate(zip(ranks,calls,side)):
        ticket, legal, rows = rank['ticket'],rank['legal'],rank['rows']
        tag = f"{game} counter {n}"
        fields(call, tag+' ticket', ticket=ticket, seat=ticket['seat'], frame=ticket['frame'],
               seq=ticket['seq'], mask=[True]*len(rows))
        same(rank['context'], dict(game=game, opening=job['opening'], geometry=job['geometry'],
             seat=ticket['seat'], call=ticket['call'], seq=ticket['seq'], frame=ticket['frame'],
             origin=rank['origin'], legal=legal), tag+' context')
        reach = layout.column(rank['origin'],legal,rows)
        need(type(row['reach']) is list and all(number(v) for v in row['reach']), tag+' column format')
        same(dict(row,reach=list(map(float,row['reach']))),
             dict(ticket,schema='route-reach6-side/1',ordinal=n+1,graph=layout.stamp,reach=reach),
             tag+' column or identity')
        chosen = call['sample']['index']
        data = dict(counter=n,rows=rows,mask=call['mask'],reach=reach,
                    draw=uniform(mode,game,n),chosen=chosen)
        metrics = predict(mode,lane,cp,snapshots,data,call['sample'])
        target = legal[chosen] if legal else 0
        same([rank['target'],call['target']],[target,target],tag+' target')
        final = None
        if legal:
            final = actions[(ticket['seat'],ticket['seq'])]
            fields(final,tag+' closed execution',legal=legal,target=target)
        link = dict(line=n+1,input=rank['line'],proposal=call['proposal'],choice=call['choice'],
                    ticket=ticket,sample=key(call['sample']),column=key(row))
        joins.append(link)
        tickets.append(data)
        trace.append(dict(**link,counter=n,k=len(rows),target=target,legal=legal,metrics=metrics,
                          closure=final['close'] if final else None,
                          issued=final['issued'] if final else None))
    same(result['reach']['joined'],key(joins),'different ticket join')
    stats = analysis['stats']
    fields(stats,'action totals',new=len(tickets),draws=len(tickets),closed=len(actions),
           cache=sum(v['noRankReturns'] for v in observed.values()),
           resumed=sum(v['resumed'] for v in observed.values()),
           freshIssued=sum(t['issued'] is not None for t in trace))
    fields(result['reach'],'digest',graph=key(graph),seal=seal,packet=job['packet'],
           candidates=sum(t['k'] for t in trace))
    reward = 1 if verdict['win'] else -1
    data = dict(game=game,lane=lane,seed=D['seeds'][i],reward=reward,tickets=tickets)
    proof = dict(game=game,lane=lane,seed=data['seed'],role=D[mode]['slots'][lane],
                 ticks=end,reward=reward,samples=len(verdict['samples']),graph=layout.stamp,
                 side=digest,joined=key(joins),decisions=trace,new=len(tickets),
                 multi=sum(t['k']>=2 for t in trace),candidates=sum(t['k'] for t in trace),
                 issued=stats['freshIssued'],closures=len(actions),cached=stats['cache'],
                 received=stats['freshFeedback'],reconstructed=key(data))
    return data, proof
