"""R98. Two generations on their own greedy paths. Only the controller may open games."""
import json
import sys
import subprocess
from collections import Counter, defaultdict
from itertools import combinations
from math import exp, fsum, isfinite, log1p, sqrt
from pathlib import Path
from random import Random
from zipfile import ZipFile

from harness import frozen_execution as prior
from harness.escape_study import (net, duel, league, sg, board, actor, invariant, SEEDS, SEATS,
                                 SCORE, TRACKS, require, sha, digest, encode, read, put, STORE)

ZIP91='312673e46fbe23e051a4f51ad114c6124ee71743181a03938dad654e4704ad5e'
HEAD91='e617867a58770ab50755bdc95a4c9d3b91da4880f2310c2bbb2348b96f9c1cfe'
PRIOR='de1c48898b85c1c9a8305f4c8e493a1366b6c92d3a0e78b01366e7154c3d0f0c'
SID=tuple(map(str,SEEDS))
PHASES=('g1','g2','test')
EFFECTS=('N2-A','N2-N0','N1-N0','N2-N1','N2-I')
ADAM=dict(name='Adam',lr=.02,beta=[.9,.999],eps=1e-8,steps=16,decay=0)
RULES=dict(network=net.SPEC,optimizer=ADAM,objective='mean positions / mean strict pairs / logistic',
           choice='98015/seed/name/seat: choice(multi) then sample(other, min(3, count))',
           maps=[98010,98011,98013],draws=98030,seeds=list(SEEDS),effects=list(EFFECTS),
           seats=list(SEATS),caps=[256,768,1536],primary='N2-A',replicas=2)


def sources():
    src,tables,bank=prior.sources()
    roles=prior.old.sources()[0]['roles']
    require(roles==dict(src['roles'],I=roles['I']),'R69 roles')
    path=STORE/'frozen-execution-20261214-dmCZShMJ.zip'
    require(digest(path.read_bytes())==ZIP91,'R91 ZIP')
    with ZipFile(path) as z:
        load=lambda k:json.loads(z.read(k+'.json'))
        rec,plan=load('receipt'),load('plan')
        require(sha(rec)==HEAD91 and rec['source']==prior.HEAD and rec['models']==prior.BANK
                and rec['seal']==digest(z.read('sealed.sha256')) and rec['plan']==sha(plan)
                and plan['source']==src and plan['models']==bank and not plan['fixture'],'R91 bindings')
        for line in z.read('sealed.sha256').decode().splitlines():
            h,k=line.split()
            require(digest(z.read(k))==h,'sealed '+k)
        for line in z.read('source.sha256').decode().splitlines():
            h,k=line.split()
            if k.startswith('harness/'):
                require(digest(Path(k).read_bytes())==h,'fixed implementation '+k)
        tables['retired']=league.extend(tables['retired'],plan['test'])
        require(tables=={k:load(k) for k in tables} and rec['tables']=={k:sha(v) for k,v in tables.items()}
                and [len(tables[t]) for t in ('retired','reserved','unused')]==[1728,32,96]
                and sha(prior.union(tables))==PRIOR==rec['excluded'],'R91 accounting')
    base={s:bank['T/'+s] for s in SID}
    for s,m in base.items():
        net.restore(m,sha(m),'T',int(s))
    return dict(state=src['state'],receipt69=src['receipts']['69'],roles=roles,zip90=prior.ZIP,
                receipt90=prior.HEAD,bank=prior.BANK,zip91=ZIP91,receipt91=HEAD91,excluded=PRIOR,
                originals={s:sha(m) for s,m in base.items()}),base,tables


