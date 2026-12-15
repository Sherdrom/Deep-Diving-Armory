"""Compare frozen route scores on a fixed set of development requests. No gameplay."""
import argparse
from contextlib import contextmanager
from math import exp, fsum, tanh
from pathlib import Path
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from summary import (WAVE1, anchor, checkpoint, decode, dot, encoded, file_hash,
                     key, request_gradient, require, same, sha, subset)
from verify_run import LIB, read

REFERENCE = ('resident-continuous-20261215-9a5d888937a1.zip',
             '85c57a1d2c7a342793cdd58679abc516bcc2e8c683be47a3c0a9b3daf1d73760')
FIRST = ('resident-wave-0144-1b251fe8e9089904.zip', WAVE1)


@contextmanager
def archive(name, pin):
    p = LIB/name
    require(p.parent == LIB and not p.is_symlink(), 'archive path')
    with p.open('rb') as f:
        require(file_hash(f) == pin, 'archive digest')
        f.seek(0)
        with zipfile.ZipFile(f) as z:
            require(len(set(z.namelist())) == len(z.namelist()), 'duplicate entry')
            yield z


def published(name, pin):
    """Load a real *published* head, never an abandoned in-wave checkpoint."""
    require(Path(name).name == name and name.startswith('resident-finished-'), 'publication')
    doc = read(LIB/name, pin)
    subset(doc, 'published', schema='resident-finished/1', status='PASS')
    with archive(doc['archive']['file'], doc['archive']['sha256']) as z:
        raw = z.read('evidence/receipt.json')
        require(sha(raw) == doc['receipt'], 'receipt')
        receipt = decode(raw)
        subset(receipt, 'receipt', status='PASS_RESIDENT_TRAINING',
               authorization=doc['authorization'], request=doc['request'])
        cp = decode(z.read(doc['member']))
    checkpoint(cp)
    same(anchor(cp), doc['head'], 'checkpoint')
    same(receipt['training']['parent'], doc['head'], 'receipt head')
    return cp


def bank():
    """A fixed bank of 624 real observations, all from training, without rewards."""
    with archive(*FIRST) as z:
        start = decode(z.read('evidence/run/pending/fork.json'))
    checkpoint(start)
    require(start['step'] == 23, 'start')
    with archive(*REFERENCE) as z:
        ref = decode(z.read('clearance.json'))
        end = decode(z.read('state.json'))
        plan = decode(z.read('plan.json'))
    checkpoint(end)
    subset(ref, 'reference', status='MATCH', plan=key(plan))
    require(end['step'] == 79 and key(end) == ref['final']['state'], 'reference end')
    previous = plan['parent']['state']
    checkpoints = [start]
    requests, games = [], set()
    for a in ref['archives']:
        with archive(a['name'], a['sha256']) as z:
            cp = decode(z.read('evidence/run/pending/fork.json'))
            require(key(cp) == previous, 'parent changed')
            if not requests:
                checkpoints.append(cp)
            for i in range(2):
                checkpoint(cp)
                for slot, worker in enumerate('ab'):
                    path = f'evidence/run/output/{worker}/decision{i}.json'
                    ep = decode(z.read(path))['episodeData']
                    subset(ep, 'episode', slot=slot, start=cp['cursor'], model=cp['policy'])
                    require(ep['game'] not in games, 'duplicate game')
                    games.add(ep['game'])
                    for j, q in enumerate(ep['requests']):
                        counter = cp['cursor'] + 2*j + slot
                        request_gradient(cp['model'], q, counter)  # independently check old scores, draw and choice
                        require(len(q['rows']) > 1, 'fixed bank expects multi-choice')
                        requests.append((ep['game'], counter, q['rows'], q['draw']))
                child_name, = [p for p in z.namelist() if p.endswith(f'/batch-{i+1:05d}/child.json')]
                nxt = decode(z.read(child_name))
                require(nxt['previous'] == key(cp) and nxt['step'] == cp['step']+1, 'child chain')
                previous, cp = key(nxt), nxt
    require(key(end) == previous and len(games) == 24 and len(requests) == 624 and
            len({q[1] for q in requests}) == 624, 'bank coverage')
    return requests, checkpoints + [end]


