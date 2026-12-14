"""Two independent challenges to one unmodified snapshot. No league transition."""
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json
import subprocess
import sys

from harness import unified_suffix as u, verified_step as v
from harness.unified_suffix import m,im,old,a,d,l,read,sha,digest,require,encode,pre,SIDES,OTHER,RUN,SEEK,TRACKS
from harness.named_report import Book,Panel,Column,Slot,Entry,Evidence,bounds

ZIP69 = im.STORE/'verified-step-20261214-EAhZnJdE.zip'
ZIP77 = im.STORE/'continuation-20261214-DXM97tdn.zip'
ARCHIVE69 = '6b062921022b429d569c4d1a4eb90bf7e0eda8763d8f1b7bce83da6fb6e7706c'
ARCHIVE77 = '3ebbec40aa5b4506be71b57a765015705b5d324b527aad3582cc0964d88c65a9'
SEAL77 = '7ed6be7d5c9e48f193dd0d370c571025d0c4db3fe64437d628c87eb0f87ce201'
RECEIPT77 = '5eb31695d2479040cfcebfec7ac1567be34e0d64ac2f5e1467b9646a3eb6b4c4'
BASE = '4e5f54b93e9ad74e47b1abdce15e612135144963dbfa3a77613479eee40621d2'
ORDER = {RUN:('P','C','I'),SEEK:('I','P','C')}
OFFSETS = {'A':78000,'B':78100}
CAP = {'A':1152,'B':768}


def opponents(state,s):
    # Resolve league.roster priority by side without advancing or rewriting the step.
    foe = OTHER[s]
    pool = state['models'][foe]
    active,fixed = state['pointers'][foe],state['fixed'][foe]
    options = [('former',state['former'][foe]),('parent',pool[active].get('parent'))]
    options.extend(('rejected',k) for k in state['rejected'][foe])
    origin,history = next((role,k) for role,k in options if k and k not in (active,fixed))
    extra = ('492d41d7','ac7a11c1') if s==RUN else ('640f6554','b864fd1b')
    keys = []
    for prefix in extra:
        key, = [k for k in pool if k.startswith(prefix)]
        keys.append(key)
    return [active,fixed,history],origin,keys


def content(side,model):
    if 'interface' in model:
        return sha([side,model['interface'],model['base'],model['theta'],model['scale']])
    return im.content(side,model)


