"""CPU float64 scorer and REINFORCE update. No engine or array-library dependency."""
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BASE = ROOT.parent / 'probe109'
OLD = '3bee3c8ac628b59c90706660ab0e7a017861a1b92ea93c4f7e514898d14ea754'
SCHEMA = 'ordered-six-residual/1'
SEED = 110
OPT = dict(name='momentum-ascent/1', rate=0.24, momentum=0.5, outputOnly=2)
TOL = 2e-12


def need(ok, why):
    if not ok:
        raise ValueError(why)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    return (json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n').encode()


def digest(obj):
    return sha(encode(obj))


def strict(pairs):
    need(len(dict(pairs)) == len(pairs), 'duplicate key')
    return dict(pairs)


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=strict)


def write(path, value):
    with path.open('xb') as f:
        f.write(encode(value))


def real(x):
    return type(x) in (int, float) and math.isfinite(x)


def valid_sha(s):
    return type(s) is str and len(s) == 64 and all(c in '0123456789abcdef' for c in s)


def unit(domain, counter):
    # First 52 digest bits, midpoint of a binary bin. Reproducible without RNG state.
    return (int(sha(f'{domain}/{SEED}/{counter}'.encode())[:13], 16)+0.5) / (1 << 52)


def migrate():
    legacy = BASE/'policy.json'
    need(sha(legacy.read_bytes()) == OLD, 'ordered-six/1 bytes')
    old = read(legacy)
    need(old == dict(schema='ordered-six/1', weights=[1, 0, 0, 4, 1, 0.5]), 'legacy')
    theta = []
    for h in range(8):
        for j in range(7):
            u = unit('hidden', 7*h+j)-0.5
            theta.append(-0.3+0.4*u if j == 6 else float(h == j)+(0.4 if h < 6 else 1.2)*u)
    return dict(schema=SCHEMA, base=old['weights'], parent=OLD, step=0, theta=theta+[0.0]*8)


def validate(model):
    need(type(model) is dict and set(model) == {'schema','base','parent','step','theta'}
         and model['schema'] == SCHEMA and valid_sha(model['parent']), 'model schema')
    need(type(model['step']) is int and 0 <= model['step'] < 2**31
         and (model['parent'] == OLD) == (model['step'] == 0), 'lineage')
    need(model['base'] == [1,0,0,4,1,0.5] and all(map(real, model['base'])), 'frozen base')
    w = model['theta']
    need(type(w) is list and len(w) == 64 and all(real(x) and abs(x) <= 4 for x in w), 'weights')
    if model['step'] == 0:
        need(w == migrate()['theta'], 'initialization')
    return w


def validate_input(rows, mask):
    need(type(rows) is list and type(mask) is list and len(rows) == len(mask) <= 64
         and all(type(b) is bool for b in mask) and (not rows or any(mask)), 'candidate mask')
    for x in rows:
        need(type(x) is list and len(x) == 6 and all(real(v) and 0 <= v <= 1 for v in x)
             and x[3] in (1, 1/2, 1/3, 1/4, 1/5, 1/6) and x[5] in (.2,.4,.6,.8,1), 'descriptor')


def linear(w, row):
    # Retain the legacy left-to-right summation even on Python versions with compensated sum.
    s = 0.
    for a, b in zip(w, row):
        s += a*b
    return s


def forward(model, rows, mask):
    w = validate(model)
    validate_input(rows, mask)
    hidden = [[math.tanh(linear(w[i:i+6], x)+w[i+6]) for i in range(0,56,7)] for x in rows]
    scores = [linear(model['base'], x)+linear(w[56:], h) for x,h in zip(rows,hidden)]
    active = [i for i,b in enumerate(mask) if b]
    best = max(active, key=scores.__getitem__, default=-1)
    mass = [math.exp(s-scores[best]) if b else 0. for b,s in zip(mask,scores)]
    total = math.fsum(mass)
    return scores, [q/total for q in mass], best, hidden


def pick(probs, best, draw):
    if best == -1:
        return -1, 0.
    if draw is None:
        return best, 1.
    need(real(draw) and 0 <= draw < 1, 'draw')
    chosen = max(i for i,q in enumerate(probs) if q)
    for i,q in enumerate(probs):
        if q and draw < math.fsum(probs[:i+1]):
            chosen = i
            break
    return chosen, probs[chosen]


def log_gradient(model, rows, mask, action):
    _, p, _, hidden = forward(model, rows, mask)
    need(type(action) is int and 0 <= action < len(rows) and mask[action], 'action')
    g = [0.]*64
    for i,(x,h) in enumerate(zip(rows,hidden)):
        coeff = (i == action)-p[i]
        for j,y in enumerate(h):
            g[56+j] += coeff*y
            local = coeff*model['theta'][56+j]*(1-y*y)
            for k,z in enumerate(x+[1.]):
                g[7*j+k] += local*z
    return g


def start():
    model = migrate()
    return dict(schema='six-checkpoint/1', seed=SEED, optimizer=OPT.copy(), step=0, cursor=0,
                policy=digest(model), model=model, velocity=[0.]*64, previous=None)


def restore(cp, expected):
    need(digest(cp) == expected and set(cp) == set(start()) and cp['schema']=='six-checkpoint/1'
         and cp['seed']==SEED and cp['optimizer']==OPT, 'checkpoint')
    validate(cp['model'])
    need(cp['policy']==digest(cp['model']) and type(cp['step']) is int and cp['step']==cp['model']['step']
         and type(cp['cursor']) is int and cp['cursor']>=0 and len(cp['velocity'])==64
         and all(map(real, cp['velocity'])), 'optimizer state')
    need(cp == start() if not cp['step'] else valid_sha(cp['previous']), 'checkpoint lineage')
    return cp


def update(cp, games, verify):
    """verify binds a full episode's actual draws, old probabilities and single return."""
    need(1 <= len(games) <= 32, 'batch')
    model = cp['model']
    need(cp['policy']==digest(model) and model['step']==cp['step'] and cp['optimizer']==OPT, 'behavior snapshot')
    cursor = cp['cursor']
    totals = [0.]*64
    seen = set()
    for game in games:
        need(game['episode'] not in seen, 'duplicate episode')
        seen.add(game['episode'])
        steps, reward = verify(game, model, cursor)
        need(type(reward) is int and reward in (-1,1) and 1 <= len(steps) <= 6, 'terminal return')
        terms = [log_gradient(model, *step) for step in steps]
        cursor += len(terms)
        for k in range(64):
            totals[k] += reward*math.fsum(t[k] for t in terms)
    g = [v/len(games) for v in totals]
    first = 56 if cp['step'] < OPT['outputOnly'] else 0
    velocity = [0. if i < first else OPT['momentum']*v+d for i,(v,d) in enumerate(zip(cp['velocity'],g))]
    theta = [x+OPT['rate']*v for x,v in zip(model['theta'],velocity)]
    new = dict(model, step=cp['step']+1, parent=digest(model), theta=theta)
    validate(new)
    return dict(cp, model=new, policy=digest(new), cursor=cursor, step=new['step'],
                velocity=velocity, previous=digest(cp)), g
