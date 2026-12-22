"""Paired whole-opening estimates. Seconds are means, other totals are counts."""
from collections import Counter
from itertools import product
import numpy as np

from domain_arena import DOMAINS, TEST
from domain_plan import ARMS, MAIN_LAYOUTS
from endgame_audit import require
from endgame_report import measure
from league_score import paired

ROLES = {'both':(0,1), 'defense':(0,), 'attack':(1,)}
CONTRASTS = (('plain','randomized'), ('anchor','randomized'), ('anchor','plain'))


def check_row(row, spec, weights, starts):
    require(all(row[k] == v for k,v in spec.items()) and row['weights'] == weights, 'wrong job or policy')
    a = row['applied']
    speed, hit = DOMAINS[spec['domain']]
    require(a['hit'] == a['baseHit']*hit and
            np.allclose(a['speed'], np.array(a['baseSpeed'])*speed, atol=1e-10, rtol=0) and
            (a['after'] == row['opening']) == (speed == 1.), 'dynamics mismatch')
    require(starts.setdefault(row['seed'], row['opening']) == row['opening'], 'opening mismatch')
    for g in row['games']:
        t = g['firstRemnant']
        require(t is None or 0 < t <= g['seconds'], 'remnant clock')
    return measure(row)


def check_starts(starts, old):
    require(len(set(starts.values())) == len(starts) and not set(starts.values()) & set(old),
            'opening collision')


def verdict(groups):
    checks = {}
    for ref in ('plain','anchor'):
        g = groups['randomized-'+ref]
        standard = g['standard/all/all/both']['delta']
        checks[ref+'Standard'] = standard['wins'] >= -2 and standard['timeouts'] <= 2
        checks[ref+'Held'] = g['held/all/all/both']['delta']['wins'] > 0
    dr = groups['randomized-plain']
    checks['interval'] = dr['held/all/all/both']['ci95']['wins'][0] > 0
    checks['domains'] = all(dr[d+'/all/all/both']['delta']['wins'] > 0 for d in TEST[1:])
    checks['batches'] = all(dr[f'held/{b}/all/both']['delta']['wins'] > 0 for b in range(2))
    return dict(passed=all(checks.values()), checks=checks)


def summarize(cfg, rows, weights, old):
    values, games, starts, behavior, endings = {}, {}, {}, {}, {}
    for r, job in zip(rows, cfg['evaluation'], strict=True):
        seed, d, s, arm = (r[k] for k in ('seed','domain','side','arm'))
        key = seed, d, s, arm
        require(key not in values, 'duplicate job')
        values[key] = check_row(r, job, weights[arm], starts)
        games[key] = [g['outcome'] for g in r['games']]
        label = f'{d}/{s}/{arm}'
        behavior.setdefault(label, Counter()).update(r['stats'])
        end = endings.setdefault(label, Counter())
        for g in r['games']:
            if g['firstRemnant'] is not None:
                end[{1:'wins', -1:'losses', 0:'timeouts'}[g['outcome']]] += 1
                end['entered'] += 1
    check_starts(starts, old)
    strata = {(b,m):sorted({r['seed'] for r in rows if r['batch']==b and r['layout']==m})
              for b,m in product(range(2), MAIN_LAYOUTS)}
    n = cfg['repeats']
    rng = np.random.default_rng(cfg['bootstrapSeed'])
    draws = {k:rng.multinomial(n, [1./n]*n, size=cfg['replicates']) for k in strata}
    groups, transitions = {}, {}
    slices = [('all','all'), (0,'all'), (1,'all')] + [('all',m) for m in MAIN_LAYOUTS]
    for base, alt in CONTRASTS:
        contrast = alt+'-'+base
        groups[contrast], transitions[contrast] = {}, {}
        for domain in (*TEST,'held'):
            domains = TEST[1:] if domain == 'held' else [domain]
            for (batch, layout), (role, sides) in product(slices, ROLES.items()):
                keys = [k for k in strata if batch in ('all',k[0]) and layout in ('all', k[1])]
                panel = np.array([[[sum(values[i,d,s,a] for d in domains for s in sides)
                                    for i in strata[k]] for k in keys] for a in (base,alt)])
                # Sum roles and domains WITHIN a seed before drawing. Every contrast
                # uses the very same multiplicities for the same stratum.
                label = f'{domain}/{batch}/{layout}/{role}'
                groups[contrast][label] = paired(panel, np.hstack([draws[k] for k in keys]))
                matrix = np.zeros((3,3), int)  # win, loss, timeout
                for k in keys:
                    for i,d,s in product(strata[k], domains, sides):
                        for x,y in zip(games[i,d,s,base], games[i,d,s,alt], strict=True):
                            matrix[{1:0,-1:1,0:2}[x], {1:0,-1:1,0:2}[y]] += 1
                transitions[contrast][label] = matrix.tolist()
    return dict(groups=groups, transitions=transitions, verdict=verdict(groups), behavior=behavior,
                remnantEpisodes=endings, openings=starts, units='counts, mean seconds, delta pp or seconds',
                matrix='rows baseline, columns candidate, both W/L/T')
