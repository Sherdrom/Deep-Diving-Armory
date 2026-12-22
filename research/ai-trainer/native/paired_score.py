"""Analysis of complete native triples only. Never simulate or select an actor."""
from collections import Counter
from itertools import product
import json
import math

import numpy as np

ARMS = ('mirror','defense','attack')
ROLES = {'both':(0,1),'defense':(0,),'attack':(1,)}
METRICS = ('wins','losses','timeouts','seconds','alive','opposingAlive','dead','incapacitated',
           'noSight','stalemate','remnants','entered','closed','saw','first','down','ownFirst','enemyFirst',
           'contact30','down60')
RATES = {'wins','losses','timeouts','noSight','stalemate','remnants','entered','closed','saw','first','down',
         'ownFirst','enemyFirst','contact30','down60'}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def earliest(seq):
    return min((x for x in seq if x is not None),default=None)


def validate(row, job, cfg):
    """Check technical integrity separately from comparability and performance."""
    actual = row['job']
    for key,val in job.items():
        if key in cfg['routes']:
            require(actual[key].endswith('/weights/'+val+'.json'), 'weight path '+key)
        else:
            require(actual[key]==val,'job drift '+key)
    require(set(job)==set(actual),'job fields')
    files = {k:cfg['weights'][job[k]] for k in cfg['routes']}
    require(row['release']['files']==files,'staged weight hashes')
    actors, units, end = row['release']['actors'], row['opening']['units'], row['ending']
    require(len(actors)==len(units)==len(end)==len({a['id'] for a in actors})==10,'roster')
    for i,(a,u,f) in enumerate(zip(actors,units,end,strict=True)):
        s = i//5
        learned = job['arm']==ARMS[s+1]
        require(a['id']==u['id']==f['id'] and a['team']==s and u['tier']==7
                and a['slot']==cfg['slots'][i%5] and u['firearms'], 'invalid actor')
        require(a['g1']==actual[f'team{s}G1'] and a['space']==actual[f'team{s}G2']
                and a['command']==(None if s else actual['team0Cmd'])
                and a['tactics'] and a['combat'], 'wrong live support or combat')
        require(a['window']==(8 if learned else 0) and a['weights']==(cfg['gate']['weights'] if learned else None),
                'wrong live intent')
    for s in (0,1):
        v = row[f'neural{s}']
        require(v['mode']=='on' and v['combat']=='override' and v['g2Override']=='1'
                and (v['sector']=='override+cmd' if not s else v['weights']=='override'), 'inactive route')
        require(int(v['intentChoices'])==int(v['intentHeld'])+int(v['intentEarly'])
                and int(v['intentSafety'])<=int(v['intentForced']), 'intent accounting')
        if job['arm']!=ARMS[s+1]:
            require(all(int(v[k])==0 for k in v if k.startswith('intent')), 'gate leaked')
        alive = [a['slot'] for a,state in zip(actors,end) if a['team']==s
                 and not state['dead'] and not state['incapacitated']]
        require(alive==row[f'rolesAlive{s}'] and len(alive)==row[f'alive{s}'], 'survival accounting')
    win = 'team0' if not row['alive1'] else 'team1' if not row['alive0'] else 'timeout'
    require(win==row['winner'] and 0<row['frames']<=job['maxFrames']
            and (win!='timeout' or row['frames']==job['maxFrames'])
            and math.isclose(row['frames']/60,row['seconds']), 'bad terminal')
    require(row['firstSight']==earliest(row['firstTeamSight']) and row['firstDown']==earliest(row['firstTeamDown']),
            'inconsistent first event')
    for t in [*row['firstTeamDown'],*row['firstTeamSight'],row['firstRemnant']]:
        require(t is None or 0<t<=row['frames'], 'invalid event time')
    require(all(t is None or t%15==0 for t in row['firstTeamSight']), 'invalid observation step')


