"""Frozen-parent exploration versus matched random directions. No league effects."""
from collections import Counter, defaultdict
from itertools import combinations
from math import fsum, sqrt, isclose
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json
import subprocess
import sys

from harness import imitation as im, imitation_audit as old
from harness.imitation import a,d,l,read,sha,digest,require,encode,pre,SIDES,OTHER,RUN,SEEK,TRACKS
from harness.named_report import Book,Panel,Column,Slot,Entry,Evidence,bounds

ZIP = im.STORE/'imitation-20261214-bdnry0Ak.zip'
ARCHIVE = 'a855c852debb7450598d814978311812ac3715ff94e2ffd21158782fd9e789fa'
SEAL = '74b65ceee20fb3471fd0bebe9d1b9e6461acd00decf2e41585261dbf4dd7a4b8'
RECEIPT = '50b8cb58117f704cd3e2ac271cf9134f029cc38d48295cbab0fbe3c3d65fbdce'
BASE = '44992c86976c5810ea05c6c2be8576cdf4ea0c4ad1a0cdfe6034ca31f3058e80'
ARMS = ('C','T')
ORDER = {RUN:('T','P','C'),SEEK:('C','P','T')}
BOOT = 75030


def unit(v):
    norm = sqrt(fsum(x*x for x in v))
    return [x/norm for x in v] if norm else [0.]*7


def explore(direction,parent,arm):
    shift = unit(parent) if arm=='T' else [0.]*7
    return [x+y for x,y in zip(shift,unit(direction))]


def import_source():
    """Read both training manifests. Deserialize only development, fit and ledger evidence."""
    old.guard()
    require(digest(ZIP.read_bytes())==ARCHIVE,'Wrong predecessor')
    with ZipFile(ZIP) as z,TemporaryDirectory() as tmp:
        root = Path(tmp)
        receipt = json.loads(z.read('experiment/receipt.json'))
        require(sha(receipt)==RECEIPT and receipt['seal']==SEAL,'R74 receipt')
        names = ['design.sha256','sealed.sha256','plan.json']
        for manifest in ('design.sha256','sealed.sha256'):
            names += [line.split()[1] for line in z.read(manifest).decode().splitlines()]
        z.extractall(tmp,sorted(set(names)))
        plan,ledgers = im.inputs(root,SEAL)
        require(sha(plan)==receipt['plan'] and not plan['fixture'],'R74 plan')
        folder = root/'experiment/main'
        for name,h in receipt['proof']['files'].items():
            if name in ('test.jsonl','report.json','opened-test.jsonl'):
                continue
            path = 'experiment/main/'+name
            raw = z.read(path)
            require(digest(raw)==h and raw==z.read('experiment/replay/'+name),'Prior training evidence')
            z.extract(path,tmp)
        proof = old.check_fit(plan,folder)
        require(proof==read(folder/'training-audit.json') and proof['actions']==receipt['proof']['train_actions'],
                'Prior independent reconstruction')
        ledgers['retired'] = l.extend(l.extend(ledgers['retired'],plan['dev']),plan['test'])
        base = {k:v for tab in ledgers.values() for k,v in tab.items()}
        require([len(tab) for tab in ledgers.values()]==[1344,32,96] and len(base)==len(set(base.values()))==1472
                and sha(base)==BASE and all(t==read(folder/(k+'.json')) for k,t in ledgers.items()),'R74 ledger')
        bank = read(folder/'models.json')
        rows = old.log_rows(folder/'development.jsonl')
        parents,winners,checks = {},{},{}
        for s in SIDES:
            (key,model), = [(k,x) for k,x in bank.items() if x['method']=='W' and x['side']==s]
            fit = read(folder/(s+'-W.json'))
            require(sha(model)==key and model['theta']==fit['path'][-1] and sha(fit)==model['provenance'],
                    'Parent identity')
            im.policy(model)
            mixed,_ = im.dataset(plan,rows,s)
            winners[s] = [({'graph':job['graph'],'opening':job['opening']},
                           {'condition':row['condition'],'games':[g if i in ids else None
                             for i,g in enumerate(row['games'])]},ids) for job,row,ids in mixed]
            data,selected = im.samples(plan['dev'],winners[s],s,'W')
            require(selected==fit['chosen'] and len(data)==fit['rows'],'Parent winner labels')
            theta = model['theta']
            factor = sqrt(fsum(t*t for t in theta))
            require(factor>0 and all(isclose(x*factor,t,abs_tol=1e-14) for x,t in zip(unit(theta),theta)),
                    'Positive scaling')
            for x,_,_ in data:
                for row in x:
                    after = fsum(w*f for w,f in zip(unit(theta),row))
                    before = fsum(w*f for w,f in zip(theta,row))
                    require(isclose(after*factor,before,rel_tol=1e-12,abs_tol=1e-12),'Logit direction')
            parents[s] = dict(key=key,model=model)
            checks[s] = dict(conditions=len(mixed),games=len(selected),turns=len(data),labels=sha(selected),
                             norm=factor,effective=fit['effective'])
        return dict(archive=ARCHIVE,seal=SEAL,receipt=RECEIPT,training=proof['files']['development.jsonl'],
                    parent=parents,checks=checks,source=plan['source'],dev=plan['dev'],winners=winners,
                    ledgers=ledgers)


