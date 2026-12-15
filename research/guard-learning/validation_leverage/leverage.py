"""Fixed training bank only. No optimizer, parameter perturbation, sampling or rollout."""
import argparse
from hashlib import sha256
import json
from math import fsum, isclose, log, sqrt, tanh
from pathlib import Path
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
READERS = {
    'validation_capacity/capacity.py': 'dbb5ff219a546b1ca3ced5e40a471e0ea67f52b296dcac37bd69dd6fda2e01e5',
    'validation_series/effect.py': 'd6472fbc09d918a32838312048dd5fd02553ecd8238c8c7763a4fe9fbbf766e5',
    'validation_series/summary.py': '2b2b6f26416cbe86b5a42a6a23e40b2a68f082b6eab3fb9c70972b4d51c0efe5',
    'validation_series/verify_run.py': 'd6ec875c0f68c26c46892fcae894a40e33a9a15b0d507a5e87b7be9ea771f3e1',
}
PUBLICATIONS = {
    169: ('resident-finished-0297-8c928f01b095aade.json',
          '99718f5c05cd2ef881dcbc09188cc9f5ad8dece0df14788a2eb3d27366cb31aa',
          '49424aa26e22077a6156d55daf7ed208d91f8a56e8dacd4024df8108ebab5fb6',
          '98a5d3636df16c5f08078fd3905c1af03e66506c2157d21eb2e8fc6109544ca4', 9523),
    219: ('resident-finished-0348-bacca8d8af84b586.json',
          'd16036959e45b8dff9cd570c904ad2f9548f252bb48d28e99abd2f2ed1f4efe0',
          'a4f838220c3c1df13d6622e856d9784f4bf8fd16bc4ab4cb4f4093c25294e91e',
          'ed1941ef1ecc048314d64cee5c21f9b9f4351aca91bca5e33d15acf71cbd2393', 12441),
}
TOL = 2e-12


def sources():
    for path, digest in READERS.items():
        if sha256((ROOT / path).read_bytes()).hexdigest() != digest:
            raise ValueError('review reader change first: '+path)
    sys.path.insert(0, str(ROOT / 'validation_capacity'))
    import capacity as cap
    ref = cap.ref
    bank, chain = ref.bank()
    ref.require(ref.key(bank) == cap.BANK, 'fixed bank SHA')
    sizes = dict(games=len(set(r[0] for r in bank)), requests=len(bank),
                 candidates=sum(len(r[2]) for r in bank))
    ref.same(sizes, dict(games=24, requests=624, candidates=21233), 'bank size')
    names = {79: cap.PINS[79], **{s: h[:2] for s, h in PUBLICATIONS.items()}}
    heads = {s: cap.load_head(*h) for s, h in names.items()}
    ref.same(heads[79], chain[-1], 'bank end')
    for s, (_, _, policy, state, cursor) in PUBLICATIONS.items():
        ref.same(ref.anchor(heads[s]), dict(step=s, model=policy, state=state, cursor=cursor), 'head')
    provenance = {str(s): dict(file=f, pin=pin, **ref.anchor(heads[s])) for s, (f, pin) in names.items()}
    return cap, bank, {s: cp['model'] for s, cp in heads.items()}, dict(
        **sizes, bank=cap.BANK, publications=provenance, readers=READERS)


def inner(a, b):
    if len(a) != len(b):
        raise ValueError('vector width')
    return fsum(x*y for x, y in zip(a, b))


def moment(p, v):
    if len(p) != len(v):
        raise ValueError('candidate count')
    return fsum(u*x*x for u, x in zip(p, v))


def check(a, b, name):
    if not isclose(a, b, abs_tol=TOL, rel_tol=0):
        raise ValueError(f'{name}: {a} vs {b}')
    return abs(a-b)


