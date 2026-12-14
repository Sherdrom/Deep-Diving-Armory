"""One isolated continuation. A numerical decision never authorizes publication."""
from copy import deepcopy
from itertools import combinations
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json
import os
import secrets
import subprocess
import sys

from harness import crossover as f, leaf_value as v, lookahead as q
from harness.crossover import RUN, SEEK, ROLES, a, d, l, digest, encode, read, require, sha

OLD = 'e93fcdb18e4b4424570c073ebcd9073f8a705ce5e5d6811362b7fbd54725ca41'
OLD_SEAL = '6a6803b4a65158e2508d46dffdf916c87ca841b22fe945f5a95688cc1e5aaf5a'
PRIOR = '1483a2a5073f726e245de031e35ffdbaba859ef7617eaa5b5133b33c268bb24a'
PLAN = 'bbb9d210df9aea8a3d9dea1f5cb2a937d08d8eaec26680f15fd3b623476821ee'
TRACKS = ('main','replay')
CHECKS = ('source','ledger','streams','actions','referee','nomination','version','decision','state')
CODE = digest(Path(__file__).read_bytes())


def permit(receipt,binding):
    """Fail closed, including for a validly reproduced audit STOP."""
    if not receipt or receipt.get('status')!='PASS':
        raise ValueError('Missing or unsuccessful independent audit')
    require(receipt.get('binding')==binding and set(receipt.get('checks',{}))==set(CHECKS) and
            all(x is True for x in receipt['checks'].values()) and
            receipt.get('id')==sha({k:t for k,t in receipt.items() if k!='id'}), 'Unbound audit')


def validate(state):
    for side in a.SIDES:
        pool = state['models'][side]
        fixed,active = state['fixed'][side],state['pointers'][side]
        former,rejected = state['former'][side],state['rejected'][side]
        require({fixed,active,*rejected}<=pool.keys() and active not in (fixed,*rejected)
                and len(rejected)==len(set(rejected)) and (not former or
                (former in pool and former not in (active,fixed,*rejected))), 'Broken roster')
        for key in pool:
            f.q.player(state,side,key)  # includes full-precision composite historical attempts
            seen = set()
            while key:
                require(key in pool and key not in seen,'Damaged lineage')
                seen.add(key)
                key = pool[key].get('parent')
    return l.roster(state)


