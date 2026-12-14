"""One generation of full-game selection on the frozen R99 M executor. No league writes."""
from collections import Counter, defaultdict
from itertools import combinations
from math import fsum, sqrt
from pathlib import Path
from random import Random
from zipfile import ZipFile, Path as ZipPath
import json
import subprocess
import sys

from harness import priority_test as old, priority_audit as checks, escape_study as base
from harness.priority_test import (SEEDS, SEATS, SCORE, TRACKS, STORE, g, net, duel, sg,
    actor, board, require, league, invariant, put, read, sha, encode, digest)

ZIP99 = 'priority-20261214-HHJmCA27.zip'
PIN99 = '4144c203b8cd537d0f29b89ae63122c15304829f2384709fd7542c1bf3bfecff'
HEAD99 = '05048878d658891583d8dd56c533791b6710622a1b414a9240d2e8ed156a8df3'
UNION = '293d3d7063067437b539a14adaa0948a17621d3073ad8c38e5f4178c6daa6c14'
TRAIN = [f'{i}/{s}' for s in SEEDS for i in range(9)]
TEST = ['A','I'] + [f'{name}/{s}' for s in SEEDS for name in 'MC']
RULES = dict(executor=old.EXEC, mode='M', contract=net.SPEC, turns=12, seeds=list(SEEDS),
             search='105015/{seed}, 4 gaussian directions, half parent L2, +/-', optimizer=None,
             nomination='wins > parent and net >= parent then max(wins,net,-index)',
             columns=[TRAIN,TEST], maps=[105010,105011,105013,105110,105111,105113],
             primary='C-M', secondary='C-A', diagnostic='C-I', bootstrap=[105030,4000,100,3900],
             gates=['escape lower >0','both seed wins >=','both family net >=','each seat net >= -0.10'],
             max_attempts=256, per_lane=[1152,1152], max_games=4608)


def trusted_roles():
    name,pin,seal,receipt=base.ARCHIVES[69]
    path=STORE/(name+'.zip')
    require(g.filehash(path)==pin,'R69 ZIP')
    with ZipFile(path) as z:
        p=ZipPath(z)/'experiment/commit/'
        r=read(p/'receipt.json')
        require(sha(r)==receipt and r['seal']==seal==digest(z.read('sealed.sha256')) and
                len({v['nonce'] for v in r['tickets'].values()})==2,'R69 receipt')
        for lane in ('main','replay'):
            proof=read(p/(lane+'-audit.json'))
            bind=proof['binding']
            state=read(p/lane/'current.json')
            require(sha(state)==base.STATE==proof['state']==r['files']['current.json'] and
                    proof['status']=='PASS' and all(proof['checks'].values()) and
                    sha(proof)==r['tickets'][lane]['audit'] and bind['track']==lane and
                    bind['nonce']==r['tickets'][lane]['nonce'] and bind['materials']==sha(r['files']) and
                    all(bind[k]==r[k] for k in ('plan','event','previous')),'R69 audit')
    ids=dict(active=state['pointers']['seekers'],fixed=state['fixed']['seekers'],
             history=state['rejected']['seekers'][0],A=net.PARENT,I=state['pointers']['runners'])
    roles={k:dict(id=i,model=state['models']['seekers' if k in SEATS else 'runners'][i]) for k,i in ids.items()}
    require(all(sha(v['model'])==v['id'] for v in roles.values()) and ids['history'].startswith('048cff43')
            and ids['I'].startswith('de4238d0') and [actor(roles,k).version for k in ('A','active','fixed')]
            ==['avoid/1','intercept/1','scan/1'],'roster')
    return roles


