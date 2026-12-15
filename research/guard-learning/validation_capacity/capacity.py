"""Compare frozen residual heads on the signed, fixed effect.bank() only."""
import argparse
from collections import Counter
from math import exp, fsum, log, sqrt, tanh
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'validation_series'))
import effect as ref


BANK = '38cbab5906fdd04a8b4dac3d3ba1f5c4e7494f87d2dea6a0804746261c3bd117'
PINS = {
    79: ('resident-finished-0204-9f08b52693a45b46.json',
         '9a5d888937a1614855569ff629b8c497c2e195506dbf79ac38a3de7da9a7eb71'),
    95: ('resident-finished-0220-fdd8950f2366b135.json',
         '9d451f9ccd04c9422805cb9e83e2fecae0cced295aa68c273e9756d7be104d1b'),
    133: ('resident-finished-0259-2d4891e156208aaa.json',
          'be82eeeace5258ffc72be6d2460d81c88d74c39c30c205635afb0d2e0945eca5'),
}
BASE = [1, 0, 0, 4, 1, .5]
EPS = 1e-12


def mean(xs):
    return fsum(xs) / len(xs)


def span(xs):
    return max(xs) - min(xs)


def centered(xs):
    m = mean(xs)
    return [x - m for x in xs]


def rms(xs):
    return sqrt(fsum(x*x for x in xs) / len(xs))


def stats(xs):
    """Equal observations, linear interpolation at (n-1)*q. Empty means unknown."""
    v = sorted(xs)
    if not v:
        return dict(n=0)
    def at(q):
        j, t = divmod((len(v)-1)*q, 100)
        return v[j] if not t else ((100-t)*v[j] + t*v[j+1])/100
    return dict(n=len(v), mean=mean(v), min=v[0], p05=at(5), p50=at(50), p95=at(95), max=v[-1])


def predict(scores, u):
    best = max(scores)
    unscaled = [exp(x-best) for x in scores]
    z = fsum(unscaled)
    p = [x/z for x in unscaled]
    sampled = next((j for j in range(len(p)) if u < fsum(p[:j+1])), len(p)-1)
    return scores.index(best), sampled, p


def entropy(p):
    return -fsum(x*log(x) for x in p if x)


def residual(w, rows):
    units = [[tanh(ref.dot(w[i:i+6], x) + w[i+6]) for x in rows] for i in range(0, 56, 7)]
    return units, [ref.dot(w[56:], h) for h in zip(*units)]


def contest(b, r, i, j):
    """Compare each rival's own gain to its own base deficit, using the real top indices."""
    if j != i:
        return 'changedBaseTie' if b[i] == b[j] else 'changedLowerBase'
    if max(r) == min(r):
        return 'keptExactConstant'
    if max(r) == r[i]:
        return 'keptBaseAlsoResidualMax'
    if span(r) < min((b[i]-x for x in b if x < b[i]), default=0.):
        return 'keptSpanBelowPositiveGap'
    return 'keptRivalGainInsufficientOrTie'


def top_kind(b, rows):
    peak = max(b)
    tops = [tuple(x) for x, s in zip(rows, b) if s == peak]
    if len(tops) == 1:
        return 'unique'
    return 'identicalSixOnly' if len(set(tops)) == 1 else 'distinctSixTie'


def input_stats(bank, bases):
    classes = [Counter(map(tuple, rows)) for _, _, rows, _ in bank]
    kinds = Counter(top_kind(b, x) for b, (_, _, x, _) in zip(bases, bank))
    return dict(
        sha256=ref.key(bank), games=len({g for g, *_ in bank}), requests=len(bank),
        candidates=sum(map(len, bases)), K=stats(map(len, bases)),
        distinctSix=stats(map(len, classes)), distinctWithinRequestSum=sum(map(len, classes)),
        duplicateRequests=sum(len(c) < len(b) for c, b in zip(classes, bases)),
        oneClass=sum(len(c) == 1 for c in classes),
        columnSpan=[stats(span([x[k] for x in rows]) for _, _, rows, _ in bank) for k in range(6)],
        baseSpan=stats(map(span, bases)), baseTopKinds=dict(kinds),
        firstPositiveBaseGap=stats(max(b)-max(s for s in b if s < max(b)) for b in bases if span(b)))


