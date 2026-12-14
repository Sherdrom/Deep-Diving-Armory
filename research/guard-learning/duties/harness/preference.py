"""One blocked comparison of first-divergence preferences. No league writes."""
from collections import Counter, defaultdict
from itertools import combinations
from math import exp, fsum, isfinite, log1p
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json
import subprocess
import sys

from harness import guided as g, imitation as im, imitation_audit as old
from harness.guided import a,d,l,read,sha,digest,require,encode,pre,SIDES,OTHER,RUN,SEEK,TRACKS
from harness.named_report import Book,Panel,Column,Slot,Entry,Evidence,bounds

ZIP75 = im.STORE/'guided-20261214-QiZPPEeJ.zip'
ARCHIVE75 = 'dfed6c61b87844e0ad0ed7f56bee11df172656e3a14ca724bccb391cff863b0e'
SEAL75 = '00ca95f712c87f8f6066e0cf5cf467c35b7af123993fa358da95b1250afe5cb1'
RECEIPT75 = '1f2a86c224a89e1b4bba5c094f0e3cc2eada8c24fe86ce0a889ff45dda304c59'
BASE = '4d1f752147fba6506fb1a157dc311ab6d2ae9c620c6048f072b2658bc17e95ae'
BOOT = 76030
ORDER = {RUN:('V','P','D'),SEEK:('D','V','P')}


def sealed_source(z,seal,key):
    raw = z.read('experiment/receipt.json')
    rec = json.loads(raw)
    require(digest(raw)==key and rec['seal']==digest(z.read('sealed.sha256'))==seal,'Predecessor receipt')
    for manifest in ('sealed.sha256','design.sha256'):
        for line in z.read(manifest).decode().splitlines():
            h,n = line.split()
            require(digest(z.read(n))==h,'Changed input '+n)
    require(digest(z.read('plan.json'))==rec['plan'],'Wrong source plan')
    return rec


def checked_file(z,rec,name):
    raw = z.read('experiment/main/'+name)
    require(raw==z.read('experiment/replay/'+name) and digest(raw)==rec['proof']['files'][name],'Bad '+name)
    return raw


def opponents():
    path = im.STORE/'verified-step-20261214-EAhZnJdE.zip'
    require(digest(path.read_bytes())=='6b062921022b429d569c4d1a4eb90bf7e0eda8763d8f1b7bce83da6fb6e7706c','R69')
    with ZipFile(path) as z, TemporaryDirectory() as tmp:
        z.extractall(tmp)
        ack = im.trusted.reenter(Path(tmp),digest(z.read('sealed.sha256')),im.HEAD)
        state = read(Path(tmp)/'experiment/commit/main/current.json')
        require(ack['state']==sha(state)==im.STATE and ack['games']==0,'R69 current')
    bank,roles = {},{}
    for s in SIDES:
        pool = state['models'][s]
        history, = [k for k in pool if k.startswith('b3537c9b' if s==SEEK else '26528c14')]
        ids = [state['pointers'][s],state['fixed'][s],history]
        require(len({im.content(s,pool[k]) for k in ids})==3,'Repeated role')
        for k in ids:
            l.policy(state,s,k)
        bank[s] = {k:pool[k] for k in ids}
        roles[OTHER[s]] = ids
    require([bank[SEEK][k]['version'] for k in roles[RUN][:2]]==['intercept/1','scan/1']
            and roles[SEEK][0].startswith('de4238d0') and bank[RUN][roles[SEEK][1]]['version']=='direct/1'
            and bank[RUN][roles[SEEK][0]]['parent']==roles[SEEK][2],'Unexpected assignments')
    return dict(roles=roles,models=bank,head=im.HEAD,state=im.STATE)