def snapshots():
    require(digest(ZIP69.read_bytes())==ARCHIVE69 and digest(ZIP77.read_bytes())==ARCHIVE77,'Archive digest')
    with ZipFile(ZIP69) as z,TemporaryDirectory() as tmp:
        z.extractall(tmp)
        seal69 = digest(z.read('sealed.sha256'))
        ack = v.reenter(Path(tmp),seal69,im.HEAD)
        state = read(Path(tmp)/'experiment/commit/main/current.json')
        tickets = read(Path(tmp)/'experiment/commit/receipt.json')['tickets']
        require(ack['state']==sha(state)==im.STATE and ack['step']==3 and ack['games']==ack['commits']==0,
                'Invalid trusted snapshot')
    with ZipFile(ZIP77) as z:
        rec = m.sealed_source(z,SEAL77,RECEIPT77)
        plan = json.loads(z.read('plan.json'))
        src = json.loads(z.read('source.json'))
        require(not plan['fixture'] and sha(src)==u.SOURCE==plan['source'] and sha(src['groups'])==plan['pairs']
                and src['source']['head']==im.HEAD and src['source']['state']==im.STATE,'Parent source')
        tables = {k:json.loads(m.checked_file(z,rec,k+'.json')) for k in ('retired','reserved','unused')}
        union = {k:v for t in tables.values() for k,v in t.items()}
        require(list(map(len,tables.values()))==[1472,32,96] and sha(union)==BASE==plan['union']
                and len(union)==len(set(union.values()))==1600 and
                tables['retired']==l.extend(src['ledgers']['retired'],plan['test']) and
                all(tables[k]==src['ledgers'][k] for k in ('unused','reserved')),'Prior ledger')
        bank = json.loads(m.checked_file(z,rec,'models.json'))
        proof = json.loads(m.checked_file(z,rec,'fit-proof.json'))
        require(proof['files']=={k:rec['proof']['files'][k] for k in proof['files']}
                and proof['models']==sha(bank) and proof['plan']==sha(plan),'R77 frozen bank')
        roles,history,cols,models,execution = {'A':{},'B':{}},{},{},{},{}
        natural = l.roster(state)
        for s in SIDES:
            foe = OTHER[s]
            roster,origin,extra = opponents(state,s)
            if s==natural['side']:
                require(roster==[natural[k] for k in a.ROLES] and origin==natural['history_role'],'History priority')
            require(roster[:2]==src['source']['roles'][s][:2] and
                    roster[-1].startswith('048cff43' if s==RUN else '26528c14'),'Unexpected roster')
            roles['A'][s],history[s],roles['B'][s] = roster,origin,extra
            for k in roster+extra:
                v.f.q.player(state,foe,k)
                execution[k] = content(foe,state['models'][foe][k])
            require(len(set(roster+extra))==len({execution[k] for k in roster+extra})==5,'Seat overlap')
            ck, = [key for side,tag,key,h in proof['directory'] if (side,tag)==(s,'C')]
            pk = src['parents'][s]['key']
            ckpt = json.loads(m.checked_file(z,rec,s+'-C.json'))
            require(bank[ck]['method']=='C' and sha(ckpt)==bank[ck]['provenance']
                    and ckpt['side']==s and ckpt['source']==u.SOURCE and ckpt['plan']==rec['plan']
                    and ckpt['parent']==pk and ckpt['pairs']==sha(src['groups'][s])
                    and ckpt['branches']==proof['files']['branches.jsonl'] and bank[ck]['theta']==ckpt['path'][-1]
                    and len(ckpt['path'])==81 and bank[pk]==src['parents'][s]['model'] and bank[pk]['method']=='W',
                    'Wrong C or P origin')
            cols[s] = dict(C=ck,I=state['pointers'][s],P=pk)
            for k in (pk,ck):
                require(sha(bank[k])==k and bank[k]['side']==s,'Bad logit model')
                im.policy(bank[k])
                models[k] = bank[k]
                execution[k] = content(s,bank[k])
    require(sha(state)==im.STATE and all(len({execution[k] for k in c.values()})==3 for c in cols.values()),
            'State mutation or duplicate strategy')
    return dict(archive69=ARCHIVE69,archive77=ARCHIVE77,receipt69=im.HEAD,receipt77=RECEIPT77,
                seal69=seal69,seal77=SEAL77,tickets=tickets,state=state,models=models,columns=cols,roles=roles,
                history=history,execution=execution,ledgers=tables)


SOURCE = 'e4325a0a5dd1a1f4953c4638e582a67186a268bf0eb9ab22eff6ed49c5d4f92b'


def frozen(root):
    src = read(root/'source.json')
    require(sha(src)==SOURCE and sha(src['state'])==im.STATE and a.duel.TURNS==12,'Untrusted inputs')
    return src