def sources():
    roles=trusted_roles()
    require(g.filehash(STORE/ZIP99)==PIN99 and g.filehash(STORE/old.ARCHIVE)==old.PIN,'R99/98 ZIP')
    with ZipFile(STORE/ZIP99) as x, ZipFile(STORE/old.ARCHIVE) as y:
        p,q=ZipPath(x),ZipPath(y)
        for z,path,head in ((x,p,HEAD99),(y,q,old.RECEIPT)):
            r=read(path/'receipt.json')
            require(len(set(z.namelist()))==len(z.namelist()) and sha(r)==head and not r['fixture']
                    and g.seal(path)==r['seal'] and sha(read(path/'plan.json'))==r['plan'],'prior seal')
        a,b=read(p/'plan.json'),read(q/'plan.json')
        rec=read(p/'receipt.json')
        src=a['source']
        require(a['rules']==old.RULES and b['rules']==g.RULES and src['roles']==roles==b['source']['roles']
                and src['state']==base.STATE and src['receipt69']==base.ARCHIVES[69][3]
                and src['origin']==old.PIN and src['receipt']==old.RECEIPT and src['seal']==r['seal']
                and sha(src)==rec['origin'] and sha(b['source'])==r['source'],'parent source')
        for lane in TRACKS:
            chain=g.chain(b,q/lane,2)
            require(g.columns(b,chain)==r['models'] and chain[-1]==a['models'],'N2 lineage')
        checks.preflight(a,a['roster'])
        tables={k:read(q/(k+'.json')) for k in ('retired','reserved','unused')}
        require(sha(g.prior.union(tables))==old.UNION==r['excluded'],'98 ledger')
        checks.graphs(a['test'],tables)
        tables['retired']=league.extend(tables['retired'],a['test'])
        require(tables=={k:read(p/(k+'.json')) for k in tables} and rec['tables']=={k:sha(v) for k,v in tables.items()}
                and list(map(len,tables.values()))==[1856,32,96] and sha(g.prior.union(tables))==UNION==rec['excluded'],
                '99 ledger')
    return dict(roles=roles,state=base.STATE,receipt69=src['receipt69'],zip98=old.PIN,zip99=PIN99,
                receipt99=HEAD99,excluded=UNION,parents={s:dict(N2=src['identities'][s],M=a['roster']['M/'+s],
                weights=a['models'][s]['weights']) for s in SEEDS}),tables