def import_source(protected=False):
    if not protected:
        old.guard()
    require(digest(ZIP75.read_bytes())==ARCHIVE75 and digest(g.ZIP.read_bytes())==g.ARCHIVE,'Archive mismatch')
    with ZipFile(ZIP75) as z:
        r = sealed_source(z,SEAL75,RECEIPT75)
        tables = {k:json.loads(checked_file(z,r,k+'.json')) for k in ('retired','reserved','unused')}
        union = {k:v for tab in tables.values() for k,v in tab.items()}
        require(list(map(len,tables.values()))==[1408,32,96] and len(union)==len(set(union.values()))==1536
                and sha(union)==BASE,'Ledger mismatch')
    src = opponents()
    with ZipFile(g.ZIP) as z:
        r = sealed_source(z,g.SEAL,g.RECEIPT)
        plan = json.loads(z.read('plan.json'))
        require(not plan['fixture'] and all(plan['source'][k]==v for k,v in src.items())
                and plan['conditions']==im.schedule(plan['dev']),'Source roster or streams')
        raw = checked_file(z,r,'development.jsonl')
        rows = list(map(json.loads,raw.splitlines()))
        require(len(rows)==len(plan['conditions'])==256,'Incomplete original records')
        graphs = {m['name']:m for m in plan['dev']}
        boards = {k:a.sg.board(m['n'],m['edges']) for k,m in graphs.items()}
        mixed = defaultdict(list)
        jobs = []
        actions = 0
        for j,(row,job) in enumerate(zip(rows,plan['conditions'])):
            s,name = job['side'],job['graph']
            key = src['roles'][s][job['seat']]
            require((row['condition'],row['opponent'],len(row['games']))==(j,key,8),'Source condition')
            opponent = l.policy(src,OTHER[s],key)
            start = graphs[name]['starts'][job['opening']]
            games = []
            for v,game in zip(job['vectors'],row['games']):
                actor = (a.rg if s==RUN else a.gen).policy(v)
                value,n = old.audit_game(game,boards[name],start,s,actor,opponent,job['stream'],False)
                actions += n
                games.append((value,game[1]))
            if 0<sum(y==1 for y,_ in games)<8:
                mixed[s].append((j,boards[name],start[2],games))
            jobs.append({k:v for k,v in job.items() if k!='vectors'})
        require(actions==r['proof']['train_actions'],'Original action count')
        bank = json.loads(checked_file(z,r,'models.json'))
        parents = {}
        for s in SIDES:
            (key,m), = [(k,t) for k,t in bank.items() if (t['side'],t['method'])==(s,'W')]
            trace = json.loads(checked_file(z,r,s+'-W.json'))
            old.check_gradients(trace,mixed[s],'W',s)
            require(key==sha(m) and m['provenance']==sha(trace) and m['theta']==trace['path'][-1]
                    and trace['games']==digest(raw) and trace['plan']==r['plan'],'Parent identity')
            im.policy(m)
            parents[s] = dict(key=key,model=m)
    return dict(ledgers=tables,source=src,parents=parents,archive74=g.ARCHIVE,archive75=ARCHIVE75,
                records=digest(raw),actions=actions,dev=plan['dev'],jobs=jobs,rows=rows)


PRIOR = 'fe8b193a62a9c521138d103baa4b349dc7dd0877b7616f0ea91dff7f2b90e430'


def prior(root):
    data = read(root/'prior.json')
    require(sha(data)==PRIOR,'Wrong source material')
    return data


