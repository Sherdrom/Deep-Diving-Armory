"""Keep the R76 action pairs, use one fixed continuation after each forced action."""
from collections import Counter,defaultdict
from itertools import combinations
from math import exp,fsum,isfinite,log1p
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json
import subprocess
import sys

from harness import preference as m, preference_audit as pa
from harness.preference import im,old,a,d,l,read,sha,digest,require,encode,pre,SIDES,OTHER,RUN,SEEK,TRACKS
from harness.named_report import Book,Panel,Column,Slot,Entry,Evidence,bounds

ZIP76 = im.STORE/'preference-20261214-yxsPvmDn.zip'
ARCHIVE = '504940285560f7517d6fad90467d06c42748d8cb87da79583d3c80203832530d'
SEAL = 'f3b448b01133081e6325cadf0f6a3fa4a82bea748ec0cc79cf7409c8fd0f9378'
RECEIPT = '90a32be05e95502e3fd9c9143585ef8185fb52f384cdbf2d28a1807b800ab7ff'
BASE = '5577a1790faea5d138e3ca672a5f9bad8439573f307445cd2c3d972e99c88c24'
ORDER = {RUN:('D','V','C'),SEEK:('C','V','D')}
BOOT = 77030


def branch_key(index,path,turn,seat):
    return (index,tuple(map(tuple,path[:turn])),path[turn][seat])


def inventory(source):
    # Full joint prefixes, not hashes, determine equality. An index refers to one original shared stream.
    keys = {}
    refs = {}
    for s in SIDES:
        refs[s] = []
        for group in source['groups'][s]:
            n = group['condition']
            games = source['rows'][n]['games']
            ids = []
            for i,j,t,x,y,prefix,z in group['pairs']:
                duo = []
                for trial,action in ((i,x),(j,y)):
                    key = branch_key(n,games[trial][1],t,int(s==RUN))
                    require(key[-1]==action and sha(key[1])==prefix,'Bad branch label')
                    duo.append(keys.setdefault(key,len(keys)))
                ids.append(duo)
            refs[s].append(ids)
    return list(keys),refs


def source_archive():
    data = m.import_source(protected=True)
    require(sha(data)==m.PRIOR and digest(ZIP76.read_bytes())==ARCHIVE,'R74/R76 records')
    with ZipFile(ZIP76) as z, TemporaryDirectory() as tmp:
        rec = m.sealed_source(z,SEAL,RECEIPT)
        require(digest(z.read('prior.json'))==m.PRIOR,'Wrong R74 projection')
        plan = json.loads(z.read('plan.json'))
        require(not plan['fixture'] and plan['prior']==m.PRIOR and plan['roles']==data['source']['roles'],'R76 plan')
        root = Path(tmp)
        for name in rec['proof']['files']:
            if name in ('test.jsonl','report.json','opened.jsonl'):
                continue
            (root/name).write_bytes(m.checked_file(z,rec,name))
        proof = pa.check_fit(plan,data,root)
        require(proof==read(root/'fit-proof.json'),'R76 fit audit')
        groups = read(root/'pairs.json')
        require(groups==m.preferences(data),'Ordered pair mismatch')
        tables = {k:read(root/(k+'.json')) for k in ('retired','reserved','unused')}
        require(tables['retired']==l.extend(data['ledgers']['retired'],plan['test'])
                and all(tables[k]==data['ledgers'][k] for k in ('reserved','unused')),'Ledger change')
        union = {k:v for bank in tables.values() for k,v in bank.items()}
        require(list(map(len,tables.values()))==[1440,32,96] and len(union)==len(set(union.values()))==1568
                and sha(union)==BASE==plan['union'],'R76 exclusion')
        data.update(groups=groups,bank=read(root/'models.json'),ledgers=tables,receipt=RECEIPT,archive76=ARCHIVE)
    keys,refs = inventory(data)
    counts = []
    for s in SIDES:
        stat = m.coverage(groups[s])
        counts.append((len(refs[s]),stat['pairs'],stat['opposite_local'],len({i for rows in refs[s] for pair in rows for i in pair})))
    require(counts==[(106,1177,15,560),(84,948,3,421)] and len(keys)==981,'Pair/cache census')
    return data


SOURCE = 'b8d11bb60532778d689d4771feeb4ed12827c38b9697075328559543a922f13c'