def profile(preds):
    return dict(maxP=mean([max(p) for _, _, p in preds]), entropy=mean([entropy(p) for _, _, p in preds]),
                uniformGap=mean([log(len(p))-entropy(p) for _, _, p in preds]))


def compare(bank, old, new):
    counts = ref.compare(bank, old, new)
    for field in ('topCounters', 'drawCounters'):
        counts.pop(field)
    counts['deltaMaxP'] = stats(max(q)-max(p) for (_, _, p), (_, _, q) in zip(old, new))
    counts['deltaEntropy'] = stats(entropy(q)-entropy(p) for (_, _, p), (_, _, q) in zip(old, new))
    return counts


def analyze(model, bank, bases, fixed):
    w = model['theta']
    preds, records, pooled, ratios, correlations = [], [], [], [], []
    hidden = [[] for _ in range(8)]
    for (game, counter, rows, u), b, (i, _, p) in zip(bank, bases, fixed):
        units, r = residual(w, rows)
        for dest, h in zip(hidden, units):
            dest.append(h)
        scores = [x+y for x, y in zip(b, r)]
        pred = predict(scores, u)
        ref.require(pred == ref.score(model, rows, u), f'forward mismatch {counter}')
        preds.append(pred)
        j, _, q = pred
        # An identical feature tuple cannot be distinguished by this pointwise head.
        seen = {}
        for x, s, prob in zip(rows, scores, q):
            ref.require(seen.setdefault(tuple(x), (s, prob)) == (s, prob), 'identical six mismatch')
        c, d = centered(r), centered(b)
        pooled.extend(c)
        if span(b) > 0:
            ratios.append(span(r)/span(b))
        if span(b) > EPS and span(r) > EPS:
            correlations.append(fsum(x*y for x, y in zip(c, d))/(len(c)*rms(c)*rms(d)))
        rival = max((k for k in range(len(b)) if k != i), key=scores.__getitem__)
        records.append(dict(
            game=game, counter=counter, K=len(rows), baseIndex=i, modelIndex=j, baseTop=top_kind(b, rows),
            bestRivalIndex=rival, reason=contest(b, r, i, j), baseMargin=b[i]-b[rival],
            rivalGain=r[rival]-r[i], rivalLead=scores[rival]-scores[i],
            topTwin=sum(x == rows[j] for x in rows) > 1, baseSpan=span(b),
            meanResidual=mean(r), rms=rms(c), residualSpan=span(r), topCentered=c[i],
            tv=fsum(abs(x-y) for x, y in zip(p, q))/2))
    # Cross-check all eight units, including the saturation convention, against the frozen reader.
    sensitivity = ref.sensitivity(model, bank)
    units_report = []
    for j, calls in enumerate(hidden):
        sat = sum(abs(x) > .99 for h in calls for x in h)
        spans = stats(map(span, calls))
        ref.require(sat == sensitivity['absAbove99'][j] and
                    spans['mean'] == sensitivity['meanWithinCallSpan'][j], 'hidden mismatch')
        units_report.append(dict(unit=j, absAbove99=sat, saturatedFraction=sat/len(pooled),
                                 allOneSide=sum(min(h) > .99 or max(h) < -.99 for h in calls),
                                 withinSpan=spans, withinSD=stats(rms(centered(h)) for h in calls),
                                 meanReadoutSpan=abs(w[56+j])*spans['mean']))

    def example(group, field):
        return max(group, key=lambda x: x[field], default=None)
    flips = [v for v in records if v['baseIndex'] != v['modelIndex']]
    stays = [v for v in records if v['baseIndex'] == v['modelIndex']]
    delta = compare(bank, fixed, preds)
    ref.require(len(flips) == delta['topChanged'] and len(pooled) == sensitivity['candidates'], 'totals')
    ref.require(all(v['rivalLead'] >= 0 and v['bestRivalIndex'] == v['modelIndex'] for v in flips)
                and all(v['rivalLead'] <= 0 for v in stays), 'rival identity')
    return preds, dict(
        policy=profile(preds), versusBase=delta,
        request={k: stats(v[k] for v in records)
                 for k in ('meanResidual', 'rms', 'residualSpan', 'topCentered')},
        centeredCandidate=stats(pooled), absCenteredCandidate=stats(map(abs, pooled)),
        relativeSpan=stats(ratios), zeroBaseSpan=len(records)-len(ratios),
        residualBaseCorrelation=stats(correlations),
        smallSpan={str(t): sum(v['residualSpan'] <= t for v in records) for t in (EPS, .01, .1)},
        smallRelativeSpan=sum(x <= .1 for x in ratios),
        partition=dict(Counter(v['reason'] for v in records)),
        flipsByBaseTop=dict(Counter(v['baseTop'] for v in flips)),
        greedyChanges=[{k: v[k] for k in ('counter', 'baseIndex', 'modelIndex', 'baseMargin',
                                         'rivalGain', 'rivalLead')} for v in flips],
        topWithIdenticalTwin=sum(v['topTwin'] for v in records),
        saturatedFraction=sum(sensitivity['absAbove99'])/(8*len(pooled)),
        meanUnitWithinSD=mean([u['withinSD']['mean'] for u in units_report]),
        hidden=units_report,
        examples=dict(biggestGapOverturned=example(flips, 'baseMargin'),
                      largestRivalLead=example(flips, 'rivalLead'),
                      largestSpanWithoutFlip=example(stays, 'residualSpan'),
                      largestTVWithoutFlip=example(stays, 'tv'),
                      smallestSpan=min(records, key=lambda v: v['residualSpan'])))


