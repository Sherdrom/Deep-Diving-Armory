"""Read-only audit. Reconstruct decisions from individual recorded paths."""
from collections import Counter,defaultdict
from random import Random
from harness import return_policy as r,challenge_audit as prior
from harness.return_policy import (h,a,l,old,pre,sha,read,encode,digest,require,Book,Column,Panel,Slot,
                                    Entry,Evidence,OTHER,RUN,SEEK,SIDES)


def proposals(s):
    rng = Random('79020/'+s)
    return [[rng.randrange(-8,9) for _ in range(7)] for i in range(8)]


def reloaded(src,s,theta=None,always=False):
    original = r.v.f.q.player(src['state'],s,src['state']['pointers'][s])
    if theta is None:
        return original
    after = old.greedy(s,theta)
    def pick(b,view,u):
        on = always or any(x==z and len(b.links[x])>1 for x,z in zip(view.trail,view.trail[2:]))
        return (after if on else original).choose(b,view,u)
    return a.duel.Policy('return/audit',pick)


def inspect_pair(b,s,base,other):
    idx = 1 if s=='runners' else 0
    def at(path):
        for j in range(2,len(path)-1):
            pos = path[j][idx]
            if path[j-2][idx]==pos and len(b.links[pos])>1:
                return j+1
    k = at(base)
    require(at(other)==k and (other==base if not k else
            base[:k]==other[:k] and base[k][1-idx]==other[k][1-idx]),'Unequal prefix or switch')
    a.rg.diverged(base,other,idx)
    return k


def conditions(src,graphs,sides,count):
    for j,g in enumerate(graphs):
        b = a.sg.board(g['n'],g['edges'])
        for s in sides:
            for key in src['roles'][s][:count]:
                other = l.policy(src['state'],OTHER[s],key)
                for stream in g['streams']:
                    yield j,b,[s,g['family'],g['name'],g['starts'][0],stream,key],other


def audit_train(folder,src,plan):
    records = old.log_rows(folder/'games.jsonl')
    require(len(records)==256,'Training length')
    totals = {s:[Counter() for _ in range(9)] for s in SIDES}
    weights = {s:proposals(s) for s in SIDES}
    require(weights==plan['vectors'],'Seed mismatch')
    actions = runs = 0
    for rec,(_,b,key,foe) in zip(records,conditions(src,plan['graphs'],SIDES,2)):
        s,_,_,start,stream,_ = key
        ptr = src['state']['pointers'][s]
        require(rec['slot']==key and rec['incumbent']==ptr,'Training seat')
        games = rec['games']
        base = games[0][1]
        k = inspect_pair(b,s,base,base)
        require(rec['trigger']==k and rec['index']==([0]*9 if k is None else list(range(9)))
                and len(games)==(9 if k else 1),'Invalid reuse')
        points = []
        for i,(score,path) in enumerate(games):
            policy = reloaded(src,s,None if i==0 else weights[s][i-1])
            y,n = old.audit_game([score,path],b,start,s,policy,foe,stream,plan['literal'])
            inspect_pair(b,s,base,path)
            actions += n
            runs += 1
            points.append(y)
        x = points[0]
        for i,ix in enumerate(rec['index']):
            y = points[ix]
            totals[s][i].update(wins=int(y>0),losses=int(y<0),draws=int(not y),net=y,
                    triggers=int(k is not None),changed=int(games[ix][1]!=base),gain=int(y>x and y==1),
                    lost=int(x>y and x==1),delta=y-x)
    decisions,bank = {},{}
    for s,items in totals.items():
        ordered = sorted(((-v['wins'],-v['net'],i) for i,v in enumerate(items)
                          if v['wins']>items[0]['wins'] and v['net']>=items[0]['net']))
        choice = ordered[0][-1] if ordered else None
        decisions[s] = dict(items=items,pick=choice)
    require(encode(decisions)==(folder/'selection.json').read_bytes(),'Incorrect choice or counts')
    for s,rec in decisions.items():
        if rec['pick']:
            i = rec['pick']
            bank[s] = dict(side=s,index=i,theta=weights[s][i-1],incumbent=src['state']['pointers'][s],
                plan=sha(plan),selection=sha(decisions),training=digest((folder/'games.jsonl').read_bytes()),
                api='room-duel/1:imitation-max/return-1')
    require(bank==read(folder/'models.json') and runs<=2304,'Frozen nomination')
    return dict(actions=actions,runs=runs,logical=2304,reused=2304-runs,models=sha(bank),directory=directory(src,bank))


