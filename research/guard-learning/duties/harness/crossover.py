"""Learn one split at the first disagreement between two frozen runners."""
from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
from random import Random
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from harness import relay as q
from harness.relay import RUN, SEEK, ROLES, a, c, d, h, l, m, digest, encode, read, require, sha

ARCHIVE = 'c5ad9bfe6c1067dad05a20e1aee9a98ba9a1d409fa8aaa8d7c494e13c377e21e'
SEAL = '340950b7e2862da4c0675d3cf33cf7ad7f09f66ad6624f8bd99b5c66d63dc2d5'
HEAD = 'cf7c70a423b75edb9af3977ff65bd067aba17e3490b6e2eabcd02084f5132c8c'
PRIOR = '35080f359d556aabe745b002ae3f2dd06242ab3c159de00cce2f57fce4f7418b'
API = 'room-duel/1:first-disagreement/1'


def origin(paths):
    require(len(paths)==15 and digest(paths[-1].read_bytes())==ARCHIVE, 'Wrong predecessor')
    with ZipFile(paths[-1]) as z, TemporaryDirectory() as tmp:
        seal = z.read('sealed.sha256')
        require(digest(seal)==SEAL, 'Wrong predecessor seal')
        for line in seal.decode().splitlines():
            key,name = line.split()
            require(digest(z.read(name))==key, 'Bad predecessor input')
        d.c.sources(z.read('source.sha256'))
        old = json.loads(z.read('plan.json'))
        require(sha(old)==q.PLAN and [digest(p.read_bytes()) for p in paths[:-1]]==old['source']['archives'],
                'Source drift')
        base = 'experiment/main/'
        z.extractall(tmp,[k for k in z.namelist() if k.startswith(base+'line/')])
        line = Path(tmp)/base/'line'
        state,ledger = q.restore(line,old,2,HEAD)
        prior = l.extend(ledger,old['jobs'][2]['graphs'])
        reserved = old['source']['reserved']
        require(sha(prior)==PRIOR and len(prior)==928 and encode(prior)==z.read(base+'retired.json')
                and encode(reserved)==z.read(base+'reserved.json') and len(reserved)==32
                and len(set(prior.values())|set(reserved.values()))==960, 'Bad final ledger')
        info = l.roster(state)
        first,last = (read(line/str(i)/'decision.json') for i in (1,2))
        key = first['candidate']
        require(first['action']==last['action']=='retain' and key==state['rejected'][RUN][0] and
                key.startswith('b864fd1b') and info['incumbent']==first['incumbent'] and
                info['incumbent'].startswith('de4238d0') and info['history']==last['candidate']
                and info['history_role']=='rejected' and info['active']==last['incumbent'], 'Bad lineage')
        require(q.player(state,SEEK,info['fixed']).version=='scan/1' and
                q.player(state,SEEK,info['active']).version=='intercept/1', 'Wrong development seats')
        source = dict(archive=ARCHIVE,seal=SEAL,head=HEAD,state=sha(state),roster=info,rejected=key,
                      prior=PRIOR,reserved=reserved,external=old['source']['external'],panel=old['panel'])
    return source,state,prior


def features(b,v,p,r):
    require(p!=r and p in v.legal and r in v.legal, 'Invalid divergence')
    return [int(v.visible is not None),b.distance[r][v.exit]-b.distance[p][v.exit],
            v.trail.count(r)-v.trail.count(p),len(b.links[r])-len(b.links[p])]


def take(rule,x):
    if x is None or rule is None:
        return False
    left = 2*x[rule['feature']]<=rule['lo']+rule['hi']
    return left==rule['left']


def combined(p,r,rule):
    locked = None
    def choose(b,v,draw):
        nonlocal locked
        if len(v.trail)==1:
            locked = None
        left,right = p.choose(b,v,draw),r.choose(b,v,draw)
        if locked is None and left!=right:
            locked = take(rule,features(b,v,left,right))
        return right if locked else left
    return a.duel.Policy(API,choose)