def prior(root):
    data = read(root/'source.json')
    require(sha(data)==SOURCE,'Untrusted record')
    return data


def literal(data):
    # Two scenarios on a tiny board. The two possible first moves each have both
    # a winning and a losing suffix. Only these handwritten paths are replayed.
    board = dict(n=9,name='example',starts=[[1,2,9]],edges=[[1,3],[1,4],[1,5],[2,3],[2,5],[2,6],
                 [3,7],[4,7],[5,7],[6,7],[5,9],[6,9],[3,9],[4,9],[7,8]])
    rows,jobs = [],[]
    for n,s in enumerate(SIDES):
        if s==RUN:
            games = [[-1 if y==9 else 1,[[1,2],[3,x],[7,y]]] for x in (5,6) for y in (9,7)]
            games += [[1,[[1,2],[3,3]]]]*4
        else:
            games = [[1 if y==9 else -1,[[1,2],[x,5],[y,9]]] for x in (3,4) for y in (9,7)]
            games += [[1,[[1,2],[5,5]]]]*4
        rows.append(dict(condition=n,opponent=data['source']['roles'][s][0],games=games))
        jobs.append(dict(side=s,graph='example',opening=0,seat=0,stream='literal/'+s))
    data.update(dev=[board],jobs=jobs,rows=rows,records=sha(rows))
    data['groups'] = pa.reconstruct(data)


