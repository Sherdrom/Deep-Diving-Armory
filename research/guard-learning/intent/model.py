"""Small shared encoder, GRU and named binary heads. Matrices include a final bias column."""
import hashlib
import json
import math
import random
import re
from typing import NamedTuple

ROUTE = 'a4f838220c3c1df13d6622e856d9784f4bf8fd16bc4ab4cb4f4093c25294e91e'
SCHEMA = 'patrol-intent/1'
FEATURES = 'enter-prefix/1'
WIDTH = 16
TRUNK = ('encoder', 'update', 'reset', 'proposal')
DEFAULT_HEADS = ('renew', 'move')
ZERO = (0.,) * WIDTH


def check(ok, message):
    if not ok:
        raise ValueError(message)


def dump(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def parse(data):
    def distinct(pairs):
        result = dict(pairs)
        check(len(pairs) == len(result), 'duplicate key')
        return result

    def bad_number(_):
        raise ValueError('non-finite number')
    return json.loads(data, object_pairs_hook=distinct, parse_constant=bad_number)


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def valid_name(name):
    check(type(name) is str and re.fullmatch('[a-z][a-z0-9_]{0,30}', name)
          and name not in TRUNK, 'head name')


def matrix(rows, m, n, *, positive=False):
    check(type(rows) is list and len(rows) == m and all(
        type(row) is list and len(row) == n and
        all(finite(v) and (not positive or v >= 0) for v in row) for row in rows),
        'matrix shape or value')


def tensors(model):
    return {**model['weights'], **model['heads']}


def validate(model):
    check(type(model) is dict and set(model) == {'schema', 'features', 'route', 'width', 'weights', 'heads'}
          and model['schema'] == SCHEMA and model['features'] == FEATURES and model['route'] == ROUTE
          and type(model['width']) is int and model['width'] == WIDTH, 'model identity')
    check(type(model['weights']) is dict and set(model['weights']) == set(TRUNK), 'trunk')
    for name, mat in model['weights'].items():
        matrix(mat, WIDTH, WIDTH + 1 if name == 'encoder' else 2 * WIDTH + 1)
    check(type(model['heads']) is dict and 1 <= len(model['heads']) <= 32, 'heads')
    for name, mat in model['heads'].items():
        valid_name(name)
        matrix(mat, 1, WIDTH + 1)


def load(data, expected):
    check(sha(data) == expected, 'model digest')
    model = parse(data)
    validate(model)
    check(dump(model) == data, 'non-canonical model')
    return model


def attach(model, name):
    """Register a neutral head. It has no right to drive navigation just by being present."""
    valid_name(name)
    heads = model['heads']
    check(name not in heads and len(heads) < 32, 'duplicate or excess head')
    heads[name] = [[0.] * (WIDTH + 1)]


def initialize(seed, heads=DEFAULT_HEADS):
    rng = random.Random(seed)
    result = dict(schema=SCHEMA, features=FEATURES, route=ROUTE, width=WIDTH, weights={}, heads={})
    for name in TRUNK:
        n = WIDTH if name == 'encoder' else 2 * WIDTH
        lim = math.sqrt(6. / (n + WIDTH))
        result['weights'][name] = [[rng.uniform(-lim, lim) for _ in range(n)] + [0.]
                                   for _ in range(WIDTH)]
    for name in sorted(heads):
        attach(result, name)
    validate(result)
    return result


def sigmoid(v):
    exp = math.exp(-abs(v))
    return 1. / (1. + exp) if v >= 0 else exp / (1. + exp)


def head_bounds(model, name, threshold):
    """A sufficient test for a dead threshold. Passing does not imply reachable states."""
    check(finite(threshold) and 0 < threshold < 1, 'probability threshold')
    row = model['heads'][name][0]
    # Every GRU step mixes its previous state with a tanh output. Initial state is zero.
    radius = math.fsum(abs(w) for w in row[:-1])
    low, high = row[-1] - radius, row[-1] + radius
    cut = math.log(threshold / (1. - threshold))
    return dict(minLogit=low, maxLogit=high, minProbability=sigmoid(low),
                maxProbability=sigmoid(high), threshold=threshold,
                belowPossible=low < cut, aboveOrEqualPossible=high >= cut)


def dot(row, x):
    return math.fsum(a * b for a, b in zip(row, x))


class Step(NamedTuple):
    x: tuple
    prev: tuple
    encoded: tuple
    update: tuple
    reset: tuple
    proposal: tuple
    hidden: tuple
    logits: dict


def forward(model, x, prev=ZERO, enabled=None):
    check(len(x) == len(prev) == WIDTH and all(finite(v) for v in (*x, *prev)), 'input shape or value')
    weights = model['weights']
    inp = (*x, 1.)
    enc = tuple(math.tanh(dot(row, inp)) for row in weights['encoder'])
    gate = (*enc, *prev, 1.)
    z = tuple(sigmoid(dot(row, gate)) for row in weights['update'])
    r = tuple(sigmoid(dot(row, gate)) for row in weights['reset'])
    masked = (*enc, *(a * b for a, b in zip(r, prev)), 1.)
    u = tuple(math.tanh(dot(row, masked)) for row in weights['proposal'])
    h = tuple((1. - a) * b + a * c for a, b, c in zip(z, prev, u))
    which = model['heads'] if enabled is None else enabled
    readout = (*h, 1.)
    logits = {name: dot(model['heads'][name][0], readout) for name in which}
    check(all(math.isfinite(v) for v in logits.values()), 'non-finite logit')
    return Step(tuple(x), tuple(prev), enc, z, r, u, h, logits)