def centered_jacobian(aug, h, out, p):
    """D rows in [hidden 0 features+bias,...,hidden 7 features+bias,readouts] order."""
    rows = []
    if not aug or len(aug) != len(h) or any(len(y) != len(out) for y in h):
        raise ValueError('activation shape')
    for x, acts in zip(aug, h):
        row = []
        for y, v in zip(acts, out):
            d = v*(1-y*y)
            row.extend(d*z for z in x)
        rows.append(row+list(acts))
    mu = [inner(p, col) for col in zip(*rows)]
    jac = [[d-m for d, m in zip(row, mu)] for row in rows]
    diag = [moment(p, col) for col in zip(*jac)]
    zero = max(abs(inner(p, col)) for col in zip(*jac))
    check(zero, 0., 'expected log derivative')
    return jac, mu, diag, zero


def measure(aug, h, out, p):
    """Cross-check the trace by second moments, independently of the centered Jacobian."""
    jac, mu, diag, zero = centered_jacobian(aug, h, out, p)
    width = len(aug[0])
    norms = [inner(x, x) for x in aug]
    total_raw, units = [], []
    worst = 0.
    for j, ys in enumerate(zip(*h)):
        slopes = [1-y*y for y in ys]
        # Sum of E||d score||² minus ||E d score||², separately for the two kinds of weights.
        raw_h = out[j]**2 * fsum(q*d*d*r for q, d, r in zip(p, slopes, norms))
        mean_d = [fsum(q*d*x for q, d, x in zip(p, slopes, col)) for col in zip(*aug)]
        raw_v = moment(p, ys)
        total_raw.append(raw_h + raw_v)
        hidden, readout = fsum(diag[width*j:width*(j+1)]), diag[width*len(out)+j]
        worst = max(worst, check(hidden, raw_h-out[j]**2*inner(mean_d, mean_d), 'hidden variance'),
                    check(readout, raw_v-inner(p, ys)**2, 'readout variance'))
        units.append(dict(hidden=hidden, readout=readout, trace=hidden+readout,
                          saturated=sum(abs(y) > .99 for y in ys)))
    trace, raw, common = fsum(diag), fsum(total_raw), inner(mu, mu)
    worst = max(worst, check(trace, raw-common, 'total variance'))
    return jac, dict(trace=trace, hidden=fsum(u['hidden'] for u in units),
                     readout=fsum(u['readout'] for u in units), raw=raw, common=common,
                     units=units, zeroError=zero, varianceError=worst)


def forward(cap, model, rows, draw, aug):
    """Follow the original scalar operation order, including ties; use effect as a second reader."""
    w = model['theta']
    h = [[tanh(cap.ref.dot(w[k:k+6], x)+w[k+6]) for k in range(0, 56, 7)] for x in rows]
    scores = [cap.ref.dot(model['base'], x)+cap.ref.dot(w[56:], a) for x, a in zip(rows, h)]
    top, sample, p = cap.predict(scores, draw)
    cap.ref.same([top, sample, p], cap.ref.score(model, rows, draw), 'head probabilities/order')
    jac, info = measure(aug, h, w[56:], p)
    return info, (scores, p, top, sample, h, jac)