def batch(seen):
    graphs = []
    for fam in a.sg.FAMILIES:
        for n in range(32,48):
            name = f'r76/test/{fam}/{n}'
            for attempt in range(4):
                rng = Random(f'76010/{name}/{attempt}')
                tree = {(rng.randrange(1,i),i) for i in range(2,n+1)}
                extra = rng.sample(sorted(set(combinations(range(1,n+1),2))-tree),2 if fam=='two_cycles' else n//2)
                graph = dict(name=name,family=fam,n=n,attempt=attempt,edges=sorted(tree.union(extra)))
                sig = a.prev.invariant(graph)
                if sig not in seen:
                    seen.add(sig)
                    break
            else:
                raise ValueError('No fresh graph')
            start, = a.duel.openings(a.sg.board(n,graph['edges']),'76011/'+name,1)
            graphs.append(dict(**graph,signature=sig,starts=[start],streams=[f'76013/{len(graphs)}/{i}' for i in (0,1)]))
    return graphs


def literal(data):
    b = pre.fixture()['board']
    data['dev'] = [dict(b,name='example',starts=[b['start']])]
    jobs,rows = [],[]
    for s in SIDES:
        for k,pattern in enumerate(('WWTTLLLL','WLLLLLLL','TTTLLLLL','LLLLLLLL')):
            jobs.append(dict(graph='example',side=s,seat=k%2,opening=0,stream='literal/'+str(len(rows))))
            rows.append(dict(condition=len(rows),opponent=data['source']['roles'][s][k%2],
                             games=[g.literal_game(s,val) for val in pattern]))
    data.update(jobs=jobs,rows=rows,records=sha(rows))


def prepare(root,dummy):
    require(not (root/'plan.json').exists(),'No replan')
    data = prior(root)
    if dummy:
        b = pre.fixture()['board']
        test = [dict(**b,name=f'literal/{j}',family=a.sg.FAMILIES[j//16],starts=[b['start']],streams=['0','1'])
                for j in range(32)]
        attempts,union = 0,BASE
    else:
        im.design(root)
        base = {k:v for table in data['ledgers'].values() for k,v in table.items()}
        require(sha(base)==BASE,'Prior ledger')
        test = batch(set(base.values()))
        union = sha(l.extend(base,test))
        attempts = sum(x['attempt']+1 for x in test)
    l.write(root,'plan.json',dict(fixture=dummy,prior=PRIOR,roles=data['source']['roles'],order=ORDER,
            parents={s:data['parents'][s]['key'] for s in SIDES},test=test,attempts=attempts,union=union,
            bootstrap=BOOT,penalty=.005,steps=80))


def inputs(root,seal):
    data,plan = prior(root),read(root/'plan.json')
    require(plan['prior']==PRIOR and plan['roles']==data['source']['roles'] and a.duel.TURNS==12
            and plan['parents']=={s:data['parents'][s]['key'] for s in SIDES}
            and plan['order']=={s:list(ORDER[s]) for s in SIDES}
            and (plan['bootstrap'],plan['penalty'],plan['steps'])==(BOOT,.005,80),'Plan drift')
    if seal=='fixture':
        require(plan['fixture'],'Fixture only')
        literal(data)
    else:
        require(not plan['fixture'] and digest((root/'sealed.sha256').read_bytes())==seal,'Bad seal')
        for line in (root/'sealed.sha256').read_text().splitlines():
            h,name = line.split()
            require(digest((root/name).read_bytes())==h,'Sealed drift')
        im.design(root)
        base = {k:v for t in data['ledgers'].values() for k,v in t.items()}
        require(sha(base)==BASE and sha(l.extend(base,plan['test']))==plan['union']
                and plan['attempts']==sum(x['attempt']+1 for x in plan['test'])<=128,'Ledger')
        for j,x in enumerate(plan['test']):
            b = a.sg.board(x['n'],x['edges'])
            start, = x['starts']
            s,r,e = start
            require(x['n']==32+j%16 and x['attempt'] in range(4) and x['name']==f"r76/test/{x['family']}/{x['n']}"
                    and len(x['edges'])==x['n']-1+(2 if j<16 else x['n']//2)
                    and x['streams']==[f'76013/{j}/0',f'76013/{j}/1']
                    and 2<=b.distance[s][r]<=6 and 3<=b.distance[r][e]<=6
                    and abs(b.distance[s][e]-b.distance[r][e])<=1,'Invalid test graph')
    return plan,data


def first(side,b,exit,hi,lo):
    p = int(side==RUN)
    for t,(u,v) in enumerate(zip(hi,lo)):
        if u==v:
            continue
        require(t>0 and u[1-p]==v[1-p] and hi[:t]==lo[:t],'Different prefix or simultaneous rival')
        def view(path):
            return a.duel.observe(b,tuple(z[p] for z in path[:t]),path[t-1][1-p],exit)
        obs = view(hi)
        require(obs==view(lo) and u[p] in obs.legal and v[p] in obs.legal,'Bad divergence view')
        x = dict(zip(obs.legal,im.features(side,b,obs)))
        return [t,u[p],v[p],sha(hi[:t]),[i-j for i,j in zip(x[u[p]],x[v[p]])]]
    raise ValueError('Unequal outcomes without divergence')


def preferences(data):
    graphs = {x['name']:x for x in data['dev']}
    boards = {k:a.sg.board(x['n'],x['edges']) for k,x in graphs.items()}
    out = {s:[] for s in SIDES}
    for job,row in zip(data['jobs'],data['rows']):
        s,k = job['side'],job['graph']
        games = [d.own(s,t) for t in row['games']]
        top = max(y for y,_ in games)
        if all(y==top for y,_ in games):
            continue
        goal = graphs[k]['starts'][job['opening']][2]
        pairs = [[i,j,*first(s,boards[k],goal,hi,lo)] for i,(x,hi) in enumerate(games) if x==top
                 for j,(y,lo) in enumerate(games) if y<top]
        out[s].append(dict(condition=row['condition'],kind='V' if top==1 else 'extra',pairs=pairs))
    return out


def coverage(groups):
    diffs,actions = Counter(),Counter()
    used = set()
    for group in groups:
        k = group['condition']
        for i,j,t,x,y,prefix,z in group['pairs']:
            diffs[tuple(z)] += 1
            actions[k,prefix,x,y] += 1
            used.update(((k,i),(k,j)))
    nonzero = {k:n for k,n in diffs.items() if any(k)}
    return dict(conditions=len(groups),games=len(used),pairs=sum(diffs.values()),
                nonzero=sum(nonzero.values()),effective_conditions=sum(any(any(p[-1]) for p in r['pairs']) for r in groups),
                unique_vectors=len(nonzero),duplicate_vectors=sum(nonzero.values())-len(nonzero),
                opposite_vectors=sum(tuple(-x for x in k) in nonzero for k in nonzero)//2,
                repeated_local=sum(actions.values())-len(actions),
                opposite_local=sum((k,t,j,i) in actions for k,t,i,j in actions)//2)


def fit(groups):
    weights = defaultdict(list)
    for group in groups:
        for pair in group['pairs']:
            weights[tuple(pair[-1])].append(1/(len(groups)*len(group['pairs'])))
    items = [(x,fsum(ws)) for x,ws in weights.items()]
    rate = 1/(.01+fsum(w*sum(v*v for v in x) for x,w in items)/4)
    path,loss = [[0.]*7],[]
    for _ in range(80):
        theta = path[-1]
        terms,grad = [],[]
        for x,w in items:
            z = fsum(u*v for u,v in zip(theta,x))
            q = exp(-abs(z))
            terms.append(w*(max(0.,-z)+log1p(q)))
            scale = -w*(q if z>=0 else 1)/(1+q)
            grad.append([scale*v for v in x])
        loss.append(fsum(terms)+.005*fsum(t*t for t in theta))
        after = [t-rate*(fsum(c)+.01*t) for t,c in zip(theta,zip(*grad))]
        require(len(after)==7 and all(map(isfinite,after)),'Nonfinite update')
        path.append(after)
    return dict(path=path,rate=rate,loss=loss,conditions=[[r['condition'],len(r['pairs'])] for r in groups])


def train(folder,plan,data):
    groups = preferences(data)
    l.write(folder,'pairs.json',groups)
    info = {s:{k:coverage([q for q in group if k=='D' or q['kind']==k]) for k in ('V','extra','D')}
            for s,group in groups.items()}
    l.write(folder,'coverage.json',info)
    if not all(info[s][k]['nonzero'] for s in SIDES for k in ('V','extra')):
        return 'no-signal'
    bank = {p['key']:p['model'] for p in data['parents'].values()}
    for s in SIDES:
        for arm in ('D','V'):
            subset = [x for x in groups[s] if arm=='D' or x['kind']=='V']
            result = fit(subset)
            result.update(plan=sha(plan),records=data['records'],pairs=sha(subset),arm=arm,side=s)
            l.write(folder,s+'-'+arm+'.json',result)
            model = dict(api=im.API,side=s,method=arm,theta=result['path'][-1],provenance=sha(result))
            bank[sha(model)] = model
    l.write(folder,'models.json',bank)
    return sha(bank)


def measures(cases):
    out = g.stats(cases)
    per_graph = Counter()
    for name,x,y in cases:
        per_graph[name] += int(x==-1)-int(y==-1)
    out.update(saved=sum(per_graph.values()),less_loss=sum(v>0 for v in per_graph.values()),
               more_loss=sum(v<0 for v in per_graph.values()))
    return out


def report(checked,evidence):
    out = checked(evidence)
    _,events = checked.engine.project(evidence)
    require(len(events)==384,'Missing conditions')
    names = {name:j for j,name in enumerate(evidence.graphs)}
    out['effects'] = {}
    for target,ref in checked.engine.pairs():
        saved,wins = [0]*32,[0]*32
        groups = defaultdict(list)
        for slot,row in events.items():
            x,y = row[ref][0],row[target][0]
            saved[names[slot.graph]] += int(x==-1)-int(y==-1)
            wins[names[slot.graph]] += int(y==1)-int(x==1)
            for k in ('total',slot.family,slot.opponent):
                groups[slot.side,k].append((slot.graph,x,y))
        strata = {s:{k:measures(v) for (side,k),v in groups.items() if side==s} for s in SIDES}
        out['effects'][target+'-'+ref] = dict(strata=strata,saved=saved,wins=wins,
            reduction=sum(saved)/384,win_delta=sum(wins)/384,loss_reduction_ci=bounds(saved,384,BOOT),
            win_ci=bounds(wins,384,BOOT))
    main = out['effects']['D-V']
    gates = dict(interval=main['loss_reduction_ci'][0]>0)
    for panel in checked.engine.book.panels:
        by = main['strata'][panel.side]
        gates[panel.side+'_loss'] = by['total']['saved']>=0
        gates[panel.side+'_win'] = by['total']['wins']>=0
        gates[panel.side+'_history'] = by[panel.opponents[2]]['net']>=0
    return dict(out,gates=gates,support=all(gates.values()))


def evaluate(folder,plan,data,directory):
    bank = read(folder/'models.json')
    panels,actors = [],{}
    for s in SIDES:
        cols = []
        for tag in ORDER[s]:
            method = 'W' if tag=='P' else tag
            (key,m), = [(k,v) for k,v in bank.items() if (v['side'],v['method'])==(s,method)]
            require(sha(m)==key and (tag!='P' or key==plan['parents'][s]),'Bad reload')
            actors[key] = im.policy(m)
            cols.append(Column(tag,key,im.content(s,m)))
        panels.append(Panel(s,tuple(cols),tuple(plan['roles'][s])))
    book = Book('contrasts','P','D','V',tuple(panels),BOOT)

    def execute(checked):
        graphs,slots,rows = {},[],[]
        count = 0
        with (folder/'test.jsonl').open('xb') as log,(folder/'opened.jsonl').open('xb') as opened:
            for x in plan['test']:
                b = a.sg.board(x['n'],x['edges'])
                graphs[x['name']] = x
                if not plan['fixture']:
                    opened.write(encode([x['name'],x['signature']]))
                    opened.flush()
                for p in checked.engine.book.panels:
                    s = p.side
                    for i,stream in enumerate(x['streams']):
                        for j,key in enumerate(p.opponents):
                            rival = l.policy(data['source'],OTHER[s],key)
                            slot = Slot(s,x['family'],x['name'],tuple(x['starts'][0]),stream,key)
                            entries = []
                            for c in p.columns:
                                require(count<1152,'External cap')
                                if plan['fixture']:
                                    game = g.literal_game(s,{'D':'TTTTTL','V':'LWTTTL','P':'WWTLLT'}[c.name][3*i+j])
                                else:
                                    game = a.gen.game(b,slot.start,*d.matchup(s,actors[c.source],rival),stream)
                                entries.append(Entry(c.source,c.content,str(count),game))
                                log.write(encode(dict(side=s,graph=x['name'],stream=stream,opponent=key,
                                                      id=c.source,tag=c.name,game=game)))
                                count += 1
                            slots.append(slot)
                            rows.append((slot,tuple(entries)))
        require(count==1152,'Incomplete panel')
        return report(checked,Evidence(graphs,tuple(slots),tuple(rows)))
    return pre.before(book,execute,sources=directory)


def manifest(folder):
    return {p.name:digest(p.read_bytes()) for p in folder.iterdir()
            if p.name in ('models.json','coverage.json','pairs.json') or p.name.startswith(('runners-','seekers-'))}


def invoke(*args):
    return json.loads(subprocess.check_output([sys.executable,'-B','-m','harness.preference',*map(str,args)]))


def command(root,seal,mode,track=None):
    from harness import preference_audit as audit
    if seal=='fixture' or mode in ('check-fit','check-test','verify'):
        old.guard(literal=seal=='fixture')
    if mode in ('check-fit','check-test','verify'):
        previous = sys.getprofile()
        def forbid(frame,event,arg):
            if event=='call' and frame.f_code.co_name in ('train','fit','batch','evaluate') and frame.f_code.co_filename==__file__:
                raise RuntimeError('Read-only worker')
            previous(frame,event,arg)
        sys.setprofile(forbid)
    if mode=='prepare':
        prepare(root,seal=='fixture')
        return 'planned'
    plan,data = inputs(root,seal)
    dest = root/'experiment'
    if mode=='verify':
        if not plan['fixture']:
            require(sha(import_source(protected=True))==PRIOR,'Source drift')
        return audit.verify_bundle(dest,seal,plan,data)
    if mode=='run':
        dest.mkdir()
        proofs = []
        for t in TRACKS:
            folder = dest/t
            folder.mkdir()
            identity = invoke(root,seal,'fit',t)
            proof = invoke(root,seal,'check-fit',t)
            require(identity==proof['models'],'Unverified fit')
            l.write(folder,'fit-proof.json',proof)
            if identity=='no-signal':
                l.write(dest,'stop.json',dict(reason=identity,track=t,seal=seal))
                return identity
            invoke(root,seal,'test',t)
            proofs.append(invoke(root,seal,'check-test',t))
        receipt = dict(seal=seal,plan=sha(plan),proof=old.match(dest,proofs))
        l.write(dest,'receipt.json',receipt)
        return sha(receipt)
    require(track in TRACKS,'Unknown track')
    folder = dest/track
    if mode=='fit':
        return train(folder,plan,data)
    if mode=='check-fit':
        return audit.check_fit(plan,data,folder)
    proof = read(folder/'fit-proof.json')
    require(proof['files']==manifest(folder) and proof['plan']==sha(plan)
            and proof['models']==sha(read(folder/'models.json')),'Training handoff')
    if mode=='test':
        output = evaluate(folder,plan,data,proof['directory'])
        l.write(folder,'report.json',output)
        for k,t in data['ledgers'].items():
            if k=='retired' and not plan['fixture']:
                t = l.extend(t,plan['test'])
            l.write(folder,k+'.json',t)
        return sha(output)
    require(mode=='check-test','Bad phase')
    return audit.check_test(plan,data,folder,proof)


if __name__=='__main__':
    print(json.dumps(command(Path(sys.argv[1]),*sys.argv[2:]),sort_keys=True))