def schedule(dev):
    rows = []
    for side in SIDES:
        for j,g in enumerate(dev):
            for k in range(2):
                rng = Random(f'75001/{side}/{j}/{k}')
                v = [[rng.randint(-8,8) for _ in range(7)] for _ in range(8)]
                rows.append(dict(side=side,graph=g['name'],seat=k,opening=0,vectors=v,stream=f'75012/{side}/{j}/{k}'))
    return rows


def batch(phase,seen):
    graphs = []
    for fam in a.sg.FAMILIES:
        for n in range(32,48):
            name = f'r75/{phase}/{fam}/{n}'
            for attempt in range(4):
                rng = Random(f'75010/{name}/{attempt}')
                tree = {(rng.randrange(1,i),i) for i in range(2,n+1)}
                extra = rng.sample(sorted(set(combinations(range(1,n+1),2))-tree),2 if fam=='two_cycles' else n//2)
                g = dict(name=name,family=fam,n=n,attempt=attempt,edges=sorted(tree.union(extra)))
                sig = a.prev.invariant(g)
                if sig not in seen:
                    seen.add(sig)
                    break
            else:
                raise ValueError('No fresh graph')
            start, = a.duel.openings(a.sg.board(n,g['edges']),'75011/'+name,1)
            streams = [] if phase=='dev' else [f'75013/{len(graphs)}/{i}' for i in range(2)]
            graphs.append(dict(**g,signature=sig,starts=[start],streams=streams))
    return graphs


ORIGIN = 'dd9606699cd94be24f02b1ee4ef62f9c5d5505b874a5c6ca6b5ecd8f8034469d'


def origin(root):
    data = read(root/'origin.json')
    require(sha(data)==ORIGIN and data['source']['head']==im.HEAD and data['source']['state']==im.STATE,
            'Wrong training source')
    return data


def union(data):
    banks = data['ledgers']
    out = {k:v for bank in banks.values() for k,v in bank.items()}
    require(sha(out)==BASE and len(set(out.values()))==1472,'Exclusion')
    return out


def prepare(root,dummy=False):
    require(not (root/'plan.json').exists(),'No replan')
    data = origin(root)
    base = union(data)
    if dummy:
        b = pre.fixture()['board']
        dev,test = [[dict(**b,name=f'literal/{phase}/{j}',family=a.sg.FAMILIES[j%2 if phase=='dev' else j//16],
                          starts=[b['start']],streams=['0','1'])
                     for j in range(2 if phase=='dev' else 32)] for phase in ('dev','test')]
        attempts = 0
    else:
        im.design(root)
        seen = set(base.values())
        dev,test = batch('dev',seen),batch('test',seen)
        base = l.extend(l.extend(base,dev),test)
        attempts = sum(g['attempt']+1 for g in dev+test)
    l.write(root,'plan.json',dict(fixture=dummy,origin=ORIGIN,dev=dev,test=test,conditions=schedule(dev),
            attempts=attempts,exclusion=sha(base),order=ORDER,arms=ARMS,bootstrap=BOOT,roles=data['source']['roles'],
            parents={s:data['parent'][s]['key'] for s in SIDES},steps=80,penalty=.005,old_mass=.5))


def inputs(root,seal):
    data,plan = origin(root),read(root/'plan.json')
    require(plan['origin']==ORIGIN and plan['roles']==data['source']['roles'] and a.duel.TURNS==12 and
            plan['parents']=={s:data['parent'][s]['key'] for s in SIDES} and plan['conditions']==schedule(plan['dev'])
            and plan['order']=={s:list(ORDER[s]) for s in SIDES} and plan['arms']==list(ARMS)
            and (plan['bootstrap'],plan['steps'],plan['penalty'],plan['old_mass'])==(BOOT,80,.005,.5),'Plan drift')
    if seal=='fixture':
        require(plan['fixture'] is True,'Fixture only')
    else:
        require(not plan['fixture'] and digest((root/'sealed.sha256').read_bytes())==seal,'Not sealed')
        for line in (root/'sealed.sha256').read_text().splitlines():
            h,name = line.split()
            require(digest((root/name).read_bytes())==h,'Sealed input drift')
        im.design(root)
        require(sha(l.extend(l.extend(union(data),plan['dev']),plan['test']))==plan['exclusion']
                and plan['attempts']==sum(g['attempt']+1 for g in plan['dev']+plan['test'])<=256,'Contamination')
        for phase in ('dev','test'):
            for j,g in enumerate(plan[phase]):
                b = a.sg.board(g['n'],g['edges'])
                start, = g['starts']
                s,r,e = start
                require(g['name']==f"r75/{phase}/{g['family']}/{g['n']}" and g['n']==32+j%16 and g['attempt'] in range(4)
                        and len(g['edges'])==g['n']-1+(2 if j<16 else g['n']//2)
                        and g['streams']==([] if phase=='dev' else [f'75013/{j}/0',f'75013/{j}/1'])
                        and 2<=b.distance[s][r]<=6 and 3<=b.distance[r][e]<=6
                        and abs(b.distance[s][e]-b.distance[r][e])<=1,'Bad graph, opening or stream')
    return plan,data


def literal_game(side,result):
    fixture = pre.fixture()
    return (dict(W=1,L=-1,T=0)[result]*(1 if side==SEEK else -1),
            fixture['paths'][fixture['own_path'][side][result]])


def collect(folder,plan,data):
    graphs = {g['name']:g for g in plan['dev']}
    seen,rows = set(),[]
    with (folder/'development.jsonl').open('xb') as log,(folder/'opened-dev.jsonl').open('xb') as opened:
        for n,job in enumerate(plan['conditions']):
            g,s = graphs[job['graph']],job['side']
            board,start = a.sg.board(g['n'],g['edges']),tuple(g['starts'][0])
            key = plan['roles'][s][job['seat']]
            rival = l.policy(data['source'],OTHER[s],key)
            if not plan['fixture'] and g['name'] not in seen:
                opened.write(encode([g['name'],g['signature']]))
                opened.flush()
                seen.add(g['name'])
            games = {arm:[] for arm in ARMS}
            for arm in ARMS:
                for i,v in enumerate(job['vectors']):
                    require(n<128 and i<8,'Development cap')
                    theta = explore(v,data['parent'][s]['model']['theta'],arm)
                    actor = im.policy(dict(api=im.API,side=s,theta=theta))
                    if plan['fixture']:
                        seq = {'C':['WLLLLTTT','WWTTTTLL','TTTTLLLL','WWWWWWWW'],
                               'T':['WWLLLLTT','TTTTLLLL','WWWWTTLL','WLLLLTTT']}
                        game = literal_game(s,seq[arm][n%4][i])
                    else:
                        game = a.gen.game(board,start,*d.matchup(s,actor,rival),job['stream'])
                    games[arm].append(game)
            row = dict(condition=n,opponent=key,games=games)
            log.write(encode(row))
            rows.append(row)
    return rows


def train(folder,plan,data):
    rows = collect(folder,plan,data)
    coverage,sets = {},{}
    graphs = {g['name']:g for g in plan['dev']}
    for s in SIDES:
        previous = im.samples(data['dev'],data['winners'][s],s,'W')
        coverage[s] = {}
        for arm in ARMS:
            subset = [dict(row,games=row['games'][arm]) for row in rows]
            mixed,counts = im.dataset(plan,subset,s)
            current = im.samples(plan['dev'],mixed,s,'W')
            for group,c in counts.items():
                games = [row['games'] for job,row in zip(plan['conditions'],subset) if job['side']==s
                         and group in ('total',row['opponent'],graphs[job['graph']]['family'])]
                c['losses'] = sum(d.own(s,t)[0]<0 for gs in games for t in gs)
                c['draws'] = len(games)*8-c['wins']-c['losses']
                c['turns'] = sum(len(row['games'][i][1])-1 for job,row,ids in mixed for i in ids
                                 if group in ('total',row['opponent'],graphs[job['graph']]['family']))
            coverage[s][arm] = counts
            sets[s,arm] = previous,current
    l.write(folder,'coverage.json',coverage)
    if not all(any(len(set(x))>1 for x,_,_ in new[0]) for _,new in sets.values()):
        return 'no-signal'
    bank = {p['key']:p['model'] for p in data['parent'].values()}
    for (s,arm),batches in sets.items():
        matrix = [(x,y,2*den) for obs,_ in batches for x,y,den in obs]
        chosen = [[[j,i,n,2*den] for j,i,n,den in ids] for _,ids in batches]
        trace = im.fit(matrix)
        trace.update(chosen=chosen,side=s,arm=arm,plan=sha(plan),prior=data['training'],
                     games=digest((folder/'development.jsonl').read_bytes()))
        l.write(folder,s+'-'+arm+'.json',trace)
        m = dict(api=im.API,side=s,method=arm,theta=trace['path'][-1],provenance=sha(trace),parent=plan['parents'][s])
        bank[sha(m)] = m
    l.write(folder,'models.json',bank)
    return sha(bank)


def stats(records):
    moves,diff = Counter(),Counter()
    for graph,x,y in records:
        name = {1:'win',-1:'loss',0:'draw'}
        moves[name[x]+'>'+name[y]] += 1
        diff[graph] += int(y==1)-int(x==1)
    return dict(n=len(records),wins=sum(diff.values()),net=sum(y-x for _,x,y in records),transitions=moves,
                changed_graphs=len({g for g,x,y in records if x!=y}),
                gained=sum(v>0 for v in diff.values()),lost=sum(v<0 for v in diff.values()))


def report(checked,evidence):
    result = checked(evidence)
    _,events = checked.engine.project(evidence)
    require(len(events)==384,'Test denominator')
    graphs = {name:j for j,name in enumerate(evidence.graphs)}
    wins = {}
    for target,ref in checked.engine.pairs():
        pair = target+'-'+ref
        blocks,groups = [0]*32,defaultdict(list)
        for slot,items in events.items():
            x,y = items[ref][0],items[target][0]
            blocks[graphs[slot.graph]] += int(y==1)-int(x==1)
            for key in ('total',slot.family,slot.opponent):
                groups[slot.side,key].append((slot.graph,x,y))
        strata = {s:{k:stats(v) for (side,k),v in groups.items() if side==s} for s in SIDES}
        entry = dict(blocks=blocks,delta=sum(blocks)/384,interval=bounds(blocks,384,BOOT),strata=strata)
        if target=='T':
            gates = dict(interval=entry['interval'][0]>0)
            for p in checked.engine.book.panels:
                cell = strata[p.side]
                gates[p.side+'_success'] = cell['total']['wins']>=int(ref=='P')
                gates[p.side+'_net'] = cell['total']['net']>=0
                if ref=='P':
                    gates[p.side+'_history'] = cell[p.opponents[2]]['wins']>=0
            entry.update(gates=gates,support=all(gates.values()))
        wins[pair] = entry
    return dict(result,wins=wins)


def evaluate(folder,plan,data,directory):
    bank = read(folder/'models.json')
    panels,actors = [],{}
    for s in SIDES:
        cols = []
        for tag in ORDER[s]:
            if tag=='P':
                key = plan['parents'][s]
                model = bank[key]
                require(model==data['parent'][s]['model'],'Wrong first generation')
            else:
                (key,model), = [(k,m) for k,m in bank.items() if (m['side'],m['method'])==(s,tag)]
            require(sha(model)==key,'Reload mismatch')
            cols.append(Column(tag,key,im.content(s,model)))
            actors[key] = im.policy(model)
        panels.append(Panel(s,tuple(cols),tuple(plan['roles'][s])))
    book = Book('contrasts','P','T','C',tuple(panels),BOOT)

    def execute(checked):
        graphs,slots,rows = {},[],[]
        count = 0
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
                            rival = l.policy(data['source'],OTHER[s],key)
                            slot = Slot(s,g['family'],g['name'],tuple(g['starts'][0]),stream,key)
                            entries = []
                            for c in p.columns:
                                require(count<1152,'External cap')
                                if plan['fixture']:
                                    game = literal_game(s,{'T':'WLLLLT','C':'LTTTTT','P':'WWTLLT'}[c.name][3*r+k])
                                else:
                                    game = a.gen.game(board,slot.start,*d.matchup(s,actors[c.source],rival),stream)
                                entries.append(Entry(c.source,c.content,str(count),game))
                                log.write(encode(dict(side=s,graph=g['name'],stream=stream,opponent=key,
                                                      id=c.source,tag=c.name,game=game)))
                                count += 1
                            slots.append(slot)
                            rows.append((slot,tuple(entries)))
        require(count==1152,'Incomplete panel')
        return report(checked,Evidence(graphs,tuple(slots),tuple(rows)))
    return pre.before(book,execute,sources=directory)


def invoke(*args):
    return json.loads(subprocess.check_output([sys.executable,'-B','-m','harness.guided',*map(str,args)]))


def command(root,seal,mode,track=None):
    from harness import guided_audit as audit
    if mode=='prepare':
        prepare(root)
        return 'design checked'
    if seal=='fixture' or mode in ('verify','check-fit','check-test'):
        old.guard(literal=seal=='fixture')
    if mode=='literal':
        require(seal=='fixture','Literal only')
        prepare(root,True)
        return 'literal'
    plan,data = inputs(root,seal)
    dest = root/'experiment'
    if mode=='verify':
        if not plan['fixture']:
            require(sha(import_source())==ORIGIN,'Old sample change')
        return audit.verify_bundle(dest,seal,plan,data)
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
        receipt = dict(seal=seal,plan=sha(plan),proof=old.match(dest,proofs))
        l.write(dest,'receipt.json',receipt)
        return sha(receipt)
    require(track in TRACKS,'Unknown track')
    folder = dest/track
    if mode=='train':
        return train(folder,plan,data)
    if mode=='check-fit':
        return audit.check_fit(plan,data,folder)
    proof = read(folder/'training-audit.json')
    require(proof['files']==im.train_material(folder) and proof['plan']==sha(plan)
            and proof['models']==sha(read(folder/'models.json')),'Training handoff')
    if mode=='test':
        output = evaluate(folder,plan,data,proof['directory'])
        l.write(folder,'report.json',output)
        for k,t in data['ledgers'].items():
            if k=='retired' and not plan['fixture']:
                t = l.extend(l.extend(t,plan['dev']),plan['test'])
            l.write(folder,k+'.json',t)
        return sha(output)
    require(mode=='check-test','Bad phase')
    return audit.check_test(plan,data,folder,proof)


if __name__=='__main__':
    print(json.dumps(command(Path(sys.argv[1]),*sys.argv[2:]),sort_keys=True))
