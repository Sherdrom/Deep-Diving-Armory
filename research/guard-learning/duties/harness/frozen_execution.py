"""Round 91. One paired test of two execution rules for four immutable checkpoints."""
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from random import Random
from zipfile import ZipFile
import json
import subprocess
import sys

from harness import escape_study as old
from harness.escape_study import (net, duel, sg, league, invariant, SEEDS, SEATS, SCORE, TRACKS,
                                  digest, encode, sha, require, board, actor, read, put)

ARCHIVE='active-policy-20261214-vaE7vXbi.zip'
ZIP='7bc3fe5f4710249a0015480dcc45083db8c012187de96754b3d03d2de61ca3fe'
SEAL='ea5149b2dd67e1b37cf6dc1049ce849a1d4d902f5536a31917533cb879ebb0ad'
HEAD='c7ca8eeb49ff0892ca8300d52dc0cac3d4413b3aad1510dd73dabaac2096ae44'
BANK='d33509b33c85e55d0f882f4eba4752bc9560723c2262eb1bb1ccae565f31da2d'
PRIOR='37e5f4f64c28677bc33ccb96bd920b297bf8485bde1e4963b4f29dde689c5c63'
EFFECTS=('T_S-P_S','T_G-P_G','T_S-T_G','P_S-P_G','T_S-Z','P_S-Z','T_S-A','T_G-A')
KEYS=('T_G','T_S','P_G','P_S')
COLUMNS=['A','Z']+[f'{key}/{seed}' for seed in SEEDS for key in KEYS]


def union(tables):
    merged={k:v for tab in tables.values() for k,v in tab.items()}
    require(sum(map(len,tables.values()))==len(merged)==len(set(merged.values())),'overlapping ledger')
    return merged


def sources():
    src,prior=old.sources()
    path=old.STORE/ARCHIVE
    require(digest(path.read_bytes())==ZIP,'parent archive')
    with ZipFile(path) as z:
        load=lambda k:json.loads(z.read(k))
        rec,plan=load('receipt.json'),load('plan.json')
        require(digest(z.read('sealed.sha256'))==SEAL==rec['seal'] and sha(rec)==HEAD and
                sha(plan)==rec['plan'] and plan['source']==src and rec['engineering']
                and rec['experiment']=='formal' and rec['tested'],'source binding')
        for line in z.read('sealed.sha256').decode().splitlines():
            h,k=line.split()
            require(digest(z.read(k))==h,'frozen '+k)
        for line in z.read('source.sha256').decode().splitlines():
            h,k=line.split()
            if k.startswith('harness/'):
                require(digest(Path(k).read_bytes())==h,'original implementation '+k)
        models=load('main/models.json')
        require(sha(models)==BANK==rec['per_track']['models.json']==digest(z.read('repeat/models.json')),
                'frozen bank')
        tables={name:load(name+'.json') for name in ('retired','reserved','unused')}
    for batch in ('train','test'):
        prior['retired']=league.extend(prior['retired'],plan[batch])
    require(tables==prior and list(map(len,tables.values()))==[1696,32,96] and
            {k:sha(v) for k,v in tables.items()}==rec['tables'] and
            sha(union(tables))==PRIOR==rec['excluded'],'R90 ledger')
    del src['roles']['I']
    src.update(zip90=ZIP,seal90=SEAL,receipt90=HEAD)
    return src,tables,models


def roster(models,roles):
    require(set(roles)==set((*SEATS,'A')) and all(sha(v['model'])==v['id'] for v in roles.values())
            and roles['A']['id']==net.PARENT,'role source')
    require(set(models)=={f'{arm}/{s}' for s in SEEDS for arm in 'TP'},'unexpected model')
    ids={'A':dict(rule='avoid/1',id=net.PARENT),
         'Z':dict(rule='S',zero=[sha(net.initial(s)) for s in SEEDS],contract=net.SPEC)}
    for name,m in models.items():
        arm,seed=name.split('/')
        net.restore(m,sha(m),arm,int(seed))
        for mode in 'GS':
            ids[f'{arm}_{mode}/{seed}']=dict(rule=mode,id=sha(m),training=m['training'])
    require(set(ids)==set(COLUMNS) and len(set(map(sha,ids.values())))==10,'duplicate roster')
    return ids