def directory(src,bank):
    rows = []
    for s,z in bank.items():
        k = src['state']['pointers'][s]
        m = src['state']['models'][s][k]
        require(sha(m)==k==z['incumbent'] and z['side']==s and 1<=z['index']<=8
                and z['api']==r.API and z['theta']==proposals(s)[z['index']-1],'M origin')
        params = m.get('weights')
        rows.extend([[s,'I',k,sha([s,'room-duel/1',params if params is not None else m['version']])],
                     [s,'M',sha(z),sha([r.API,'M',s,k,z['theta']])],
                     [s,'U',sha([sha(z),'always']),sha([r.API,'U',s,None,z['theta']])]])
    return sorted(rows)


def independent(book,data):
    events,_ = pre.adjudicated(book,data)
    order = list(data.graphs)
    require(len(order)==32 and len(events)==192*len(book.panels),'Panel size')
    result = {}
    for panel in book.panels:
        groups = defaultdict(list)
        coverage = Counter()
        for slot,values in events.items():
            if slot.side==panel.side:
                j = order.index(slot.graph)
                coverage[j,slot.opponent] += 1
                for name in ('total',slot.family,slot.opponent):
                    groups[name].append((j,values))
        require(len(coverage)==96 and set(coverage.values())=={2},'Missing pairs')
        strata = {k:[(j,{t:v[0] for t,v in row.items()}) for j,row in items] for k,items in groups.items()}
        result[panel.side] = out = {}
        for pair in ('M-I','M-U','U-I'):
            t,b = pair[0],pair[2]
            net,changes = [0]*32,[0]*32
            for j,v in strata['total']:
                net[j] += v[t]-v[b]
                changes[j] += v[t]!=v[b]
            counts = {}
            for name,items in groups.items():
                def tally(tag):
                    c = Counter(z[tag][0] for _,z in items)
                    return dict(wins=c[1],losses=c[-1],draws=c[0],net=c[1]-c[-1],success=c[1]/len(items))
                left,right = tally(b),tally(t)
                counts[name] = dict(before=left,after=right,delta=(right['net']-left['net'])/len(items),
                    success_delta=(right['wins']-left['wins'])/len(items),
                    outcomes=sum(z[t][0]!=z[b][0] for _,z in items),changed=sum(z[t][1]!=z[b][1] for _,z in items))
            out[pair] = dict(scores=counts,blocks=net,changes=changes,interval=pre.ci(tuple(net),192,79030),
                             **prior.rates(strata,t,b,79030,192))
    return result


def audit_test(folder,src,plan,graphs,bank):
    raw = old.log_rows(folder/'games.jsonl')
    n = len(bank)*576
    require(0<len(raw)==n<=1152,'Test budget')
    rows = {(sha(x['slot']),x['tag']):x for x in raw}
    require(len(rows)==n,'Duplicate test slot')
    roster = directory(src,bank)
    panels = []
    actions = 0
    evidence = []
    for s in bank:
        cols = tuple(Column(tag,k,c) for side,tag,k,c in roster if side==s)
        panels.append(Panel(s,cols,tuple(src['roles'][s])))
    book = Book('contrasts','I','M','U',tuple(panels),79030)
    for j,b,key,foe in conditions(src,graphs,bank,3):
        s,fam,name,start,stream,opp = key
        entries,paths = [],{}
        for side,tag,k,c in roster:
            if s!=side:
                continue
            require((sha(key),tag) in rows,'Missing scheduled test slot')
            rec = rows[sha(key),tag]
            require(rec['id']==k and rec['slot']==key,'Test binding')
            actor = reloaded(src,s,None if tag=='I' else bank[s]['theta'],tag=='U')
            _,count = old.audit_game(rec['game'],b,start,s,actor,foe,stream,plan['literal'])
            actions += count
            paths[tag] = rec['game'][1]
            entries.append(Entry(k,c,str(len(evidence))+tag,rec['game']))
        inspect_pair(b,s,paths['I'],paths['M'])
        evidence.append((Slot(s,fam,name,tuple(start),stream,opp),tuple(entries)))
    data = Evidence({g['name']:g for g in graphs},tuple(slot for slot,_ in evidence),tuple(evidence))
    result = independent(book,data)
    require(encode(result)==(folder/'report.json').read_bytes(),'Test mismatch')
    flags = {}
    for s,table in result.items():
        x = table['M-I']
        stats = x['strata']
        flags[s] = dict(win_interval=x['win_ci'][0]>0,interval=x['interval'][0]>0,
            families=min(stats[k]['net'] for k in ('two_cycles','many_cycles'))>=0,
            opponents=all(10*stats[k]['net']>=-64 for k in src['roles'][s]),success=stats['total']['wins']>=0)
    return dict(actions=actions,logical=n,runs=n,reused=0,directory=roster,checks=flags)