def divergence(b,start,stream,p,r,one,two):
    rng,trail = Random(stream+'/r'),()
    for i,((s,x),(t,y)) in enumerate(zip(one[1],two[1]),1):
        require((s,x)==(t,y), 'Prefix mismatch')
        if i==len(one[1]) or i==len(two[1]):
            break
        trail += (x,)
        v,draw = a.duel.observe(b,trail,s,start[2]),rng.random()
        left,right = p.choose(b,v,draw),r.choose(b,v,draw)
        require(one[1][i][0]==two[1][i][0] and (left,right)==(one[1][i][1],two[1][i][1]),
                'Mismatched simultaneous actions')
        if left!=right:
            return dict(turn=i,x=features(b,v,left,right),p=left,r=right)
    require(one==two, 'Different results without disagreement')
    return dict(turn=None,x=None)


def fit(rows):
    # Observations and paired terminal scores only. Graph order determines the two constraints.
    def stats(which):
        values = [row[which(row)] for row in rows]
        half = len(values)//2
        return dict(net=sum(values),escape=values.count(1),families=[sum(values[:half]),sum(values[half:])])
    base = stats(lambda row:'P')
    trials = []
    best = None
    for f in range(4):
        values = sorted({row['x'][f] for row in rows if row['x'] is not None})
        for lo,hi in zip(values,values[1:]):
            for left in (True,False):
                rule = dict(feature=f,lo=lo,hi=hi,left=left)
                selected = [take(rule,row['x']) for row in rows]
                n = sum(selected)
                require(0<n<sum(x['x'] is not None for x in rows), 'Empty split')
                score = stats(lambda row:'R' if take(rule,row['x']) else 'P')
                eligible = score['escape']>=base['escape'] and all(
                    x>=y for x,y in zip(score['families'],base['families']))
                if eligible and (best is None or score['net']>trials[best]['net']):
                    best = len(trials)
                trials.append(dict(rule=rule,n=n,eligible=eligible,**score))
    choice = trials[best]['rule'] if best is not None and trials[best]['net']>base['net'] else None
    return dict(baseline=base,trials=trials,best=best,rule=choice)


PLAN = '0db0d7b1344f2a01dafd08939e03ee2512ecb43a5570bc243a42fd402127934d'
CODE = digest(Path(__file__).read_bytes())


def slots(job,t):
    for j,g in enumerate(job['graphs']):
        b = a.sg.board(g['n'],g['edges'])
        starts = a.duel.openings(b,'66011/'+g['name'],2 if t==1 else 1)
        require(g['starts']==list(map(list,starts)) and len({tuple(sorted(v[:2])) for v in starts})==len(starts),
                'Wrong opening')
        for i,start in enumerate(starts):
            for k in range(2):
                stream = g['streams'][i][k]
                require(stream==f'66013/{t}/{j}/{i}/{k}', 'Wrong stream')
                yield j,b,start,stream


def inspect_source(state,src):
    require(sha(state)==src['state'] and src['head']==HEAD, 'Wrong predecessor')
    info = l.roster(state)
    require(info==src['roster']
            and src['rejected']==state['rejected'][RUN][0] and
            state['models'][RUN][src['rejected']]['challenged']==info['incumbent'], 'Broken parent chain')
    return q.player(state,RUN,info['incumbent']),q.player(state,RUN,src['rejected'])


def load(state,src,key,model):
    require(src['head']==HEAD and src['rejected'] in state['rejected'][RUN], 'Missing rejected source')
    require(sha(model)==key and model['interface']==API and model['plan']==PLAN and model['source']==CODE
            and model['parent']==src['roster']['incumbent'] and model['rejected']==src['rejected']
            and model['previous']==HEAD and model['side']==RUN and model['rules']==a.duel.RULES,
            'Broken combination identity')
    return combined(q.player(state,RUN,model['parent']),q.player(state,RUN,model['rejected']),model['rule'])


