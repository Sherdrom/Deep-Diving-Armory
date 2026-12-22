"""Full denominator metrics and paired seed-group uncertainty for Hunter G1."""
from collections import Counter
import numpy as np

from domain_score import check_row, check_starts
from endgame_audit import require
from hunt_plan import MODES, MAIN_LAYOUTS, TEST

COUNTS = ('wins','losses','timeouts','seconds','noContact','stalemate','remnants','missing',
          'attackSight','search','reacquire','routeReacquire','split','jointSight','jointFire',
          'firstMove','firstChoice','clueMove','remnant','engagedRem','blindRem','freeRem','blindFreeRem',
          'movedRem','favored','freeFavored','favoredWin','freeFavoredWin',
          'remTOContact','remTOBlind','remTONoChoice','remTOBlindOpportunity',
          'remSeconds','blindSeconds','choiceSeconds','crossings')
MEANS = ('seconds','missing','remSeconds','blindSeconds','choiceSeconds','crossings')
CONTRASTS = (('hunt','basic'),('hunt','anchor'),('basic','anchor'))


def utility(g, arm):
    result = g['outcome']
    if arm=='basic':
        return float(result)
    require(arm=='hunt','unknown objective')
    value = result - .15*(5-g['lowAttack'])/5
    if result>=0:
        value += sum(w for k,w in [('search',.10),('routeReacquire',.12),('jointSight',.18)] if g[k] is not None)
    if g['freeFavored'] is not None:
        value += .25 if result>0 else -.10
    return value


def check(r, job, theta, starts):
    require(r['side']==1 and r['score']==theta,'non-attack or wrong weights')
    # Reuse the sealed episode, clock, treatment and gate validators.
    m = check_row(dict(r,weights=r['score']),job,theta,starts)
    u = r['route']
    require(u['due']==u['wait']+u['forced']+u['free']==u['wait']+u['keep']+u['commits']
            and u['free']==sum(g['freeRows'] for g in r['games'])
            and u['commits']==sum(g['commits'] for g in r['games'])
            and u['crossings']==sum(g['crossings'] for g in r['games'])
            and u['commits']>=u['moved']>=u['reached'] and u['free']>=u['changed']>=u['changedCommit']
            >=u['changedMoved']>=u['changedReached'] and u['crossings']>=u['clearedAfter']>=u['contactAfter']
            and (job['arm']!='anchor' or not u['changed']), 'route counts')
    values = Counter(dict(zip(COUNTS[:7],m.tolist())))
    for g in r['games']:
        for k in COUNTS[8:26]:
            t = g[k]
            require(t is None or 0<=t<=g['seconds'],'event time')
            values[k] += int(t is not None)
        for late,early in [('routeReacquire','reacquire'),('search','attackSight'),('jointFire','jointSight'),
                           ('jointSight','split'),('freeFavored','favored'),('blindFreeRem','blindRem'),
                           ('favored','remnant'),('freeRem','remnant'),('movedRem','remnant')]:
            if g[late] is not None:
                require(g[early] is not None and g[early]<=g[late], 'event ordering')
        win = g['outcome']>0
        values['favoredWin'] += int(win and g['favored'] is not None)
        values['freeFavoredWin'] += int(win and g['freeFavored'] is not None)
        values['missing'] += 5-g['alive1']
        values['crossings'] += g['crossings']
        for name,key in [('remSeconds','remTicks'),('blindSeconds','blindTicks'),('choiceSeconds','freeTicks')]:
            values[name] += .25*g[key]
        if g['outcome']==0 and g['sight'] is not None and min(g['alive0'],g['alive1'])<=2:
            values['remTOContact' if g['lastSight'] else 'remTOBlind'] += 1
            values['remTONoChoice'] += int(g['freeRem'] is None)
            values['remTOBlindOpportunity'] += int(g['blindFreeRem'] is not None)
    require(values['remTOContact']+values['remTOBlind']==values['remnants'],'remnant classification')
    return np.array([values[k] for k in COUNTS])


def ratio(num,den):
    return 100*num/den if den else None


def totals(t):
    n = int(t[:3].sum())
    r = {k:float(v/n) if k in MEANS else int(v) for k,v in zip(COUNTS,t,strict=True)}
    return dict(r,games=n,conversion=ratio(r['favoredWin'],r['favored']),
                freeConversion=ratio(r['freeFavoredWin'],r['freeFavored']))


