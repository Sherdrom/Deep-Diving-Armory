"""One fixed, offline escape-credit experiment. No league operations."""
from collections import Counter
from itertools import combinations
from math import fsum
from pathlib import Path
from random import Random
from zipfile import ZipFile
import json
import os
import subprocess
import sys

from harness import escape_head as net, league, patrol_duel as duel, synthetic_generation as sg
from harness.escape_head import digest,encode,require,sha
from harness.seeker_generation import invariant

STORE=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
ARCHIVES={
    69:('verified-step-20261214-EAhZnJdE','6b062921022b429d569c4d1a4eb90bf7e0eda8763d8f1b7bce83da6fb6e7706c',
        '7ce733e8425aa8dd53e34e9863118ab2a0188ac5b91b324d861a7db4a6a553b2',
        '84380f2aea9749961396a0679a45d2609910cf4e71a1cd836071f3bbbc5f4882'),
    82:('visibility-20261214-FHZoUWIx','bd32e1e9f7797daa2e5be20e15ecbb247990d62f7e910cce408c94abca5a7f59',
        '540cba28b2a47345d696afd7f48d0eae03e63d2e294c469d39a1e97ea7a2f27e',
        '35247b412ec51d8d506b47af1b389c1a90f3d6faf9634dc708880e221f76c682'),
    89:('route-input-20261214-ONsr0J4F','e97b0aed0fbe029973e085543478a33493321284e4f416538ae6237178ccf233',
        '69208bb1ed76e60756e7e8dbfcf50aea28eb893fb3a5a6b3c9c108d1cb574390',
        '4b12da065f395c1b7caa3cd7b221873b4f4c40ec8f507ea2a7c9ab6ba4e15f95')}
STATE='73ae8634996c07315fca4071b9e4d20071e84c00ea31e8fd3c133ca676454454'
EXCLUDED='b784cdec3993414bc8549f075bbf9d6d2311874eb8adee033510316ca385b612'
SEEDS=(90001,90002)
SEATS=('active','fixed','history')
ARMS=('T','P')
TRACKS=('main','repeat')
SCORE={'escape':1,'timeout':0,'meet':-1,'swap':-1}


def put(path,item):
    with path.open('xb') as f:
        f.write(encode(item))
    return sha(item)


def read(path):
    return json.loads(path.read_bytes())


def sources():
    receipts={}
    for n,(name,zipid,seal,head) in ARCHIVES.items():
        file=STORE/(name+'.zip')
        require(digest(file.read_bytes())==zipid,'archive')
        with ZipFile(file) as z:
            prefix={69:'experiment/commit/',82:'experiment/',89:''}[n]
            load=lambda p:json.loads(z.read(p))
            rec=load(prefix+'receipt.json')
            require(sha(rec)==head and rec['seal']==digest(z.read('sealed.sha256'))==seal,'receipt')
            receipts[str(n)]=head
            if n==89:
                require(rec['accepted'] and not rec['fixture'],'source acceptance')
            if n==82:
                tables={k:load(prefix+k+'.json') for k in ('retired','reserved','unused')}
                union={k:v for t in tables.values() for k,v in t.items()}
                require([len(t) for t in tables.values()]==[1632,32,96] and
                        len(union)==len(set(union.values()))==1760 and sha(union)==rec['excluded']==EXCLUDED
                        and {k:sha(t) for k,t in tables.items()}==rec['tables'],'prior tables')
            if n==69:
                require(len({t['nonce'] for t in rec['tickets'].values()})==2,'audit tickets')
                for lane in ('main','replay'):
                    proof=load(prefix+lane+'-audit.json')
                    bind=proof['binding']
                    require(sha(proof)==rec['tickets'][lane]['audit'] and proof['status']=='PASS'
                            and all(proof['checks'].values()) and bind['track']==lane
                            and bind['nonce']==rec['tickets'][lane]['nonce'] and bind['materials']==sha(rec['files'])
                            and all(bind[k]==rec[k] for k in ('plan','event','previous'))
                            and proof['state']==rec['files']['current.json']==STATE,'R69 audit')
                    state=load(prefix+lane+'/current.json')
                    require(sha(state)==STATE,'trusted state')
    seekers=state['models']['seekers']
    runners=state['models']['runners']
    keys=dict(active=state['pointers']['seekers'],fixed=state['fixed']['seekers'],
              history=state['rejected']['seekers'][0],A=net.PARENT,I=state['pointers']['runners'])
    roles={name:dict(id=k,model=(seekers if name in SEATS else runners)[k]) for name,k in keys.items()}
    require(all(sha(v['model'])==v['id'] for v in roles.values()) and
            keys['history'].startswith('048cff43') and keys['I'].startswith('de4238d0') and
            [actor(roles,k).version for k in ('active','fixed','A')]==['intercept/1','scan/1','avoid/1'],'roles')
    return dict(state=STATE,receipts=receipts,roles=roles),tables


