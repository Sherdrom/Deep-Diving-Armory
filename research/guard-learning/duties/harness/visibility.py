"""One frozen runner motion predictor, three values at its first invisible successor."""
from collections import Counter,defaultdict
from itertools import combinations
from math import fsum,isfinite
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json
import subprocess
import sys

from harness import horizon as x
from harness.horizon import (a,duel,l,im,h,pre,old,sha,read,encode,digest,require,Book,Panel,Column,
                             Entry,Evidence,Report,bounds,RUN,SEEK,TRACKS)

ZIP = im.STORE/'horizon-20261214-8kP09xgi.zip'
ARCHIVE = 'fd6724d459245e265f66dbe671f954365253d161a4f7add38e53df0d00658b86'
SEAL = 'b3f1a40f3c5d406683b9e3e4b5cd152bb8b1c5be144e607cc459f378e59e0dde'
HEAD = '9020b0307c9bac9c69774e5e5499be74428fb079f719abcc14affe6b392c2900'
PREDICTOR = '96f20b5b11c5a6c3d8b5c9fd948e0448b049e437ebfb685eb0bd291ff2531c60'
BASE = '4066e93672c2e8a08f7ef16e51dcc1376b1eb7254b473fd5d13c2d3ad5294bf8'
API = 'room-duel/1:invisible-value/1'
PANELS = ('LKM','LMI')
SEED = 82030


def source():
    require(digest(ZIP.read_bytes())==ARCHIVE and digest(h.ZIP69.read_bytes())==h.ARCHIVE69,'ZIP identity')
    with TemporaryDirectory() as tmp,ZipFile(h.ZIP69) as z:
        z.extractall(tmp)
        root = Path(tmp)
        proof = x.r.v.reenter(root,digest(z.read('sealed.sha256')),im.HEAD)
        state = read(root/'experiment/commit/main/current.json')
        require(proof['state']==sha(state)==im.STATE,'R69 state')
        tickets = read(root/'experiment/commit/receipt.json')['tickets']
    with ZipFile(ZIP) as z:
        load = lambda k:json.loads(z.read(k))
        rec = load('experiment/receipt.json')
        require(sha(rec)==HEAD and digest(z.read('sealed.sha256'))==rec['seal']==SEAL,'R81 receipt')
        for manifest in ('sealed.sha256','design.sha256'):
            for line in z.read(manifest).decode().splitlines():
                sig,name = line.split()
                require(sig==digest(z.read(name)),'R81 seal')
        tables = {k:load('experiment/'+k+'.json') for k in ('retired','reserved','unused')}
        union = {k:v for t in tables.values() for k,v in t.items()}
        require({k:sha(v) for k,v in tables.items()}==rec['tables'] and [len(v) for v in tables.values()]==[1600,32,96]
            and len(union)==len(set(union.values()))==1728 and sha(union)==rec['excluded']==BASE,'Ledger')
        plan = load('plan.json')
        roles = h.opponents(state,RUN)[0]
        require(sha(plan)==rec['plan'] and plan['source']==x.SOURCE and not plan['literal'] and
                roles==plan['roles'] and state['pointers'][RUN]==plan['I'],'R81 roster')
        proof = load('experiment/train/main.json')
        require(proof==load('experiment/train/replay.json') and sha(proof)==rec['training'],'Training audit')
        for name,expected in proof['files'].items():
            require(all(digest(z.read('experiment/train/'+track+'/'+name))==expected for track in TRACKS),'Old file')
        model = load('experiment/train/main/model.json')
        require(sha(model)==rec['model']==PREDICTOR==proof['model'] and model['plan']==sha(plan)
                and model['training']==proof['files']['games.jsonl'] and model['incumbent']==plan['I']
                and model['api']==x.API and model['samples']==proof['files']['visible.json']
                and model['fit']['theta']==proof['weights'][-1],'Predictor')
        logs = list(map(json.loads,z.read('experiment/train/main/games.jsonl').splitlines()))
    src = dict(archive=ARCHIVE,head=HEAD,seal=SEAL,archive69=h.ARCHIVE69,tickets=tickets,head69=im.HEAD,
        state=state,roles=roles,I=plan['I'],ledgers=tables,predictor=model,train=plan['train'],logs=logs)
    base,_ = x.incumbent(src)
    n = actions = 0
    for g in src['train']:
        b = a.sg.board(g['n'],g['edges'])
        for slot in x.slots(b,g,roles[:2]):
            graph,foe,seed,game = logs[n]
            require([graph,foe,seed]==[slot.graph,slot.opponent,slot.stream],'Old slot')
            actor = l.policy(state,SEEK,foe)
            actions += old.audit_game(game,b,slot.start,RUN,base,actor,seed,False)[1]
            n += 1
    require(len(logs)==n==128 and actions==proof['actions']==1402,'Old sample')
    for key in roles:
        l.policy(state,SEEK,key)
    return src


