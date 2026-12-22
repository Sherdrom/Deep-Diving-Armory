"""Audited job execution and stratified paired evaluation for scale and joint arms."""
from collections import Counter
from concurrent.futures import as_completed
from hashlib import sha256
from itertools import product

import numpy as np

from combat_main import read, sha256_file as sha
from domain_score import check_starts
from endgame_audit import require
from evolve_arena import battle, defenses, fingerprint
from evolve_scale import canonical, seal
from hunt_arena import play
from hunt_plan import MAIN_LAYOUTS, TEST
from hunt_score import check, paired, totals

# A job always comprises 24 lanes. All rollouts sharing that seed remain together.
def execute(path,spec,pack,base):
    if 'graph' not in pack:
        row = play((spec,pack['score']))
    else:
        row = battle((spec,pack,base))
    seal(path,dict(row=row,digest=sha256(canonical(row)).hexdigest()))


def validate(path,spec,pack,base,starts):
    item = read(path)
    row = item['row']
    require(item['digest']==sha256(canonical(row)).hexdigest(), 'job drift '+str(path))
    if 'graph' not in pack:
        w = pack['score']
    else:
        w = pack['graph']['layers']['score'][0][:-1]
        require(row['attack']==fingerprint(pack) and
                row['defense']==fingerprint(defenses()[spec.get('opponent','g78')]), 'mounted modules')
        stats = row['opponentStats']
        require(not stats['illegal'] and not stats['safetyFault'],'opponent gating')
        if base is not None:
            actual = Counter()
            for g in row['games']:
                actual.update(g['actual'])
            t = row['totals']
            require(t==dict(actual) and t['pointEligible']==t['pointCommit']>=t['pointReached']>=
                    t['changedPointReached'] and t['pointChanged']>=t['changedPointReached'] and
                    t['combatIssued']==sum(t['action'+str(i)] for i in range(6)) and
                    t['combatChanged']<=t['proposalChanged']<=t['combatIssued'] and
                    t['remShot']<=t['visibleShot'] and t['walkRem']<=t['walkContact'],'execution mismatch')
            if pack['space']==base['space']:
                require(t['pointChanged']==0,'frozen points changed')
            if pack['combat']==base['combat']:
                require(not t['combatChanged'] and not t['proposalChanged'],'frozen actions changed')
    return row, check(row,spec,w,starts)


def process(path,args,pool,old):
    """Persist and verify each completed job. Never rerun an existing sample."""
    files = [(path/f'{i:04}.json',*arg) for i,arg in enumerate(args)]
    starts, ordered, measures = {},[None]*len(args),[None]*len(args)
    # A partially collected stage can resume, a sealed stage must fail closed.
    name = path.name
    marker = {'jobs':'sealed.json','dev':'development.json','match':'entry.json'}.get(name)
    if name.startswith('train-'):
        marker = 'step-'+name[6:]+'.json'
    recorded = marker and (path.parent/marker).exists()
    pending = []
    for i,job in enumerate(files):
        if job[0].exists():
            ordered[i],measures[i] = validate(*job,starts)
        else:
            pending.append(i)
    if pending:
        require(pool is not None and not recorded,'missing sealed job')
        futures = {pool.submit(execute,*files[i]):i for i in pending}
        for n,f in enumerate(as_completed(futures),1):
            f.result()
            i = futures[f]
            ordered[i],measures[i] = validate(*files[i],starts)
            if n%48==0:
                print(path.name,'jobs',n,len(pending),flush=True)
    check_starts(starts,old)
    digests = {p.name:sha(p) for p,*_ in files}
    return ordered,measures,dict(openings={str(k):v for k,v in starts.items()},files=digests)


def freeze(out, name, data, writing):
    path = out/name
    if writing:
        seal(path,data)
    require(path.read_bytes()==canonical(data),'replay mismatch '+str(path))


def after_sight(row):
    # Conservative subset: attack has seen an enemy by its FIRST advantage.
    # No claim that sight is still active or was continuous.
    values = np.zeros(2,dtype=np.int64)
    for g in row['games']:
        t,u = g['attackSight'],g['favored']
        if t is not None and u is not None and t<=u:
            values += (int(g['outcome']>0),1)
    return values


