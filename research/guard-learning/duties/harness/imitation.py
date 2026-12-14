"""Single round of winner imitation versus imitation of all games from the same mixed conditions."""
from collections import Counter, defaultdict
from itertools import combinations
from math import exp, fsum, isfinite, log
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json
import subprocess
import sys

from harness import verified_step as trusted, reinforce, report_preflight as pre
from harness.bilateral import a,d,l,digest,encode,read,require,sha
from harness.named_report import Column,Panel,Book,Slot,Entry,Evidence,bounds

STORE = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
ARCHIVE = '95317d93c3820ebe170dfdca9112b8cc9d8f2d58079373f0125ed1c49c199457'
PREV = '817bcf6ab403451a02776100f59e6c649a2f31e05e8a0cf4847c4d351e8fe8c7'
RECEIPT = '36ac700eb96080e9d5e8be26ce2dbed680748de976a310970658a0b121445179'
EXCLUDE = 'dd666a5f459f2dc69fdd214b974cf08755b7115abd153f93d437dedea4d1abc9'
HEAD = '84380f2aea9749961396a0679a45d2609910cf4e71a1cd836071f3bbbc5f4882'
STATE = '73ae8634996c07315fca4071b9e4d20071e84c00ea31e8fd3c133ca676454454'
RUN,SEEK = SIDES = a.SIDES
OTHER = {RUN:SEEK,SEEK:RUN}
ORDER = {RUN:('W','I','U'),SEEK:('U','W','I')}
ARMS,TRACKS = ('W','U'),('main','replay')
BOOT = 74030
API = 'room-duel/1:conditional-logit/1'


def sources():
    path = STORE/'frozen-test-20261214-Ba4EGSpg.zip'
    require(digest(path.read_bytes())==ARCHIVE,'R73 ZIP')
    with ZipFile(path) as z:
        raw = z.read('experiment/receipt.json')
        require(digest(z.read('sealed.sha256'))==PREV and digest(raw)==RECEIPT,'R73 seal/receipt')
        receipt = json.loads(raw)
        require(not receipt['fixture'] and receipt['seal']==PREV,'Wrong predecessor')
        for line in z.read('sealed.sha256').decode().splitlines():
            h,n = line.split()
            require(digest(z.read(n))==h,'Broken seal')
        for track in TRACKS:
            for n,h in receipt['proof']['files'].items():
                require(digest(z.read(f'experiment/{track}/{n}'))==h,'R73 proof binding')
        tables = {k:json.loads(z.read('experiment/main/'+k+'.json')) for k in ('retired','reserved','unused')}
    union = {k:v for t in tables.values() for k,v in t.items()}
    require([len(t) for t in tables.values()]==[1280,32,96] and len(union)==len(set(union.values()))==1408
            and sha(union)==EXCLUDE,'Exclusions')
    path = STORE/'verified-step-20261214-EAhZnJdE.zip'
    require(digest(path.read_bytes())=='6b062921022b429d569c4d1a4eb90bf7e0eda8763d8f1b7bce83da6fb6e7706c','R69 ZIP')
    with ZipFile(path) as z,TemporaryDirectory() as tmp:
        z.extractall(tmp)
        ack = trusted.reenter(Path(tmp),digest(z.read('sealed.sha256')),HEAD)
        state = json.loads(z.read('experiment/commit/main/current.json'))
        require(sha(state)==ack['state']==STATE and ack['step']==3,'R69 current')
    bank,roles = {},{}
    for s in SIDES:
        pool = state['models'][s]
        history, = [k for k in pool if k.startswith('b3537c9b' if s==SEEK else '26528c14')]
        ids = [state['pointers'][s],state['fixed'][s],history]
        bank[s] = {k:pool[k] for k in ids}
        roles[OTHER[s]] = ids
        require(len({content(s,pool[k]) for k in ids})==3,'Roster overlap')
        for k in ids:
            l.policy(state,s,k)
    require([bank[SEEK][k]['version'] for k in roles[RUN][:2]]==['intercept/1','scan/1']
            and roles[SEEK][0].startswith('de4238d0') and bank[RUN][roles[SEEK][1]]['version']=='direct/1'
            and bank[RUN][roles[SEEK][0]]['parent']==roles[SEEK][2],'Bad train or test assignment')
    return dict(receipt=RECEIPT,head=HEAD,state=STATE,prior=EXCLUDE,roles=roles,models=bank),tables,union