def change(left, right, aug, readout, delta):
    """Evaluate endpoint differences and the starting tangent. All squared norms use old p."""
    scores, p, top, chosen, h, jac = left
    new, q, top2, chosen2, _, _ = right
    local = [inner(d, delta) for d in jac]
    # Independent forward-mode derivative with no 64-vector of log derivatives.
    hidden_terms = [[readout[j]*(1-y*y)*inner(delta[7*j:7*j+7], x)
                     for j, y in enumerate(acts)] for x, acts in zip(aug, h)]
    output_terms = [[y*delta[56+j] for j, y in enumerate(acts)] for acts in h]
    dhid, dout = list(map(fsum, hidden_terms)), list(map(fsum, output_terms))
    tangent = [a+b for a, b in zip(dhid, dout)]
    shift = inner(p, tangent)
    err = max(check(a, b-shift, 'tangent') for a, b in zip(local, tangent))
    ah, av = inner(p, dhid), inner(p, dout)
    h2 = moment(p, [x-ah for x in dhid])
    v2 = moment(p, [x-av for x in dout])
    cross = 2*fsum(u*(x-ah)*(y-av) for u, x, y in zip(p, dhid, dout))
    l2 = moment(p, local)
    check(l2, h2+v2+cross, 'directional blocks')
    check(l2, moment(p, tangent)-shift**2, 'directional variance')
    # Signed projections include interactions. Squaring each term alone would lose them.
    parts = []
    for a, b in zip(zip(*hidden_terms), zip(*output_terms)):
        u, v = inner(p, a), inner(p, b)
        total = [(x-u)+(y-v) for x, y in zip(a, b)]
        parts.append(dict(meanSquare=moment(p, total),
                          hidden=fsum(r*l*(x-u) for r, l, x in zip(p, local, a)),
                          readout=fsum(r*l*(x-v) for r, l, x in zip(p, local, b))))
    check(l2, fsum(r['hidden']+r['readout'] for r in parts), 'directional projection')
    ds = [b-a for a, b in zip(scores, new)]
    actual = [log(b)-log(a) for a, b in zip(p, q)]
    kl = -inner(p, actual)
    center = inner(p, ds)
    nonlinear = [d-center-t for d, t in zip(ds, local)]
    error = [b-a for a, b in zip(local, actual)]
    log_err = max(check(e, r-kl, 'finite identity') for e, r in zip(error, nonlinear))
    e2 = moment(p, error)
    check(e2, moment(p, nonlinear)+kl**2, 'nonlinear remainder')
    tv = .5*fsum(abs(b-a) for a, b in zip(p, q))
    j = max(range(len(p)), key=lambda k: abs(error[k]))
    return dict(local=sqrt(l2), actual=sqrt(moment(p, actual)), error=sqrt(e2),
                nonlinear=sqrt(moment(p, nonlinear)), kl=kl, tv=tv,
                linearTV=.5*inner(p, list(map(abs, local))),
                maxProbabilityChange=max(abs(a-b) for a,b in zip(p,q)),
                tangentRaw=sqrt(moment(p, tangent)), tangentShift=shift, scoreShift=center,
                scoreRaw=sqrt(moment(p, ds)), scoreCentered=sqrt(moment(p, [d-center for d in ds])),
                hidden=sqrt(h2), readout=sqrt(v2), cross=cross, greedy=[top, top2],
                sameDraw=[chosen, chosen2], tangentError=err, logError=log_err, parts=parts,
                worstAction=dict(index=j, p=p[j], q=q[j], linear=local[j],
                                 actual=actual[j], error=error[j]))


def ratio(a, b):
    return a/b if b else None


def profile(cap, records, step, model):
    obs = [r['fisher'][step] for r in records]
    count = sum(r['k'] for r in records)
    means = {k: cap.mean([o[k] for o in obs]) for k in ('raw', 'common', 'trace', 'hidden', 'readout')}
    by_unit = []
    for j in range(8):
        units = [o['units'][j] for o in obs]
        values = {k: cap.mean([u[k] for u in units]) for k in ('hidden', 'readout', 'trace')}
        by_unit.append(dict(unit=j, **values, share=ratio(values['trace'], means['trace']),
                            readoutWeight=model['theta'][56+j],
                            saturatedFraction=sum(u['saturated'] for u in units)/count))
    check(fsum(u['trace'] for u in by_unit), means['trace'], 'unit conservation')
    return dict(mean=means, traceFraction=ratio(means['trace'], means['raw']),
                byRequest=cap.stats(o['trace'] for o in obs), byUnit=by_unit,
                zeroTrace=sum(o['trace'] == 0 for o in obs),
                maxTraceCounter=max(records, key=lambda r: r['fisher'][step]['trace'])['counter'],
                maxCenterError=max(o['zeroError'] for o in obs),
                maxVarianceError=max(o['varianceError'] for o in obs))