def batch(phase,seen):
    seed = OFFSETS[phase]
    graphs = []
    for fam in a.sg.FAMILIES:
        for n in range(32,48):
            name = f'r78/{phase}/{fam}/{n}'
            for attempt in range(4):
                rng = Random(f'{seed+10}/{name}/{attempt}')
                tree = {(rng.randrange(1,i),i) for i in range(2,n+1)}
                extra = rng.sample(sorted(set(combinations(range(1,n+1),2))-tree),2 if fam=='two_cycles' else n//2)
                graph = dict(name=name,family=fam,n=n,attempt=attempt,edges=sorted(tree.union(extra)))
                sig = a.prev.invariant(graph)
                if sig not in seen:
                    seen.add(sig)
                    break
            else:
                raise ValueError('No fresh structure')
            opening, = a.duel.openings(a.sg.board(n,graph['edges']),f'{seed+11}/{name}',1)
            graphs.append(dict(**graph,signature=sig,starts=[opening],
                               streams=[f'{seed+13}/{len(graphs)}/{i}' for i in (0,1)]))
    return graphs


def schedule(phase,base,literal):
    seed = OFFSETS[phase]
    if literal:
        b = pre.fixture()['board']
        graphs = [dict(**b,name=f'{phase}/{j}',family=a.sg.FAMILIES[j//16],starts=[b['start']],
                       streams=[f'{phase}/{j}/0',f'{phase}/{j}/1']) for j in range(32)]
        attempts = 0
    else:
        graphs = batch(phase,set(base.values()))
        attempts = sum(x['attempt']+1 for x in graphs)
    return dict(phase=phase,bootstrap=seed+30,cap=CAP[phase],base=sha(base),graphs=graphs,attempts=attempts)


def extend(base,stage,literal):
    phase,graphs = stage['phase'],stage['graphs']
    seed = OFFSETS[phase]
    require((stage['base'],stage['bootstrap'],stage['cap'])==(sha(base),seed+30,CAP[phase]),'Phase origin')
    if literal:
        require({k:v for k,v in stage.items() if k!='authorization'}==schedule(phase,base,True),'Literal schedule')
        return base
    require(stage['attempts']==sum(x['attempt']+1 for x in graphs)<=128,'Attempt limit')
    for j,x in enumerate(graphs):
        b = a.sg.board(x['n'],x['edges'])
        start, = x['starts']
        s,r,e = start
        require(x['n']==32+j%16 and x['attempt'] in range(4) and x['name']==f"r78/{phase}/{x['family']}/{x['n']}"
                and len(x['edges'])==x['n']-1+(2 if j<16 else x['n']//2)
                and x['streams']==[f'{seed+13}/{j}/0',f'{seed+13}/{j}/1']
                and 2<=b.distance[s][r]<=6 and 3<=b.distance[r][e]<=6
                and abs(b.distance[s][e]-b.distance[r][e])<=1,'Invalid test graph')
    return l.extend(base,graphs)


def union(src):
    tables = src['ledgers']
    all_graphs = {k:v for t in tables.values() for k,v in t.items()}
    require(sha(all_graphs)==BASE,'Wrong exclusions')
    return all_graphs


def spec(src):
    return dict(source=SOURCE,state=im.STATE,roles=src['roles'],columns=src['columns'],order={s:list(ORDER[s]) for s in SIDES},
                offsets=OFFSETS,cap=CAP,stream_count=2,draws=4000,metric='C-I',rules=a.duel.RULES)


def prepare(root,scenario):
    src = frozen(root)
    require(not (root/'plan.json').exists() and scenario in (None,'reject','runner','seeker'),'No replan')
    if not scenario:
        im.design(root)
    l.write(root,'plan.json',dict(spec=spec(src),fixture=scenario,A=schedule('A',union(src),bool(scenario))))


def inputs(root,key):
    src,plan = frozen(root),read(root/'plan.json')
    require(plan['spec']==spec(src) and plan['A']['phase']=='A','Plan drift')
    if key=='fixture':
        require(plan['fixture'] in ('reject','runner','seeker'),'No literal substitution')
    else:
        require(plan['fixture'] is None and digest((root/'sealed.sha256').read_bytes())==key,'Bad seal')
        for line in (root/'sealed.sha256').read_text().splitlines():
            h,name = line.split()
            require(digest((root/name).read_bytes())==h,'Changed sealed inputs')
        im.design(root)
    return src,plan


def summarize(checked,evidence):
    # Drop the generic report's pooled fields. Only within-side estimates enter this study.
    net = checked(evidence)['contrasts']
    _,events = checked.engine.project(evidence)
    names = {name:i for i,name in enumerate(evidence.graphs)}
    result = {s:{} for s in SIDES}
    for side in SIDES:
        for target,ref in checked.engine.pairs():
            wins,groups = [0]*32,defaultdict(list)
            for slot,row in events.items():
                if slot.side==side:
                    x,y = row[ref][0],row[target][0]
                    wins[names[slot.graph]] += int(y==1)-int(x==1)
                    for k in ('total',slot.family,slot.opponent):
                        groups[k].append((slot.graph,x,y))
            pair = target+'-'+ref
            result[side][pair] = dict(net[pair]['sides'][side],wins=wins,
                 win_ci=bounds(wins,len(groups['total']),checked.engine.book.seed),
                 strata={k:m.measures(cases) for k,cases in groups.items()})
    return result


def gates(scores,interval,roles):
    require(len(roles) in (2,3) and len(set(roles))==len(roles),'Opponent count')
    per = {k:scores[k] for k in ('total',*a.sg.FAMILIES)}
    if len(roles)==3:
        per.update({name:scores[k] for name,k in zip(a.ROLES,roles)})
        return l.gates(dict(scores=per,interval=interval))
    # The historical helper expects exactly three named seats. Phase B has exactly two.
    return dict(interval=interval[0]>0,families=all(per[k]['delta']>=0 for k in a.sg.FAMILIES),
                opponents=all(scores[k]['delta']>=-.10 for k in roles),success=per['total']['success_delta']>=0)


def hand_game(s,tag,phase,scenario):
    passed = (phase=='A' and ((scenario=='runner' and s==RUN) or (scenario=='seeker' and s==SEEK))) or phase=='B'
    return m.g.literal_game(s,{'C':'W' if passed else 'L','P':'W','I':'T'}[tag])


def evaluate(folder,src,plan,stage,directory):
    phase = stage['phase']
    panels,actors = [],{}
    for s in SIDES:
        cols = []
        for tag in ORDER[s]:
            k = src['columns'][s][tag]
            if tag=='I':
                model = src['state']['models'][s][k]
                require(k==src['state']['pointers'][s],'False incumbent')
                actor = v.f.q.player(src['state'],s,k)
            else:
                model = src['models'][k]
                require(model['side']==s and model['method']==('W' if tag=='P' else 'C'),'Wrong method')
                actor = im.policy(model)
            require(sha(model)==k and content(s,model)==src['execution'][k],'Changed execution')
            actors[k] = actor
            cols.append(Column(tag,k,content(s,model)))
        panels.append(Panel(s,tuple(cols),tuple(src['roles'][phase][s])))
    book = Book('contrasts','I','C','P',tuple(panels),stage['bootstrap'])

    def execute(checked):
        graphs,slots,rows = {},[],[]
        count = 0
        with (folder/'games.jsonl').open('xb') as log,(folder/'opened.jsonl').open('xb') as opened:
            for x in stage['graphs']:
                b = a.sg.board(x['n'],x['edges'])
                graphs[x['name']] = x
                if not plan['fixture']:
                    opened.write(encode([x['name'],x['signature']]))
                    opened.flush()
                for p in checked.engine.book.panels:
                    s = p.side
                    for stream in x['streams']:
                        for key in p.opponents:
                            rival = v.f.q.player(src['state'],OTHER[s],key)
                            slot = Slot(s,x['family'],x['name'],tuple(x['starts'][0]),stream,key)
                            entries = []
                            for c in p.columns:
                                require(count<stage['cap'],'Game limit')
                                if plan['fixture']:
                                    game = hand_game(s,c.name,phase,plan['fixture'])
                                else:
                                    game = a.gen.game(b,slot.start,*d.matchup(s,actors[c.source],rival),stream)
                                entries.append(Entry(c.source,c.content,str(count),game))
                                log.write(encode(dict(graph=x['name'],stream=stream,side=s,opponent=key,
                                                      tag=c.name,id=c.source,game=game)))
                                count += 1
                            slots.append(slot)
                            rows.append((slot,tuple(entries)))
        require(count==stage['cap'],'Incomplete panel')
        return summarize(checked,Evidence(graphs,tuple(slots),tuple(rows)))
    return pre.before(book,execute,sources=directory)


def directions(src,phase,report):
    result = {}
    for s in SIDES:
        base = report[s]['C-I']
        result[s] = gates(base['scores'],base['interval'],src['roles'][phase][s])
    return result


def phase_record(src,plan,stage,folder,proofs,previous):
    phase = stage['phase']
    proof = old.match(folder,proofs)
    require(proof['files']==a.hashes(folder/'main') and proof['stage']==sha(stage) and
            proof['plan']==sha(plan) and proof['source']==SOURCE and proof['games']==CAP[phase],'Unbound proof')
    checks = directions(src,phase,read(folder/'main/report.json'))
    require(checks==proof['checks'],'Gate disagreement')
    qualified = {s:all(checks[s].values()) for s in SIDES}
    return dict(phase=phase,previous=previous,schedule=sha(stage),proofs=dict(zip(TRACKS,proofs)),
                gates=checks,passed=qualified)


def existing(dest,src,plan,phase,stage,previous):
    folder = dest/phase
    record = read(folder/'decision.json')
    proofs = [read(folder/(t+'-audit.json')) for t in TRACKS]
    require(record==phase_record(src,plan,stage,folder,proofs,previous),'Decision receipt mismatch')
    return record


def phase_input(dest,src,plan,phase):
    base = extend(union(src),plan['A'],plan['fixture'])
    if phase=='A':
        return plan['A'],im.HEAD,base
    require(phase=='B','Unknown phase')
    first = existing(dest,src,plan,'A',plan['A'],im.HEAD)
    require(any(first['passed'].values()),'B not authorized')
    stage = read(dest/'B-plan.json')
    require(stage['phase']=='B' and stage['authorization']==sha(first),'Bad B origin')
    return stage,sha(first),extend(base,stage,plan['fixture'])


def outcome(records):
    first = records['A']['passed']
    require(('B' in records)==any(first.values()),'Incomplete confirmation')
    return {s:dict(eligible=first[s],recommend=first[s] and records['B']['passed'][s]) for s in SIDES}


def settlement(key,src,plan,records,stages):
    tables = src['ledgers'].copy()
    if not plan['fixture']:
        for stage in stages.values():
            tables['retired'] = l.extend(tables['retired'],stage['graphs'])
    all_graphs = {k:v for t in tables.values() for k,v in t.items()}
    verdict = outcome(records)
    for s in SIDES:
        verdict[s]['offline_choice'] = src['columns'][s]['C' if verdict[s]['recommend'] else 'I']
    receipt = dict(seal=key,plan=sha(plan),source=SOURCE,snapshot=im.STATE,trusted=im.HEAD,columns=src['columns'],
        stages={p:sha(r) for p,r in records.items()},outcome=verdict,ledgers={k:sha(v) for k,v in tables.items()},
        excluded=sha(all_graphs),games=sum(2*CAP[p] for p in stages),training=0,league_writes=0)
    return receipt,tables


def reenter(root,key,src,plan,audit=False):
    from harness import challenge_audit as checker
    dest = root/'experiment'
    committed = dest/'settled'
    require(not (dest/'STOP.json').exists() and committed.is_dir(),'No accepted receipt')
    stages,records = {},{}
    for p in ('A','B'):
        if p=='B' and not any(records['A']['passed'].values()):
            require(not (dest/'B').exists() and not (dest/'B-plan.json').exists(),'Unauthorized phase')
            break
        stage,prev,_ = phase_input(dest,src,plan,p)
        stages[p] = stage
        records[p] = existing(dest,src,plan,p,stage,prev)
        if audit:
            for name in TRACKS:
                checked = checker.check(dest/p/name,src,plan,stage)
                require(checked==records[p]['proofs'][name],'Unexpected audit')
    receipt,tables = settlement(key,src,plan,records,stages)
    require(receipt==read(committed/'receipt.json') and
            all(t==read(committed/(k+'.json')) for k,t in tables.items()),'Bad settlement')
    return dict(receipt=sha(receipt),outcome=receipt['outcome'],games=0,training=0,commits=0)


def invoke(*args):
    return json.loads(subprocess.check_output([sys.executable,'-B','-m','harness.dual_challenge',*map(str,args)]))


def run(root,key,src,plan):
    dest = root/'experiment'
    if dest.exists():
        return invoke(root,key,'reenter')
    dest.mkdir()
    stages,records = {},{}
    try:
        for phase in ('A','B'):
            if phase=='B':
                if not any(records['A']['passed'].values()):
                    break
                first = existing(dest,src,plan,'A',plan['A'],im.HEAD)
                base = extend(union(src),plan['A'],plan['fixture'])
                generated = schedule(phase,base,plan['fixture'])
                l.write(dest,'B-plan.json',dict(generated,authorization=sha(first)))
            stage,previous,_ = phase_input(dest,src,plan,phase)
            stages[phase] = stage
            folder = dest/phase
            folder.mkdir()
            proofs = []
            for name in TRACKS:
                (folder/name).mkdir()
                manifest = invoke(root,key,'evaluate',phase,name,sha(stage))
                proof = invoke(root,key,'audit',phase,name,sha(stage))
                require(proof['files']==manifest,'Modified material')
                proofs.append(proof)
                l.write(folder,name+'-audit.json',proof)
            records[phase] = phase_record(src,plan,stage,folder,proofs,previous)
            l.write(folder,'decision.json',records[phase])
        receipt,tables = settlement(key,src,plan,records,stages)
        temp = dest/'pending'
        temp.mkdir()
        for k,t in tables.items():
            l.write(temp,k+'.json',t)
        l.write(temp,'receipt.json',receipt)
        temp.rename(dest/'settled')
        ack = invoke(root,key,'reenter')
        require(ack==dict(receipt=sha(receipt),outcome=receipt['outcome'],games=0,training=0,commits=0),'Reentry')
        return ack['receipt']
    except Exception as exc:
        opened = {}
        for path in dest.glob('*/*/opened.jsonl'):
            opened.update(old.log_rows(path))
        schedules = [plan['A']]
        if (dest/'B-plan.json').exists():
            schedules.append(read(dest/'B-plan.json'))
        unused = [x['name'] for stage in schedules for x in stage['graphs'] if x['name'] not in opened]
        l.write(dest,'STOP.json',dict(reason=str(exc),opened=opened,unused=unused,plan=sha(plan)))
        raise


def command(root,key,mode,phase=None,track=None,expected=None):
    from harness import challenge_audit as audit
    if key=='fixture' or mode in ('verify','reenter','audit'):
        old.guard()
    if mode=='prepare':
        prepare(root,phase if key=='fixture' else None)
        return 'planned'
    src,plan = inputs(root,key)
    if mode=='run':
        return run(root,key,src,plan)
    if mode in ('reenter','verify'):
        if mode=='verify' and not plan['fixture']:
            require(sha(snapshots())==SOURCE,'Archive drift')
        return reenter(root,key,src,plan,mode=='verify')
    require(track in TRACKS and mode in ('evaluate','audit'),'Unknown worker')
    dest = root/'experiment'
    stage,_,_ = phase_input(dest,src,plan,phase)
    require(sha(stage)==expected,"Stage changed before dispatch")
    folder = dest/phase/track
    if mode=='audit':
        return audit.check(folder,src,plan,stage)
    output = evaluate(folder,src,plan,stage,audit.directory(src))
    l.write(folder,'report.json',output)
    return a.hashes(folder)


if __name__=='__main__':
    print(json.dumps(command(Path(sys.argv[1]),*sys.argv[2:]),sort_keys=True))