def graphs(tables):
    prior=g.prior.union(tables)
    seen=set(prior.values())
    out={}
    for phase,offset in [('train',105000),('test',105100)]:
        batch=[]
        for family in sg.FAMILIES:
            for n in range(32,48):
                name=f'r105/{phase}/{family}/{n}'
                for attempt in range(4):
                    rng=Random(f'{offset+10}/{name}/{attempt}')
                    tree={(rng.randrange(1,i),i) for i in range(2,n+1)}
                    rest=sorted(set(combinations(range(1,n+1),2))-tree)
                    edges=tree.union(rng.sample(rest,2 if family=='two_cycles' else n//2))
                    spec=dict(name=name,n=n,family=family,edges=list(map(list,sorted(edges))),attempt=attempt)
                    sig=invariant(spec)
                    if sig not in seen:
                        seen.add(sig)
                        break
                else:
                    raise ValueError('structure attempts exhausted')
                batch.append(dict(**spec,signature=sig,start=list(duel.openings(board(spec),f'{offset+11}/{name}',1)[0]),
                                  streams=[f'{offset+13}/{name}/{i}' for i in range(1+(phase=='test'))]))
        prior=league.extend(prior,batch)
        out[phase]=batch
    return out


def proposals(source):
    bank={}
    for s,p in source['parents'].items():
        w=p['weights']
        bank['0/'+s]=p
        rng=Random('105015/'+s)
        radius=sqrt(fsum(x*x for x in w))/2
        for j in range(4):
            v=[rng.gauss(0,1) for _ in w]
            scale=radius/sqrt(fsum(x*x for x in v))
            for sign,i in ((1,2*j+1),(-1,2*j+2)):
                bank[f'{i}/{s}']=dict(entry=old.EXEC,mode='M',contract=net.SPEC,seed=int(s),parent=p['M'],
                    origin=p['N2'],optimizer=None,method='whole-selection/1',index=i,
                    weights=[x+sign*(scale*y) for x,y in zip(w,v)])
    return bank


def identities(roles,bank):
    return dict({k:roles[k]['id'] for k in ('A','I') if 'M/90001' in bank},
                **{k:v['M'] if 'M' in v else sha(v) for k,v in bank.items()})


def panel(folder,phase,maps,roles,bank,stamp,fixture):
    from harness import whole_audit as audit
    columns=TRAIN if phase=='train' else TEST
    seats=SEATS[:2] if phase=='train' else SEATS
    ids=identities(roles,bank)
    audit.roster(roles,bank,columns,ids,phase)
    put(folder/(phase+'-roster.json'),dict(binding=stamp,columns=columns,ids=ids))
    limit=(36 if fixture else 1152) if phase=='test' else (72 if fixture else 1152)
    count=0
    with (folder/(phase+'.jsonl')).open('xb') as file:
        for i,m in enumerate(maps):
            b=board(m)
            file.write(encode(dict(opened=m['name'])))
            file.flush()
            for seat in seats:
                foe=actor(roles,seat)
                for stream in m['streams']:
                    for col in columns:
                        require(count<limit,'budget')
                        if col in ('A','I'):
                            name,models=col,{}
                        else:
                            s=col.split('/')[1]
                            name,models='M/'+s,{s:bank[col]}
                        game=old.play(b,m,foe,roles,name,models,stream)
                        file.write(encode(dict(**game,index=i,seat=seat,foe=roles[seat]['id'],stream=stream,
                                               name=col,identity=ids[col])))
                        count+=1
    require(count==limit,'panel size')


def groups(file):
    batches=defaultdict(dict)
    for r in old.ref.rows(file):
        if 'opened' in r:
            continue
        block=batches[r['index'],r['seat'],r['stream']]
        require(r['name'] not in block,'duplicate')
        block[r['name']]=r
    return batches


def contrast(items):
    pairs=[(x,y) for _,x,y in items]
    result=g.cell(pairs)
    plus=Counter(i for i,x,y in items if SCORE[x['outcome']]==1 and SCORE[y['outcome']]!=1)
    minus=Counter(i for i,x,y in items if SCORE[y['outcome']]==1 and SCORE[x['outcome']]!=1)
    changed={i for i,x,y in items if x['trace']!=y['trace']}
    different={i for i,x,y in items if SCORE[x['outcome']]!=SCORE[y['outcome']]}
    return dict(**result,gains=sum(plus.values()),lost=sum(minus.values()),gain_maps=len(plus),loss_maps=len(minus),
                max_gain_on_one=max(plus.values(),default=0),max_loss_on_one=max(minus.values(),default=0),
                path_maps=len(changed),score_maps=len(different))


def nominate(stats):
    ok=[i for i in range(1,9) if stats[i]['wins']>0 and stats[i]['net']>=0]
    return max(ok,key=lambda i:(stats[i]['wins'],stats[i]['net'],-i),default=0)


def selection(plan,folder):
    blocks=groups(folder/'train.jsonl')
    rows={}
    for s in SEEDS:
        rows[s]=[contrast([(i,b[f'{j}/{s}'],b['0/'+s]) for (i,seat,u),b in blocks.items()]) for j in range(9)]
    chosen={s:nominate(x) for s,x in rows.items()}
    versions={k+'/'+s:plan['bank'][str(j)+'/'+s] for s,id_ in chosen.items() for k,j in [('M',0),('C',id_)]}
    return dict(stats=rows,chosen=chosen),versions


def package(plan,folder,summary,versions):
    return dict(plan=sha(plan),training=g.filehash(folder/'train.jsonl'),summary=sha(summary),
                selected=summary['chosen'],versions=versions,roster=identities(plan['source']['roles'],versions),
                execution=old.EXEC,roles=plan['source']['roles'],maps=plan['test'],fixture=plan['fixture'])


def decision(vals):
    d=dict(lower=vals['all']['wins_ci'][0]>0,seeds={s:vals[s]['wins']>=0 for s in SEEDS},
           families={f:vals[f]['net']>=0 for f in sg.FAMILIES},
           seats={k:vals[k]['net']/vals[k]['n']>=-.1 for k in SEATS})
    return dict(**d,passed=d['lower'] and all(all(d[k].values()) for k in ('seeds','families','seats')))


def report(folder,maps):
    pairs={name:defaultdict(list) for name in ('C-M','C-A','C-I')}
    totals=defaultdict(lambda:defaultdict(list))
    for (i,seat,stream),block in groups(folder/'test.jsonl').items():
        require(set(block)==set(TEST),'columns')
        for s in SEEDS:
            data={k:block[k+'/'+s if k in 'CM' else k] for k in 'CMAI'}
            for tag in old.slices(maps[i],seat,s):
                for k,row in data.items():
                    if k in 'AI' and s==SEEDS[1] and not tag.startswith(s):
                        continue
                    totals[tag][k].append(row)
                for key,arr in pairs.items():
                    arr[tag].append((i,data['C'],data[key[-1]]))
    counts={t:{k:g.prior.absolute(v) for k,v in d.items()} for t,d in totals.items()}
    results={k:{t:contrast(v) for t,v in d.items()} for k,d in pairs.items()}
    rng=Random(105030)
    n=len(maps)//2
    samples=[[base_+rng.randrange(n) for base_ in (0,n) for _ in range(n)] for _ in range(4000)]
    for by in results.values():
        total=by['all']
        for metric in ('wins','net'):
            vals=[by[m['name']][metric] for m in maps]
            dist=sorted(sum(vals[i] for i in sample) for sample in samples)
            total[metric+'_ci']=[dist[j]/total['n'] for j in (99,3899)]
            total[metric+'_delta']=sum(vals)/total['n']
            total[metric+'_maps']=[sum(x>0 for x in vals),sum(x<0 for x in vals)]
            magnitudes=sorted(map(abs,vals),reverse=True)
            total[metric+'_top2_share']=sum(magnitudes[:2])/sum(magnitudes) if any(vals) else None
    return dict(counts=counts,comparisons=results,draws=sha(samples),
                gates={k:decision(results[k]) for k in ('C-M','C-A')})


def ledger(root,tables,plan):
    result={k:v.copy() for k,v in tables.items()}
    used=set()
    for path in root.glob('*/*.jsonl'):
        if path.name in ('train.jsonl','test.jsonl'):
            for line in path.read_bytes().splitlines():
                if line.startswith(b'{"opened":') and line.endswith(b'}'):
                    used.add(json.loads(line)['opened'])
    for m in plan['train']+plan['test']:
        result['retired' if m['name'] in used else 'unused'][m['name']]=m['signature']
    g.prior.union(result)
    return result


def child(stage,root,lane,stamp,binding):
    from harness import whole_audit as audit
    require(g.seal(root)==stamp and lane in TRACKS,'worker version')
    folder=root/lane
    if stage=='external':
        # No fit data, candidate pool or hand-carried winner. Only the signed payload supplies roles and weights.
        c=read(folder/'commit.json')
        require(sha(c)==binding and c['execution']==old.EXEC and any(c['selected'].values()),'test authorization')
        require(identities(c['roles'],c['versions'])==c['roster'],'reload')
        panel(folder,'test',c['maps'],c['roles'],c['versions'],binding,c['fixture'])
        return
    plan=read(root/'plan.json')
    require(sha(plan)==binding and plan['rules']==RULES,'plan identity')
    if stage=='develop':
        audit.proposals(plan)
        panel(folder,'train',plan['train'],plan['source']['roles'],plan['bank'],binding,plan['fixture'])
        stats,models=selection(plan,folder)
        put(folder/'selection.json',stats)
        put(folder/'commit.json',package(plan,folder,stats,models))
    elif stage=='check-train':
        put(folder/'train-audit.json',audit.training(folder,plan))
    elif stage=='check-test':
        put(folder/'test-audit.json',audit.external(folder,plan))
    else:
        raise ValueError('stage')


def controller(root,stamp,fixture=False,verify=False):
    from harness import whole_audit as audit
    require(g.seal(root)==stamp and not (root/'STOP.json').exists(),'seal or stopped')
    plan=read(root/'plan.json')
    require(plan['rules']==RULES and plan['fixture'] is fixture and duel.TURNS==12,'fixed design')
    tables=dict(retired={},reserved={},unused={})
    if not fixture:
        source,tables=sources()
        require(source==plan['source'],'parent binding')
        audit.maps(plan,tables)
    audit.proposals(plan)
    lanes=TRACKS[:1] if fixture else TRACKS
    def keep(path,obj):
        g.retain(root/path,obj,verify)
    keep('started.json',dict(seal=stamp,plan=sha(plan),fixture=fixture))
    try:
        for lane in lanes:
            folder=root/lane
            def run(stage,bind):
                subprocess.run([sys.executable,'-B','-m','harness.whole_selection',stage,str(root),lane,stamp,bind],
                               check=True,timeout=180)
            if verify:
                keep(lane+'/train-audit.json',audit.training(folder,plan))
            else:
                folder.mkdir()
                run('develop',sha(plan))
                run('check-train',sha(plan))
            verified=read(folder/'train-audit.json')
            require(verified['commit']==g.filehash(folder/'commit.json'),'unbound selection')
            if verified['eligible']:
                if verify:
                    keep(lane+'/test-audit.json',audit.external(folder,plan))
                else:
                    run('external',verified['commit'])
                    run('check-test',sha(plan))
            else:
                require(not list(folder.glob('test*')),'unexpected holdout')
        if not fixture:
            base.paired(root)
        require(g.seal(root)==stamp,'seal changed')
        verified=read(root/'main/train-audit.json')
        tested=verified['eligible']
        res=None
        if tested:
            res=report(root/'main',plan['test'])
            for lane in lanes:
                audit.summary(root/lane,plan,res)
            keep('report.json',res)
        else:
            require(not (root/'report.json').exists(),'unexpected results')
        tables2=ledger(root,tables,plan)
        require(len(tables2['retired'])==len(tables['retired'])+len(plan['train'])+tested*len(plan['test']),
                'map accounting')
        for k,v in tables2.items():
            keep(k+'.json',v)
        train_stats=verified['stats']
        test_stats=read(root/'main/test-audit.json')['stats'] if tested else None
        games=train_stats['games']+(test_stats['games'] if tested else 0)
        rec=dict(fixture=fixture,seal=stamp,plan=sha(plan),source=sha(plan['source']),
                 selected=read(root/'main/commit.json')['selected'],tested=tested,
                 gates=res['gates'] if tested else None,report=sha(res) if tested else None,
                 tracks=len(lanes),per_track={x.name:g.filehash(x) for x in (root/'main').iterdir()},
                 training=train_stats,test=test_stats,logical=games*len(lanes),actual=games*len(lanes),
                 attempts=0 if fixture else sum(x['attempt']+1 for x in plan['train']+plan['test']),
                 tables={k:sha(v) for k,v in tables2.items()},counts={k:len(v) for k,v in tables2.items()},
                 excluded=sha(g.prior.union(tables2)),write_back=False)
        require(rec['actual']<=(108 if fixture else 4608),'total games')
        keep('receipt.json',rec)
        return rec
    except BaseException as err:
        if not verify:
            log=ledger(root,tables,plan)
            put(root/'STOP.json',dict(error=type(err).__name__,reason=str(err),seal=stamp,
                tables=log,excluded=sha(g.prior.union(log)),evidence={str(p.relative_to(root)):g.filehash(p)
                for p in root.glob('*/*.jsonl')}))
        raise


def design(root):
    src,tables=sources()
    plan=dict(rules=RULES,fixture=False,source=src,bank=proposals(src),**graphs(tables))
    put(root/'plan.json',plan)


if __name__=='__main__':
    op,directory,*more=sys.argv[1:]
    root=Path(directory).resolve()
    if op=='plan':
        design(root)
    elif op=='run':
        print(sha(controller(root,more[0])))
    else:
        child(op,root,*more)