def design(b,goal,u,left):
    moves = b.links[u]
    d = b.distance[u][goal]
    return [1,left/12,d/12,len(moves)/(len(moves)+1),
            sum(b.distance[i][goal]==d-1 for i in moves)/len(moves)]


def value(beta,z):
    return max(-1.,min(1.,fsum(t*u for t,u in zip(beta,z))))


def samples(src):
    games = []
    for j,g in enumerate(src['train']):
        b = a.sg.board(g['n'],g['edges'])
        for n in range(4*j,4*j+4):
            raw,trace = src['logs'][n][3]
            rows = []
            seen = prev = False
            for t,(s,u) in enumerate(trace[:-1],1):
                now = b.distance[s][u]<=2
                if not now:
                    kind = 'lost' if prev else 'after' if seen else 'opening' if t==1 else 'still'
                    rows.append([n+1,t,kind,design(b,g['starts'][0][2],u,13-t),-raw])
                seen |= now
                prev = now
            if rows:
                games.append(rows)
    return [row+[1/(len(games)*len(game))] for game in games for row in game]


def solve(rows):
    # Partial pivoting, first row on equal pivot magnitude.
    system = [[fsum(w*z[i]*z[j] for _,_,_,z,y,w in rows)+(.01 if i==j and i else 0)
               for j in range(5)]+[fsum(w*z[i]*y for _,_,_,z,y,w in rows)] for i in range(5)]
    for i in range(5):
        pivot = max(range(i,5),key=lambda j:abs(system[j][i]))
        system[i],system[pivot] = system[pivot],system[i]
        scale = system[i][i]
        require(abs(scale)>1e-14,'Singular')
        system[i] = [v/scale for v in system[i]]
        for j in range(5):
            if j!=i:
                system[j] = [u-system[j][i]*v for u,v in zip(system[j],system[i])]
    beta = [line[-1] for line in system]
    require(all(map(isfinite,beta)),'Invalid model')
    return fsum(w*y for _,_,_,z,y,w in rows),beta


def fit(folder,src,plan):
    rows = samples(src)
    K,L = solve(rows)
    l.write(folder,'samples.json',rows)
    l.write(folder,'model.json',dict(api=API,K=K,L=L,plan=sha(plan),samples=sha(rows),source=sha(src),
                                     incumbent=src['I'],predictor=PREDICTOR))


class Planner:
    def __init__(self,b,goal,base,theta,model,cost):
        self.b,self.goal,self.base,self.theta = b,goal,base,theta
        self.K,self.L = model['K'],model['L']
        self.cost,self.cache,self.kernel,self.leaves = cost,{},{},{}

    def hidden(self,i,t):
        if (i,t) not in self.leaves:
            self.leaves[i,t] = (0.,self.K,value(self.L,design(self.b,self.goal,i,12-t)))
        return self.leaves[i,t]

    def values(self,t,s,u):
        if (t,s,u) in self.cache:
            return self.cache[t,s,u]
        b = self.b
        require(1<=t<=12 and 0<b.distance[s][u]<=2 and u!=self.goal,'Visible state')
        if (s,u) not in self.kernel:
            view = duel.observe(b,(u,),s,self.goal)
            self.kernel[s,u] = x.motion.probabilities(self.theta,x.motion.features(b,view))
        qs = [[],[],[]]
        for i in b.links[u]:
            parts = []
            for j,p in zip(b.links[s],self.kernel[s,u]):
                require(self.cost['computed']<x.CAP,'Planning cap')
                self.cost['computed'] += 1
                kind,z = x.effect(t,s,u,j,i,self.goal,b)
                self.cost[kind] += 1
                if kind=='hidden':
                    leaf = self.hidden(i,t)
                elif kind=='next':
                    leaf = self.values(t+1,j,i)[1]
                else:
                    leaf = (z,z,z)
                parts.append([p*v for v in leaf])
            for q,col in zip(qs,zip(*parts)):
                q.append(fsum(col))
        result = qs,list(map(max,qs))
        self.cache[t,s,u] = result
        return result

    def player(self,tag):
        index = 'MKL'.index(tag)
        def act(board,v,draw):
            base = self.base.choose(board,v,draw)
            if v.visible is None:
                return base
            q = self.values(len(v.trail),v.visible,v.trail[-1])[0][index]
            return x.select(q,v.legal,base,draw)
        return duel.Policy(API+'/'+tag,act)


