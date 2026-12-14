"""Frozen visible-opponent model. Compare future incumbent play to repeated maximization."""
from collections import Counter,defaultdict
from itertools import combinations
from math import fsum,isfinite,log
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import ast
import inspect
import json
import subprocess
import sys

from harness import motion,return_policy as r,cutpoints as cp
from harness.return_policy import (a,l,im,h,pre,old,sha,read,encode,digest,require,Book,Panel,Column,Entry,Slot,
                                   Evidence,Report,bounds,RUN,SEEK,TRACKS)

ARCHIVE = 'f57032fbe335fea9e1089aab25241dcc2cae5808b7dc14354949b1c4f6a371a6'
SEAL = '186e3c263d9a1bd9db17b7301b085b114a3984af4a43d5766cac7f08f00cf001'
HEAD = '8695dee2bf5b2b661ca3a426195505178a9dd3b48f5a155cfa3d131efc5cd7ca'
OFFSET = {'train':81000,'test':81100}
API = 'room-duel/1:visible-tail/1'
CAP = 8_000_000
EPS = 1e-12
duel = a.duel


def inputs():
    z80 = im.STORE/'cutpoints-20261214-0W3U3Fvj.zip'
    require(digest(z80.read_bytes())==ARCHIVE and digest(cp.ZIP.read_bytes())==cp.ARCHIVE and
            digest(h.ZIP69.read_bytes())==h.ARCHIVE69,'Archive identity')
    with ZipFile(z80) as z:
        rec = json.loads(z.read('receipt.json'))
        require(sha(rec)==HEAD and rec['seal']==SEAL==digest(z.read('design.sha256'))
                and rec['ledger']==cp.EXCLUDED and rec['games']==rec['training']==rec['new_graphs']==0,
                'Diagnostic receipt')
    with ZipFile(cp.ZIP) as z:
        rec = json.loads(z.read('experiment/receipt.json'))
        require(sha(rec)==cp.HEAD and rec['seal']==cp.SEAL==digest(z.read('sealed.sha256'))
                and rec['excluded']==cp.EXCLUDED and rec['state']==im.STATE,'R79 receipt')
        tables = {k:json.loads(z.read('experiment/'+k+'.json')) for k in ('retired','reserved','unused')}
        union = {k:t for tab in tables.values() for k,t in tab.items()}
        require(rec['tables']=={k:sha(tab) for k,tab in tables.items()} and sha(union)==cp.EXCLUDED
                and list(map(len,tables.values()))==[1536,32,96] and len(union)==len(set(union.values()))==1664,
                'Exclusion mismatch')
    with ZipFile(h.ZIP69) as z,TemporaryDirectory() as tmp:
        z.extractall(tmp)
        root = Path(tmp)
        proof = r.v.reenter(root,digest(z.read('sealed.sha256')),im.HEAD)
        state = read(root/'experiment/commit/main/current.json')
        tickets = read(root/'experiment/commit/receipt.json')['tickets']
        require(proof['state']==sha(state)==im.STATE and set(tickets)==set(TRACKS),'R69 snapshot')
    seats = h.opponents(state,RUN)[0]
    key = state['pointers'][RUN]
    require(key.startswith('de4238d0') and [x[:8] for x in seats]==['8f356ce1','ab4db55d','048cff43'],'Wrong seats')
    l.policy(state,RUN,key)
    for foe in seats:
        l.policy(state,SEEK,foe)
    return dict(archive80=ARCHIVE,seal80=SEAL,head80=HEAD,archive79=cp.ARCHIVE,head79=cp.HEAD,
            archive69=h.ARCHIVE69,tickets=tickets,head69=im.HEAD,state=state,roles=seats,I=key,ledgers=tables)


def incumbent(src):
    state,key = src['state'],src['I']
    weights = state['models'][RUN][key]['weights']
    require(sha(state)==im.STATE and state['pointers'][RUN]==key and weights[2]==0 and duel.TURNS==12,
            'Incumbent or history dependence')
    # Only the current runner room may be read from the trail by the opponent model.
    reads = [n for n in ast.walk(ast.parse(inspect.getsource(motion.features)))
             if isinstance(n,ast.Attribute) and n.attr=='trail']
    require(len(reads)==1 and 'v.trail[-1]' in inspect.getsource(motion.features),'Feature history')
    return l.policy(state,RUN,key),weights