def contact_stats(v):
    win,n = map(int,v)
    return dict(seenFavored=n,seenFavoredWins=win,seenConversion=100*win/n if n else None)


def contact_pair(result,panel,weights):
    for key,values in zip(('baseline','candidate'),panel,strict=True):
        result[key].update(contact_stats(values.sum(0)))
    a,b = [result[k]['seenConversion'] for k in ('baseline','candidate')]
    result['delta']['seenConversion'] = None if a is None or b is None else b-a
    s = weights @ panel
    interval = None
    if np.all(s[:,:,1]>0):
        rates = 100*s[:,:,0]/s[:,:,1]
        interval = np.percentile(rates[1]-rates[0],[2.5,97.5]).tolist()
    result['ci95']['seenConversion'] = interval


def assemble(rows,measures):
    scores,usage,tot,gate = {},{},{},{}
    seen = {}
    for r,m in zip(rows,measures,strict=True):
        a = r['arm']
        scores.setdefault(a,[]).append(m)
        seen[a] = seen.get(a,0)+after_sight(r)
        usage.setdefault(a,Counter()).update(r['route'])
        tot.setdefault(a,Counter()).update(r.get('totals',{}))
        gate.setdefault(a,Counter()).update(r['stats'])
    return {a:dict(totals(sum(v)),**contact_stats(seen[a]),route=dict(usage[a]),actual=dict(tot[a]),gate=dict(gate[a]))
            for a,v in scores.items()}


def study(rows,measures,contrasts,seed,draws=20000):
    """Each contrast is a list of (baseline,candidate) pairs, one per stream.
    Fold streams and domains into the seed BEFORE resampling. Repeated reference
    arms get the same weight, not additional independent observations.
    """
    keys = list(product((0,1),MAIN_LAYOUTS))
    strata = {k:sorted({r['seed'] for r in rows if (r['batch'],r['layout'])==k}) for k in keys}
    n = len(strata[keys[0]])
    require(n>1 and all(len(v)==n for v in strata.values()),'unbalanced strata')
    values = {(r['seed'],r['domain'],r['arm']):m for r,m in zip(rows,measures,strict=True)}
    sight = {(r['seed'],r['domain'],r['arm']):after_sight(r) for r in rows}
    require(len(values)==len(rows),'duplicate measurement')
    rng = np.random.default_rng(seed)
    counts = {k:rng.multinomial(n,[1/n]*n,size=draws) for k in keys}
    groups, summary = {},{}
    for domain in ('standard','held',*TEST[1:]):
        ds = TEST[1:] if domain=='held' else [domain]
        use = [i for i,r in enumerate(rows) if r['domain'] in ds]
        summary[domain] = assemble([rows[i] for i in use],[measures[i] for i in use])
        for b,m in [('all','all'),(0,'all'),(1,'all')]+[('all',x) for x in MAIN_LAYOUTS]:
            chosen = [k for k in keys if b in ('all',k[0]) and m in ('all',k[1])]
            weights = np.hstack([counts[k] for k in chosen])
            ids = [i for k in chosen for i in strata[k]]
            for name,pairs in contrasts.items():
                panel = np.array([[sum(values[i,d,pair[side]] for d in ds for pair in pairs)
                                   for i in ids] for side in (0,1)])
                result = paired(panel,weights)
                conditional = np.array([[sum(sight[i,d,pair[side]] for d in ds for pair in pairs)
                                         for i in ids] for side in (0,1)])
                contact_pair(result,conditional,weights)
                groups.setdefault(name,{})[f'{domain}/{b}/{m}'] = dict(result,
                    independentGroups=len(ids),streams=len(pairs),perStreamGames=len(ids)*len(ds)*24)
    return dict(groups=groups,summary=summary,means='seconds, missing, remSeconds, blindSeconds, choiceSeconds, '
                'crossings. Conditional conversion in percent. Other totals counts. Deltas pp or means. '
                'Combined contrasts repeat the anchor in the pooled totals only, never in the number of seed groups.')