def identities(src,model):
    old_book = x.identity(src,src['predictor'])
    cols = {c.name:c for c in old_book.panels[0].columns if c.name in 'IM'}
    for tag in 'KL':
        cols[tag] = Column(tag,sha([sha(model),tag]),sha([API,tag,src['I'],PREDICTOR,model[tag]]))
    return cols


class Checked(Report):
    def __call__(self,data):
        from harness.visibility_audit import oracle
        _,events = self.project(data)
        names = {v:j for j,v in enumerate(data.graphs)}
        result = {}
        for tag,ref in self.pairs():
            stages = defaultdict(list)
            net,wins = [0]*32,[0]*32
            for slot,z in events.items():
                u,v = z[ref],z[tag]
                idx = names[slot.graph]
                net[idx] += v[0]-u[0]
                wins[idx] += (v[0]==1)-(u[0]==1)
                for k in ('total',slot.family,slot.opponent):
                    stages[k].append((u,v))
            result[tag+'-'+ref] = dict(scores={k:l.compare(items,RUN) for k,items in stages.items()},
                strata={k:h.m.measures([(0,u[0],v[0]) for u,v in items])['transitions'] for k,items in stages.items()},
                blocks=net,wins=wins,interval=bounds(net,len(events),SEED),win_ci=bounds(wins,len(events),SEED))
        require(result==oracle(self.book,data),'Directed report mismatch')
        return result


def before(src,model,directory,callback):
    cols = identities(src,model)
    require(sorted([[k,c.source,c.content] for k,c in cols.items()])==sorted(directory)
            and len(set(c.source for c in cols.values()))==4 and len(set(src['roles']))==3,'Column identity')
    checked = []
    for names in PANELS:
        p = Panel(RUN,tuple(cols[k] for k in names[::-1]),tuple(src['roles']))
        engine = Checked(Book('contrasts',names[2],names[0],names[1],(p,),SEED))
        engine(pre.probe(engine.book))
        checked.append(engine)
    return callback(checked)


def merge(first,second):
    require(first['L-M']==second['L-M'],'Shared comparison')
    return {**first,**second}


def evaluate(folder,src,plan,model,directory):
    base,_ = x.incumbent(src)
    def collect(checked):
        roster = {}
        for obj in checked:
            for c in obj.book.panels[0].columns:
                require(roster.setdefault(c.name,c)==c,'Panel drift')
        panels = [obj.book.panels[0] for obj in checked]
        graphs,rows,cost = {},[],Counter()
        with (folder/'games.jsonl').open('xb') as log,(folder/'values.jsonl').open('xb') as table:
            for b,g in x.boards(folder,plan,'test'):
                graphs[g['name']] = g
                pl = Planner(b,g['starts'][0][2],base,src['predictor']['fit']['theta'],model,cost)
                for slot in x.slots(b,g,panels[0].opponents):
                    require(len(rows)<192,'Test cap')
                    foe = l.policy(src['state'],SEEK,slot.opponent)
                    entries = {}
                    for tag in 'IMKL':
                        c = roster[tag]
                        if plan['literal']:
                            game = x.literal(dict(I='I',M='R',K='I',L='M')[tag])
                            if tag!='I':
                                for t,(s,u) in enumerate(game[1][:-1],1):
                                    if b.distance[s][u]<=2:
                                        pl.values(t,s,u)
                        else:
                            player = base if tag=='I' else pl.player(tag)
                            game = a.gen.game(b,slot.start,foe,player,slot.stream)
                        entries[tag] = Entry(c.source,c.content,str(log.tell()),game)
                        log.write(encode([slot.graph,slot.opponent,slot.stream,tag,c.source,game]))
                    rows.append((slot,entries))
                states = [[*key,*pl.cache[key]] for key in sorted(pl.cache)]
                cost['states'] += len(states)
                cost['unique'] += sum(len(b.links[s])*len(b.links[u]) for t,s,u in pl.cache)
                table.write(encode([g['name'],states]))
        require(len(rows)==192 and cost['unique']==cost['computed']<=x.CAP,'Incomplete or duplicate table')
        l.write(folder,'enumeration.json',cost)
        def evidence(p):
            return Evidence(graphs,tuple(q for q,_ in rows),
                tuple((q,tuple(z[c.name] for c in p.columns)) for q,z in rows))
        return merge(*(obj(evidence(p)) for obj,p in zip(checked,panels)))
    l.write(folder,'report.json',before(src,model,directory,collect))