def load_head(name, pin):
    ref.require(re.fullmatch(r'resident-finished-[0-9]+-[0-9a-f]{16}\.json', name)
                and re.fullmatch('[0-9a-f]{64}', pin) and not (ref.LIB/name).is_symlink(), 'name or pin')
    return ref.published(name, pin)


def report(extra=None):
    bank, checkpoints = ref.bank()
    ref.require(ref.key(bank) == BANK, 'fixed input digest')
    heads = [(load_head(*h), h) for h in PINS.values()]
    ref.require([cp['step'] for cp, _ in heads] == list(PINS), 'publication steps')
    ref.same(heads[0][0], checkpoints[-1], 'step 79 bank end')
    if extra:
        cp = load_head(*extra)
        ref.require(cp['step'] > 133, 'expected later publication')
        heads.append((cp, extra))
    bases = [[ref.dot(BASE, x) for x in rows] for _, _, rows, _ in bank]
    fixed = [predict(b, u) for b, (_, _, _, u) in zip(bases, bank)]
    result = dict(schema='residual-capacity/1', scope='FIXED_TRAINING_REQUESTS_ONLY',
                  bank=input_stats(bank, bases), fixedSix=profile(fixed), heads={}, pairs={})
    previous = {}
    for cp, (name, pin) in heads:
        ref.same(cp['model']['base'], BASE, 'shared base')
        preds, data = analyze(cp['model'], bank, bases, fixed)
        step = str(cp['step'])
        data.update(publication=name, pin=pin, checkpoint=ref.anchor(cp))
        result['heads'][step] = data
        for k, other in previous.items():
            result['pairs'][f'{k}/{step}'] = compare(bank, other, preds)
        previous[step] = preds
    return result


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--head', nargs=2, metavar=('PUBLISHED_BASENAME', 'SHA256'))
    sys.stdout.buffer.write(ref.encoded(report(cli.parse_args().head)))