def actor(roles,name):
    item=roles[name]
    side='seekers' if name in SEATS else 'runners'
    return league.policy({'models':{side:{item['id']:item['model']}}},side,item['id'])


def schedule(phase,seen,fixture):
    graphs=[]
    offset=90000 if phase=='train' else 90100
    for family in sg.FAMILIES:
        for n in (range(10,14) if fixture else range(32,48)):
            name=f'{"micro" if fixture else "r90"}/{phase}/{family}/{n}'
            for attempt in range(4):
                rng=Random(f'{offset+10}/{name}/{attempt}')
                tree={(rng.randrange(1,i),i) for i in range(2,n+1)}
                extra=rng.sample(sorted(set(combinations(range(1,n+1),2))-tree),2 if family==sg.FAMILIES[0] else n//2)
                g=dict(name=name,n=n,family=family,edges=[list(e) for e in sorted(tree.union(extra))],attempt=attempt)
                sig=invariant(g)
                if sig not in seen:
                    seen.add(sig)
                    break
            else:
                raise ValueError('structural budget')
            start=duel.openings(sg.board(n,g['edges']),f'{offset+11}/{name}',1)[0]
            graphs.append(dict(**g,signature=sig,start=list(start)))
    return graphs


def batches(seed,graphs):
    out=[]
    for b in range(8):
        # 16 per opponent, balanced within each family and swapped every batch.
        seats=[SEATS[(i+b)%2] for i in range(len(graphs))]
        permutation=list(range(len(graphs)))
        for seat in SEATS[:2]:
            indices=[j for j,v in enumerate(seats) if v==seat]
            shuffled=indices[:]
            Random(f'90015/{seed}/{b}/{seat}').shuffle(shuffled)
            for j,source in zip(indices,shuffled):
                permutation[j]=source
        streams=[f'90013/{seed}/{b}/{g["name"]}/{seats[j]}' for j,g in enumerate(graphs)]
        out.append(dict(seats=seats,shuffle=permutation,streams=streams))
    return out


def design(fixture):
    src,tables=sources()
    seen={sig for t in tables.values() for sig in t.values()}
    train=schedule('train',seen,fixture)
    test=schedule('test',seen,fixture)
    plan=dict(source=src,prior=EXCLUDED,contract=net.SPEC,fixture=fixture,train=train,test=test,
              batches={str(k):batches(k,train) for k in SEEDS},initial={str(k):sha(net.initial(k)) for k in SEEDS},
              coverage='90014/opening+all-nonterminal-one-step/v1',bootstrap=90030,rate=net.RATE,
              streams=[[f'90113/{g["name"]}/{r}' for r in range(2)] for g in test])
    check_plan(plan,tables)
    return plan


def check_plan(plan,tables):
    prior={k:v for t in tables.values() for k,v in t.items()}
    require(sha(prior)==plan['prior']==EXCLUDED and plan['contract']==net.SPEC and plan['rate']==net.RATE
            and plan['bootstrap']==90030 and duel.RULES=='room-duel/1' and duel.TURNS==12,'protocol')
    for phase in ('train','test'):
        graphs=plan[phase]
        if not plan['fixture']:
            prior=league.extend(prior,graphs)
            require([g['n'] for g in graphs]==list(range(32,48))*2 and all(g['attempt']<4 for g in graphs),'cells')
        for g in graphs:
            require(invariant(g)==g['signature'],'topology')
    require(plan['coverage']=='90014/opening+all-nonterminal-one-step/v1'
            and plan['initial']=={str(s):sha(net.initial(s)) for s in SEEDS},'identity')
    require(plan['batches']=={str(k):batches(k,plan['train']) for k in SEEDS}
            and plan['streams']==[[f'90113/{g["name"]}/{r}' for r in range(2)] for g in plan['test']],'streams')


def board(g):
    return sg.board(g['n'],g['edges'])


def coverage(boards,graphs):
    # No policy-selected paths or labels. These probes never call play().
    for g,b in zip(graphs,boards):
        s,r,exit=g['start']
        positions=[((r,),s)]
        positions.extend(((r,y),x) for x in b.links[s] for y in b.links[r]
                         if y!=x and y!=exit and (x,y)!=(r,s))
        rng=Random('90014/'+g['name'])
        for trail,other in positions:
            yield b,duel.observe(b,trail,other,exit),rng.random()


def probe(plan,models):
    boards=list(map(board,plan['train']))
    base=actor(plan['source']['roles'],'A')
    policies={k:net.restore(m,sha(m),k.split('/')[0],int(k.split('/')[1])) for k,m in models.items()}
    result=[]
    for b,v,u in coverage(boards,plan['train']):
        dest=base.choose(b,v,u)
        result.append(dict(A=dest,**{k:p.choose(b,v,u) for k,p in policies.items()}))
    return dict(positions=len(result),choices=sha(result),
                changed={k:sum(row[k]!=row['A'] for row in result) for k in policies})


def train(folder,plan):
    graphs=plan['train']
    bds=list(map(board,graphs))
    actors={k:actor(plan['source']['roles'],k) for k in SEATS[:2]}
    count=len(graphs)
    models={}
    with (folder/'training.jsonl').open('xb') as log,(folder/'updates.jsonl').open('xb') as steps, (folder/'opened-train.jsonl').open('xb') as opened:
        for seed in SEEDS:
            for arm in ARMS:
                w=net.initial(seed)
                origin=[]
                for batch,spec in enumerate(plan['batches'][str(seed)]):
                    rows,grads=[],[]
                    for i,(g,b) in enumerate(zip(graphs,bds)):
                        if (seed,arm,batch)==(SEEDS[0],'T',0):
                            opened.write(encode(g['name']))
                            opened.flush()
                        seat=spec['seats'][i]
                        logits,per_turn=[],[]
                        policy=net.actor(w,sample=True,steps=logits,gradients=per_turn)
                        outcome,trace=duel.play(b,g['start'],actors[seat],policy,spec['streams'][i])
                        row=dict(seed=seed,arm=arm,batch=batch,index=i,seat=seat,trace=trace,outcome=outcome,logits=logits)
                        log.write(encode(row))
                        rows.append(row)
                        grads.append([fsum(col) for col in zip(*per_turn)])
                    raw=[int(r['outcome']=='escape') for r in rows]
                    labels=raw[:] if arm=='T' else [raw[j] for j in spec['shuffle']]
                    gradient=[fsum(a*t for a,t in zip(col,labels))/count for col in zip(*grads)]
                    new=[a+net.RATE*b for a,b in zip(w,gradient)]
                    item=dict(seed=seed,arm=arm,batch=batch,source=sha(rows),before=w,raw=raw,
                              assigned=labels,gradient=gradient,after=new)
                    steps.write(encode(item))
                    origin.append(sha(item))
                    w=new
                models[f'{arm}/{seed}']=net.checkpoint(arm,seed,w,sha(origin))
    put(folder/'models.json',models)
    put(folder/'probe.json',probe(plan,models))


def names():
    return ['A','I']+[f'{arm}/{seed}' for seed in SEEDS for arm in ARMS]


def test_worker(request):
    # Model and test-plan bytes arrive via stdin. No paths, training data or old results.
    require(set(request)=={'models','plan'},'test channels')
    models,tp=request['models'],request['plan']
    require(set(tp)=={'test','streams','roles','identities'} and set(models)==set(names()[2:]),'roster')
    versions={k:sha(m) for k,m in models.items()}
    versions.update({k:tp['roles'][k]['id'] for k in ('A','I')})
    require(versions==tp['identities'] and len(set(versions.values()))==6,'identity binding')
    policies={k:actor(tp['roles'],k) for k in ('A','I',*SEATS)}
    for k,m in models.items():
        net.restore(m,versions[k],k.split('/')[0],int(k.split('/')[1]))
    for i,g in enumerate(tp['test']):
        b=board(g)
        sys.stdout.buffer.write(encode(dict(opened=g['name'])))
        sys.stdout.buffer.flush()
        for seat in SEATS:
            for stream in tp['streams'][i]:
                for k in names():
                    logits=[]
                    runner=policies[k] if k in ('A','I') else net.restore(models[k],versions[k],
                              k.split('/')[0],int(k.split('/')[1]),logits)
                    result,trace=duel.play(b,g['start'],policies[seat],runner,stream)
                    row=dict(index=i,seat=seat,stream=stream,name=k,identity=versions[k],
                             trace=trace,outcome=result,logits=logits)
                    sys.stdout.buffer.write(encode(row))


def evaluate(folder,plan):
    models=read(folder/'models.json')
    roles=plan['source']['roles']
    ids={k:sha(m) for k,m in models.items()}
    ids.update({k:roles[k]['id'] for k in ('A','I')})
    tp=dict(test=plan['test'],streams=plan['streams'],roles=roles,identities=ids)
    put(folder/'test-plan.json',tp)
    with (folder/'external.jsonl').open('xb') as f:
        subprocess.run([sys.executable,'-B','-m','harness.escape_study','test'],
                      input=encode(dict(models=models,plan=read(folder/'test-plan.json'))),stdout=f,check=True)


def cell(pairs):
    def counts(side):
        vals=Counter(SCORE[r[side]['outcome']] for r in pairs)
        return dict(wins=vals[1],losses=vals[-1],draws=vals[0],net=vals[1]-vals[-1])
    a,b=counts(0),counts(1)
    return dict(n=len(pairs),target=a,reference=b,wins=a['wins']-b['wins'],net=a['net']-b['net'],
                paths=sum(x['trace']!=y['trace'] for x,y in pairs),
                endings=sum(x['outcome']!=y['outcome'] for x,y in pairs),
                scores=sum(SCORE[x['outcome']]!=SCORE[y['outcome']] for x,y in pairs),
                transitions=dict(Counter(f"{SCORE[y['outcome']]}>{SCORE[x['outcome']]}" for x,y in pairs)))


def compare(rows,graphs):
    comparisons={}
    n=len(graphs)
    rng=Random(90030)
    samples=[[rng.randrange(n//2)+block for block in (0,n//2) for _ in range(n//2)] for _ in range(4000)]
    for left,right in [('T','P'),('T','A'),('P','A'),('T','I'),('P','I'),('I','A')]:
        groups={}
        for (i,seat,stream),data in rows.items():
            for seed in (SEEDS if left in ARMS else ['shared']):
                x=data[f'{left}/{seed}' if left in ARMS else left]
                y=data[f'{right}/{seed}' if right in ARMS else right]
                require(x['name'].split('/')[0]==left and y['name'].split('/')[0]==right,'wrong report direction')
                for tag in ('all',str(seed),graphs[i]['family'],seat,graphs[i]['name']):
                    groups.setdefault(tag,[]).append((x,y))
        cells={k:cell(v) for k,v in groups.items()}
        allrows=cells['all']
        per=[cells[g['name']] for g in graphs]
        for key in ('wins','net'):
            total=allrows['n']
            dist=sorted(sum(per[j][key] for j in sample) for sample in samples)
            allrows[key+'_delta']=allrows[key]/total
            allrows[key+'_ci']=[dist[99]/total,dist[3899]/total]
            allrows[key+'_graphs']=[sum(v[key]>0 for v in per),sum(v[key]<0 for v in per)]
        comparisons[left+'-'+right]=cells
    return comparisons


def gates(report,treated):
    tp,ta=report['T-P'],report['T-A']
    checks=dict(treatment=treated,interval=tp['all']['wins_ci'][0]>0,
                both_seeds=all(tp[str(k)]['wins']>0 for k in SEEDS),more_escapes=ta['all']['wins']>0,
                net=ta['all']['net']>=0,families=all(ta[k]['net']>=0 for k in sg.FAMILIES))
    return checks


def external(folder):
    rows={}
    with (folder/'external.jsonl').open('rb') as f:
        for row in map(json.loads,f):
            if 'opened' in row:
                continue
            group=rows.setdefault((row['index'],row['seat'],row['stream']),{})
            require(row['name'] not in group,'duplicate identity')
            group[row['name']]=row
    return rows


def ledger(root,tables,plan,fixture):
    used=set()
    for track in TRACKS:
        for file in ('opened-train.jsonl','external.jsonl'):
            path=root/track/file
            if not path.exists():
                continue
            for line in path.read_bytes().splitlines():
                if file=='opened-train.jsonl':
                    used.add(json.loads(line))
                elif line.startswith(b'{"opened":'):
                    used.add(json.loads(line)['opened'])
    out={k:v.copy() for k,v in tables.items()}
    graphs=[] if fixture else plan['train']+plan['test']
    for g in graphs:
        out['retired' if g['name'] in used else 'unused'][g['name']]=g['signature']
    return out


def sign(root,plan,seal,tables,verify):
    proof=read(root/'main'/'train-proof.json')
    tested=any(proof['changed'].values())
    result=dict(tested=tested,experiment='fixture' if plan['fixture'] else 'formal',seal=seal,plan=sha(plan),
                training=proof['games'],external=len(plan['test'])*36 if tested else 0,
                per_track={v.name:digest(v.read_bytes()) for v in (root/'main').iterdir()},
                tracks=list(TRACKS),reuse=0,write_back=False)
    require(proof['games']==len(plan['train'])*32 and proof['updates']==32
            and result['training']+result['external']<=2176,'budget')
    identified=all(v['labels_changed'] and v['path_changes'] for v in proof['seeds'].values())
    result.update(identified=identified,engineering=False,benefit=False)
    if tested:
        report=compare(external(root/'main'),plan['test'])
        checks=gates(report,identified)
        audit=read(root/'main'/'test-proof.json')
        require(sha(report)==audit['summary'] and audit['gates']==checks and
                audit['games']==result['external'],'independent outcome')
        result.update(checks=checks,benefit=all(checks.values()),summary=sha(report),
                      engineering=identified and bool(report['T-A']['all']['paths'] or report['P-A']['all']['paths'])
                       and all(v['learned'] for v in proof['seeds'].values()))
        if verify:
            require(read(root/'report.json')==report,'report')
        else:
            put(root/'report.json',report)
    new=ledger(root,tables,plan,plan['fixture'])
    union={k:v for t in new.values() for k,v in t.items()}
    require(len(union)==len(set(union.values()))==(1760 if plan['fixture'] else 1824),'final ledger')
    for name,t in new.items():
        if verify:
            require(read(root/(name+'.json'))==t,'tables')
        else:
            put(root/(name+'.json'),t)
    result.update(tables={k:sha(v) for k,v in new.items()},excluded=sha(union),counts={k:len(v) for k,v in new.items()})
    if verify:
        require(not (root/'STOP.json').exists() and result==read(root/'receipt.json'),'signature')
        return sha(result)
    return put(root/'receipt.json',result)


def audit(root,folder,stage,verify):
    result=subprocess.run([sys.executable,'-B','-m','harness.escape_audit',str(root),folder.name,stage],
                          capture_output=True)
    require(result.returncode==0,result.stderr.decode()[-1800:])
    data=json.loads(result.stdout)
    target=folder/(stage+'-proof.json')
    if verify:
        require(read(target)==data,'changed audit')
    else:
        put(target,data)


def paired(root):
    def material(lane):
        return {p.name:p.read_bytes() for p in (root/lane).iterdir()}
    require(material('main')==material('repeat'),'replica mismatch')


def controller(root,mode,seal):
    fixture=mode.startswith('fixture')
    verify=mode.endswith('verify')
    if not verify:
        put(root/'started.json',dict(mode=mode,seal=seal))
    plan=tables=None
    try:
        if not fixture:
            require(digest((root/'sealed.sha256').read_bytes())==seal,'seal')
            for file,base in [('sealed.sha256',root),('source.sha256',Path.cwd())]:
                for line in (root/file).read_text().splitlines():
                    h,name=line.split(maxsplit=1)
                    require(digest((base/name).read_bytes())==h,'source '+name)
        src,tables=sources()
        if fixture and not verify:
            put(root/'plan.json',design(True))
        plan=read(root/'plan.json')
        require(plan['source']==src and plan['fixture']==fixture,'plan origin')
        check_plan(plan,tables)
        for track in TRACKS:
            folder=root/track
            if not verify:
                folder.mkdir()
                train(folder,plan)
            audit(root,folder,'train',verify)
        if not verify:
            paired(root)
        if any(read(root/'main'/'train-proof.json')['changed'].values()):
            for track in TRACKS:
                folder=root/track
                if not verify:
                    evaluate(folder,plan)
                audit(root,folder,'test',verify)
        paired(root)
        return sign(root,plan,seal,tables,verify)
    except Exception as err:
        if not verify:
            put(root/'STOP.json',dict(reason=str(err),seal=seal))
            if plan and tables:
                put(root/'stop-ledger.json',ledger(root,tables,plan,fixture))
        raise


def guard(worker):
    def restrict(event,args):
        if event.startswith(('socket.','os.exec','os.spawn')) or event=='os.system':
            raise RuntimeError('offline')
        if event=='open' and not isinstance(args[0],int):
            if worker=='test' or args[2]&(os.O_CREAT|os.O_TRUNC|os.O_WRONLY|os.O_RDWR):
                raise RuntimeError('no file access')
        if event=='subprocess.Popen':
            require(worker=='verify' and args[1][:4]==[sys.executable,'-B','-m','harness.escape_audit'],'audit only')
    sys.addaudithook(restrict)
    if worker!='test':
        blocked={duel.play.__code__,train.__code__,evaluate.__code__,test_worker.__code__,net.backward.__code__}
        def forbid(frame,event,arg):
            if event=='call' and frame.f_code in blocked:
                raise RuntimeError('no opening or training')
        sys.setprofile(forbid)


if __name__=='__main__':
    if sys.argv[1:] == ['test']:
        guard('test')
        test_worker(json.load(sys.stdin))
    else:
        path,mode,seal=sys.argv[1:]
        require(mode in ('run','verify','fixture','fixture-verify'),'mode')
        if mode.endswith('verify'):
            guard('verify')
        print(controller(Path(path),mode,seal))