def schedule(phase,seen,literal):
    offset = OFFSET[phase]
    rows = []
    for family in a.sg.FAMILIES:
        for n in range(32,48):
            name = f'r81/{phase}/{family}/{n}'
            streams = [f'{offset+13}/{len(rows)}/{i}' for i in (0,1)]
            if literal:
                x = pre.fixture()['board']
                rows.append(dict(**x,name=name,family=family,starts=[x['start']],streams=streams))
                continue
            for attempt in range(4):
                rng = Random(f'{offset+10}/{name}/{attempt}')
                tree = {(rng.randrange(1,i),i) for i in range(2,n+1)}
                extras = rng.sample(sorted(set(combinations(range(1,n+1),2))-tree),2 if family=='two_cycles' else n//2)
                g = dict(name=name,family=family,n=n,attempt=attempt,edges=sorted(tree.union(extras)))
                sig = a.prev.invariant(g)
                if sig not in seen:
                    seen.add(sig)
                    break
            else:
                raise ValueError('No structure within limit')
            start, = duel.openings(a.sg.board(n,g['edges']),f'{offset+11}/{name}',1)
            rows.append(dict(**g,signature=sig,starts=[start],streams=streams))
    return rows


def effect(t,s,u,j,i,goal,b):
    if i==j:
        return 'meet',-1
    if i==s and j==u:
        return 'swap',-1
    if i==goal:
        return 'escape',1
    if t==12:
        return 'timeout',0
    if b.distance[j][i]>2:
        return 'hidden',0
    return 'next',None


def select(values,legal,original,draw):
    top = max(values)
    tied = [i for i,z in zip(legal,values) if top-z<=EPS]
    return original if original in tied else tied[int(draw*len(tied))]


class Planner:
    """One shared cache per board, exit and pair of frozen versions."""
    def __init__(self,b,goal,base,weights,theta,cost):
        require(len(theta)==4 and all(map(isfinite,theta)) and weights[2]==0,'Bad frozen model')
        self.b,self.goal,self.base,self.weights,self.theta = b,goal,base,weights,theta
        self.cost,self.cache,self.kernel = cost,{},{}

    def values(self,t,s,u):
        b,goal = self.b,self.goal
        if (t,s,u) in self.cache:
            return self.cache[t,s,u]
        require(1<=t<=12 and 0<b.distance[s][u]<=2 and u!=goal,'Invalid public state')
        if (s,u) not in self.kernel:
            v = duel.observe(b,(u,),s,goal)
            probs = motion.probabilities(self.theta,motion.features(b,v))
            costs = [sum(w*f for w,f in zip(self.weights,row)) for row in motion.r.features(b,v)]
            best = min(costs)
            self.kernel[s,u] = probs,[k for k,x in enumerate(costs) if x==best]
        probs,ties = self.kernel[s,u]
        qr,qm = [],[]
        for i in b.links[u]:
            left,right = [],[]
            for j,p in zip(b.links[s],probs):
                require(self.cost['computed']<CAP,'Enumeration cap')
                self.cost['computed'] += 1
                kind,z = effect(t,s,u,j,i,goal,b)
                self.cost[kind] += 1
                if z is None:
                    _,_,vr,vm = self.values(t+1,j,i)
                else:
                    vr = vm = z
                left.append(p*vr)
                right.append(p*vm)
            qr.append(fsum(left))
            qm.append(fsum(right))
        out = (qr,qm,fsum(qr[j] for j in ties)/len(ties),max(qm))
        self.cache[t,s,u] = out
        return out

    def player(self,tag):
        def choose(board,v,draw):
            original = self.base.choose(board,v,draw)
            if v.visible is None:
                return original
            values = self.values(len(v.trail),v.visible,v.trail[-1])[int(tag=='M')]
            return select(values,v.legal,original,draw)
        return duel.Policy(API+'/'+tag,choose)


def slots(b,g,seats):
    for key in seats:
        for stream in g['streams']:
            yield Slot(RUN,g['family'],g['name'],tuple(g['starts'][0]),stream,key)


def literal(tag):
    return h.m.g.literal_game(RUN,dict(I='T',R='L',M='W')[tag])


def boards(folder,plan,phase):
    with (folder/'opened.jsonl').open('xb') as opened:
        for g in plan[phase]:
            b = a.sg.board(g['n'],g['edges'])
            if not plan['literal']:
                opened.write(encode([g['name'],g['signature']]))
                opened.flush()
            yield b,g


def train(folder,src,plan):
    base,_ = incumbent(src)
    samples,refs,covered = [],[],set()
    n = 0
    with (folder/'games.jsonl').open('xb') as f:
        for b,g in boards(folder,plan,'train'):
            for slot in slots(b,g,src['roles'][:2]):
                require(n<128,'Training cap')
                foe = l.policy(src['state'],SEEK,slot.opponent)
                game = literal('I') if plan['literal'] else a.gen.game(b,slot.start,foe,base,slot.stream)
                f.write(encode([slot.graph,slot.opponent,slot.stream,game]))
                n += 1
                ticks = [i for i,(s,u) in enumerate(game[1][:-1],1) if b.distance[s][u]<=2]
                xs = list(motion.samples(b,slot.start[2],game[1]))
                require(len(xs)==len(ticks),'Sample alignment')
                for t,(x,y) in zip(ticks,xs):
                    samples.append((x,y))
                    refs.append([n,t,x,y])
                    covered.add(slot.graph)
    require(n==128,'Coverage')
    l.write(folder,'visible.json',refs)
    count = sum(len(x)>1 for x,_ in samples)
    stats = dict(visible=len(samples),choices=count,graphs=len(covered))
    l.write(folder,'counts.json',stats)
    if not count:
        return
    fit = motion.fit(samples)
    l.write(folder,'model.json',dict(api=API,incumbent=src['I'],plan=sha(plan),training=digest((folder/'games.jsonl').read_bytes()),
            samples=sha(refs),fit=fit))


def identity(src,model):
    weights = src['state']['models'][RUN][src['I']]
    cols = [Column('I',src['I'],im.content(RUN,weights))]
    for name in ('R','M'):
        cols.append(Column(name,sha([sha(model),name]),sha([API,name,src['I'],model['fit']['theta']])))
    return Book('contrasts','I','M','R',(Panel(RUN,tuple(cols),tuple(src['roles'])),),81030)


class Single(Report):
    def __call__(self,data):
        from harness.horizon_audit import oracle
        _,events = self.project(data)
        index = {name:i for i,name in enumerate(data.graphs)}
        out = {}
        for tag,ref in self.pairs():
            groups,net,wins = defaultdict(list),[0]*32,[0]*32
            for slot,row in events.items():
                oldv,new = row[ref],row[tag]
                j = index[slot.graph]
                net[j] += new[0]-oldv[0]
                wins[j] += (new[0]==1)-(oldv[0]==1)
                for key in ('total',slot.family,slot.opponent):
                    groups[key].append((oldv,new))
            out[tag+'-'+ref] = dict(scores={k:l.compare(items,RUN) for k,items in groups.items()},
                strata={k:h.m.measures([(0,x[0],y[0]) for x,y in items])['transitions'] for k,items in groups.items()},
                blocks=net,wins=wins,interval=bounds(net,len(events),81030),win_ci=bounds(wins,len(events),81030))
        require(out==oracle(self.book,data),'Independent contrast mismatch')
        return out


def before(book,directory,callback):
    p, = book.panels
    require((book.reference,book.first,book.second,book.seed,p.side)==('I','M','R',81030,RUN)
            and len(set(p.opponents))==len(p.opponents)==3 and len(p.columns)==len({x.source for x in p.columns})==3
            and {x.name for x in p.columns}=={'I','R','M'} and
            sorted([[RUN,x.name,x.source,x.content] for x in p.columns])==sorted(directory),'Roster mismatch')
    checked = Single(book)
    checked(pre.probe(book))
    return callback(checked)


def evaluate(folder,src,plan,model,directory):
    base,weights = incumbent(src)
    theta = model['fit']['theta']
    def collect(checked):
        panel, = checked.book.panels
        graphs,rows,cost = {},[],Counter()
        with (folder/'games.jsonl').open('xb') as log,(folder/'values.jsonl').open('xb') as values:
            for b,g in boards(folder,plan,'test'):
                graphs[g['name']] = g
                pl = Planner(b,g['starts'][0][2],base,weights,theta,cost)
                for slot in slots(b,g,panel.opponents):
                    foe = l.policy(src['state'],SEEK,slot.opponent)
                    group = []
                    for col in panel.columns:
                        require(len(rows)<192,'External cap')
                        if plan['literal']:
                            game = literal(col.name)
                            if col.name!='I':
                                for t,(s,u) in enumerate(game[1][:-1],1):
                                    if b.distance[s][u]<=2:
                                        pl.values(t,s,u)
                        else:
                            policy = base if col.name=='I' else pl.player(col.name)
                            game = a.gen.game(b,slot.start,foe,policy,slot.stream)
                        group.append(Entry(col.source,col.content,str(log.tell()),game))
                        log.write(encode([slot.graph,slot.opponent,slot.stream,col.name,col.source,game]))
                    rows.append((slot,tuple(group)))
                states = [[*key,*pl.cache[key]] for key in sorted(pl.cache)]
                cost['unique'] += sum(len(b.links[s])*len(b.links[u]) for t,s,u in pl.cache)
                cost['states'] += len(states)
                values.write(encode([g['name'],states]))
        require(len(rows)==192 and cost['unique']==cost['computed']<=CAP,'Schedule or memoization')
        l.write(folder,'enumeration.json',cost)
        return checked(Evidence(graphs,tuple(s for s,_ in rows),tuple(rows)))
    l.write(folder,'report.json',before(identity(src,model),directory,collect))


SOURCE = 'b1bc6e1326a52cf0a51b3f77afb9f5ce58f75a18377440e946a32d54ec5b2faf'


def seal(root,key):
    src,plan = read(root/'source.json'),read(root/'plan.json')
    require(sha(src)==plan['source']==SOURCE and plan['api']==API,'Source binding')
    incumbent(src)
    if key=='fixture':
        require(plan['literal'],'Fixture only')
    else:
        require(not plan['literal'] and digest((root/'sealed.sha256').read_bytes())==key,'Seal')
        for row in (root/'sealed.sha256').read_text().splitlines():
            sig,name = row.split()
            require(sig==digest((root/name).read_bytes()),'Broken plan')
        im.design(root)
        base = {k:v for t in src['ledgers'].values() for k,v in t.items()}
        require(sha(base)==cp.EXCLUDED,'Exclusions')
        for phase,seed in OFFSET.items():
            base = l.extend(base,plan[phase])
            for j,g in enumerate(plan[phase]):
                b = a.sg.board(g['n'],g['edges'])
                (s,u,z), = g['starts']
                require(g['name']==f"r81/{phase}/{g['family']}/{32+j%16}" and g['n']==32+j%16 and
                    g['streams']==[f'{seed+13}/{j}/{i}' for i in (0,1)] and g['attempt'] in range(4) and
                    len(g['edges'])==g['n']-1+(2 if j<16 else g['n']//2) and 2<=b.distance[s][u]<=6 and
                    3<=b.distance[u][z]<=6 and abs(b.distance[s][z]-b.distance[u][z])<=1,'Invalid slot')
    return src,plan


def proof(dest,phase):
    f = dest/phase
    value = old.match(f,[read(f/(k+'.json')) for k in TRACKS])
    require(value['files']==a.hashes(f/'main'),'Changed evidence')
    return value


def frozen(dest,track):
    verified = proof(dest,'train')
    require(verified['model'] is not None,'No multi-action sample')
    model = read(dest/'train'/track/'model.json')
    require(sha(model)==verified['model'],'Changed model')
    return model,verified['directory']


def audit(folder,src,plan,phase,stored=None):
    from harness import horizon_audit as check
    if phase=='train':
        evidence = check.train(folder,src,plan,stored)
    else:
        model,directory = frozen(folder.parent.parent,folder.name)
        evidence = check.test(folder,src,plan,model)
        require(sorted(directory)==sorted(evidence['roster']),'Unbound test')
    opened = [] if plan['literal'] else [[g['name'],g['signature']] for g in plan[phase]]
    require(old.log_rows(folder/'opened.jsonl')==opened,'Opening ledger')
    return dict(evidence,files=a.hashes(folder),plan=sha(plan),source=SOURCE)


def settle(dest,key,src,plan):
    train_proof = proof(dest,'train')
    tables = src['ledgers'].copy()
    models = train_proof['model']
    record = dict(seal=key,source=SOURCE,plan=sha(plan),training=sha(train_proof),model=models,
                  writes=0,per_batch=train_proof['games'])
    if not plan['literal']:
        tables['retired'] = l.extend(tables['retired'],plan['train'])
    if models:
        checked = proof(dest,'test')
        scores = read(dest/'test/main/report.json')
        flags = {k:h.gates(scores[k]['scores'],scores[k]['interval'],src['roles']) for k in ('M-R','M-I')}
        del flags['M-R']['opponents']
        require(flags==checked['checks'] and checked['games']==576 and train_proof['games']==128,'Decision disagreement')
        record.update(test=sha(checked),gates=flags,passed={k:all(v.values()) for k,v in flags.items()},per_batch=704)
        if not plan['literal']:
            tables['retired'] = l.extend(tables['retired'],plan['test'])
    else:
        require(not (dest/'test').exists(),'No test permitted')
        if not plan['literal']:
            tables['unused'] = l.extend(tables['unused'],plan['test'])
    combined = {k:v for t in tables.values() for k,v in t.items()}
    return dict(record,tables={k:sha(t) for k,t in tables.items()},excluded=sha(combined)),tables


def invoke(*args):
    return json.loads(subprocess.check_output([sys.executable,'-B','-m','harness.horizon',*map(str,args)]))


def run(root,key,src,plan):
    dest = root/'experiment'
    dest.mkdir()
    try:
        for phase in OFFSET:
            if phase=='test' and proof(dest,'train')['model'] is None:
                break
            folder = dest/phase
            folder.mkdir()
            for track in TRACKS:
                (folder/track).mkdir()
                manifest = invoke(root,key,'collect',phase,track)
                checked = invoke(root,key,'audit',phase,track)
                require(checked['files']==manifest,'Evidence drift')
                l.write(folder,track+'.json',checked)
            proof(dest,phase)
        receipt,tables = settle(dest,key,src,plan)
        for k,t in tables.items():
            l.write(dest,k+'.json',t)
        l.write(dest,'receipt.json',receipt)
        return sha(receipt)
    except Exception as exc:
        opened = {}
        for f in dest.glob('*/*/opened.jsonl'):
            opened.update(old.log_rows(f))
        unused = {g['name']:g.get('signature') for phase in OFFSET for g in plan[phase] if g['name'] not in opened}
        l.write(dest,'STOP.json',dict(reason=str(exc),opened=opened,unused=unused))
        raise


def guard(readonly):
    blocked = [cp.solve,cp.search,r.training,r.play,r.evaluate,r.generate,duel.play,duel.openings,
               a.gen.game,l.play,l.train,a.rg.play]
    if readonly:
        blocked += [Planner.values,motion.fit,train,evaluate,run]
    forbidden = {f.__code__ for f in blocked}
    def deny(frame,event,arg):
        if event=='call' and frame.f_code in forbidden:
            raise RuntimeError('Forbidden simulation, search or training')
    sys.setprofile(deny)


def command(root,key,mode,phase=None,track=None):
    if mode in ('audit','verify') or key=='fixture':
        guard(mode in ('audit','verify'))
    if mode=='prepare':
        src = read(root/'source.json')
        require(sha(src)==SOURCE and not (root/'plan.json').exists(),'Planning input')
        incumbent(src)
        literal = key=='fixture'
        if not literal:
            im.design(root)
        seen = {v for t in src['ledgers'].values() for v in t.values()}
        plan = dict(literal=literal,source=SOURCE,api=API,bootstrap=81030,cap=CAP,offset=OFFSET,epsilon=EPS,
                    roles=src['roles'],I=src['I'],**{stage:schedule(stage,seen,literal) for stage in OFFSET})
        l.write(root,'plan.json',plan)
        return 'planned'
    src,plan = seal(root,key)
    dest = root/'experiment'
    if mode=='run':
        return run(root,key,src,plan)
    if mode=='verify':
        if not plan['literal']:
            require(sha(inputs())==SOURCE,'Archive mismatch')
        require(not (dest/'STOP.json').exists(),'Stopped')
        rec,tables = settle(dest,key,src,plan)
        require(read(dest/'receipt.json')==rec and all(read(dest/(k+'.json'))==v for k,v in tables.items()),'Receipt drift')
        for name in OFFSET:
            if name=='test' and 'test' not in rec:
                continue
            for side in TRACKS:
                folder = dest/name
                original = read(folder/(side+'.json'))
                require(audit(folder/side,src,plan,name,original.get('weights'))==original,'Audit drift')
        return dict(receipt=sha(rec),passed=rec.get('passed'),games=0,training=0,old_searches=0)
    require(mode in ('collect','audit') and phase in OFFSET and track in TRACKS,'Worker')
    folder = dest/phase/track
    if mode=='audit':
        return audit(folder,src,plan,phase)
    if phase=='train':
        train(folder,src,plan)
    else:
        evaluate(folder,src,plan,*frozen(dest,track))
    return a.hashes(folder)


if __name__=='__main__':
    print(json.dumps(command(Path(sys.argv[1]),*sys.argv[2:]),sort_keys=True))