def design(fixture=False):
    source,tables,models=sources()
    if fixture:
        models={f'{a}/{s}':net.checkpoint(a,s,net.initial(s)[:72]+[(-1. if a=='P' else 1.)/(k+1)
                for k in range(8)],sha(['synthetic',a,s])) for a in 'TP' for s in SEEDS}
    seen=set(union(tables).values())
    graphs=[]
    for family in sg.FAMILIES:
        for n in ([14] if fixture else range(32,48)):
            name=f'{"micro91" if fixture else "r91"}/test/{family}/{n}'
            for attempt in range(4):
                rng=Random(f'91010/{name}/{attempt}')
                tree={(rng.randrange(1,i),i) for i in range(2,n+1)}
                extra=rng.sample(sorted(set(combinations(range(1,n+1),2))-tree),2 if family=='two_cycles' else n//2)
                g=dict(name=name,n=n,family=family,edges=[list(e) for e in sorted(tree.union(extra))],attempt=attempt)
                sig=invariant(g)
                if sig not in seen:
                    seen.add(sig)
                    break
            else:
                raise ValueError('cell budget')
            start=duel.openings(board(g),f'91011/{name}',1)[0]
            graphs.append(dict(**g,signature=sig,start=list(start),
                               streams=[f'91013/{name}/{i}' for i in range(1 if fixture else 2)]))
    return dict(fixture=fixture,source=source,prior=PRIOR,bank=sha(models),models=models,
                contract=net.SPEC,bootstrap=91030,columns=roster(models,source['roles']),test=graphs,train=[])


def check(plan,fixture):
    src,tables,models=sources()
    require(plan['fixture'] is fixture and plan['prior']==PRIOR and plan['source']==src and plan['train']==[]
            and plan['bootstrap']==91030 and plan['contract']==net.SPEC and duel.TURNS==12,'test contract')
    require(sha(plan['models'])==plan['bank'] and
            (plan['bank']!=BANK if fixture else plan['models']==models),'frozen version')
    require(plan['columns']==roster(plan['models'],src['roles']),'roster')
    graphs=plan['test']
    if not fixture:
        league.extend(union(tables),graphs)
    require([g['n'] for g in graphs]==([14,14] if fixture else list(range(32,48))*2),'design size')
    for i,g in enumerate(graphs):
        name=g['name']
        require(g['family']==sg.FAMILIES[i//(len(graphs)//2)] and invariant(g)==g['signature']
                and 0<=g['attempt']<4 and name==f'{"micro91" if fixture else "r91"}/test/{g["family"]}/{g["n"]}'
                and g['streams']==[f'91013/{name}/{r}' for r in range(1 if fixture else 2)]
                and g['start']==list(duel.openings(board(g),f'91011/{name}',1)[0]),'wrong graph or stream')
    return tables


def runner(plan,name,steps):
    if name=='A':
        policy=actor(plan['source']['roles'],'A')
        def choose(b,v,u):
            dest=policy.choose(b,v,u)
            steps.append(dict(legal=v.legal,u=u,dest=dest))
            return dest
    else:
        sample=plan['columns'][name]['rule']=='S'
        if name=='Z':
            w=net.initial(SEEDS[0])
        else:
            key,seed=name.split('/')
            w=plan['models'][key[0]+'/'+seed]['weights']
        def choose(b,v,u):
            cache=net.forward(w,b,v)
            dest=net.action(v,u,cache,sample)
            steps.append(dict(legal=v.legal,u=u,dest=dest,logits=cache[0],p=cache[1]))
            return dest
    return duel.Policy(name,choose)


def worker(plan):
    roles=plan['source']['roles']
    require(sha(plan['models'])==plan['bank'] and roster(plan['models'],roles)==plan['columns'],'version')
    require(plan['fixture'] or plan['bank']==BANK,'formal bank')
    foes={seat:actor(roles,seat) for seat in SEATS}
    write=lambda x:sys.stdout.buffer.write(encode(x))
    for i,g in enumerate(plan['test']):
        b=board(g)
        write(dict(opened=g['name']))
        sys.stdout.buffer.flush()
        for seat in SEATS:
            for stream in g['streams']:
                for name in COLUMNS:
                    steps=[]
                    outcome,trace=duel.play(b,g['start'],foes[seat],runner(plan,name,steps),stream)
                    write(dict(index=i,seat=seat,foe=roles[seat]['id'],stream=stream,name=name,
                               identity=sha(plan['columns'][name]),steps=steps,outcome=outcome,trace=trace))


def absolute(records):
    vals=Counter(SCORE[x['outcome']] for x in records)
    return dict(wins=vals[1],losses=vals[-1],draws=vals[0],net=vals[1]-vals[-1])


def summarize(rows,graphs):
    levels=defaultdict(lambda:defaultdict(list))
    pairs={k:defaultdict(list) for k in EFFECTS}
    for (i,seat,stream),data in rows.items():
        require(set(data)==set(COLUMNS) and all(x['name']==k for k,x in data.items()),'column mismatch')
        tags=['all',graphs[i]['family'],graphs[i]['name'],seat]
        for tag in tags:
            for key in ('A','Z'):
                levels[tag][key].append(data[key])
        for s in SEEDS:
            record={k:data[f'{k}/{s}'] for k in KEYS}
            record.update(A=data['A'],Z=data['Z'])
            for tag in tags+[str(s)]:
                for key in (record if tag==str(s) else KEYS):
                    levels[tag][key].append(record[key])
                for key in EFFECTS:
                    a,b=key.split('-')
                    pairs[key][tag].append((record[a],record[b]))
    counts={tag:{k:absolute(v) for k,v in sets.items()} for tag,sets in levels.items()}
    contrasts={key:{tag:old.cell(group) for tag,group in slices.items()} for key,slices in pairs.items()}
    contrasts['interaction']={}
    for tag,x in contrasts['T_S-P_S'].items():
        y=contrasts['T_G-P_G'][tag]
        contrasts['interaction'][tag]=dict(n=x['n'],wins=x['wins']-y['wins'],net=x['net']-y['net'])
    rng=Random(91030)
    half=len(graphs)//2
    draws=[[rng.randrange(half)+offset for offset in (0,half) for _ in range(half)] for _ in range(4000)]
    for cells in contrasts.values():
        overall=cells['all']
        n=overall['n']
        for metric in ('wins','net'):
            vals=[cells[g['name']][metric] for g in graphs]
            totals=sorted(sum(vals[j] for j in d) for d in draws)
            overall[metric+'_ci']=[totals[99]/n,totals[3899]/n]
            overall[metric+'_delta']=sum(vals)/n
            overall[metric+'_graphs']=[sum(x>0 for x in vals),sum(x<0 for x in vals)]
    sampling=contrasts['T_S-P_S']
    return dict(counts=counts,contrasts=contrasts,draws=sha(draws),
                interaction=contrasts['interaction']['all']['wins_ci'][0]>0,
                sampling_advantage=sampling['all']['wins_ci'][0]>0 and all(sampling[str(s)]['wins']>0 for s in SEEDS))


def receipt(root,plan,seal,tables,verify):
    from harness.frozen_audit import verify_report
    def retain(name,data):
        if verify:
            require((root/name).read_bytes()==encode(data),'changed '+name)
        else:
            put(root/name,data)
    old.paired(root)
    rows=old.external(root/'main')
    proof=read(root/'main'/'audit.json')
    require(len(rows)==(6 if plan['fixture'] else 192) and proof['games']==10*len(rows),'coverage')
    report=summarize(rows,plan['test'])
    verify_report(report,rows,plan['test'])
    new=old.ledger(root,tables,plan,plan['fixture'])
    allgraphs=union(new)
    require(len(allgraphs)==(1824 if plan['fixture'] else 1856) and new['unused']==tables['unused'],'retirement')
    for k,v in new.items():
        retain(k+'.json',v)
    retain('report.json',report)
    rec=dict(seal=seal,plan=sha(plan),source=HEAD,models=plan['bank'],fixture=plan['fixture'],
             tracks=list(TRACKS),per_track={p.name:digest(p.read_bytes()) for p in (root/'main').iterdir()},
             conditions=len(rows),external=proof['games'],turns=proof['turns'],training=0,write_back=False,
             attempts=sum(g['attempt']+1 for g in plan['test']),summary=sha(report),
             interaction=report['interaction'],sampling_advantage=report['sampling_advantage'],
             tables={k:sha(v) for k,v in new.items()},counts={k:len(v) for k,v in new.items()},excluded=sha(allgraphs))
    require(not (root/'STOP.json').exists(),'stopped')
    retain('receipt.json',rec)
    return sha(rec)


def controller(root,mode,seal):
    fixture=mode.startswith('fixture')
    verify=mode.endswith('verify')
    if not verify:
        put(root/'started.json',dict(fixture=fixture,seal=seal))
    plan=tables=None
    try:
        require(read(root/'started.json')==dict(fixture=fixture,seal=seal),'mode')
        if not fixture:
            require(digest((root/'sealed.sha256').read_bytes())==seal,'seal')
            for file,base in [('sealed.sha256',root),('source.sha256',Path.cwd())]:
                for line in (root/file).read_text().splitlines():
                    h,name=line.split(maxsplit=1)
                    require(digest((base/name).read_bytes())==h,'source '+name)
        elif not verify:
            put(root/'plan.json',design(True))
        plan=read(root/'plan.json')
        tables=check(plan,fixture)
        for lane in TRACKS:
            folder=root/lane
            if verify:
                from harness.frozen_audit import check_lane
                require(read(folder/'audit.json')==check_lane(root,lane),'independent audit')
            else:
                folder.mkdir()
                with (folder/'external.jsonl').open('xb') as f:
                    subprocess.run([sys.executable,'-B','-m','harness.frozen_execution','play'],
                                   input=encode(plan),stdout=f,check=True)
                proc=subprocess.run([sys.executable,'-B','-m','harness.frozen_audit',str(root),lane],
                                    capture_output=True)
                require(proc.returncode==0,proc.stderr.decode()[-1500:])
                put(folder/'audit.json',json.loads(proc.stdout))
        return receipt(root,plan,seal,tables,verify)
    except Exception as err:
        if not verify:
            put(root/'STOP.json',dict(reason=str(err),seal=seal))
            if plan and tables:
                put(root/'stop-ledger.json',old.ledger(root,tables,plan,fixture))
        raise


if __name__=='__main__':
    if sys.argv[1:]==['play']:
        old.guard('test')
        worker(json.load(sys.stdin))
    else:
        path,mode,seal=sys.argv[1:]
        require(mode in ('run','verify','fixture','fixture-verify'),'mode')
        if mode.endswith('verify'):
            from harness import frozen_audit
            old.guard('audit')
        print(controller(Path(path),mode,seal))