def batch(seen):
    graphs = []
    for fam in a.sg.FAMILIES:
        for n in range(32,48):
            name = f'r77/test/{fam}/{n}'
            for attempt in range(4):
                rng = Random(f'77010/{name}/{attempt}')
                tree = {(rng.randrange(1,i),i) for i in range(2,n+1)}
                extra = rng.sample(sorted(set(combinations(range(1,n+1),2))-tree),2 if fam=='two_cycles' else n//2)
                graph = dict(name=name,family=fam,n=n,attempt=attempt,edges=sorted(tree.union(extra)))
                sig = a.prev.invariant(graph)
                if sig not in seen:
                    seen.add(sig)
                    break
            else:
                raise ValueError('Exhausted structural draws')
            opening, = a.duel.openings(a.sg.board(n,graph['edges']),'77011/'+name,1)
            graphs.append(dict(**graph,signature=sig,starts=[opening],streams=[f'77013/{len(graphs)}/{i}' for i in (0,1)]))
    return graphs


def prepare(root,dummy):
    require(not (root/'plan.json').exists(),'No replan')
    data = prior(root)
    if dummy:
        literal(data)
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
    keys,refs = inventory(data)
    l.write(root,'plan.json',dict(fixture=dummy,source=SOURCE,roles=data['source']['roles'],order=ORDER,
            bank=sha(data['bank']),pairs=sha(data['groups']),keys=sha(keys),references=sha(refs),test=test,
            attempts=attempts,union=union,bootstrap=BOOT,penalty=.005,steps=80,cap=[981,1152]))


def inputs(root,seal):
    data,plan = prior(root),read(root/'plan.json')
    if seal=='fixture':
        require(plan['fixture'],'Fixture only')
        literal(data)
    else:
        require(not plan['fixture'] and digest((root/'sealed.sha256').read_bytes())==seal,'Bad seal')
        for line in (root/'sealed.sha256').read_text().splitlines():
            h,name = line.split()
            require(digest((root/name).read_bytes())==h,'Sealed input changed')
        im.design(root)
        base = {k:v for table in data['ledgers'].values() for k,v in table.items()}
        require(sha(base)==BASE and sha(l.extend(base,plan['test']))==plan['union']
                and plan['attempts']==sum(x['attempt']+1 for x in plan['test'])<=128,'Ledger')
        for j,x in enumerate(plan['test']):
            b = a.sg.board(x['n'],x['edges'])
            start, = x['starts']
            s,r,e = start
            require(x['n']==32+j%16 and x['attempt'] in range(4) and x['name']==f"r77/test/{x['family']}/{x['n']}"
                    and len(x['edges'])==x['n']-1+(2 if j<16 else x['n']//2)
                    and x['streams']==[f'77013/{j}/0',f'77013/{j}/1']
                    and 2<=b.distance[s][r]<=6 and 3<=b.distance[r][e]<=6
                    and abs(b.distance[s][e]-b.distance[r][e])<=1,'Invalid test graph')
    keys,refs = inventory(data)
    require(plan['source']==SOURCE and plan['roles']==data['source']['roles'] and a.duel.TURNS==12
            and plan['bank']==sha(data['bank']) and plan['pairs']==sha(data['groups'])
            and plan['keys']==sha(keys) and plan['references']==sha(refs)
            and plan['order']=={s:list(ORDER[s]) for s in SIDES}
            and (plan['bootstrap'],plan['penalty'],plan['steps'],plan['cap'])==(BOOT,.005,80,[981,1152]),'Plan drift')
    return plan,data


def forced(moves,parent):
    """Own moves only. The normal engine advances both random streams on every tick."""
    def choose(board,v,draw):
        t = len(v.trail)
        if t>len(moves):
            return parent.choose(board,v,draw)
        require(moves[t-1] in v.legal,'Illegal forced move')
        return moves[t-1]
    return a.duel.Policy('forced-prefix/1',choose)


def hand_branch(b,start,side,actor,stream,prefix,action):
    path = list(prefix)
    if side==RUN:
        path.append((3,action) if len(prefix)==1 else (7,action))
        if len(prefix)==1 and action!=3:
            path.append((7,9))
        opponent = (3,7)
    else:
        path.append((action,5) if len(prefix)==1 else (action,9))
        if len(prefix)==1 and action!=5:
            path.append((9,9))
        opponent = (5,9)
    rival = a.duel.Policy('literal',lambda b,v,r:opponent[len(v.trail)-1])
    game = a.gen.NET[a.duel.referee(b,start,path)],path
    d.verify(game,b,start,*d.matchup(side,actor,rival),stream)
    return game


def collect(folder,plan,data):
    keys,refs = inventory(data)
    graphs = {x['name']:x for x in data['dev']}
    boards = {k:a.sg.board(x['n'],x['edges']) for k,x in graphs.items()}
    parents = {s:im.policy(data['parents'][s]['model']) for s in SIDES}
    values = []
    with (folder/'branches.jsonl').open('xb') as out:
        for idx,(n,prefix,action) in enumerate(keys):
            require(idx<981,'Branch cap')
            job = data['jobs'][n]
            s,k = job['side'],job['graph']
            board,start = boards[k],tuple(graphs[k]['starts'][job['opening']])
            pos = int(s==RUN)
            actor = forced(tuple(pair[pos] for pair in prefix[1:])+(action,),parents[s])
            if plan['fixture']:
                game = hand_branch(board,start,s,actor,job['stream'],prefix,action)
            else:
                rival = l.policy(data['source'],OTHER[s],data['rows'][n]['opponent'])
                game = a.gen.game(board,start,*d.matchup(s,actor,rival),job['stream'])
            require(tuple(game[1][:len(prefix)])==prefix and game[1][len(prefix)][pos]==action,'Branch drift')
            out.write(encode(dict(key=[n,prefix,action],game=game)))
            values.append(d.own(s,game)[0])
    labels = {}
    for s in SIDES:
        labels[s] = []
        for group,ids in zip(data['groups'][s],refs[s]):
            items = [[i,j,1 if values[i]>values[j] else 0 if values[i]<values[j] else .5] for i,j in ids]
            labels[s].append(dict(condition=group['condition'],items=items))
    l.write(folder,'labels.json',labels)
    return labels


def fit(groups,labels):
    weights = defaultdict(list)
    for group,rel in zip(groups,labels):
        for pair,(_,_,y) in zip(group['pairs'],rel['items']):
            weights[tuple(pair[-1]),y].append(1/(len(groups)*len(group['pairs'])))
    cases = [(x,y,fsum(ws)) for (x,y),ws in weights.items()]
    rate = 1/(.01+fsum(w*sum(v*v for v in x) for x,y,w in cases)/4)
    path,loss = [[0.]*7],[]
    for _ in range(80):
        theta = path[-1]
        terms,grad = [],[]
        for x,y,w in cases:
            z = fsum(u*v for u,v in zip(theta,x))
            q = exp(-abs(z))
            terms.append(w*(max(0.,z)-y*z+log1p(q)))
            scale = w*((1 if z>=0 else q)/(1+q)-y)
            grad.append([scale*v for v in x])
        loss.append(fsum(terms)+.005*fsum(t*t for t in theta))
        after = [t-rate*(fsum(c)+.01*t) for t,c in zip(theta,zip(*grad))]
        require(len(after)==7 and all(map(isfinite,after)),'Nonfinite step')
        path.append(after)
    return dict(path=path,rate=rate,loss=loss,conditions=[[r['condition'],len(r['pairs'])] for r in groups])


def train(folder,plan,data):
    labels = collect(folder,plan,data)
    targets = {s:{y for row in labels[s] for _,_,y in row['items']} for s in SIDES}
    if any(t=={.5} for t in targets.values()) or all(t=={1} for t in targets.values()):
        return 'no-signal'
    bank = data['bank'].copy()
    for s in SIDES:
        trace = fit(data['groups'][s],labels[s])
        trace.update(side=s,source=SOURCE,plan=sha(plan),labels=sha(labels[s]),pairs=sha(data['groups'][s]),
                     branches=digest((folder/'branches.jsonl').read_bytes()),parent=data['parents'][s]['key'])
        l.write(folder,s+'-C.json',trace)
        model = dict(api=im.API,side=s,method='C',theta=trace['path'][-1],provenance=sha(trace))
        bank[sha(model)] = model
    l.write(folder,'models.json',bank)
    return sha(bank)


def report(checked,evidence):
    out = checked(evidence)
    _,events = checked.engine.project(evidence)
    require(len(events)==384,'Missing conditions')
    names = {name:j for j,name in enumerate(evidence.graphs)}
    out['effects'] = {}
    for target,ref in checked.engine.pairs():
        wins = [0]*32
        groups = defaultdict(list)
        for slot,row in events.items():
            x,y = row[ref][0],row[target][0]
            wins[names[slot.graph]] += int(y==1)-int(x==1)
            for k in ('total',slot.family,slot.opponent):
                groups[slot.side,k].append((slot.graph,x,y))
        strata = {s:{k:m.measures(v) for (side,k),v in groups.items() if side==s} for s in SIDES}
        out['effects'][target+'-'+ref] = dict(strata=strata,wins=wins,win_delta=sum(wins)/384,
                                              win_ci=bounds(wins,384,BOOT))
    guard = out['effects']['C-V']['strata']
    gates = dict(interval=out['effects']['C-D']['win_ci'][0]>0,
                 combined_loss=sum(guard[s]['total']['saved'] for s in SIDES)>0)
    for s in SIDES:
        gates[s+'_loss'] = guard[s]['total']['saved']>=0
        gates[s+'_win'] = guard[s]['total']['wins']>=0
    return dict(out,gates=gates,support=all(gates.values()))


def evaluate(folder,plan,data,directory):
    bank = read(folder/'models.json')
    panels,actors = [],{}
    for s in SIDES:
        cols = []
        for tag in ORDER[s]:
            (key,model), = [(k,v) for k,v in bank.items() if (v['side'],v['method'])==(s,tag)]
            require(sha(model)==key and (tag=='C' or data['bank'][key]==model),'Bad reload')
            actors[key] = im.policy(model)
            cols.append(Column(tag,key,im.content(s,model)))
        panels.append(Panel(s,tuple(cols),tuple(plan['roles'][s])))
    book = Book('contrasts','V','C','D',tuple(panels),BOOT)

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
                                    game = m.g.literal_game(s,{'C':'WWTTTL','D':'LWTTTL','V':'WWWLLT'}[c.name][3*i+j])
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
            if p.name in ('models.json','branches.jsonl','labels.json','runners-C.json','seekers-C.json')}


def invoke(*args):
    return json.loads(subprocess.check_output([sys.executable,'-B','-m','harness.unified_suffix',*map(str,args)]))


def command(root,seal,mode,track=None):
    from harness import suffix_audit as audit
    if seal=='fixture' or mode in ('check-fit','check-test','verify','source'):
        old.guard(literal=seal=='fixture')
    if mode in ('check-fit','check-test','verify','source'):
        previous = sys.getprofile()
        def forbid(frame,event,arg):
            if event=='call' and frame.f_code.co_name in ('train','fit','batch','evaluate','collect'):
                raise RuntimeError('Read-only worker')
            previous(frame,event,arg)
        sys.setprofile(forbid)
    if mode=='prepare':
        prepare(root,seal=='fixture')
        return 'planned'
    if mode=='source':
        return sha(source_archive())
    plan,data = inputs(root,seal)
    dest = root/'experiment'
    if mode=='verify':
        if not plan['fixture']:
            require(sha(source_archive())==SOURCE,'Predecessor drift')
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