def matches(folder,name,job,t,bank,seats,players,make):
    def schedule():
        for j,b,start,stream in slots(job,t):
            for role,key in seats.items():
                opponent = q.player(bank,SEEK,key)
                for tag,actor in players.items():
                    meta = dict(j=j,stream=stream,role=role,foe=key,runner=tag)
                    yield meta,(b,start,opponent,actor,stream)
    size = {1:256,2:192,3:256}[t]*len(players)
    return h.records(folder/(name+'.jsonl'),schedule,size,make)[0]


def summarize(pairs):
    # Each tuple contains graph, role, P, comparison game, and whether R was used.
    delta = [p[0]-v[0] for _,_,p,v,_ in pairs]
    use = [j for j,_,_,_,chosen in pairs if chosen]
    shifts = Counter(q.u.t.OUTCOMES[p[0]]+'>'+q.u.t.OUTCOMES[v[0]] for _,_,p,v,_ in pairs)
    return dict(**a.compare([(-p[0],-v[0]) for _,_,p,v,_ in pairs]),transitions=shifts,
                R=len(use),R_graphs=len(set(use)),better=sum(x>0 for x in delta),
                worse=sum(x<0 for x in delta),same=delta.count(0),
                better_graphs=len({p[0] for p,x in zip(pairs,delta) if x>0}),
                worse_graphs=len({p[0] for p,x in zip(pairs,delta) if x<0}))


def breakdown(job,pairs):
    groups = {'total':pairs}
    for f in a.sg.FAMILIES:
        groups[f] = [p for p in pairs if job['graphs'][p[0]]['family']==f]
    for k in sorted({p[1] for p in pairs}):
        groups[k] = [p for p in pairs if p[1]==k]
    graphs = [summarize([p for p in pairs if p[0]==j]) for j in range(32)]
    return dict(scores={k:summarize(v) for k,v in groups.items()},graphs=graphs)


def development(folder,plan,state,make):
    src,job = plan['source'],plan['jobs'][0]
    p,r = inspect_source(state,src)
    roles = {k:src['roster'][k] for k in ROLES[:2]}
    rows = matches(folder,'parents',job,1,state,roles,dict(P=p,R=r),make)
    refs,observations = [],[]
    for j,b,start,stream in slots(job,1):
        for role in roles:
            offset = 2*len(refs)
            one,two = [v['game'] for v in rows[offset:offset+2]]
            point = divergence(b,start,stream,p,r,one,two)
            observations.append(dict(**point,P=-one[0],R=-two[0]))
            refs.append((j,role,one,two))
    require(len(observations)==256, 'Wrong development denominator')
    search = fit([{k:row[k] for k in ('x','P','R')} for row in observations])
    rule = search['rule']
    def compare(choices):
        return breakdown(job,[(j,k,p,r if use else p,use) for (j,k,p,r),use in zip(refs,choices)])
    use = [take(rule,row['x']) for row in observations]
    report = dict(search=search,observations=observations,divergences=sum(x['x'] is not None for x in observations),
                  parents=compare([True]*256),oracle=compare([x['R']>x['P'] for x in observations]),
                  chosen=compare(use) if rule else None)
    h.artifact(folder,'development.json',report,make)
    candidate = None
    if rule:
        candidate = dict(interface=API,plan=PLAN,source=CODE,rules=a.duel.RULES,side=RUN,previous=HEAD,
                         parent=src['roster']['incumbent'],rejected=src['rejected'],rule=rule,
                         observations=sha(observations),search=sha(search),training=sha(rows))
    model = h.artifact(folder,'candidate.json',candidate,make)
    return model,[t[3 if flag else 2] for t,flag in zip(refs,use)]