def direction(cap, records, delta, old):
    obs = [r['change'] for r in records]
    rms = {k: cap.rms([o[k] for o in obs])
           for k in ('local', 'actual', 'error', 'nonlinear', 'kl', 'tangentRaw', 'tangentShift',
                     'scoreRaw', 'scoreShift', 'scoreCentered', 'hidden', 'readout')}
    dist = {k: cap.stats(o[k] for o in obs)
            for k in ('local', 'actual', 'error', 'tv', 'linearTV', 'kl', 'maxProbabilityChange')}
    changes = {k: [r['counter'] for r in records if r['change'][k][0] != r['change'][k][1]]
               for k in ('greedy', 'sameDraw')}
    norm = sqrt(inner(delta, delta))
    per_unit = []
    for j in range(8):
        parts = [o['parts'][j] for o in obs]
        h, v = (cap.mean([x[k] for x in parts]) for k in ('hidden', 'readout'))
        per_unit.append(dict(unit=j, rms=sqrt(cap.mean([x['meanSquare'] for x in parts])),
                             hiddenProjection=h, readoutProjection=v,
                             signedShare=ratio(h+v, rms['local']**2)))
    # One vote per request. Compute the contribution of the largest few squared errors.
    errors = sorted((o['error']**2 for o in obs), reverse=True)
    by = {name: max(records, key=lambda r: r['change'][name])
          for name in ('error', 'tv', 'actual', 'local')}
    by['absoluteActionError'] = max(records, key=lambda r: abs(r['change']['worstAction']['error']))
    nonzero = [r for r in records if r['change']['actual']]
    if nonzero:
        by['relativeError'] = max(nonzero, key=lambda r: r['change']['error']/r['change']['actual'])
    return dict(fromStep=169, toStep=219, deltaNorm=norm,
                hiddenDeltaNorm=sqrt(inner(delta[:56], delta[:56])),
                readoutDeltaNorm=sqrt(inner(delta[56:], delta[56:])),
                rms=rms, meanCrossTerm=cap.mean([o['cross'] for o in obs]), byUnit=per_unit,
                commonTangentShare=ratio(rms['tangentShift']**2, rms['tangentRaw']**2),
                commonScoreShare=ratio(rms['scoreShift']**2, rms['scoreRaw']**2),
                localPerUnitNorm=ratio(rms['local'], norm),
                projectedTraceShare=ratio(rms['local']**2, norm**2*old['mean']['trace']),
                relativeRMSError=ratio(rms['error'], rms['actual']),
                largestFiveErrorShare=ratio(fsum(errors[:5]), fsum(errors)),
                byRequest=dist, changedCounters=changes,
                maxTangentError=max(o['tangentError'] for o in obs),
                maxLogIdentityError=max(o['logError'] for o in obs),
                extremes={k: dict(counter=r['counter'], k=r['k'],
                                  **{a:b for a,b in r['change'].items() if a != 'parts'}) for k,r in by.items()})


def report(include_rows=False):
    cap, bank, models, pins = sources()
    left, right = models[169]['theta'], models[219]['theta']
    delta = [b-a for a, b in zip(left, right)]
    rows = []
    for _, counter, x, u in bank:
        aug = [list(row)+[1.] for row in x]
        info, endpoint = {}, {}
        try:
            for step, model in models.items():
                info[str(step)], endpoint[step] = forward(cap, model, x, u, aug)
            diff = change(endpoint[169], endpoint[219], aug, left[56:], delta)
        except ValueError as exc:
            raise ValueError(f'counter {counter}: {exc}') from exc
        rows.append(dict(counter=counter, k=len(x), fisher=info, change=diff))
    fisher = {str(step): profile(cap, rows, str(step), m) for step, m in models.items()}
    output = dict(schema='fixed-request-leverage/1', scope='SIGNED_TRAINING_BANK_ONLY',
                  sources=pins, tolerance=TOL, fisher=fisher,
                  direction=direction(cap, rows, delta, fisher['169']))
    if include_rows:
        output['requests'] = rows
    return output


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--tickets', action='store_true', help='include 624 request summaries on stdout')
    print(json.dumps(report(cli.parse_args().tickets), sort_keys=True, separators=(',', ':'), allow_nan=False))
