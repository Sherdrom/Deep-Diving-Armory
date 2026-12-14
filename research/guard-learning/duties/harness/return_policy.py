"""One-shot suffix searches from a trusted incumbent. No league publication."""
from collections import Counter,defaultdict
from itertools import combinations
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json
import subprocess
import sys

from harness import dual_challenge as h
from harness.dual_challenge import (a,d,l,v,im,pre,old,sha,read,digest,require,encode,Book,Panel,
                                    Column,Slot,Entry,Evidence,bounds,TRACKS,SIDES,RUN,SEEK,OTHER)
from harness.named_report import Report,Blocked

ZIP78 = im.STORE/'challenge-20261214-lcdqLuK7.zip'
ARCHIVE = 'daf52aae724ad1756bfe3cb0ef0ed0e3bf9421c8ea9cfc65ffeecdeaf203e1fe'
SEAL = '59b2b7e05ca1c7ae4527f61e8dd4505314311767ce2e60992a4f4327434bb5dd'
HEAD = 'b13925f6c94d1639b3f2e1f7a084f7a4264ebeb813f3defceb504013c6493c9c'
BASE = 'b2f2c588762666382b0fa804c9322cfeb5d9d34d023cf287b5546ed0c51b5beb'
API = 'room-duel/1:imitation-max/return-1'
PHASE = {'train':79000,'test':79100}
TAGS = {RUN:('I','M','U'),SEEK:('U','I','M')}


def source():
    require(digest(ZIP78.read_bytes())==ARCHIVE and digest(h.ZIP69.read_bytes())==h.ARCHIVE69,'Archive drift')
    with TemporaryDirectory() as tmp,ZipFile(ZIP78) as z:
        root = Path(tmp)
        z.extractall(root)
        ack = h.reenter(root,SEAL,*h.inputs(root,SEAL))
        require(ack['receipt']==HEAD and not any(r['eligible'] for r in ack['outcome'].values()),'Old verdict')
        ledgers = {k:read(root/'experiment/settled'/(k+'.json')) for k in ('retired','reserved','unused')}
        roster = read(root/'plan.json')['spec']['roles']['A']
    merged = {k:v for t in ledgers.values() for k,v in t.items()}
    require([len(t) for t in ledgers.values()]==[1504,32,96] and sha(merged)==BASE
            and len(merged)==len(set(merged.values()))==1632,'Exclusions')
    with TemporaryDirectory() as tmp,ZipFile(h.ZIP69) as z:
        root = Path(tmp)
        z.extractall(root)
        seal = digest(z.read('sealed.sha256'))
        proof = v.reenter(root,seal,im.HEAD)
        tickets = read(root/'experiment/commit/receipt.json')['tickets']
        state = read(root/'experiment/commit/main/current.json')
        require(proof['state']==sha(state)==im.STATE and set(tickets)==set(TRACKS),'Trusted snapshot')
        for s in SIDES:
            require(h.opponents(state,s)[0]==roster[s],'Opposition changed')
            for k in roster[s]:
                l.policy(state,OTHER[s],k)
        return dict(archive78=ARCHIVE,receipt78=HEAD,seal78=SEAL,archive69=h.ARCHIVE69,seal69=seal,
                    head=im.HEAD,tickets=tickets,state=state,roles=roster,ledgers=ledgers)


def vectors(side):
    rng = Random('79020/'+side)
    return [[rng.randint(-8,8) for _ in range(7)] for _ in range(8)]


def trigger(b,trail):
    # Decision index is one-based. Only visited rooms with at least two options qualify.
    return next((k+1 for k in range(2,len(trail)) if trail[k]==trail[k-2] and len(b.links[trail[k]])>=2),None)


def actor(side,base,theta,always=False):
    def choose(b,view,draw):
        if not always and trigger(b,view.trail) is None:
            return base.choose(b,view,draw)
        rows = im.features(side,b,view)
        costs = {i:-sum(t*x for t,x in zip(theta,row)) for i,row in zip(view.legal,rows)}
        return a.duel._best(view.legal,draw,costs.get)
    return a.duel.Policy(API+('/U' if always else '/M'),choose)


def first(b,s,path):
    return trigger(b,[step[int(s==RUN)] for step in path[:-1]])


