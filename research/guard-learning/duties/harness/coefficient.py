"""Frozen L versus U at two matched scales on four archived opponents."""
from collections import Counter, defaultdict
import json
from math import isfinite, log
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from harness import motion as u
from harness.motion import a, d, h, l, m, digest, encode, read, require, sha

ARCHIVE = 'fa7a5c1b333e3068b4e24409b06d8071f3eb8dcb6976e8fff1207955a873ce7e'
SEAL = 'cf581f1e7fae9d16f88ec9ee8aeedc69dfb954f4503637f05082591c50a52cf5'
PRIOR = '50bd00ec2f95f0971b4f04b62267f6a30502e3c2ab1bb6332da04e11681c260e'
FOES = ('492d41d7','ac7a11c1','f9e87982','5715f27c')
SEEDS = tuple(map(str,u.SEEDS))
ARMS = ('L2','U2','L4','U4')


def isolated(actors,old):
    keys = ('A','B','H')+FOES
    require(old=={role:actors[k]['id'] for role,k in zip(u.ROLES,'ABH')} and
            all(actors[k]['id'].startswith(k) for k in FOES) and
            all(len({actors[k][field] for k in keys})==7 for field in ('id','content')), 'Opponent overlap')


def origin(paths):
    require(len(paths)==13 and digest(paths[-1].read_bytes())==ARCHIVE, 'Wrong motion archive')
    src,prior,blocked,previous,originals,_ = u.origin(paths[:-1])
    base = 'experiment/main/'
    with ZipFile(paths[9]) as z:
        _,manifest,actors = m.h.roles(paths,json.loads(z.read(base+'frozen.json')))
    with ZipFile(paths[11]) as z:
        margin = json.loads(z.read('plan.json'))
        require(tuple(margin['seats'])==FOES==m.MEASURE and all(manifest[k]==v for k,v in
                margin['source']['actors'].items()), 'Historical lineup drift')
    isolated(manifest,src['foes'])
    with ZipFile(paths[-1]) as z, TemporaryDirectory() as tmp:
        seal = z.read('sealed.sha256')
        require(digest(seal)==SEAL, 'R63 seal mismatch')
        for line in seal.decode().splitlines():
            key,name = line.split()
            require(digest(z.read(name))==key, 'Broken R63 input')
        d.c.sources(z.read('source.sha256'))
        old = json.loads(z.read('plan.json'))
        require(sha(old)==u.PLAN and old['source']==src, 'Source mismatch')
        prior,blocked = (l.extend(x,old['graphs']) for x in (prior,blocked))
        require(len(prior)==800 and sha(prior)==PRIOR and encode(prior)==z.read(base+'retired.json')
                and len(blocked)==len(set(blocked.values()))==832 and blocked=={**prior,**src['reserved']}
                and encode(src['reserved'])==z.read(base+'reserved.json'), 'Invalid exclusion union')
        frozen,models,picks = (json.loads(z.read(base+k+'.json')) for k in ('baseline','models','selection'))
        require(frozen==originals and sorted(models)==sorted(picks)==list(SEEDS), 'Wrong frozen inputs')
        # Validate recorded choices against old actions without any play or training call.
        dev,_ = u.matches(Path(z.extract(base+'dev.jsonl',tmp)).parent,old,previous,frozen,models,False)
        for s in SEEDS:
            tab = {k:u.totals(row['game'] for row in dev if row['seed']==s and row['arm']==k) for k in u.TRIALS}
            choice = {k:u.choose(tab,k) for k in 'LU'}
            model = models[s]
            require(choice==dict(L=2,U=4) and model['examples']==src['seeds'][s]['examples'] and
                    len(model['theta'])==4 and all(isfinite(v) for v in model['theta']) and
                    picks[s]==dict(plan=u.PLAN,baseline=frozen['W'+s]['id'],predictor=sha(model),
                                   table=tab,choice=choice), 'Wrong model or development receipt')
    meta = dict(archive=ARCHIVE,seal=SEAL,parent=u.PLAN,retired=PRIOR,blocked=sha(blocked),
                reserved=src['reserved'],opponents={k:manifest[k] for k in ('A','B','H')+FOES},
                baseline=sha(frozen),models=sha(models),selection=sha(picks),
                identities={s:{k:picks[s][k] for k in ('baseline','predictor','choice')} for s in SEEDS})
    return meta,prior,blocked,{k:actors[k] for k in FOES},frozen,models


PLAN = '2cf52d28c6f13a18b31ab4298f9aed0b8f2a282176ef0c38b0e7b853ecb1b86e'
PROTOCOL = '51072f1a344961a796e940cbe05973170083f0f958c7efe6cff319f68e3c3442'