def maps(tables):
    used=prior.union(tables)
    seen=set(used.values())
    batches={}
    for phase in PHASES:
        graphs=[]
        for family in sg.FAMILIES:
            for n in range(32,48):
                name=f'r98/{phase}/{family}/{n}'
                for attempt in range(4):
                    rng=Random(f'98010/{name}/{attempt}')
                    tree={(rng.randrange(1,j),j) for j in range(2,n+1)}
                    extra=rng.sample(sorted(set(combinations(range(1,n+1),2))-tree),2 if family=='two_cycles' else n//2)
                    g=dict(name=name,family=family,n=n,edges=[list(e) for e in sorted(tree.union(extra))],attempt=attempt)
                    sig=invariant(g)
                    if sig not in seen:
                        seen.add(sig)
                        break
                else:
                    raise ValueError('no unique graph for '+name)
                start=duel.openings(board(g),'98011/'+name,1)[0]
                graphs.append(dict(**g,signature=sig,start=list(start),
                                   streams=[f'98013/{name}/{j}' for j in range(2 if phase=='test' else 1)]))
        used=league.extend(used,graphs)
        batches[phase]=graphs
    return batches


def design():
    source,base,tables=sources()
    return dict(fixture=False,source=source,base=base,batches=maps(tables),rules=RULES),tables


def filehash(f):
    return digest(f.read_bytes())


def seal(root):
    stamp=filehash(root/'sealed.sha256')
    for line in (root/'sealed.sha256').read_text().splitlines():
        h,f=line.split()
        require(filehash(root/f)==h,'seal '+f)
    for line in (root/'source.sha256').read_text().splitlines():
        h,f=line.split()
        require(filehash(Path(f))==h,'source '+f)
    return stamp


def start_state(model):
    # R90 used no Adam moments. Its eight policy batches are separate from this clock.
    return dict(weights=model['weights'],m=[0.]*80,v=[0.]*80,t=0)


def state(m):
    return {k:m[k] for k in ('weights','m','v','t')}


def manifest(folder,j):
    return {name:filehash(folder/name) for name in
            [f'g{j}.jsonl',f'updates{j}.json',f'N{j}.json',f'audit{j}.json']}


def chain(plan,folder,end):
    models=[plan['base']]
    for s,m in models[0].items():
        net.restore(m,plan['source']['originals'][s],'T',int(s))
    for j in range(1,end+1):
        parent=models[-1]
        child=read(folder/f'N{j}.json')
        receipt=read(folder/f'commit{j}.json')
        require(receipt==dict(plan=sha(plan),generation=j,parent=sha(parent),models=sha(child),
                              files=manifest(folder,j)) and set(child)==set(SID),'generation commit')
        for s,m in child.items():
            require(m['parent']==sha(parent[s]) and m['seed']==int(s) and m['generation']==j
                    and m['contract']==net.SPEC and m['optimizer']==ADAM and m['data']==receipt['files'][f'g{j}.jsonl']
                    and m['t']==(0 if j==1 else parent[s]['t'])+(16 if m['effective'] else 0)
                    and all(len(m[k])==80 and all(isfinite(x) for x in m[k]) for k in ('weights','m','v')),
                    'parent or Adam clock')
            net.actor(m['weights'])
        models.append(child)
    return models


def play(b,start,foe,policy,stream,forced=None):
    def act(graph,v,u):
        original=policy.choose(graph,v,u)
        if forced and len(v.trail)==forced[0]:
            require(forced[1] in v.legal and forced[1]!=original,'not an alternative')
            return forced[1]
        return original
    result,path=duel.play(b,start,foe,duel.Policy(policy.version,act),stream)
    return dict(trace=[list(p) for p in path],outcome=result)


def choose_position(b,path,seed,name,seat):
    rng=Random(f'98015/{seed}/{name}/{seat}')
    multi=[t for t in range(1,len(path)) if len(b.links[path[t-1][1]])>1]
    if not multi:
        return 0,[]
    k=rng.choice(multi)
    rest=[x for x in b.links[path[k-1][1]] if x!=path[k][1]]
    return k,rng.sample(rest,min(len(rest),3))


def collect(b,g,foe,seat,identity,s,parent):
    pol=net.actor(parent['weights'])
    stream=g['streams'][0]
    base=play(b,g['start'],foe,pol,stream)
    path=base['trace']
    k,alts=choose_position(b,path,s,g['name'],seat)
    runs=[base]
    for dest in alts:
        branch=play(b,g['start'],foe,pol,stream,(k,dest))
        trace=branch['trace']
        require(trace[:k]==path[:k] and trace[k]==[path[k][0],dest],'prefix or simultaneous action')
        runs.append(branch)
    labels=[SCORE[r['outcome']] for r in runs]
    pairs=[[i,j] for i,a in enumerate(labels) for j,c in enumerate(labels) if a>c]
    return dict(name=g['name'],seed=int(s),seat=seat,foe=identity,parent=sha(parent),stream=stream,
                k=k,moves=[path[k][1],*alts] if k else [],runs=runs,labels=labels,pairs=pairs)


def examples(games):
    for b,g,row in games:
        if not row['pairs']:
            continue
        path=row['runs'][0]['trace'][:row['k']]
        v=duel.observe(b,tuple(p[1] for p in path),path[-1][0],g['start'][2])
        orders=[tuple(v.legal.index(row['moves'][i]) for i in pair) for pair in row['pairs']]
        yield b,v,orders


def objective(w,data):
    grads=[]
    losses=[]
    for b,v,pairs in data:
        logits,_,x,h=net.forward(w,b,v)
        factors=[0.]*len(v.legal)
        terms=[]
        for i,j in pairs:
            d=logits[i]-logits[j]
            z=exp(-abs(d))
            terms.append(max(-d,0.)+log1p(z))
            a=(z if d>=0 else 1.)/(1+z)/len(pairs)
            factors[i]-=a
            factors[j]+=a
        losses.append(fsum(terms)/len(terms))
        grad=[0.]*80
        for i,f in enumerate(factors):
            for j,hij in enumerate(h[i]):
                grad[72+j]+=f*hij
                slope=f*w[72+j]*(1.-hij*hij)
                for k,val in enumerate(x[i]):
                    grad[9*j+k]+=slope*val
        grads.append(grad)
    return fsum(losses)/len(data),[fsum(col)/len(data) for col in zip(*grads)]


def fit(initial,data):
    w,m,v,t=(initial[k] for k in ('weights','m','v','t'))
    history=[]
    for _ in range(16 if data else 0):
        loss,grad=objective(w,data)
        t+=1
        m=[.9*x+.1*g for x,g in zip(m,grad)]
        v=[.999*x+.001*g*g for x,g in zip(v,grad)]
        w=[x-.02*(u/(1-.9**t))/(sqrt(q/(1-.999**t))+1e-8) for x,u,q in zip(w,m,v)]
        history.append(dict(loss=loss,gradient=grad,t=t,m=m,v=v,weights=w))
    return dict(weights=w,m=m,v=v,t=t),history


def train(plan,folder,j):
    roles=plan['source']['roles']
    parent=chain(plan,folder,j-1)[-1]
    games={s:[] for s in SID}
    file=folder/f'g{j}.jsonl'
    with file.open('xb') as f:
        for g in plan['batches'][f'g{j}']:
            b=board(g)
            f.write(encode(dict(opened=g['name'])))
            f.flush()
            for seat in SEATS[:2]:
                foe=actor(roles,seat)
                for s in SID:
                    row=collect(b,g,foe,seat,roles[seat]['id'],s,parent[s])
                    games[s].append((b,g,row))
                    f.write(encode(row))
    updates,models={},{}
    for s,m in parent.items():
        data=list(examples(games[s]))
        before=start_state(m) if j==1 else state(m)
        params,updates[s]=fit(before,data)
        models[s]=dict(**params,contract=net.SPEC,seed=int(s),generation=j,parent=sha(m),optimizer=ADAM,
                       effective=len(data),data=filehash(file),source=sha([row for _,_,row in games[s]]),
                       initialization='R90 T8 + zero Adam' if j==1 else 'committed N1 + Adam')
    put(folder/f'updates{j}.json',updates)
    put(folder/f'N{j}.json',models)


def columns(plan,models):
    cols={k:plan['source']['roles'][k]['id'] for k in ('A','I')}
    for j,group in enumerate(models):
        cols.update({f'N{j}/{s}':sha(m) for s,m in group.items()})
    return cols


def examine(plan,folder):
    from harness.growth_audit import preflight
    models=chain(plan,folder,2)
    roles=plan['source']['roles']
    cols=columns(plan,models)
    preflight(plan,folder,cols)
    put(folder/'roster.json',cols)
    policies={name:actor(roles,name) for name in ('A','I')}
    for j,group in enumerate(models):
        for s,m in group.items():
            policies[f'N{j}/{s}']=net.actor(m['weights'])
    with (folder/'external.jsonl').open('xb') as f:
        for i,g in enumerate(plan['batches']['test']):
            b=board(g)
            f.write(encode(dict(opened=g['name'])))
            f.flush()
            for seat in SEATS:
                foe=actor(roles,seat)
                for stream in g['streams']:
                    for name,ident in cols.items():
                        game=play(b,g['start'],foe,policies[name],stream)
                        f.write(encode(dict(**game,index=i,seat=seat,foe=roles[seat]['id'],
                                            stream=stream,name=name,identity=ident)))


def cell(pairs):
    out=prior.old.cell(pairs)
    first=Counter()
    for a,b in pairs:
        if a['trace']==b['trace']:
            continue
        k=next(i for i,(x,y) in enumerate(zip(a['trace'],b['trace'])) if x!=y)
        require(a['trace'][k][0]==b['trace'][k][0],'opponent changed before divergence')
        first[str(k)]+=1
    return dict(**out,first=dict(first))


def gates(c):
    tests={}
    for name in EFFECTS[:2]:
        d=c[name]
        tests[name]=dict(lower=d['all']['wins_ci'][0]>0,
                         seeds={s:d[s]['wins']>0 for s in SID},
                         families={k:d[k]['net']>=0 for k in sg.FAMILIES})
    return tests,all(g['lower'] and all(g['seeds'].values()) and all(g['families'].values()) for g in tests.values())


def summarize(folder,graphs):
    rows=prior.old.external(folder)
    counts=defaultdict(lambda:defaultdict(list))
    groups={k:defaultdict(list) for k in EFFECTS}
    for (i,seat,stream),items in rows.items():
        tags=['all',graphs[i]['family'],seat,graphs[i]['name']]
        for ref in ('A','I'):
            for tag in tags:
                counts[tag][ref].append(items[ref])
        for s in SID:
            data={k:items[k] if k in ('A','I') else items[k+'/'+s] for k in ('A','I','N0','N1','N2')}
            for tag in tags+[s,s+'/'+seat,s+'/'+graphs[i]['family']]:
                for k,v in data.items():
                    if k not in ('A','I') or tag not in tags:
                        counts[tag][k].append(v)
                for key in EFFECTS:
                    a,b=key.split('-')
                    groups[key][tag].append((data[a],data[b]))
    levels={k:{name:prior.absolute(seq) for name,seq in d.items()} for k,d in counts.items()}
    contrasts={k:{t:cell(seq) for t,seq in slices.items()} for k,slices in groups.items()}
    rng=Random(98030)
    half=len(graphs)//2
    draws=[[i+rng.randrange(half) for i in (0,half) for _ in range(half)] for _ in range(4000)]
    for cells in contrasts.values():
        overall=cells['all']
        for metric in ('wins','net'):
            vals=[cells[g['name']][metric] for g in graphs]
            results=sorted(sum(vals[i] for i in draw) for draw in draws)
            overall[metric+'_ci']=[results[i]/overall['n'] for i in (99,3899)]
            overall[metric+'_delta']=sum(vals)/overall['n']
            overall[metric+'_graphs']=[sum(x>0 for x in vals),sum(x<0 for x in vals)]
    tests,passed=gates(contrasts)
    return dict(counts=levels,contrasts=contrasts,draws=sha(draws),checks=tests,supported=passed)


def accounting(root,tables,plan):
    ledger={k:v.copy() for k,v in tables.items()}
    graphs=[g for phase in PHASES for g in plan['batches'][phase]]
    used=set()
    for lane in TRACKS:
        for file in ['g1.jsonl','g2.jsonl','external.jsonl']:
            path=root/lane/file
            if path.exists():
                for line in path.read_bytes().splitlines():
                    if line.startswith(b'{"opened":'):
                        used.add(json.loads(line)['opened'])
    for g in graphs:
        ledger['retired' if g['name'] in used else 'unused'][g['name']]=g['signature']
    prior.union(ledger)
    return ledger


def checked_child(root,lane,action,stamp):
    subprocess.run([sys.executable,'-B','-m','harness.greedy_growth',action,str(root),lane,stamp],
                   check=True,timeout=160)


def retain(path,obj,verify):
    if verify:
        require(path.read_bytes()==encode(obj),'changed '+path.name)
    else:
        put(path,obj)


def finish(root,plan,tables,stamp,verify):
    from harness import growth_audit as audit
    lanes=TRACKS[:1] if plan['fixture'] else TRACKS
    if len(lanes)==2:
        prior.old.paired(root)
    main=root/'main'
    for lane in lanes:
        f=root/lane
        if verify:
            for j in (1,2):
                retain(f/f'audit{j}.json',audit.training(plan,f,j),True)
            retain(f/'external-audit.json',audit.external(plan,f),True)
        chain(plan,f,2)
    require(not (root/'STOP.json').exists(),'stopped')
    report=summarize(main,plan['batches']['test'])
    for lane in lanes:
        audit.verify_summary(plan,root/lane,report)
    ledger=accounting(root,tables,plan)
    require(len(ledger['retired'])==len(tables['retired'])+sum(map(len,plan['batches'].values())),'exposure')
    for name,tab in ledger.items():
        retain(root/(name+'.json'),tab,verify)
    retain(root/'report.json',report,verify)
    ga=[read(main/f'audit{j}.json') for j in (1,2)]
    a=read(main/'external-audit.json')
    budget=dict(parents=sum(x['parents'] for x in ga),branches=sum(x['branches'] for x in ga),
                external=a['games'],turns=a['turns']+sum(x['turns'] for x in ga))
    budget['total']=budget['parents']+budget['branches']+budget['external']
    require(budget['total']<=(112 if plan['fixture'] else 2560),'game budget')
    rec=dict(seal=stamp,plan=sha(plan),fixture=plan['fixture'],source=sha(plan['source']),tracks=len(lanes),
             budget=budget,attempts=sum(1+g['attempt'] for gs in plan['batches'].values() for g in gs),
             report=sha(report),supported=report['supported'],models=read(main/'roster.json'),
             tables={k:sha(t) for k,t in ledger.items()},counts={k:len(t) for k,t in ledger.items()},
             excluded=sha(prior.union(ledger)),per_track={p.name:filehash(p) for p in main.iterdir()},write_back=False)
    retain(root/'receipt.json',rec,verify)
    return rec


def controller(root,fixture=False,verify=False):
    from harness import growth_audit as audit
    stamp=seal(root)
    plan=read(root/'plan.json')
    require(plan['fixture'] is fixture and plan['rules']==RULES and duel.TURNS==12,'wrong mode')
    tables={k:{} for k in ('retired','reserved','unused')}
    if not fixture:
        src,base,tables=sources()
        require(src==plan['source'] and base==plan['base'],'untrusted start')
        audit.graphs(plan,tables)
    lock=dict(seal=stamp,fixture=fixture)
    if verify:
        require(read(root/'started.json')==lock,'start record')
        return finish(root,plan,tables,stamp,True)
    put(root/'started.json',lock)
    try:
        for lane in TRACKS[:1] if fixture else TRACKS:
            f=root/lane
            f.mkdir()
            for j in (1,2):
                checked_child(root,lane,'train'+str(j),stamp)
                checked_child(root,lane,'audit'+str(j),stamp)
                put(f/f'commit{j}.json',dict(plan=sha(plan),generation=j,
                    parent=sha(chain(plan,f,j-1)[-1]),models=sha(read(f/f'N{j}.json')),files=manifest(f,j)))
            checked_child(root,lane,'examine',stamp)
            checked_child(root,lane,'rejudge',stamp)
        require(seal(root)==stamp,'code drift')
        return finish(root,plan,tables,stamp,False)
    except BaseException as e:
        ledger=accounting(root,tables,plan)
        put(root/'STOP.json',dict(error=type(e).__name__,detail=str(e),seal=stamp,tables=ledger,
                                   excluded=sha(prior.union(ledger))))
        raise


def readonly():
    from harness import growth_audit
    def guard(event,args):
        if event.startswith(('subprocess.','socket.','os.exec','os.spawn')) or event in ('os.system','os.fork',
                'os.mkdir','os.remove','os.rename','os.posix_spawn') or (event=='open' and args[2] & 3):
            raise RuntimeError('read only')
    sys.addaudithook(guard)
    def deny(frame,event,arg):
        if event=='call' and frame.f_code.co_name in forbidden and frame.f_code.co_filename.endswith(('greedy_growth.py','patrol_duel.py')):
            raise RuntimeError('no play or training')
    forbidden={f.__name__ for f in (duel.play,play,train,fit,objective,examine,checked_child,maps,collect)}
    sys.setprofile(deny)


def cli():
    from harness import growth_audit as audit
    op,folder,*more=sys.argv[1:]
    root=Path(folder).resolve()
    if op=='plan':
        put(root/'plan.json',design()[0])
    elif op in ('run','verify'):
        if op=='verify':
            readonly()
        require(seal(root)==more[0],'unexpected seal')
        rec=controller(root,verify=op=='verify')
        print(sha(rec),rec['budget'],rec['supported'])
    else:
        lane,stamp=more
        require(lane in TRACKS and seal(root)==stamp and read(root/'started.json')['seal']==stamp,'worker lock')
        plan=read(root/'plan.json')
        f=root/lane
        if op in ('train1','train2'):
            train(plan,f,int(op[-1]))
        elif op in ('audit1','audit2'):
            put(f/f'audit{op[-1]}.json',audit.training(plan,f,int(op[-1])))
        elif op=='examine':
            examine(plan,f)
        elif op=='rejudge':
            put(f/'external-audit.json',audit.external(plan,f))
        else:
            raise ValueError('unknown stage')


if __name__=='__main__':
    cli()