def generate(phase,base,literal):
    offset = PHASE[phase]
    graphs,seen = [],set(base.values())
    for family in a.sg.FAMILIES:
        for n in range(32,48):
            name = f'r79/{phase}/{family}/{n}'
            streams = [f'{offset+13}/{len(graphs)}/{i}' for i in (0,1)]
            if literal:
                b = pre.fixture()['board']
                graphs.append(dict(**b,name=name,family=family,starts=[b['start']],streams=streams))
                continue
            for attempt in range(4):
                rng = Random(f'{offset+10}/{name}/{attempt}')
                tree = {(rng.randrange(1,i),i) for i in range(2,n+1)}
                extra = rng.sample(sorted(set(combinations(range(1,n+1),2))-tree),2 if family=='two_cycles' else n//2)
                g = dict(name=name,family=family,n=n,attempt=attempt,edges=sorted(tree.union(extra)))
                sig = a.prev.invariant(g)
                if sig not in seen:
                    seen.add(sig)
                    break
            else:
                raise ValueError('Structure attempts exhausted')
            start, = a.duel.openings(a.sg.board(n,g['edges']),f'{offset+11}/{name}',1)
            graphs.append(dict(**g,signature=sig,starts=[start],streams=streams))
    return graphs


def extend(base,phase,graphs,literal):
    if literal:
        require(graphs==generate(phase,base,True),'Invalid fixture')
        return base
    for j,g in enumerate(graphs):
        b = a.sg.board(g['n'],g['edges'])
        (x,y,z), = g['starts']
        require(g['attempt'] in range(4) and g['n']==32+j%16 and
                g['name']==f"r79/{phase}/{g['family']}/{g['n']}" and
                g['streams']==[f'{PHASE[phase]+13}/{j}/{i}' for i in (0,1)] and
                len(g['edges'])==g['n']-1+(2 if j<16 else g['n']//2) and
                2<=b.distance[x][y]<=6 and 3<=b.distance[y][z]<=6 and
                abs(b.distance[x][z]-b.distance[y][z])<=1,'Invalid structure or stream')
    return l.extend(base,graphs)


def slots(src,graphs,sides,phase):
    for j,g in enumerate(graphs):
        b = a.sg.board(g['n'],g['edges'])
        for s in sides:
            for key in src['roles'][s][:(2 if phase=='train' else 3)]:
                for stream in g['streams']:
                    yield j,b,Slot(s,g['family'],g['name'],tuple(g['starts'][0]),stream,key)


def hand(s,which,slot,tag):
    # Handwritten paths with a common two-step prefix, or no eligible return.
    if slot.stream.endswith('/0'):
        return [1,[[4,8],[3,3]]]
    trace = [[4,8],[5,3],[4,8]]
    good = tag in ('M','1') and which in ('both',s)
    if s==SEEK:
        return [int(good),trace+([[3,3]] if good else [[11,3],[4,8]]*5)]
    return [-int(good),trace+([[5,3],[6,2],[7,1]] if good else [[5,9],[4,8]]*5)]


def play(src,plan,b,slot,policy,tag):
    if plan['literal']:
        return hand(slot.side,plan['literal'],slot,tag)
    foe = l.policy(src['state'],OTHER[slot.side],slot.opponent)
    return a.gen.game(b,slot.start,*d.matchup(slot.side,policy,foe),slot.stream)


def training(folder,src,plan):
    samples = {s:[[] for _ in range(9)] for s in SIDES}
    runs,last = 0,-1
    with (folder/'games.jsonl').open('xb') as f,(folder/'opened.jsonl').open('xb') as ledger:
        for j,b,slot in slots(src,plan['graphs'],SIDES,'train'):
            s = slot.side
            if not plan['literal'] and last!=j:
                last = j
                ledger.write(encode([slot.graph,plan['graphs'][j]['signature']]))
                ledger.flush()
            key = src['state']['pointers'][s]
            base = l.policy(src['state'],s,key)
            require(len(samples[s][0])<128,'Training slots')
            games = [play(src,plan,b,slot,base,'I')]
            k = first(b,s,games[0][1])
            if k:
                for idx,theta in enumerate(plan['vectors'][s],1):
                    games.append(play(src,plan,b,slot,actor(s,base,theta),str(idx)))
            runs += len(games)
            require(runs<=2304,'Training cap')
            indices = list(range(9)) if k else [0]*9
            f.write(encode(dict(slot=list(slot.__dict__.values()),incumbent=key,trigger=k,index=indices,games=games)))
            base_score,path = d.own(s,games[0])
            for i,r in enumerate(indices):
                score,trace = d.own(s,games[r])
                samples[s][i].append((k,base_score,score,path!=trace))
    summary = {}
    for s,cols in samples.items():
        tally = []
        for col in cols:
            w = sum(y==1 for _,_,y,_ in col)
            losses = sum(y==-1 for _,_,y,_ in col)
            tally.append(dict(wins=w,losses=losses,draws=len(col)-w-losses,net=w-losses,
                triggers=sum(bool(k) for k,_,_,_ in col),changed=sum(z for *_,z in col),
                gain=sum(y==1!=x for _,x,y,_ in col),lost=sum(x==1!=y for _,x,y,_ in col),
                delta=sum(y-x for _,x,y,_ in col)))
        choices = [i for i in range(1,9) if tally[i]['wins']>tally[0]['wins'] and tally[i]['delta']>=0]
        pick = max(choices,key=lambda i:(tally[i]['wins'],tally[i]['net'],-i),default=None)
        summary[s] = dict(items=tally,pick=pick)
    l.write(folder,'selection.json',summary)
    bank = {}
    for s in SIDES:
        i = summary[s]['pick']
        if i:
            bank[s] = dict(side=s,api=API,incumbent=src['state']['pointers'][s],theta=plan['vectors'][s][i-1],
                           index=i,plan=sha(plan),training=digest((folder/'games.jsonl').read_bytes()),selection=sha(summary))
    l.write(folder,'models.json',bank)


def columns(src,bank):
    panels,actors = [],{}
    for s in SIDES:
        if s not in bank:
            continue
        key = src['state']['pointers'][s]
        base = l.policy(src['state'],s,key)
        model = bank[s]
        require(model['incumbent']==key and model['api']==API and model['side']==s and
                model['theta']==vectors(s)[model['index']-1] and 1<=model['index']<=8,'Invalid model')
        cols = []
        for tag in TAGS[s]:
            if tag=='I':
                k,c = key,im.content(s,src['state']['models'][s][key])
                actors[s,tag] = base
            else:
                k = sha(model) if tag=='M' else sha([sha(model),'always'])
                c = sha([API,tag,s,key if tag=='M' else None,model['theta']])
                actors[s,tag] = actor(s,base,model['theta'],tag=='U')
            cols.append(Column(tag,k,c))
        panels.append(Panel(s,tuple(cols),tuple(src['roles'][s])))
    return Book('contrasts','I','M','U',tuple(panels),79030),actors


class Single(Report):
    """The original two-role contrast has no value when only one side qualified."""
    def __call__(self,data):
        from harness.return_audit import independent
        _,events = self.project(data)
        s = self.book.panels[0].side
        by_name = {k:j for j,k in enumerate(data.graphs)}
        out = {}
        for t,r in self.pairs():
            groups,net,flips = defaultdict(list),[0]*32,[0]*32
            for slot,row in events.items():
                j = by_name[slot.graph]
                x,y = row[r],row[t]
                net[j] += y[0]-x[0]
                flips[j] += x[0]!=y[0]
                for k in ('total',slot.family,slot.opponent):
                    groups[k].append((x,y))
            out[t+'-'+r] = dict(scores={k:l.compare(v,s) for k,v in groups.items()},
                                 blocks=net,changes=flips,interval=bounds(net,len(events),self.book.seed))
        expected = independent(self.book,data)[s]
        require(out=={k:{field:v[field] for field in out[k]} for k,v in expected.items()},'Single report mismatch')
        return out


def before(book,callback,directory):
    if len(book.panels)==2:
        return pre.before(book,callback,sources=directory)
    p, = book.panels
    require(p.side in SIDES and len(set(p.opponents))==3 and len(p.columns)==len(directory)==3 and
            len({x.source for x in p.columns})==3 and {c.name for c in p.columns}=={'M','I','U'} and
            (book.reference,book.first,book.second,book.seed)==('I','M','U',79030) and
            sorted([[p.side,c.name,c.source,c.content] for c in p.columns])==sorted(directory),'Invalid single binding')
    checked = Single(book)
    checked(pre.probe(book))
    return callback(checked)


def evaluate(folder,src,plan,graphs,bank,directory):
    book,actors = columns(src,bank)
    def collect(checked):
        engine = checked.engine if hasattr(checked,'engine') else checked
        boards,rows = {},[]
        last = -1
        with (folder/'games.jsonl').open('xb') as f,(folder/'opened.jsonl').open('xb') as ledger:
            for j,b,slot in slots(src,graphs,[p.side for p in engine.book.panels],'test'):
                if not plan['literal'] and last!=j:
                    ledger.write(encode([slot.graph,graphs[j]['signature']]))
                    ledger.flush()
                    last = j
                boards[slot.graph] = graphs[j]
                p, = [p for p in engine.book.panels if p.side==slot.side]
                entries = []
                for c in p.columns:
                    require(len(rows)<192*len(bank),'Test budget')
                    game = play(src,plan,b,slot,actors[slot.side,c.name],c.name)
                    entries.append(Entry(c.source,c.content,str(f.tell()),game))
                    f.write(encode(dict(slot=list(slot.__dict__.values()),tag=c.name,id=c.source,game=game)))
                rows.append((slot,tuple(entries)))
        require(len(rows)==len(bank)*192,'Test coverage')
        data = Evidence(boards,tuple(slot for slot,_ in rows),tuple(rows))
        if len(bank)==2:
            return h.summarize(checked,data)
        s, = bank
        values = checked(data)
        _,events = checked.project(data)
        for pair,rec in values.items():
            groups,wins = defaultdict(list),[0]*32
            by_name = {k:j for j,k in enumerate(boards)}
            for slot,row in events.items():
                x,y = row[pair[2]][0],row[pair[0]][0]
                wins[by_name[slot.graph]] += (y==1)-(x==1)
                for k in ('total',slot.family,slot.opponent):
                    groups[k].append((slot.graph,x,y))
            rec.update(wins=wins,win_ci=bounds(wins,192,79030),
                       strata={k:h.m.measures(cases) for k,cases in groups.items()})
        return {s:values}
    l.write(folder,'report.json',before(book,collect,directory))


SOURCE = '20c4ea94b735a4231ef586eef9e2e41b90d5a6b6a26be2607912c700a2590ab5'


def inputs(root,key):
    src,plan = read(root/'source.json'),read(root/'plan.json')
    require(sha(src)==SOURCE==plan['source'] and sha(src['state'])==im.STATE and plan['api']==API
            and plan['vectors']=={s:vectors(s) for s in SIDES} and a.duel.TURNS==12,'Changed inputs')
    if key=='fixture':
        require(plan['literal'] in ('none','both',*SIDES),'Literal only')
    else:
        require(not plan['literal'] and digest((root/'sealed.sha256').read_bytes())==key,'Bad seal')
        for row in (root/'sealed.sha256').read_text().splitlines():
            sig,path = row.split()
            require(sig==digest((root/path).read_bytes()),'Broken plan')
        im.design(root)
    base = extend({k:v for t in src['ledgers'].values() for k,v in t.items()},'train',plan['graphs'],plan['literal'])
    return src,plan,base


def pair(folder):
    proof = old.match(folder,[read(folder/(name+'.json')) for name in TRACKS])
    require(proof['files']==a.hashes(folder/'main'),'Changed track')
    return proof


def training_bank(dest,plan):
    proof = pair(dest/'train')
    bank = read(dest/'train/main/models.json')
    require(proof['models']==sha(bank) and proof['plan']==sha(plan),'Wrong training evidence')
    return bank,proof


def work_inputs(dest,plan,base,phase):
    if phase=='train':
        return plan['graphs'],{},None
    require(phase=='test','Invalid phase')
    bank,proof = training_bank(dest,plan)
    batch = read(dest/'test-plan.json')
    require(bank and batch['train']==sha(proof) and batch['base']==sha(base),'Test authorization')
    extend(base,'test',batch['graphs'],plan['literal'])
    return batch['graphs'],bank,proof['directory']


def inspect_track(folder,src,plan,phase,graphs,bank):
    from harness import return_audit as audit
    proof = (audit.audit_train(folder,src,plan) if phase=='train'
             else audit.audit_test(folder,src,plan,graphs,bank))
    require(old.log_rows(folder/'opened.jsonl')==([] if plan['literal'] else [[g['name'],g['signature']] for g in graphs]),
            'Ledger drift')
    return dict(proof,files=a.hashes(folder),plan=sha(plan),graphs=sha(graphs))


def receipt(dest,key,src,plan,base):
    bank,train = training_bank(dest,plan)
    result = {}
    tables = src['ledgers'].copy()
    if not plan['literal']:
        tables['retired'] = l.extend(tables['retired'],plan['graphs'])
    records = {'train':sha(train)}
    n,runs = train['logical'],train['runs']
    if bank:
        test = pair(dest/'test')
        graphs,_,directory = work_inputs(dest,plan,base,'test')
        require(test['graphs']==sha(graphs) and test['directory']==directory and test['plan']==sha(plan),'Wrong test evidence')
        if not plan['literal']:
            tables['retired'] = l.extend(tables['retired'],graphs)
        report = read(dest/'test/main/report.json')
        for s in bank:
            values = report[s]['M-I']
            flags = h.gates(values['scores'],values['interval'],src['roles'][s])
            flags['win_interval'] = values['win_ci'][0]>0
            require(flags==test['checks'][s],'Gate mismatch')
            result[s] = dict(model=sha(bank[s]),gates=flags,supported=all(flags.values()))
        records.update(test=sha(test),test_plan=sha(read(dest/'test-plan.json')))
        n += test['logical']
        runs += test['runs']
    else:
        require(not (dest/'test').exists() and not (dest/'test-plan.json').exists(),'Unauthorized test')
    merged = {k:v for t in tables.values() for k,v in t.items()}
    require(n<=3456 and runs<=n and len(merged)==sum(map(len,tables.values())),'Budget or table mismatch')
    return dict(seal=key,plan=sha(plan),state=im.STATE,source=SOURCE,proofs=records,
                outcome=result,no_nomination=[s for s in SIDES if s not in bank],per_batch=dict(logical=n,runs=runs,reused=n-runs),
                tables={k:sha(v) for k,v in tables.items()},excluded=sha(merged),league_writes=0),tables


def invoke(*args):
    return json.loads(subprocess.check_output([sys.executable,'-B','-m','harness.return_policy',*map(str,args)]))


def run(root,key,src,plan,base):
    dest = root/'experiment'
    dest.mkdir()
    try:
        for phase in PHASE:
            if phase=='test':
                bank,proof = training_bank(dest,plan)
                if not bank:
                    break
                l.write(dest,'test-plan.json',dict(train=sha(proof),base=sha(base),graphs=generate(phase,base,plan['literal'])))
            folder = dest/phase
            folder.mkdir()
            graphs,_,_ = work_inputs(dest,plan,base,phase)
            for track in TRACKS:
                (folder/track).mkdir()
                files = invoke(root,key,'collect',phase,track,sha(graphs))
                checked = invoke(root,key,'audit',phase,track,sha(graphs))
                require(checked['files']==files,'Material changed')
                l.write(folder,track+'.json',checked)
            pair(folder)
        rec,tables = receipt(dest,key,src,plan,base)
        for k,vv in tables.items():
            l.write(dest,k+'.json',vv)
        l.write(dest,'receipt.json',rec)
        return sha(rec)
    except Exception as exc:
        opened = {}
        for path in dest.glob('*/*/opened.jsonl'):
            opened.update(old.log_rows(path))
        scheduled = list(plan['graphs'])
        if (dest/'test-plan.json').exists():
            scheduled.extend(read(dest/'test-plan.json')['graphs'])
        l.write(dest,'STOP.json',dict(reason=str(exc),opened=opened,unused={g['name']:g.get('signature')
            for g in scheduled if g['name'] not in opened}))
        raise


def command(root,key,mode,phase=None,track=None,expected=None):
    if key=='fixture' or mode in ('audit','verify'):
        old.guard()
    if mode=='prepare':
        src = read(root/'source.json')
        require(sha(src)==SOURCE and not (root/'plan.json').exists(),'No replanning')
        literal = phase if key=='fixture' else None
        if not literal:
            im.design(root)
        base = {k:v for t in src['ledgers'].values() for k,v in t.items()}
        require(sha(base)==BASE,'Wrong ledger')
        l.write(root,'plan.json',dict(literal=literal,source=SOURCE,api=API,seeds=PHASE,bootstrap=79030,
                vectors={s:vectors(s) for s in SIDES},graphs=generate('train',base,literal)))
        return 'planned'
    src,plan,base = inputs(root,key)
    dest = root/'experiment'
    if mode=='run':
        return run(root,key,src,plan,base)
    if mode=='verify':
        if not plan['literal']:
            require(sha(source())==SOURCE,'Changed archive')
        require(not (dest/'STOP.json').exists(),'Stopped')
        rec,tables = receipt(dest,key,src,plan,base)
        require(read(dest/'receipt.json')==rec and all(read(dest/(k+'.json'))==v for k,v in tables.items()),'Bad receipt')
        for step in PHASE:
            if step in rec['proofs']:
                graphs,models,_ = work_inputs(dest,plan,base,step)
                for name in TRACKS:
                    folder = dest/step
                    require(inspect_track(folder/name,src,plan,step,graphs,models)==read(folder/(name+'.json')),'Proof drift')
        return dict(receipt=sha(rec),outcome=rec['outcome'],no_nomination=rec['no_nomination'],games=0,training=0)
    require(mode in ('collect','audit') and track in TRACKS,'Worker mode')
    folder = dest/phase/track
    graphs,bank,directory = work_inputs(dest,plan,base,phase)
    require(sha(graphs)==expected,'Wrong schedule')
    if mode=='audit':
        return inspect_track(folder,src,plan,phase,graphs,bank)
    if phase=='train':
        training(folder,src,plan)
    else:
        evaluate(folder,src,plan,graphs,bank,directory)
    return a.hashes(folder)


if __name__=='__main__':
    print(json.dumps(command(Path(sys.argv[1]),*sys.argv[2:]),sort_keys=True))