def evaluate(folder,plan,state,model,t,make,external=None):
    src,job = plan['source'],plan['jobs'][t-1]
    bank = deepcopy(state)
    if t==2:
        seats = {k:src['roster'][k] for k in ROLES}
    else:
        require(t==3 and sha(external)==src['panel'], 'Panel mismatch')
        bank['models'][SEEK].update(external)
        seats = {k:src['external'][k]['id'] for k in c.FOES}
    p,r = inspect_source(state,src)
    actor = load(state,src,sha(model),model)
    rows = matches(folder,'evaluation',job,t,bank,seats,dict(P=p,J=actor),make)
    pairs = []
    for left,right in zip(rows[::2],rows[1::2]):
        require(all(left[k]==right[k] for k in ('j','stream','foe','role')), 'Pair drift')
        one,two = left['game'],right['game']
        # Selecting R implies that the first different move is actually made.
        used = a.rg.diverged(one[1],two[1],1)
        pairs.append((left['j'],left['role'],one,two,used))
    report = breakdown(job,pairs)
    gains = [x['after']['net']-x['before']['net'] for x in report['graphs']]
    ordered = sorted(sum(gains[j] for j in ix) for ix in m.draws(job['bootstrap']))
    report['interval'] = [ordered[k]/len(pairs) for k in (99,3899)]
    if t==2:
        report['gates'] = l.gates(report)
    return report


def transition(state,src,model,decision):
    inspect_source(state,src)
    after = deepcopy(state)
    report = decision['report']
    if model is None:
        require(report is None and decision['candidate'] is None and decision['action']=='stop', 'Missing model')
        return after
    key = decision['candidate']
    load(state,src,key,model)
    require(key not in state['models'][RUN] and report['gates']==l.gates(report) and
            decision['action']==('promote' if all(report['gates'].values()) else 'retain'), 'Wrong decision')
    after['models'][RUN][key] = model
    after['step'] += 1
    if decision['action']=='promote':
        after['former'][RUN],after['pointers'][RUN] = model['parent'],key
    else:
        after['rejected'][RUN].insert(0,key)
    return after


def check_inputs(root):
    d.c.sources((root/'source.sha256').read_bytes())
    for line in (root/'sealed.sha256').read_text().splitlines():
        key,name = line.split()
        require(digest((root/name).read_bytes())==key, 'Unsealed input')
    plan = read(root/'plan.json')
    require(sha(plan)==PLAN and plan['interface']==API and plan['attempts']<=384, 'Plan mismatch')
    return plan


def commit(folder,plan,make):
    src = plan['source']
    state = read(folder/'start.json')
    model,targets = development(folder,plan,state,False)
    work = folder/('pending' if make else 'commit')
    if make:
        require(not (folder/'commit').exists(), 'Duplicate commit')
        work.mkdir()
    action,report,key = 'stop',None,None
    if model:
        key = sha(model)
        actor = load(state,src,key,model)
        seats = {k:src['roster'][k] for k in ROLES[:2]}
        rows = matches(work,'execution',plan['jobs'][0],1,state,seats,dict(J=actor),make)
        require([x['game'] for x in rows]==targets, 'Wrong branch or stale per-game state')
        report = evaluate(work,plan,state,model,2,make)
        action = 'promote' if all(report['gates'].values()) else 'retain'
    decision = dict(action=action,report=report,candidate=key)
    after = transition(state,src,model,decision)
    h.artifact(work,'decision.json',decision,make)
    h.artifact(work,'current.json',after,make)
    seal = dict(previous=HEAD,plan=PLAN,files=l.files(work),candidate=key)
    h.artifact(work,'seal.json',seal,make)
    if make:
        work.rename(folder/'commit')
    return sha(seal)


def restore(folder,plan,expected):
    work = folder/'commit'
    model = read(folder/'candidate.json')
    seal = dict(previous=HEAD,plan=PLAN,files=l.files(work),candidate=sha(model) if model else None)
    require(sha(seal)==expected and (work/'seal.json').read_bytes()==encode(seal), 'Bad successor seal')
    state = read(folder/'start.json')
    decision = read(work/'decision.json')
    after = transition(state,plan['source'],model,decision)
    require(encode(after)==(work/'current.json').read_bytes() and
            plan['source']['rejected'] in after['rejected'][RUN] and
            after['pointers'][RUN]!=plan['source']['rejected'], 'Rejected version became incumbent')
    committed = read(work/'current.json')
    active = committed['pointers'][RUN]
    if active==plan['source']['roster']['incumbent']:
        q.player(committed,RUN,active)
    else:
        require(active==decision['candidate'], 'Unexpected active key')
        load(committed,plan['source'],active,committed['models'][RUN][active])
    return decision