def score(model, rows, u):
    """Use exactly the original order for the first-maximum and cumulative draw."""
    w = model['theta']
    scores = []
    for row in rows:
        hidden = [tanh(dot(w[j:j+6], row) + w[j+6]) for j in range(0, 56, 7)]
        scores.append(dot(model['base'], row) + dot(w[56:], hidden))
    peak = max(scores)
    mass = [exp(s - peak) for s in scores]
    total = fsum(mass)
    probs = [v/total for v in mass]
    selected = next((j for j in range(len(probs)) if u < fsum(probs[:j+1])), len(probs)-1)
    return scores.index(peak), selected, probs


def compare(rows, left, right):
    require(len(left) == len(right) == len(rows) > 0, 'comparison domain')
    first, draws, distances = [], [], []
    for (game, counter, x, _), (la, li, lp), (ra, ri, rp) in zip(rows, left, right):
        require(len(lp) == len(rp) == len(x), 'candidate alignment')
        if la != ra:
            first.append((game, counter))
        if li != ri:
            draws.append((game, counter))
        distances.append(fsum(abs(p-q) for p, q in zip(lp, rp))/2)
    return dict(requests=len(rows), topChanged=len(first), sameDrawChanged=len(draws),
                topGames=len({g for g, _ in first}), drawGames=len({g for g, _ in draws}),
                meanTV=fsum(distances)/len(rows), maxTV=max(distances),
                topCounters=[c for _, c in first], drawCounters=[c for _, c in draws])


def sensitivity(model, rows):
    """Count near-limit activations per candidate, and within-call variation per unit."""
    w = model['theta']
    counts, spans, total = [0]*8, [[] for _ in range(8)], 0
    for _, _, options, _ in rows:
        total += len(options)
        for j in range(8):
            weights = w[7*j:7*j+7]
            values = [tanh(dot(weights[:-1], x) + weights[-1]) for x in options]
            counts[j] += sum(abs(x) > .99 for x in values)
            spans[j].append(max(values)-min(values))
    return dict(candidates=total, absAbove99=counts,
                meanWithinCallSpan=[fsum(v)/len(v) for v in spans])


def report(additional):
    rows, models = bank()
    models.extend(additional)
    steps = [cp['step'] for cp in models]
    require(steps == sorted(set(steps)), 'duplicate or out-of-order step')
    base = dict(models[0]['model'], theta=[0.]*64)
    preds = {'fixedSix': [score(base, x, u) for _, _, x, u in rows]}
    for cp in models:
        preds[str(cp['step'])] = [score(cp['model'], x, u) for _, _, x, u in rows]
    pairs = {}
    for i, j in zip(steps, steps[1:]):
        pairs[f'{i}/{j}'] = compare(rows, preds[str(i)], preds[str(j)])
    for j in steps:
        pairs[f'fixedSix/{j}'] = compare(rows, preds['fixedSix'], preds[str(j)])
    for i in [23, 79]:
        if i != steps[-1]:
            pairs[f'{i}/{steps[-1]}'] = compare(rows, preds[str(i)], preds[str(steps[-1])])
    return dict(scope='DEVELOPMENT_INPUTS_ONLY', modelHeads=[anchor(cp) for cp in models],
                inputs=key(rows), games=len({r[0] for r in rows}), requests=len(rows),
                candidates=sum(len(r[2]) for r in rows), comparisons=pairs,
                sensitivity={str(cp['step']): sensitivity(cp['model'], rows) for cp in models},
                meanMaxP={k: fsum(max(p) for _, _, p in v)/len(v) for k, v in preds.items()})


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--head', nargs=2, action='append', default=[], metavar=('FILE', 'SHA256'))
    args = cli.parse_args()
    sys.stdout.buffer.write(encoded(report([published(*h) for h in args.head])))