def paired(panel, draws):
    # panel[arm, seed, metric] has already summed all 24 lanes and shared domains.
    total = panel.sum(1)
    a,b = map(totals,total)
    units = np.array([1 if k in MEANS else 100 for k in COUNTS])/a['games']
    delta = dict(zip(COUNTS,((total[1]-total[0])*units).tolist()))
    sample = (draws@(panel[1]-panel[0]))*units
    ci = dict(zip(COUNTS,np.percentile(sample,[2.5,97.5],axis=0).T.tolist()))
    for field,den in [('conversion','favored'),('freeConversion','freeFavored')]:
        values = draws@panel[:,:,[COUNTS.index(den+'Win'),COUNTS.index(den)]]
        rate = np.divide(100*values[:,:,0],values[:,:,1],out=np.full(values.shape[:2],np.nan),
                         where=values[:,:,1]>0)
        delta[field] = b[field]-a[field] if None not in (a[field],b[field]) else None
        ci[field] = np.percentile(rate[1]-rate[0],[2.5,97.5]).tolist() if np.isfinite(rate).all() else None
    return dict(baseline=a,candidate=b,delta=delta,ci95=ci)


def verdict(groups):
    checks = {}
    for base in ('basic','anchor'):
        g = groups['hunt-'+base]
        checks[base+'Interval'] = g['held/all/all']['ci95']['wins'][0]>0
        checks[base+'Slices'] = all(g[k]['delta']['wins']>0 for k in
            ('held/0/all','held/1/all','fastLight/all/all','slowHeavy/all/all'))
        checks[base+'Standard'] = g['standard/all/all']['delta']['wins']>=-2
        for d in ('held','standard'):
            x = g[d+'/all/all']['delta']
            checks[base+d+'Pace'] = x['timeouts']<=0 and x['remnants']<=0
            checks[base+d+'Safety'] = x['missing']<=.1
    return dict(checks=checks,passed=all(checks.values()))


def summarize(cfg, rows, weights, old):
    data, games, starts, usage, gates = {},{},{},{},{}
    for r,j in zip(rows,cfg['evaluation'],strict=True):
        i,d,a = r['seed'],r['domain'],r['arm']
        require((i,d,a) not in data,'duplicate')
        data[i,d,a] = check(r,j,weights[a],starts)
        games[i,d,a] = [g['outcome'] for g in r['games']]
        usage.setdefault(d+'/'+a,Counter()).update(r['route'])
        gates.setdefault(d+'/'+a,Counter()).update(r['stats'])
    check_starts(starts,old)
    strata = {(b,m):sorted({r['seed'] for r in rows if r['batch']==b and r['layout']==m})
              for b in (0,1) for m in MAIN_LAYOUTS}
    rng = np.random.default_rng(cfg['bootstrapSeed'])
    n = cfg['reps']
    draws = {k:rng.multinomial(n,[1/n]*n,size=cfg['replicates']) for k in strata}
    groups, matrices = {},{}
    for alt,ref in CONTRASTS:
        name = alt+'-'+ref
        groups[name],matrices[name] = {},{}
        for domain in ('held',*TEST):
            ds = TEST[1:] if domain=='held' else [domain]
            for b,m in [('all','all'),(0,'all'),(1,'all')]+[('all',x) for x in MAIN_LAYOUTS]:
                label = f'{domain}/{b}/{m}'
                keys = [k for k in strata if b in ('all',k[0]) and m in ('all',k[1])]
                ids = [i for k in keys for i in strata[k]]
                panel = np.array([[sum(data[i,d,a] for d in ds) for i in ids] for a in (ref,alt)])
                groups[name][label] = paired(panel,np.hstack([draws[k] for k in keys]))
                matrix = np.zeros((3,3),int)
                for i in ids:
                    for d in ds:
                        for x,y in zip(games[i,d,ref],games[i,d,alt],strict=True):
                            matrix[{1:0,-1:1,0:2}[x],{1:0,-1:1,0:2}[y]] += 1
                matrices[name][label] = matrix.tolist()
    return dict(groups=groups,transitions=matrices,verdict=verdict(groups),usage=usage,gates=gates,
                openings=starts,units='counts except per-game means and conversion in percent. Deltas pp or means.',
                means=list(MEANS),matrix='rows reference, columns candidate, W/L/T')