def run(root,paths,make):
    plan = check_inputs(root)
    src,state,prior = origin(paths)
    require(src==plan['source'], 'Wrong successor origin')
    union = {**prior,**src['reserved']}
    streams = set()
    for i,job in enumerate(plan['jobs'],1):
        union = l.extend(union,job['graphs'])
        streams.update(s[-1] for s in slots(job,i))
        require(sha(m.draws(job['bootstrap']))==job['draws'], 'Resampling drift')
    require(len(streams)==256 and len(union)==1056, 'Graph or stream drift')
    dest = root/'experiment'
    if make:
        dest.mkdir()
    main,replay = tracks = [dest/k for k in ('main','replay')]
    for folder in tracks:
        if make:
            folder.mkdir()
        start = h.artifact(folder,'start.json',state,make)
        development(folder,plan,start,make)
    require(q.snapshot(main)==q.snapshot(replay), 'Development replica mismatch')
    model = read(main/'candidate.json')
    for folder in tracks:
        mode = 'commit' if make else 'audit-commit'
        pid,head = subprocess.check_output([sys.executable,'-B','-m','harness.crossover',mode,
                                            str(root),folder.name],text=True).split()
        require(int(pid)!=os.getpid(), 'Missing independent worker')
        decision = restore(folder,plan,head)
        h.artifact(folder,'head.json',head,make)
        if make:
            l.write(dest,folder.name+'-process.json',dict(parent=os.getpid(),worker=int(pid)))
    require(q.snapshot(main)==q.snapshot(replay), 'Successor mismatch')
    retired = l.extend(prior,plan['jobs'][0]['graphs'])
    result = dict(action=decision['action'],candidate=decision['candidate'],actual=512)
    if model:
        with ZipFile(paths[-1]) as z:
            panel = json.loads(z.read('external.json'))
        for job in plan['jobs'][1:]:
            retired = l.extend(retired,job['graphs'])
        for folder in tracks:
            final = evaluate(folder,plan,state,read(folder/'candidate.json'),3,make,panel)
            h.artifact(folder,'external.json',final,make)
        require(q.snapshot(main)==q.snapshot(replay), 'External mismatch')
        checks = dict(promoted=decision['action']=='promote',lower=final['interval'][0]>0,
                      families=all(final['scores'][f]['delta']>=0 for f in a.sg.FAMILIES),
                      escape=final['scores']['total']['success_delta']>=0)
        result.update(actual=1664,gates=checks,supported=all(checks.values()))
    for folder in tracks:
        for k,v in [('retired',retired),('reserved',src['reserved']),
                    ('delta',{k:v for k,v in retired.items() if k not in prior}),
                    ('unused',{k:v for k,v in union.items() if k not in retired and k not in src['reserved']})]:
            h.artifact(folder,k+'.json',v,make)
    require(q.snapshot(main)==q.snapshot(replay), 'Ledger mismatch')
    h.artifact(dest,'report.json',result,make)


if __name__=='__main__':
    mode,root = sys.argv[1],Path(sys.argv[2])
    require(mode in ('run','check','commit','audit-commit'), 'Invalid mode')
    make = mode in ('run','commit')
    count = 0
    play = a.gen.game
    def bounded(*args):
        global count
        require(make and count<(640 if mode=='commit' else 2048), 'Game budget or read-only violation')
        count += 1
        return play(*args)
    a.gen.game = bounded
    if mode in ('commit','audit-commit'):
        require(sys.argv[3] in ('main','replay'), 'Wrong track')
        folder = root/'experiment'/sys.argv[3]
        head = commit(folder,check_inputs(root),make)
        require(count==(640 if make and read(folder/'candidate.json') else 0), 'Wrong worker budget')
        print(os.getpid(),head)
    else:
        run(root,list(map(Path,sys.argv[3:])),make)
        result = read(root/'experiment/report.json')
        require(count==((2048 if result['candidate'] else 1024) if make else 0), 'Wrong parent budget')
        print('Verified parent history, complete development search, per-game selection, decisions and replica')