def normalized(u):
    # Ignore item enumeration order, never slot order, counts, attachments, ammunition or plates.
    guns = [dict(g, attachments=sorted(g['attachments'] or [])) for g in u['firearms']]
    return dict(sortedGuns=sorted(guns,key=lambda g:json.dumps(g,sort_keys=True)),
                items=sorted(u['items']), talents=sorted(u['talents']),
                **{k:u[k] for k in ('role','tier','hiddenHeat','radioChannel','medicine','frag','smoke',
                                      'suit','body','head')})


def compare(ref, alt, cfg):
    raw = ref['opening']==alt['opening']
    fields = Counter()
    slots = []
    max_pos, max_float = 0., 0.
    for i,(a,b,u,v) in enumerate(zip(ref['release']['actors'],alt['release']['actors'],
                                     ref['opening']['units'],alt['opening']['units'],strict=True)):
        diff = []
        if u['id']!=v['id']:
            fields['entityID'] += 1
        if u!=v:
            fields['rawUnit'] += 1
        if not a['active'] or not b['active']:
            diff.append('inactive')
        diff.extend(k for k in ('team','slot','prefab','hull') if a[k]!=b[k])
        na, nb = normalized(u), normalized(v)
        diff.extend(k for k in na if na[k]!=nb[k])
        if u['facing']!=v['facing']:
            diff.append('facing')
        pos = max(math.hypot(x['x']-y['x'], x['y']-y['y']) for x,y in ((a,b),(u,v)))
        max_pos = max(max_pos,pos)
        if pos>cfg['positionTolerance']:
            diff.append('position')
        if pos:
            fields['positionNonzero'] += 1
        for key,left,right in [('vitality',a,b),('maxVitality',u,v),('ammo',u,v)]:
            delta = abs(left[key]-right[key])
            max_float = max(max_float,delta)
            if delta>cfg['numericTolerance']:
                diff.append(key)
        fields.update(diff)
        if diff:
            slots.append([i,diff])
    # The map file is hashed separately. Preserve geometry differences, even if
    # the raw order of hulls/waypoints or the engine's entity identifiers differ.
    def geometry(r):
        return sorted((round(h['x'],2),round(h['y'],2),h['width'],h['height'],round(h['range'],3))
                      for h in r['opening']['hulls'])
    geometry_match = geometry(ref)==geometry(alt)
    return dict(raw=raw, comparable=not slots and geometry_match, slots=slots, fields=dict(fields),
                geometry=geometry_match, maxDistance=max_pos, maxNumericDifference=max_float)


def measure(r,s):
    timeout = r['winner']=='timeout'
    sight = r['firstSight']
    left = r['firstRemnant']
    few = min(r['alive0'],r['alive1'])<=2
    own = r['ending'][5*s:5*s+5]
    first = r['firstTeamSight'][s]
    down, enemy = r['firstTeamDown'][s],r['firstTeamDown'][1-s]
    return np.array([r['winner']==f'team{s}',r['winner']==f'team{1-s}',timeout,r['seconds'],
                     r[f'alive{s}'],r[f'alive{1-s}'],sum(x['dead'] for x in own),
                     sum(x['incapacitated'] and not x['dead'] for x in own),
                     timeout and sight is None, timeout and sight is not None and not few,
                     timeout and sight is not None and few,left is not None,left is not None and not timeout,
                     first is not None,first is not None and (r['firstTeamSight'][1-s] or math.inf)>first,
                     r['firstDown'] is not None,down is not None and (enemy or math.inf)>down,
                     enemy is not None and (down or math.inf)>enemy,
                     sight is not None and sight<=1800,r['firstDown'] is not None and r['firstDown']<=3600],float)


def observed(values):
    v = [t/60 for t in values if t is not None]
    return dict(n=len(v), mean=float(np.mean(v)) if v else None, median=float(np.median(v)) if v else None)


def timings(samples):
    return dict(contact=observed(r['firstSight'] for r,s in samples),
                ownSight=observed(r['firstTeamSight'][s] for r,s in samples),
                down=observed(r['firstDown'] for r,s in samples),
                firstRemnant=observed(r['firstRemnant'] for r,s in samples),
                sinceRemnant=observed(r['frames']-r['firstRemnant'] for r,s in samples if r['firstRemnant'] is not None),
                firstToDown=observed(r['firstDown']-r['firstSight'] for r,s in samples
                                     if r['firstSight'] is not None and r['firstDown'] is not None
                                     and r['firstDown']>=r['firstSight']))