def schedule(phase,seen,literal):
    offset = 82000
    rows = []
    for family in a.sg.FAMILIES:
        for n in range(32,48):
            name = f'r82/{phase}/{family}/{n}'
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


SOURCE = '1fb4b7813011c49e7b2c31823fbdc3dc985b576d85b1628ea5e0f8ea6572628a'
PHASES = ('fit','test')


def seal(root,key):
    src,plan = read(root/'source.json'),read(root/'plan.json')
    require(sha(src)==plan['source']==SOURCE and plan['api']==API and plan['bootstrap']==SEED and
            plan['predictor']==sha(src['predictor'])==PREDICTOR and plan['roles']==src['roles'] and
            plan['I']==src['I'] and len(plan['test'])==32,'Source binding')
    x.incumbent(src)
    if key=='fixture':
        require(plan['literal'],'Fixture only')
        src['train'] = plan['test']
        src['logs'] = [[g['name'],key,z,x.literal('IMR'[(i+j)%3])]
                       for i,g in enumerate(src['train']) for key in src['roles'][:2]
                       for j,z in enumerate(g['streams'])]
    else:
        require(not plan['literal'] and digest((root/'sealed.sha256').read_bytes())==key,'Seal')
        for row in (root/'sealed.sha256').read_text().splitlines():
            sig,name = row.split()
            require(sig==digest((root/name).read_bytes()),'Broken plan')
        im.design(root)
        base = {k:v for t in src['ledgers'].values() for k,v in t.items()}
        require(sha(base)==BASE and len(l.extend(base,plan['test']))==1760,'Exclusions')
        for j,g in enumerate(plan['test']):
            b = a.sg.board(g['n'],g['edges'])
            (s,u,z), = g['starts']
            require(g['name']==f"r82/test/{g['family']}/{32+j%16}" and g['n']==32+j%16 and
                    g['family']==a.sg.FAMILIES[j//16] and g['streams']==[f'82013/{j}/{i}' for i in (0,1)] and
                    g['attempt'] in range(4) and len(g['edges'])==g['n']-1+(2 if j<16 else g['n']//2)
                    and 2<=b.distance[s][u]<=6 and 3<=b.distance[u][z]<=6 and
                    abs(b.distance[s][z]-b.distance[u][z])<=1,'Invalid slot')
    return src,plan


def frozen(dest,track):
    verified = x.proof(dest,'fit')
    model = read(dest/'fit'/track/'model.json')
    require(sha(model)==verified['model'],'Changed model')
    return model,verified['directory']


def audit(folder,src,plan,phase):
    from harness import visibility_audit as check
    if phase=='fit':
        evidence = check.fitting(folder,src,plan)
    else:
        model,directory = frozen(folder.parent.parent,folder.name)
        evidence = check.test(folder,src,plan,model)
        require(directory==evidence['roster'],'Unbound test')
        opened = [] if plan['literal'] else [[g['name'],g['signature']] for g in plan['test']]
        require(old.log_rows(folder/'opened.jsonl')==opened,'Opening ledger')
    return dict(evidence,files=a.hashes(folder),plan=sha(plan),source=SOURCE)


def settle(dest,key,src,plan):
    fitted = x.proof(dest,'fit')
    checked = x.proof(dest,'test')
    scores = read(dest/'test/main/report.json')
    flags = {k:h.gates(scores[k]['scores'],scores[k]['interval'],src['roles']) for k in ('L-M','L-K','L-I')}
    for k in ('L-M','L-K'):
        del flags[k]['opponents']
    require(flags==checked['checks'] and checked['games']==768,'Decision disagreement')
    passed = {k:all(v.values()) for k,v in flags.items()}
    tables = src['ledgers'].copy()
    if not plan['literal']:
        tables['retired'] = l.extend(tables['retired'],plan['test'])
    combined = {k:v for t in tables.values() for k,v in t.items()}
    return dict(seal=key,source=SOURCE,plan=sha(plan),fit=sha(fitted),model=fitted['model'],test=sha(checked),
                predictor=PREDICTOR,gates=flags,passed=passed,state_increment=passed['L-M'] and passed['L-K'],
                writes=0,training_games=0,per_batch=768,tables={k:sha(t) for k,t in tables.items()},
                excluded=sha(combined)),tables


def invoke(*args):
    return json.loads(subprocess.check_output([sys.executable,'-B','-m','harness.visibility',*map(str,args)]))


def run(root,key,src,plan):
    dest = root/'experiment'
    dest.mkdir()
    try:
        if not plan['literal']:
            require(sha(source())==SOURCE,'Archive mismatch')
        for phase in PHASES:
            folder = dest/phase
            folder.mkdir()
            for track in TRACKS:
                (folder/track).mkdir()
                manifest = invoke(root,key,'collect',phase,track)
                checked = invoke(root,key,'audit',phase,track)
                require(checked['files']==manifest,'Evidence drift')
                l.write(folder,track+'.json',checked)
            x.proof(dest,phase)
        receipt,tables = settle(dest,key,src,plan)
        for k,t in tables.items():
            l.write(dest,k+'.json',t)
        l.write(dest,'receipt.json',receipt)
        return sha(receipt)
    except Exception as exc:
        opened = {}
        for f in dest.glob('test/*/opened.jsonl'):
            opened.update(old.log_rows(f))
        unused = {g['name']:g.get('signature') for g in plan['test'] if g['name'] not in opened}
        l.write(dest,'STOP.json',dict(reason=str(exc),opened=opened,unused=unused))
        raise


def guard(readonly):
    blocked = [x.cp.solve,x.cp.search,x.r.training,x.r.play,x.r.evaluate,x.r.generate,duel.play,duel.openings,
               a.gen.game,l.play,l.train,a.rg.play,x.Planner.values,x.motion.fit,x.train,x.evaluate,x.run]
    if readonly:
        blocked += [Planner.values,solve,fit,evaluate,run,schedule]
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
        x.incumbent(src)
        literal = key=='fixture'
        if not literal:
            im.design(root)
        seen = {v for t in src['ledgers'].values() for v in t.values()}
        plan = dict(literal=literal,source=SOURCE,api=API,bootstrap=SEED,cap=x.CAP,epsilon=x.EPS,
                    roles=src['roles'],I=src['I'],predictor=PREDICTOR,panels=PANELS,
                    test=schedule('test',seen,literal))
        l.write(root,'plan.json',plan)
        return 'planned'
    src,plan = seal(root,key)
    dest = root/'experiment'
    if mode=='run':
        return run(root,key,src,plan)
    if mode=='verify':
        if not plan['literal']:
            require(sha(source())==SOURCE,'Archive mismatch')
        require(not (dest/'STOP.json').exists(),'Stopped')
        rec,tables = settle(dest,key,src,plan)
        require(read(dest/'receipt.json')==rec and all(read(dest/(k+'.json'))==v for k,v in tables.items()),'Receipt drift')
        for name in PHASES:
            for side in TRACKS:
                folder = dest/name
                require(audit(folder/side,src,plan,name)==read(folder/(side+'.json')),'Audit drift')
        return dict(receipt=sha(rec),passed=rec['passed'],state_increment=rec['state_increment'],
                    games=0,training=0,old_searches=0)
    require(mode in ('collect','audit') and phase in PHASES and track in TRACKS,'Worker')
    folder = dest/phase/track
    if mode=='audit':
        return audit(folder,src,plan,phase)
    if phase=='fit':
        fit(folder,src,plan)
    else:
        evaluate(folder,src,plan,*frozen(dest,track))
    return a.hashes(folder)


if __name__=='__main__':
    print(json.dumps(command(Path(sys.argv[1]),*sys.argv[2:]),sort_keys=True))