def origin(paths,log=None):
    require(len(paths)==18 and digest(paths[-1].read_bytes())==OLD,'Bad source ZIP')
    _,state,prior = f.origin(paths[:15])
    prev,ledger,blocked,_,_ = v.origin(paths[:17])
    info = validate(state)
    require(sha(state)==prev['lineage']['state'],'Bad trusted state')
    require(info['step']==3 and info['side']==RUN and info['history']==state['rejected'][SEEK][0]
            and info['history_role']=='rejected', 'Unexpected turn')
    with ZipFile(paths[0]) as z:
        dev = json.loads(z.read('plan.json'))['jobs'][info['step']-1]['dev']
        trials = json.loads(z.read('experiment/continuous/00000003/search.json'))['trials']
        prior_weights = [t['weights'] for t in trials[1:]]
    base = 'experiment/main/'
    deltas = []
    reserved,unused = (prev['lineage'][k] for k in ('reserved','unused'))
    for n,path in enumerate(paths[-3:],66):
        with ZipFile(path) as z:
            obj = lambda k: json.loads(z.read(base+k+'.json'))
            plan = json.loads(z.read('plan.json'))
            if n==66:
                require(obj('head')==q.HEAD and obj('commit/current')==state and
                        obj('commit/decision')['action']=='stop', 'Bad no-nomination stop')
                batches = [plan['jobs'][0]['graphs']]
            elif n==67:
                batches = [plan['graphs']]
            else:
                require(sha(plan)==v.PLAN and plan['source']==prev and
                        digest(z.read('sealed.sha256'))==OLD_SEAL, 'Untrusted STOP source')
                for line in z.read('sealed.sha256').decode().splitlines():
                    key,name = line.split()
                    require(digest(z.read(name))==key,'Old seal changed')
                d.c.sources(z.read('source.sha256'))
                stop = json.loads(z.read('stop.json'))
                raw = json.loads(z.read('experiment/report.json'))
                require(stop['status']=='STOP' and raw['challenge'] is True and
                        all(raw['gates'].values()) and len(stop['mismatches'])==4, 'Unexplained audit result')
                for tag in ('Q2','QV'):
                    observed,reported = stop['distance'][tag],raw['distance'][tag]
                    for k,j in [('closer','farther'),('farther','closer'),('equal','equal'),('same_trace','same_trace')]:
                        require(observed[k]==reported[j] and (k==j or observed[k]!=reported[k]),
                                'Unexplained diagnostic mismatch')
                if log is not None:
                    # Pinned archive. The wrapper runs the original failing check, then checks the four differences.
                    with TemporaryDirectory() as tmp:
                        z.extractall(tmp)
                        proc = subprocess.run(['bash',str(Path(tmp)/'verify-stop.sh')],text=True,
                                              stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
                        require(proc.returncode==0 and 'audit.py", line 210' in proc.stdout
                                and 'AssertionError' in proc.stdout and 'STOP reproduced.' in proc.stdout,
                                'Unexpected old verification result: '+proc.stdout[-600:])
                        log.update(wrapper=proc.returncode,original=1,
                                   diagnostic=['audit.py'+line.split('audit.py')[-1] if 'File ' in line and 'audit.py' in line
                                               else line for line in proc.stdout.splitlines()],
                                   differences=len(stop['mismatches']))
                proof = dict(status=stop['status'],binding=dict(plan=sha(plan),previous=sha(state),
                             materials=digest(z.read('experiment/report.json'))),evidence=sha(stop),
                             numeric=raw['gates'],diagnostics=stop['mismatches'])
                try:
                    permit(proof,proof['binding'])
                except ValueError as error:
                    require(str(error)=='Missing or unsuccessful independent audit','Wrong quarantine reason')
                else:
                    raise ValueError('Audit STOP entered the league')
                batches = [plan['jobs'][k] for k in ('train','test')]
            before = prior
            for batch in batches:
                prior = l.extend(prior,batch)
                if n==68:
                    blocked = l.extend(blocked,batch)
            delta = {k:t for k,t in prior.items() if k not in before}
            require(delta==obj('delta') and prior==obj('retired') and obj('reserved')==reserved
                    and obj('unused')==unused and (n!=67 or prior==ledger), 'Invalid topology delta')
            deltas.append(dict(round=n,count=len(delta),delta=sha(delta),ledger=sha(prior)))
    require(sha(prior)==PRIOR and (len(prior),len(reserved),len(unused))==(1056,32,64)
            and blocked=={**prior,**reserved,**unused} and len(blocked)==len(set(blocked.values()))==1152,
            'Invalid cumulative exclusions')
    anchor = dict(parent=f.HEAD,stop=q.HEAD,state=sha(state),models=sha(state['models']),roster=info,
                  retired=PRIOR,reserved=sha(reserved),unused=sha(unused),blocked=sha(blocked),deltas=deltas,
                  quarantine=sha(proof),archives=[digest(t.read_bytes()) for t in paths])
    return dict(anchor=anchor,current=state,retired=prior,reserved=reserved,unused=unused,quarantine=proof,
                dev=dev,old_weights=prior_weights)


def graphs(excluded):
    seen,job = set(excluded.values()),[]
    for family in a.sg.FAMILIES:
        for n in range(32,48):
            name = f'r69/{family}/{n}'
            for attempt in range(4):
                rng = Random(f'69001/{name}/{attempt}')
                tree = {(rng.randrange(1,j),j) for j in range(2,n+1)}
                pool = sorted(set(combinations(range(1,n+1),2))-tree)
                edges = sorted(tree.union(rng.sample(pool,2 if family=='two_cycles' else n//2)))
                g = dict(name=name,n=n,family=family,edges=edges,attempt=attempt)
                sig = a.prev.invariant(g)
                if sig not in seen:
                    seen.add(sig)
                    break
            else:
                raise ValueError('No unused structure')
            start, = a.duel.openings(a.sg.board(n,edges),'69002/'+name,1)
            job.append(dict(**g,signature=sig,start=start,streams=[f'69005/3/{len(job)}/{k}' for k in range(2)]))
    l.extend(excluded,job)
    return job


def offsets():
    rng = Random(69003)
    widths = [a.rg.WIDTH]*4 + [[max(1,w//2) for w in a.rg.WIDTH]]*4
    return [[rng.randint(-r,r) for r in width] for width in widths]


def prepare(root,paths):
    src = origin(paths)
    blocked = {**src['retired'],**src['reserved'],**src['unused']}
    job = graphs(blocked)
    dev = src['dev']
    streams = {}
    for name in a.duel.MAPS:
        require(a.duel.openings(a.duel.Board.load(name),'41001/'+name,16)==list(map(tuple,dev[name])),
                'Changed dev starts')
        streams[name] = [f'69004/3/{name}/{j}' for j in range(16)]
    plan = dict(anchor=src['anchor'],dev=dev,streams=streams,offsets=offsets(),seed=69003,
                graphs=job,bootstrap=69025,draws=sha(v.m.draws(69025)),budget=[576,384],
                attempts=sum(g['attempt']+1 for g in job),protocol=digest((root/'protocol.md').read_bytes()))
    l.write(root,'plan.json',plan)
    print(sha(plan),plan['attempts'],sha(plan['anchor']))


def sealed(root,key):
    raw = (root/'sealed.sha256').read_bytes()
    require(digest(raw)==key, 'Wrong precommitment')
    for line in raw.decode().splitlines():
        checksum,name = line.split()
        require(digest((root/name).read_bytes())==checksum,'Changed protocol or source')
    d.c.sources((root/'source.sha256').read_bytes())
    plan = read(root/'plan.json')
    require(sha(plan)==PLAN and plan['attempts']<=128 and plan['bootstrap']==69025 and plan['draws']==sha(v.m.draws(69025))
            and plan['offsets']==offsets() and plan['budget']==[576,384] and
            plan['protocol']==digest((root/'protocol.md').read_bytes()), 'Design drift')
    return plan


def event(plan):
    return sha(dict(origin=sha(plan['anchor']),plan=sha(plan),turn=plan['anchor']['roster']['step']))


def train(folder,state,info,plan,old_weights):
    """league.train with a separate random schedule. Save each trial in original case order."""
    actors = [f.q.player(state,info['foe'],info[k]) for k in ROLES[:2]]
    cases = []
    for name in a.duel.MAPS:
        b = a.duel.Board.load(name)
        for j,start in enumerate(plan['dev'][name]):
            cases.extend((b,tuple(start),opp,plan['streams'][name][j]) for opp in actors)
    require(len(cases)==64, 'Training budget')
    side = info['side']
    center = state['models'][side][info['incumbent']]['weights']
    trials = []
    with (folder/'training.jsonl').open('xb') as log:
        for k,offset in enumerate([None]+plan['offsets']):
            w = [x+y for x,y in zip(center,offset)] if k else None
            require(not k or w not in old_weights,'Old proposal collision')
            actor = a.rg.policy(w) if k else f.q.player(state,side,info['incumbent'])
            games = [l.play(side,b,start,actor,opp,seed) for b,start,opp,seed in cases]
            if not k:
                base = games
            stats = l.compare(list(zip(base,games)),side)
            trials.append(dict(weights=w,net=stats['after']['net'],**stats))
            log.write(encode(dict(trial=k,games=games)))
            if k==4:
                best = a.rg.nominate(trials)
                if best is not None:
                    center = trials[best]['weights']
    k = a.rg.nominate(trials)
    l.write(folder,'search.json',dict(trials=trials,selected=k))
    if k is None:
        return None
    hashes = l.files(folder)
    return dict(side=side,parent=info['incumbent'],trial=k,weights=trials[k]['weights'],
                rules=a.duel.RULES,source=CODE,input=hashes['input.json'],search=hashes['search.json'],
                training=hashes['training.jsonl'])


def evaluate(folder,state,info,plan,key):
    child = read(folder/'candidate.json')
    search = read(folder/'search.json')
    k = a.rg.nominate(search['trials'])
    require(k==search['selected']==child['trial'] and child['weights']==search['trials'][k]['weights']
            and sha(child)==key,'Failed challenger reload')
    copy = deepcopy(state)
    copy['models'][RUN][key] = child
    actors = [f.q.player(copy,RUN,x) for x in (info['incumbent'],key)]
    foes = {r:f.q.player(copy,SEEK,info[r]) for r in ROLES}
    groups = {k:[] for k in ('total',*a.sg.FAMILIES,*ROLES)}
    blocks = {k:[] for k in a.sg.FAMILIES}
    with (folder/'opened.jsonl').open('xb') as used,(folder/'evaluation.jsonl').open('xb') as log:
        for g in plan['graphs']:
            b = a.sg.board(g['n'],g['edges'])
            used.write(encode([g['name'],g['signature']]))
            used.flush()
            games = {r:[[l.play(RUN,b,tuple(g['start']),actor,foe,seed) for actor in actors]
                         for seed in g['streams']] for r,foe in foes.items()}
            log.write(encode(dict(graph=g['name'],games=games)))
            net = 0
            for role,pairs in games.items():
                for x,y in pairs:
                    net += y[0]-x[0]
                    for group in ('total',g['family'],role):
                        groups[group].append((x,y))
            blocks[g['family']].append(net)
    require(len(groups['total'])==192, 'Evaluation volume')
    rng = Random(plan['bootstrap'])
    boot = sorted(sum(rng.choice(blocks[k]) for k in a.sg.FAMILIES for _ in range(16)) for _ in range(4000))
    report = dict(scores={k:l.compare(rows,RUN) for k,rows in groups.items()},
                  blocks=blocks,interval=[boot[i]/192 for i in (99,3899)])
    report['gates'] = l.gates(report)
    return report


def transition(state,decision,child):
    info = validate(state)
    require(all(decision[k]==info[k] for k in ('incumbent','side','step')),'Stale turn')
    out = deepcopy(state)
    out['step'] = info['step']
    side = info['side']
    if child is None:
        require(decision['action']=='retain' and decision['candidate'] is None and decision['report'] is None,
                'Invalid empty nomination')
    else:
        key,report = sha(child),decision['report']
        require(child['side']==side and child['parent']==info['incumbent'] and
                key==decision['candidate'] and key not in state['models'][side]
                and report['gates']==l.gates(report) and
                decision['action']==('promote' if all(report['gates'].values()) else 'retain'), 'Bad decision')
        out['models'][side][key] = child
        if decision['action']=='promote':
            out['former'][side],out['pointers'][side] = info['incumbent'],key
        else:
            out['rejected'][side].insert(0,key)
    validate(out)
    return out


def stage(folder,base,plan):
    folder.mkdir()
    state = read(base/'current.json')
    prior = read(base/'retired.json')
    info = dict(**validate(state),previous=sha(plan['anchor']),plan=sha(plan),event=event(plan))
    require(sha(state)==plan['anchor']['state'] and sha(prior)==PRIOR,'Stale training state')
    l.write(folder,'input.json',info)
    child = train(folder,state,info,plan,read(base/'old_weights.json'))
    l.write(folder,'candidate.json',child)
    key = sha(child) if child else None
    report = evaluate(folder,state,info,plan,key) if child else None
    action = 'promote' if report and all(report['gates'].values()) else 'retain'
    decision = dict(step=info['step'],side=info['side'],incumbent=info['incumbent'],action=action,
                    candidate=key,report=report)
    l.write(folder,'decision.json',decision)
    l.write(folder,'current.json',transition(state,decision,child))
    retired = l.extend(prior,plan['graphs']) if child else prior
    l.write(folder,'retired.json',retired)
    l.write(folder,'delta.json',{k:x for k,x in retired.items() if k not in prior})
    l.write(folder,'unused.json',read(base/'unused.json') if child else
            {**read(base/'unused.json'),**{g['name']:g['signature'] for g in plan['graphs']}})
    l.write(folder,'reserved.json',read(base/'reserved.json'))


def manifest(folder):
    require(folder.is_dir() and not folder.is_symlink() and
            all(p.is_file() and not p.is_symlink() for p in folder.iterdir()), 'Bad material tree')
    return {p.name:digest(p.read_bytes()) for p in folder.iterdir()}


def binding(plan,base,folder,nonce):
    return dict(event=event(plan),previous=sha(plan['anchor']),plan=sha(plan),origin=sha(manifest(base)),
                materials=sha(manifest(folder)),track=folder.name,nonce=nonce)


def matched(folder):
    main,replay = [folder/t for t in TRACKS]
    require(manifest(main)==manifest(replay) and all(p.read_bytes()==(replay/p.name).read_bytes()
            for p in main.iterdir()), 'Inconsistent replica')


def authorize(plan,base,folder,tickets):
    matched(folder)
    require(set(tickets)==set(TRACKS) and len({t['nonce'] for t in tickets.values()})==2, 'Stale tickets')
    for t in TRACKS:
        proof = read(folder/(t+'-audit.json'))
        permit(proof,binding(plan,base,folder/t,tickets[t]['nonce']))
        require(sha(proof)==tickets[t]['audit'],'Audit changed after validation')


def receipt(plan,pending,tickets,seal):
    material = manifest(pending/'main')
    return dict(previous=sha(plan['anchor']),plan=sha(plan),seal=seal,event=event(plan),tickets=tickets,
                files=material,step=plan['anchor']['roster']['step'])


def publish(plan,base,pending,tickets,key):
    target = pending.parent/'commit'
    require(not target.exists(), 'Already published')
    rec = receipt(plan,pending,tickets,key)
    l.write(pending,'receipt.json',rec)
    authorize(plan,base,pending,tickets)
    require(read(pending/'receipt.json')==receipt(plan,pending,tickets,key),'Commit drift')
    pending.rename(target)
    return sha(rec)


def reenter(root,key,expected):
    """Receipt-only idempotent path. Never consult the source ZIPs or invoke training."""
    plan = sealed(root,key)
    dest = root/'experiment'
    folder = dest/'commit'
    rec = read(folder/'receipt.json')
    require(sha(rec)==expected and rec==receipt(plan,folder,rec['tickets'],key)
            and not (dest/'pending').exists(), 'Wrong committed event')
    authorize(plan,dest/'base',folder,rec['tickets'])
    state = read(folder/'main/current.json')
    require(state['step']==rec['step'] and sha(state)==rec['files']['current.json'], 'Bad state')
    validate(state)
    return dict(head=expected,event=event(plan),state=sha(state),step=state['step'],
                pointers=state['pointers'],training=0,games=0,commits=0)


def invoke(root,key,mode,*args):
    raw = subprocess.check_output([sys.executable,'-B','-m',mode,str(root),key,*map(str,args)])
    return json.loads(raw)


def run(root,key,paths,make):
    plan = sealed(root,key)
    dest = root/'experiment'
    base = dest/'base'
    pending = dest/('pending' if make else 'commit')
    if make:
        dest.mkdir()
        base.mkdir()
        pending.mkdir()
    previous_check = {}
    src = origin(paths,previous_check)
    f.h.artifact(dest,"stop-reproduction.json",previous_check,make)
    require(plan['anchor']==src['anchor'] and plan['dev']==src['dev'],'Bad predecessor')
    l.extend({**src['retired'],**src['unused'],**src['reserved']},plan['graphs'])
    for k,obj in src.items():
        f.h.artifact(base,k+'.json',obj,make)
    tickets = {}
    processes = {'parent':os.getpid()}
    for track in TRACKS:
        folder = pending/track
        if make:
            stage(folder,base,plan)
        nonce = secrets.token_hex(24) if make else read(pending/(track+'-audit.json'))['binding']['nonce']
        result = invoke(root,key,'harness.step_audit',pending.name,track,nonce,*paths)
        require(result['pid']!=os.getpid(),'In-process audit')
        proof = result['receipt']
        permit(proof,binding(plan,base,folder,nonce))
        f.h.artifact(pending,track+'-audit.json',proof,make)
        tickets[track] = dict(nonce=nonce,audit=sha(proof))
        processes[track] = result['pid']
    if make:
        head = publish(plan,base,pending,tickets,key)
    else:
        authorize(plan,base,pending,tickets)
        head = sha(receipt(plan,pending,tickets,key))
    latest = dest/'commit'
    before = manifest(latest/'main')
    result = invoke(root,key,'harness.verified_step','run')
    processes['reentry'] = result['pid']
    require(result['pid']!=os.getpid() and before==manifest(latest/'main')
            and result['receipt']==reenter(root,key,head),'Non-idempotent reload')
    if make:
        l.write(dest,'processes.json',processes)
    saved = read(dest/'processes.json')
    require(len(set(saved.values()))==4,'Expected separate processes')
    f.h.artifact(dest,'reentry.json',result['receipt'],make)
    print('Verified quarantine, independent approvals and receipt-only reload',head)


def forbid_games():
    def forbidden(*args):
        raise RuntimeError('No matches or training allowed')
    a.gen.game = a.duel.play = a.rg.play = l.play = forbidden


if __name__=='__main__':
    root = Path(sys.argv[1])
    if sys.argv[2]=='prepare':
        forbid_games()
        prepare(root,list(map(Path,sys.argv[3:])))
    else:
        key,mode = sys.argv[2:4]
        require(mode in ('run','check'),'Wrong mode')
        commit = root/'experiment/commit'
        if mode=='run' and commit.exists():
            forbid_games()
            head = sha(read(commit/'receipt.json'))
            print(json.dumps(dict(pid=os.getpid(),receipt=reenter(root,key,head))))
        else:
            if mode=='check':
                forbid_games()
            require(len(sys.argv[4:])==18,'Fresh run needs original sources')
            run(root,key,list(map(Path,sys.argv[4:])),mode=='run')