def group(triples, sides, weights):
    arms, result = [], {}
    for name,idx in [('baseline',lambda s:0),('candidate',lambda s:s+1)]:
        samples = [(t[idx(s)],s) for t in triples for s in sides]
        mat = np.array([sum(measure(t[idx(s)],s) for s in sides) for t in triples])
        arms.append(mat)
        n = len(samples)
        result[name] = dict(n=n, physicalGames=len(triples) if name=='baseline' else n,
                            timing=timings(samples), **dict(zip(METRICS,mat.sum(0).tolist())))
    units = np.array([100 if k in RATES else 1 for k in METRICS])/n
    diffs = arms[1]-arms[0]
    result['delta'] = dict(zip(METRICS,(diffs.sum(0)*units).tolist()))
    ci = np.percentile((weights@diffs)*units,[2.5,97.5],axis=0)
    result['ci95'] = dict(zip(METRICS,ci.T.tolist()))
    return result


def verdict(groups, matches, live):
    allg = groups['all/all/both']
    tests = dict(comparable=all(x['comparable'] for x in matches),
                 gain=allg['delta']['wins']>=3, lower=allg['ci95']['wins'][0]>0,
                 batches=all(groups[f'{b}/all/both']['delta']['wins']>0 for b in (0,1)),
                 roles=all(groups[f'all/all/{s}']['delta']['wins']>=0 for s in ARMS[1:]), live=live)
    return dict(passed=all(tests.values()), descriptive=not tests['comparable'] or not live, checks=tests)


def summarize(cfg, rows):
    index = {}
    behavior = {}
    for row in rows:
        j = row['job']
        key = j['seed'],j['arm']
        require(key not in index,'duplicate game')
        index[key] = row
        for s in (0,1):
            counter = behavior.setdefault(j['arm']+'/'+str(s),Counter())
            fields = row[f'neural{s}']
            counter.update({k:int(fields[k]) for k in cfg['counters']})
            counter['gamesWithCombat'] += int(fields['combatDec'])>0
            counter['gamesWithChoices'] += int(fields['intentChoices'])>0
            counter['gamesWithInference'] += int(fields['inferences'])>0
    strata, matches = {}, []
    for j in cfg['groups']:
        triple = [index[j['seed'],a] for a in ARMS]
        strata.setdefault((j['batch'],j['map']),[]).append(triple)
        for r in triple[1:]:
            matches.append(dict(seed=j['seed'],map=j['map'],arm=r['job']['arm'],**compare(triple[0],r,cfg)))
    require(len(index)==72 and len(strata)==6 and all(len(v)==4 for v in strata.values()),'coverage')
    rng = np.random.default_rng(cfg['bootstrapSeed'])
    copies = {k:rng.multinomial(4,[.25]*4,size=cfg['replicates']).astype(float) for k in strata}
    groups = {}
    for b,m,s in product(('all',0,1),('all',*cfg['maps']),ROLES):
        keys = [k for k in strata if b in ('all',k[0]) and m in ('all',k[1])]
        groups[f'{b}/{m}/{s}'] = group([t for k in keys for t in strata[k]],ROLES[s],
                                        np.hstack([copies[k] for k in keys]))
    live = all(c['gamesWithInference']==24 and c['combatDec'] and c['spatialPicks']
               and (name.endswith('/1') or c['commandCalls']) and not c['intentIllegal']
               and not c['sameFrameSafetyYield'] for name,c in behavior.items())
    live = live and all(behavior[k]['intentEarly'] and behavior[k]['intentHeld'] for k in ('defense/0','attack/1'))
    return dict(**verdict(groups,matches,live),groups=groups,behavior=behavior,openingPairs=matches,
                physicalGames=len(rows), mirror=Counter(r['winner'] for r in rows if r['job']['arm']=='mirror'),
                rates=sorted(RATES))
