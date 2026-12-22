"""Deterministic bounded evolution. All adaptation uses completed training games."""
from collections import Counter
from copy import deepcopy

import numpy as np

from combat_intent import COLUMNS
from endgame_audit import require
from league_arena import CORE, BATCH


def score(rows, weighted=False):
    tally = Counter()
    for r in rows:
        mult = 2 if weighted and r['quota'] == 'target' else 1
        for g in r['games']:
            tally[g['outcome']] += mult
    return dict(wins=tally[1], losses=tally[-1], timeouts=tally[0], value=3*tally[1]-tally[-1])


def weakness(previous):
    result = []
    for i in range(0, len(previous), 2):
        pair = previous[i:i+2]
        r = pair[0]
        require([x['side'] for x in pair]==[0,1] and r['seed']==pair[1]['seed'], 'incomplete pair')
        result.append(dict(index=i//2, opponent=r['opponent'], layout=r['layout'], **score(pair)))
    return sorted(result, key=lambda r:(r['value'], r['wins'], r['index']))


def allocate(cfg, n, previous):
    # n is one-based. The core quota cycles all nine maps before repeating.
    maps = cfg['train']
    slots = [(maps[((n-1)*3+j)%9], CORE[(j+2)%3] if n==4 else k, 'core') for j,k in enumerate(CORE)]
    weak = weakness(previous)
    if n == 1:
        slots += [(maps[6+j], CORE[(j+2)%3], 'core') for j in range(3)]
    else:
        slots.append((maps[(n+2)%9], f'snap{n-1}', 'snapshot'))
        slots += [(v['layout'], v['opponent'], 'target') for v in weak[:2]]
    return [[m,seed,opp,quota] for (m,opp,quota),seed in zip(slots,cfg['trainSeeds'][n-1],strict=True)], weak


def proposals(anchor, parent, n, weak):
    # Modulate the trigger for replacing an old movement. The six decision
    # logits, visibility, safety interrupts and maximum duration stay fixed.
    delay = sum(x['timeouts'] for x in weak[:2])/(4*BATCH) if weak else .5
    features = [
        dict(oldPush=.80, oldHold=-.5, newHold=.7, newPush=-.45, underFire=.35),
        dict(age=.95, hp=-.5, underFire=.65, newCover=.6, oldCover=-.3),
        dict(distance=.85, differentRoom=.65, oldHold=.55, newCover=-.65, bias=-.5),
        dict(age=-.45, loaded=.45, oldCover=.75, newHold=.65, newPush=-.55, ammo=.4),
    ][n-1]
    v = np.array([features.get(key,0.) for key in COLUMNS])
    v[0] += .75*(delay-.5)
    v[13] += .6*(delay-.5)
    v[10] -= .6*(delay-.5)
    start = np.array(anchor['combat']['movementIntent']['weights'])
    current = np.array(parent['combat']['movementIntent']['weights'])
    variants = {}
    for name, sign in (('plus',1),('minus',-1)):
        child = deepcopy(parent)
        w = np.clip(current + sign*v, start-1.5, start+1.5)
        child['combat']['movementIntent']['weights'] = w.tolist()
        require(child != parent, 'empty change')
        variants[name] = child
    return variants, dict(delay=delay, direction=v.tolist())


def winner(train):
    scores = {k:score(rows, True) for k,rows in train.items()}
    best = max(('plus','minus'), key=lambda k:(scores[k]['value'],scores[k]['wins']))
    return best, scores


def development(rows):
    return {k:score([r for r in rows if k in ('all',r['opponent'])]) for k in ('all',*CORE)}


def decide(train, best, base, old, new):
    reasons = []
    if train[best]['value'] <= train['parent']['value']:
        reasons.append('training')
    if new['all']['wins'] <= old['all']['wins']:
        reasons.append('wins')
    if new['all']['losses'] > old['all']['losses']:
        reasons.append('losses')
    for foe in CORE:
        if new[foe]['wins'] < max(base[foe]['wins'], old[foe]['wins']) - 3:
            reasons.append(foe)
    return dict(promote=not reasons, rejectedBy=reasons)


def select(leader, ledger):
    if leader != 'base':
        return dict(selected=leader, diagnostic=False)
    best = max(ledger, key=lambda x:(x['development']['all']['wins'], -x['development']['all']['losses']))
    return dict(selected=best['snapshot'], diagnostic=True)
