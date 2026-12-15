"""Full backpropagation through one role at a time, followed by a joint Adam update."""
import math
from typing import NamedTuple

from .model import TRUNK, WIDTH, ZERO, check, finite, forward, matrix, sigmoid, tensors, validate


class Sample(NamedTuple):
    x: tuple
    labels: dict


def bce(logit, label):
    return max(logit, 0.) - label * logit + math.log1p(math.exp(-abs(logit)))


def zeros(mat):
    return [[0.] * len(row) for row in mat]


def accumulate(weight, grad, delta, inputs, back):
    """Add the outer product; propagate through the non-bias columns."""
    for row, dr, d in zip(weight, grad, delta):
        for j, v in enumerate(inputs):
            dr[j] += d * v
            if back is not None:
                back[j] += d * row[j]
        dr[-1] += d


def backward(steps, weights, grads, factors):
    carry = ZERO
    for step, labels in reversed(steps):
        x, prev, enc, z, r, u, h, logits = step
        dh = list(carry)
        for name, factor in factors.items():
            y = labels.get(name)
            if y is not None:
                d = factor * (sigmoid(logits[name]) - y)
                accumulate(weights[name], grads[name], (d,), h, dh)
        du = [v * a * (1. - c*c) for v, a, c in zip(dh, z, u)]
        dz = [v * (c - b) * a * (1. - a) for v, a, b, c in zip(dh, z, prev, u)]
        masked = [a * b for a, b in zip(r, prev)]
        dm = [0.] * (2 * WIDTH)
        accumulate(weights['proposal'], grads['proposal'], du, (*enc, *masked), dm)
        dr = [v * b * a * (1. - a) for v, b, a in zip(dm[WIDTH:], prev, r)]
        de = dm[:WIDTH] + [0.] * WIDTH
        for key, delta in (('reset', dr), ('update', dz)):
            accumulate(weights[key], grads[key], delta, (*enc, *prev), de)
        carry = [v * (1. - a) + dp * b + dg
                 for v, a, dp, b, dg in zip(dh, z, dm[WIDTH:], r, de[WIDTH:])]
        de = [g * (1. - v*v) for g, v in zip(de, enc)]
        accumulate(weights['encoder'], grads['encoder'], de, x, None)


def objective(model, sequences, losses, *, gradients=True):
    """Each head uses its own count. Missing targets contribute no direct gradient."""
    check(losses and set(losses) <= set(model['heads'])
          and all(finite(v) and v > 0. for v in losses.values()), 'loss specification')
    counts = {k: sum(sample.labels.get(k) is not None for seq in sequences for sample in seq)
              for k in sorted(losses)}
    factors = {k: losses[k] / n for k, n in counts.items() if n}
    weights = tensors(model)
    grads = {k: zeros(weights[k]) for k in (*TRUNK, *factors)} if gradients else {}
    total = {k: 0. for k in counts}
    for sequence in sequences:
        prev = ZERO
        tape = []
        for x, labels in sequence:
            step = forward(model, x, prev, factors)
            prev = step.hidden
            for key in factors:
                y = labels.get(key)
                if y is not None:
                    check(type(y) is int and y in (0, 1), 'binary target')
                    total[key] += bce(step.logits[key], y)
            if gradients:
                tape.append((step, labels))
        if gradients:
            backward(tape, weights, grads, factors)
    loss = math.fsum(total[k] * f for k, f in factors.items())
    return loss, grads, counts


def check_slots(model, slots):
    weights = tensors(model)
    check(type(slots) is dict and set(slots) <= set(weights), 'optimizer keys')
    for key, entry in slots.items():
        check(type(entry) is dict and set(entry) == {'step', 'm', 'v'} and
              type(entry['step']) is int and entry['step'] > 0, 'optimizer clock')
        mat = weights[key]
        matrix(entry['m'], len(mat), len(mat[0]))
        matrix(entry['v'], len(mat), len(mat[0]), positive=True)


def train_batch(model, slots, sequences, losses, *, selected=None, rate=.01):
    """Only selected, supervised tensors advance. Inactive clocks and moments remain intact."""
    validate(model)
    check_slots(model, slots)
    check(finite(rate) and 0. < rate <= 1., 'rate')
    available = set(TRUNK) | set(losses)
    trainable = set(available if selected is None else selected)
    check(trainable and trainable <= available, 'unknown or unsupervised parameter group')
    loss, grads, counts = objective(model, sequences, losses)
    keys = sorted(set(grads) & trainable) if any(counts.values()) else []
    norm = math.sqrt(math.fsum(v*v for k in keys for row in grads[k] for v in row))
    check(math.isfinite(norm) and math.isfinite(loss), 'non-finite objective')
    scale = 1. / max(1., norm)
    weights = tensors(model)
    for key in keys:
        mat = weights[key]
        if key not in slots:
            slots[key] = dict(step=0, m=zeros(mat), v=zeros(mat))
        slot = slots[key]
        slot['step'] += 1
        t = slot['step']
        dm, dv = 1. - .9**t, 1. - .999**t
        for row, grad, m, v in zip(mat, grads[key], slot['m'], slot['v']):
            for j, raw in enumerate(grad):
                d = raw * scale
                m[j] = .9 * m[j] + .1 * d
                v[j] = .999 * v[j] + .001 * d*d
                row[j] -= rate * (m[j] / dm) / (math.sqrt(v[j] / dv) + 1e-8)
    return dict(loss=loss, support=counts, norm=norm, updated=keys)