def content(side,m):
    if 'theta' in m:
        return sha([side,API,m['theta']])
    return sha([side,'room-duel/1',m.get('weights') if m.get('weights') is not None else m['version']])


def vectors(side,j,i,k):
    rng = Random(f'74001/{side}/{j}/{i}/{k}')
    return [[rng.randint(-8,8) for _ in range(7)] for _ in range(8)]


def schedule(graphs):
    return [dict(side=s,graph=g['name'],opening=i,seat=k,stream=f'74012/{s}/{j}/{i}/{k}',
                 vectors=vectors(s,j,i,k)) for s in SIDES for j,g in enumerate(graphs) for i in range(2) for k in range(2)]


def batch(phase,seen):
    out = []
    for family in a.sg.FAMILIES:
        for n in range(32,48):
            name = f'r74/{phase}/{family}/{n}'
            for attempt in range(4):
                rng = Random(f'74010/{name}/{attempt}')
                tree = {(rng.randrange(1,j),j) for j in range(2,n+1)}
                pool = sorted(set(combinations(range(1,n+1),2))-tree)
                edges = sorted(tree.union(rng.sample(pool,2 if family=='two_cycles' else n//2)))
                g = dict(name=name,n=n,family=family,edges=edges,attempt=attempt)
                sig = a.prev.invariant(g)
                if sig not in seen:
                    seen.add(sig)
                    break
            else:
                raise ValueError('Cell exhausted')
            starts = a.duel.openings(a.sg.board(n,edges),'74011/'+name,2 if phase=='dev' else 1)
            streams = [] if phase=='dev' else [f'74013/{len(out)}/{r}' for r in range(2)]
            out.append(dict(**g,signature=sig,starts=starts,streams=streams))
    return out


def design(root):
    for line in (root/'design.sha256').read_text().splitlines():
        h,name = line.split()
        require(digest((root/name).read_bytes())==h,'Changed '+name)
    d.c.sources((root/'source.sha256').read_bytes())


def prepare(root,dummy=False):
    require(not (root/'plan.json').exists(),'No replan')
    src,_,union = sources()
    if dummy:
        board = pre.fixture()['board']
        dev,test = [[dict(**board,name=f'literal/{phase}/{j}',family=a.sg.FAMILIES[j%2 if phase=='dev' else j//16],
                          starts=[board['start']]*(2 if phase=='dev' else 1),streams=['0','1'])
                     for j in range(2 if phase=='dev' else 32)] for phase in ('dev','test')]
        attempts = 0
    else:
        design(root)
        seen = set(union.values())
        dev,test = batch('dev',seen),batch('test',seen)
        union = l.extend(l.extend(union,dev),test)
        attempts = sum(g['attempt']+1 for g in dev+test)
    l.write(root,'plan.json',dict(fixture=dummy,source=src,dev=dev,test=test,conditions=schedule(dev),
            attempts=attempts,exclusion=sha(union),order=ORDER,arms=ARMS,bootstrap=BOOT,steps=80,penalty=0.005))


def inputs(root,seal):
    plan = read(root/'plan.json')
    src,tables,base = sources()
    require(src==plan['source'] and a.duel.TURNS==12 and plan['conditions']==schedule(plan['dev'])
            and plan['order']=={s:list(ORDER[s]) for s in SIDES} and plan['arms']==list(ARMS)
            and (plan['bootstrap'],plan['steps'],plan['penalty'])==(BOOT,80,0.005),'Plan drift')
    if seal=='fixture':
        require(plan['fixture'] is True,'Fixture only')
    else:
        require(not plan['fixture'] and digest((root/'sealed.sha256').read_bytes())==seal,'Not sealed')
        for line in (root/'sealed.sha256').read_text().splitlines():
            h,name = line.split()
            require(digest((root/name).read_bytes())==h,'Sealed input drift')
        design(root)
        require(sha(l.extend(l.extend(base,plan['dev']),plan['test']))==plan['exclusion']
                and plan['attempts']==sum(g['attempt']+1 for g in plan['dev']+plan['test'])<=256,'Contamination')
        for phase in ('dev','test'):
            for j,g in enumerate(plan[phase]):
                board = a.sg.board(g['n'],g['edges'])
                require(g['name']==f"r74/{phase}/{g['family']}/{g['n']}" and g['n']==32+j%16 and g['attempt'] in range(4)
                        and len(g['edges'])==g['n']-1+(2 if j<16 else g['n']//2)
                        and g['streams']==([] if phase=='dev' else [f'74013/{j}/0',f'74013/{j}/1'])
                        and len(g['starts'])==len({tuple(sorted(t[:2])) for t in g['starts']})==(2 if phase=='dev' else 1),
                        'Wrong graph schedule')
                for s,r,e in g['starts']:
                    require(2<=board.distance[s][r]<=6 and 3<=board.distance[r][e]<=6
                            and abs(board.distance[s][e]-board.distance[r][e])<=1,'Bad opening')
    return plan,tables


def features(side,board,view):
    if side==RUN:
        return reinforce.features(board,view)
    other,here = view.visible,view.trail[-1]
    moves = () if other is None else board.links[other]
    hits = {i:[j for j in moves if j==i or (i==other and j==here)] for i in view.legal}
    risk = {j:(sum(j in row for row in hits.values()),board.distance[j][view.exit]) for j in moves}
    safe = min(risk.values(),default=None)
    return [[sum(board.distance[j][view.exit]+1==board.distance[other][view.exit] for j in hits[i]),
             len(hits[i]),sum(risk[j]==safe for j in hits[i]),-board.distance[i][view.exit],
             -board.distance[i].get(other,0),len(board.links[i]),int(i in view.trail)] for i in view.legal]


def policy(m):
    side,theta = m['side'],m['theta']
    require(m['api']==API and len(theta)==7 and all(type(x) is float and isfinite(x) for x in theta),'Bad logit')
    def choose(board,v,draw):
        scores = {i:fsum(t*f for t,f in zip(theta,x)) for i,x in zip(v.legal,features(side,board,v))}
        return a.duel._best(v.legal,draw,lambda i:-scores[i])
    return a.duel.Policy(API,choose)


def collect(folder,plan):
    src,dev = plan['source'],plan['dev']
    boards = {g['name']:a.sg.board(g['n'],g['edges']) for g in dev}
    roster = {g['name']:g for g in dev}
    literal = pre.fixture()
    seen,rows = set(),[]
    with (folder/'development.jsonl').open('xb') as log,(folder/'opened-dev.jsonl').open('xb') as opened:
        for n,job in enumerate(plan['conditions']):
            g,side = roster[job['graph']],job['side']
            board,start = boards[g['name']],tuple(g['starts'][job['opening']])
            key = src['roles'][side][job['seat']]
            opponent = l.policy(src,OTHER[side],key)
            if not plan['fixture'] and g['name'] not in seen:
                opened.write(encode([g['name'],g['signature']]))
                opened.flush()
                seen.add(g['name'])
            games = []
            for trial,weights in enumerate(job['vectors']):
                require(n<256 and trial<8,'Development cap')
                if plan['fixture']:
                    result = ('WLLLLTTT','WWWWTTLL','TTTTLLLL','WWWWWWWW')[n%4][trial]
                    path = literal['paths'][literal['own_path'][side][result]]
                    game = (dict(W=1,L=-1,T=0)[result]*(1 if side==SEEK else -1),path)
                else:
                    actor = (a.rg if side==RUN else a.gen).policy(weights)
                    game = a.gen.game(board,start,*d.matchup(side,actor,opponent),job['stream'])
                games.append(game)
            row = dict(condition=n,opponent=key,games=games)
            log.write(encode(row))
            rows.append(row)
    return rows


def dataset(plan,rows,side):
    groups = defaultdict(list)
    graphs = {g['name']:g for g in plan['dev']}
    mixed = []
    for job,row in zip(plan['conditions'],rows):
        if job['side']!=side:
            continue
        wins = [j for j,game in enumerate(row['games']) if d.own(side,game)[0]==1]
        count = len(wins)
        name = job['graph']
        for k in ('total',graphs[name]['family'],row['opponent']):
            groups[k].append((name,count))
        if 0<count<8:
            mixed.append((job,row,wins))
    def counts(items):
        return dict(all=sum(n==8 for _,n in items),none=sum(n==0 for _,n in items),
                    mixed=sum(0<n<8 for _,n in items),graphs=len({g for g,n in items if 0<n<8}),
                    wins=sum(n for _,n in items),mixed_wins=sum(n for _,n in items if 0<n<8))
    return mixed,{k:counts(v) for k,v in groups.items()}


def samples(dev,mixed,side,arm):
    seat = int(side==RUN)
    boards = {g['name']:a.sg.board(g['n'],g['edges']) for g in dev}
    goals = {g['name']:g['starts'] for g in dev}
    data,selected = [],[]
    for job,row,wins in mixed:
        board = boards[job['graph']]
        goal = goals[job['graph']][job['opening']][2]
        use = wins if arm=='W' else range(8)
        for ix in use:
            path = row['games'][ix][1]
            den = len(mixed)*len(use)*(len(path)-1)
            selected.append([row['condition'],ix,len(path)-1,den])
            for t in range(1,len(path)):
                v = a.duel.observe(board,tuple(p[seat] for p in path[:t]),path[t-1][1-seat],goal)
                x = features(side,board,v)
                data.append((tuple(tuple(a-b for a,b in zip(r,x[0])) for r in x),v.legal.index(path[t][seat]),den))
    return data,selected


def fit(data):
    # Subtracting the first row from all choices preserves softmax and the range bound.
    bins = defaultdict(list)
    for x,y,den in data:
        bins[x,y].append(1/den)
    cases = [(x,y,fsum(ws)) for (x,y),ws in bins.items() if len(set(x))>1]
    constant = fsum(fsum(ws)*log(len(x)) for (x,y),ws in bins.items() if len(set(x))==1)
    rate = 1/(0.01+fsum(w*sum((max(c)-min(c))**2 for c in zip(*x))/4 for x,y,w in cases))
    theta = [0.]*7
    trace = [theta]
    losses = []
    for step in range(80):
        grads,parts = [],[]
        for x,y,w in cases:
            logits = [fsum(t*f for t,f in zip(theta,r)) for r in x]
            m = max(logits)
            p = [exp(z-m) for z in logits]
            norm = fsum(p)
            parts.append(w*(log(norm)+m-logits[y]))
            grads.append([w*(fsum(q*f for q,f in zip(p,col))/norm-x[y][j]) for j,col in enumerate(zip(*x))])
        losses.append(constant+fsum(parts)+0.005*fsum(t*t for t in theta))
        theta = [t-rate*(fsum(g)+0.01*t) for t,g in zip(theta,zip(*grads))]
        require(len(theta)==7 and all(map(isfinite,theta)),'Invalid update')
        trace.append(theta)
    return dict(rate=rate,path=trace,loss_before=losses,rows=len(data),
                effective=sum(len(set(x))>1 for x,_,_ in data))


def train(folder,plan):
    rows = collect(folder,plan)
    coverage,sets = {},{}
    for side in SIDES:
        mixed,coverage[side] = dataset(plan,rows,side)
        sets[side] = {k:samples(plan['dev'],mixed,side,k) for k in ARMS}
    l.write(folder,'coverage.json',coverage)
    if not all(any(len(set(x))>1 for x,_,_ in data) for ds in sets.values() for data,_ in ds.values()):
        return 'no-signal'
    models = {}
    for side in SIDES:
        for arm,(data,chosen) in sets[side].items():
            trace = fit(data)
            trace.update(chosen=chosen,side=side,arm=arm,plan=sha(plan),games=digest((folder/'development.jsonl').read_bytes()))
            l.write(folder,side+'-'+arm+'.json',trace)
            m = dict(api=API,side=side,method=arm,theta=trace['path'][-1],provenance=sha(trace))
            models[sha(m)] = m
    l.write(folder,'models.json',models)
    return sha(models)


def win_report(checked,evidence):
    contrasts = checked(evidence)['contrasts']
    book = checked.engine.book
    # Apply the same checked role bindings. Win differences retain draws in the denominator.
    _,events = checked.engine.project(evidence)
    graphs = {name:j for j,name in enumerate(evidence.graphs)}
    blocks = [0]*32
    summary,gates = {},{}
    for p in book.panels:
        values = defaultdict(list)
        for slot,methods in events.items():
            if slot.side!=p.side:
                continue
            old,new = methods['U'][0],methods['W'][0]
            change = int(new==1)-int(old==1)
            blocks[graphs[slot.graph]] += change
            for group in ('total',slot.opponent,slot.family):
                values[group].append((slot.graph,old,new))
        def stats(rows):
            moves = Counter()
            diff = defaultdict(int)
            names = {1:'win',-1:'loss',0:'draw'}
            for graph,x,y in rows:
                moves[names[x]+'>'+names[y]] += 1
                diff[graph] += int(y==1)-int(x==1)
            return dict(n=len(rows),wins=sum(diff.values()),net=sum(y-x for _,x,y in rows),
                        transitions=moves,changed_graphs=len({g for g,x,y in rows if x!=y}),
                        gained=sum(v>0 for v in diff.values()),lost=sum(v<0 for v in diff.values()))
        s = {k:stats(rows) for k,rows in values.items()}
        summary[p.side] = s
        gates[p.side+'_success'] = s['total']['wins']>0
        gates[p.side+'_net'] = s['total']['net']>=0
        gates[p.side+'_history'] = s[p.opponents[2]]['wins']>=0
    require(len(events)==384,'Missing test cells')
    interval = bounds(blocks,384,BOOT)
    gates['interval'] = interval[0]>0
    return dict(contrasts=contrasts,win_blocks=blocks,win_delta=sum(blocks)/384,win_interval=interval,
                strata=summary,gates=gates,support=all(gates.values()))


def evaluate(folder,plan,directory):
    src,bank = plan['source'],read(folder/'models.json')
    panels,actors = [],{}
    for side in SIDES:
        cols = []
        for tag in ORDER[side]:
            if tag=='I':
                key = src['roles'][OTHER[side]][0]
                model = src['models'][side][key]
                actor = l.policy(src,side,key)
            else:
                (key,model), = [(k,m) for k,m in bank.items() if (m['side'],m['method'])==(side,tag)]
                actor = policy(model)
            require(sha(model)==key,'Reload mismatch')
            cols.append(Column(tag,key,content(side,model)))
            actors[key] = actor
        panels.append(Panel(side,tuple(cols),tuple(src['roles'][side])))
    book = Book('contrasts','I','W','U',tuple(panels),BOOT)
    def execute(checked):
        graphs,slots,rows = {},[],[]
        count = 0
        literal = pre.fixture()
        with (folder/'test.jsonl').open('xb') as log,(folder/'opened-test.jsonl').open('xb') as opened:
            for g in plan['test']:
                board = a.sg.board(g['n'],g['edges'])
                graphs[g['name']] = g
                if not plan['fixture']:
                    opened.write(encode([g['name'],g['signature']]))
                    opened.flush()
                for p in checked.engine.book.panels:
                    s = p.side
                    for r,stream in enumerate(g['streams']):
                        for k,key in enumerate(p.opponents):
                            rival = l.policy(src,OTHER[s],key)
                            slot = Slot(s,g['family'],g['name'],tuple(g['starts'][0]),stream,key)
                            entries = []
                            for c in p.columns:
                                require(count<1152,'External cap')
                                if plan['fixture']:
                                    y = {'W':'WLLLLT','U':'LTTTTT','I':'WWTLLT'}[c.name][3*r+k]
                                    trace = literal['paths'][literal['own_path'][s][y]]
                                    game = (dict(W=1,L=-1,T=0)[y]*(1 if s==SEEK else -1),trace)
                                else:
                                    game = a.gen.game(board,slot.start,*d.matchup(s,actors[c.source],rival),stream)
                                entries.append(Entry(c.source,c.content,str(count),game))
                                log.write(encode(dict(side=s,graph=g['name'],stream=stream,opponent=key,
                                                      id=c.source,tag=c.name,game=game)))
                                count += 1
                            slots.append(slot)
                            rows.append((slot,tuple(entries)))
        require(count==1152,'Incomplete panel')
        return win_report(checked,Evidence(graphs,tuple(slots),tuple(rows)))
    return pre.before(book,execute,sources=directory)


def invoke(*args):
    return json.loads(subprocess.check_output([sys.executable,'-B','-m','harness.imitation',*map(str,args)]))


def train_material(folder):
    return {p.name:digest(p.read_bytes()) for p in folder.iterdir() if p.name in
            ('development.jsonl','coverage.json','opened-dev.jsonl','models.json')
            or p.name.startswith(('runners-','seekers-'))}


def command(root,seal,mode,track=None):
    from harness import imitation_audit as audit
    if mode=='prepare':
        prepare(root)
        return 'sealed design'
    if seal=='fixture' or mode in ('verify','check-fit','check-test'):
        audit.guard(literal=seal=='fixture')
    if mode=='literal':
        prepare(root,True)
        return 'literal'
    plan,tables = inputs(root,seal)
    dest = root/'experiment'
    if mode=='verify':
        return audit.verify_bundle(dest,seal,plan,tables)
    if mode=='run':
        dest.mkdir()
        proofs = []
        for t in TRACKS:
            folder = dest/t
            folder.mkdir()
            identity = invoke(root,seal,'train',t)
            fit_proof = invoke(root,seal,'check-fit',t)
            require(fit_proof['models']==identity,'Unverified training state')
            l.write(folder,'training-audit.json',fit_proof)
            if identity=='no-signal':
                l.write(dest,'stop.json',dict(reason='no-signal',track=t,seal=seal))
                return 'no-signal'
            invoke(root,seal,'test',t)
            proofs.append(invoke(root,seal,'check-test',t))
        proof = audit.match(dest,proofs)
        receipt = dict(seal=seal,plan=sha(plan),proof=proof)
        l.write(dest,'receipt.json',receipt)
        return sha(receipt)
    require(track in TRACKS,'Unknown track')
    folder = dest/track
    if mode=='train':
        return train(folder,plan)
    if mode=='check-fit':
        return audit.check_fit(plan,folder)
    proof = read(folder/'training-audit.json')
    require(proof['files']==train_material(folder) and proof['plan']==sha(plan)
            and proof['models']==sha(read(folder/'models.json')),'Training handoff')
    if mode=='test':
        report = evaluate(folder,plan,proof['directory'])
        l.write(folder,'report.json',report)
        for k,t in tables.items():
            if k=='retired' and not plan['fixture']:
                t = l.extend(l.extend(t,plan['dev']),plan['test'])
            l.write(folder,k+'.json',t)
        return sha(report)
    require(mode=='check-test','Bad phase')
    return audit.check_test(plan,tables,folder,proof)


if __name__=='__main__':
    print(json.dumps(command(Path(sys.argv[1]),*sys.argv[2:]),sort_keys=True))