def batch(paths,root,folder,make):
    source,prior,blocked,actors,frozen,models = origin(paths)
    plan = read(root/'plan.json')
    require(sha(plan)==PLAN and plan['source']==source and plan['attempts']<=128 and
            plan['protocol']==PROTOCOL==digest((root/'protocol.md').read_bytes()) and
            (tuple(plan['arms']),tuple(plan['seeds']),tuple(plan['opponents']))==(ARMS,SEEDS,FOES) and
            sha(m.draws(plan['bootstrap']))==plan['draws'], 'Plan mismatch')
    l.extend(blocked,plan['graphs'])
    retired = l.extend(prior,plan['graphs'])
    slots = m.conditions(plan,'64')
    require(len({v[1] for v in slots})==64, 'Stream reused across slots')
    if make:
        folder.mkdir()
    h.artifact(folder,'models.json',models,make)
    def cases():
        pool = {s:u.players(frozen,s,models[s]) for s in SEEDS}
        for i,(_,stream,b,start) in enumerate(slots):
            for s in SEEDS:
                for foe in FOES:
                    for arm in ARMS:
                        info = dict(j=i//2,stream=stream,seed=s,foe=foe,arm=arm)
                        yield info,(b,start,actors[foe],pool[s][arm],stream)
    _,actions = h.records(folder/'test.jsonl',cases,4096,make)
    for k,x in [('actions',actions),('retired',retired),('reserved',source['reserved']),
                ('delta',{key:sig for key,sig in retired.items() if key not in prior})]:
        h.artifact(folder,k+'.json',x,make)


def unpack(rows):
    require(len(rows)==4 and tuple(v['arm'] for v in rows)==ARMS and
            all(len({v[k] for v in rows})==1 for k in ('seed','foe','j','stream')), 'Unpaired condition')
    return {v['arm']:v['game'] for v in rows}


def contrasts(totals,n):
    d2,d4 = (totals['L'+c]-totals['U'+c] for c in '24')
    return dict(main=(d2+d4)/(2*n),d2=d2/n,d4=d4/n,selected=(totals['L2']-totals['U4'])/n,
                interaction=(d4-d2)/n)


def summarize(group):
    n = len(group)
    stats = {k:u.totals(p[k] for p in group) for k in ARMS}
    effects = contrasts({k:v['net'] for k,v in stats.items()},n)
    pairs = {}
    for c in '24':
        left,right = 'U'+c,'L'+c
        changes = Counter(u.t.OUTCOMES[p[left][0]]+'>'+u.t.OUTCOMES[p[right][0]] for p in group)
        pairs[c] = dict(transitions=changes,diverted=sum(a.rg.diverged(p[left][1],p[right][1],1) for p in group))
    escape = sum(stats['L'+c]['escape']-stats['U'+c]['escape'] for c in '24')/(2*n)
    return dict(n=n,stats=stats,effects=effects,escape_delta=escape,pairs=pairs)


def gates(total,families,ci):
    return dict(lower=ci[0]>0,scales=min(total['effects'][k] for k in ('d2','d4'))>=0,
                families=min(g['effects']['main'] for g in families)>=0,escape=total['escape_delta']>=0)


def bootstrap(graphs,draws):
    require(len(graphs)==32 and all(g['n']==32 for g in graphs), 'Wrong graph denominator')
    nets = {k:[g['stats'][k]['net'] for g in graphs] for k in ARMS}
    samples = [contrasts({k:sum(v[j] for j in ix) for k,v in nets.items()},1024) for ix in draws]
    limits = {}
    for k in samples[0]:
        ordered = sorted(x[k] for x in samples)
        limits[k] = [ordered[99],ordered[3899]]
    return samples,limits


def analyze(folder,plan):
    rows = d.log_rows(folder/'test.jsonl')
    models = read(folder/'models.json')
    boards = [a.sg.board(g['n'],g['edges']) for g in plan['graphs']]
    groups,events = defaultdict(list),defaultdict(list)
    moves,visible = Counter(),Counter()
    for i in range(0,len(rows),4):
        p = unpack(rows[i:i+4])
        j,s,foe = (rows[i][k] for k in ('j','seed','foe'))
        g = plan['graphs'][j]
        for label in ('total',s,foe,g['family'],j):
            groups[label].append(p)
        for k in ('U2','U4'):
            tr = p[k][1]
            obs = [(len(x),-log(u.probabilities(models[s]['theta'],x)[y]),log(len(x)))
                   for x,y in u.samples(boards[j],g['start'][2],tr)]
            moves[k] += len(tr)-1
            visible[k] += bool(obs)
            events[k].extend(obs)
    scores = {k:summarize(v) for k,v in groups.items() if isinstance(k,str)}
    graphs = [summarize(groups[j]) for j in range(32)]
    require([scores[k]['n'] for k in ('total',*a.sg.FAMILIES,*SEEDS,*FOES)]==[1024,512,512]+[256]*8,
            'Missing strata')
    diagnostics = {k:dict(games_visible=visible[k],moves=moves[k],all=u.losses(v),
                          multi=u.losses([x for x in v if x[0]>1])) for k,v in events.items()}
    boot,interval = bootstrap(graphs,m.draws(plan['bootstrap']))
    checks = gates(scores['total'],[scores[k] for k in a.sg.FAMILIES],interval['main'])
    return dict(scores=scores,loss=diagnostics,interval=interval,gates=checks,supported=all(checks.values())),graphs,boot


def run(root,paths,make):
    d.c.sources((root/'source.sha256').read_bytes())
    for line in (root/'sealed.sha256').read_text().splitlines():
        key,name = line.split()
        require(digest((root/name).read_bytes())==key, 'Seal drift: '+name)
    dest = root/'experiment'
    if make:
        dest.mkdir()
    main,replay = dest/'main',dest/'replay'
    for folder in (main,replay):
        batch(paths,root,folder,make)
    require(l.files(main)==l.files(replay) and all(p.read_bytes()==(replay/p.name).read_bytes()
            for p in main.iterdir()), 'Replica mismatch')
    report,graphs,boot = analyze(main,read(root/'plan.json'))
    for k,v in [('report',report),('graphs',graphs),('bootstrap',boot)]:
        h.artifact(dest,k+'.json',v,make)


if __name__=='__main__':
    require(len(sys.argv)==16 and sys.argv[1] in ('run','check'), 'run|check ROOT ZIP48 49 52 53 55 56 57 58 59 60 61 62 63')
    def forbidden(*args):
        raise RuntimeError('Forbidden operation')
    u.fit = forbidden
    if sys.argv[1]=='check':
        a.gen.game = a.duel.play = forbidden
    run(Path(sys.argv[2]),list(map(Path,sys.argv[3:])),sys.argv[1]=='run')
    print('Verified frozen logits, historical seats, same-scale pairings, independent rulings and replica')
