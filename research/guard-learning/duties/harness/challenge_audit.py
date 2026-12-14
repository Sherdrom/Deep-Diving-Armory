"""Independent roster, raw-path replay, strata, bootstrap and decision checks. No games."""
from collections import Counter,defaultdict
from random import Random

from harness import dual_challenge as h
from harness.dual_challenge import a,im,v,l,old,pre,require,read,encode,sha,Book,Panel,Column,Slot,Entry,Evidence


def directory(src):
    state = src['state']
    require(sha(state)==im.STATE and src['receipt69']==im.HEAD and src['receipt77']==h.RECEIPT77,'Wrong provenance')
    directory = []
    for side,foe in [('seekers','runners'),('runners','seekers')]:
        key = state['pointers'][side]
        incumbent = state['models'][side][key]
        require(sha(incumbent)==key,'False incumbent')
        params = incumbent.get('weights')
        directory.append([side,'I',key,sha([side,'room-duel/1',params if params is not None else incumbent['version']])])
        for method,role in [('C','C'),('W','P')]:
            (k,z), = [(k,z) for k,z in src['models'].items() if z['method']==method and z['side']==side]
            require(sha(z)==k and z['api']==im.API,'Bad imported model')
            im.policy(z)
            directory.append([side,role,k,sha([side,im.API,z['theta']])])
        seats = src['roles']['A'][side]+src['roles']['B'][side]
        pool = state['models'][foe]
        active,fixed = state['pointers'][foe],state['fixed'][foe]
        options = [state['former'][foe],pool[active].get('parent'),*state['rejected'][foe]]
        prior = next(k for k in options if k and k!=active and k!=fixed)
        require(seats[:3]==[active,fixed,prior] and [k[:8] for k in seats[3:]]==
                (['640f6554','b864fd1b'] if side=='seekers' else ['492d41d7','ac7a11c1']),'Wrong opposition')
        for k in seats:
            v.f.q.player(state,foe,k)
            z = pool[k]
            if 'interface' in z:
                payload = [foe,z['interface'],z['base'],z['theta'],z['scale']]
            else:
                payload = [foe,'room-duel/1',z['weights'] if z.get('weights') is not None else z['version']]
            require(sha(z)==k and sha(payload)==src['execution'][k],'Seat identity')
        require(len({src['execution'][k] for k in seats})==5,'Repeated opponent')
    for side,tag,k,sig in directory:
        require(src['columns'][side][tag]==k and src['execution'][k]==sig,'Column binding')
    return directory


def rates(samples,tag,ref,seed,n):
    wins = [0]*32
    result = {}
    for group,items in samples.items():
        require(len(items)==(n if group=='total' else n//2 if group in a.sg.FAMILIES else 64),'Stratum size')
        inc,saved,trans = Counter(),Counter(),Counter()
        changed = set()
        names = ('draw','win','loss')
        net = 0
        for idx,row in items:
            x,y = row[ref],row[tag]
            inc[idx] += (y>0)-(x>0)
            saved[idx] += (y>=0)-(x>=0)
            if x!=y:
                changed.add(idx)
            trans[names[x]+'>'+names[y]] += 1
            net += y-x
        if group=='total':
            wins = [inc[j] for j in range(32)]
        result[group] = dict(n=len(items),wins=sum(inc.values()),saved=sum(saved.values()),net=net,
            changed_graphs=len(changed),transitions=trans,gained=sum(x>0 for x in inc.values()),
            lost=sum(x<0 for x in inc.values()),less_loss=sum(x>0 for x in saved.values()),
            more_loss=sum(x<0 for x in saved.values()))
    rng = Random(seed)
    ordered = sorted(sum(wins[rng.randint(start,start+15)] for start in (0,16) for _ in range(16)) for _ in range(4000))
    return dict(wins=wins,win_ci=[ordered[i]/n for i in (99,3899)],strata=result)


def check(folder,src,plan,stage):
    phase = stage['phase']
    n,seed = (192,78030) if phase=='A' else (128,78130)
    truth = directory(src)
    ids = {(s,t):(k,sig) for s,t,k,sig in truth}
    actors,panels = {},[]
    tags = ('C','I','P')
    for s in ('runners','seekers'):
        cols = []
        for tag in tags:
            k,c = ids[s,tag]
            actors[s,tag] = l.policy(src['state'],s,k) if tag=='I' else old.greedy(s,src['models'][k]['theta'])
            cols.append(Column(tag,k,c))
        panels.append(Panel(s,tuple(cols),tuple(src['roles'][phase][s])))
    raw = old.log_rows(folder/'games.jsonl')
    index = {(r['graph'],r['side'],r['opponent'],r['stream'],r['tag']):r for r in raw}
    require(len(index)==len(raw)==6*n,'Incomplete or duplicate rows')
    rows,graphs,cells = [],{},defaultdict(lambda:defaultdict(list))
    actions = 0
    for j,x in enumerate(stage['graphs']):
        graphs[x['name']] = x
        board = a.sg.board(x['n'],x['edges'])
        start, = x['starts']
        for s,foe in [('runners','seekers'),('seekers','runners')]:
            for key in src['roles'][phase][s]:
                other = v.f.q.player(src['state'],foe,key)
                for stream in x['streams']:
                    slot = Slot(s,x['family'],x['name'],tuple(start),stream,key)
                    points,entries = {},[]
                    for tag in tags:
                        row = index[x['name'],s,key,stream,tag]
                        model,c = ids[s,tag]
                        require(row['id']==model,'Wrong test identity')
                        points[tag],count = old.audit_game(row['game'],board,start,s,actors[s,tag],other,stream,plan['fixture'])
                        entries.append(Entry(model,c,f'{len(rows)}/{tag}',row['game']))
                        actions += count
                    rows.append((slot,tuple(entries)))
                    for k in ('total',key,x['family']):
                        cells[s][k].append((j,points))
    require(len(rows)==2*n,'Bad denominator')
    oracle = pre.independent(Book('contrasts','I','C','P',tuple(panels),seed),
                             Evidence(graphs,tuple(s for s,_ in rows),tuple(rows)))['contrasts']
    result,checks = {},{}
    for s,groups in cells.items():
        result[s] = {}
        for pair in ('C-I','C-P','P-I'):
            raw_stats = rates(groups,pair[0],pair[2],seed,n)
            result[s][pair] = dict(oracle[pair]['sides'][s],**raw_stats)
        rec = result[s]['C-I']
        stats = rec['strata']
        checks[s] = dict(interval=rec['interval'][0]>0,success=stats['total']['wins']>=0,
            opponents=all(10*stats[key]['net']>=-64 for key in src['roles'][phase][s]),
            families=min(stats[k]['net'] for k in a.sg.FAMILIES)>=0)
    require(encode(result)==(folder/'report.json').read_bytes(),'Report mismatch')
    opened = [] if plan['fixture'] else [[x['name'],x['signature']] for x in stage['graphs']]
    require(old.log_rows(folder/'opened.jsonl')==opened,'Unrecorded graph')
    return dict(files=a.hashes(folder),actions=actions,games=len(raw),plan=sha(plan),stage=sha(stage),
                source=h.SOURCE,roster=truth,checks=checks)
