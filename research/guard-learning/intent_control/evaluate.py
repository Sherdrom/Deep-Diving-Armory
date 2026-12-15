"""Frozen inference, including a hidden-state reset diagnostic on identical observations."""
import argparse
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from intent.assess import metrics
from intent.model import check, dump, forward, load, parse, sha
from intent_control.learn import TARGET, examples, parent, reload, stream

MANIFEST = '4fe4d5dc246abf5ec2724f591d84e12f10eac6410039909323c5ce1979f984a7'
FITTED = 'ffc20e95d7fc41144b75d4430b79dad972ed26b7ccadb2f14b344a2b8cd38304'
MODEL = '9372d4033351a26eefe71ac5321f67d4c0d6ffabf4a20c443b956750a45d3c3f'


def report(model, raw, games, prior):
    rows = list(stream(model, games))
    unshifted = list(stream(raw, games))
    check(len(rows) == len(unshifted), 'different opportunities')
    index = {g.key:g for g in games}
    for row, old in zip(rows, unshifted):
        check(dict(row, score=old['score']) == old, 'different samples')
        x = index[row['game']].sequences[row['seat']][row['call']-1].x
        row['reset'] = forward(model, x).logits[TARGET]
        row['raw'] = old['score']
    eligible = [r for r in rows if r['y'] is not None]
    def count(pred):
        subset = [r for r in rows if (r['score'] >= 0.) == pred]
        return dict(n=len(subset), games=len({r['game'] for r in subset}),
                    expired=sum(r['y'] == 1 for r in subset), arrived=sum(r['y'] == 0 for r in subset),
                    censored=sum(r['y'] is None for r in subset))
    pos = [r['raw'] for r in eligible if r['y']]
    neg = [r['raw'] for r in eligible if not r['y']]
    auc = (math.fsum((p>n)+.5*(p==n) for p in pos for n in neg)/(len(pos)*len(neg))
           if pos and neg else None)
    result = dict(games=len(games), opportunities=len(rows), observed=len(eligible),
                  resetChanges=sum((r['reset']>=0.) != (r['score']>=0.) for r in rows),
                  keep=count(False), reconsider=count(True), auc=auc,
                  unshifted=metrics([(r['y'], r['raw']) for r in eligible]),
                  prior=metrics([(r['y'], prior) for r in eligible]))
    return result, rows


def evaluate(root, data, fit):
    train = examples(root, data, MANIFEST, 'train')
    model = reload(fit, train, MANIFEST, FITTED)
    check(sha(dump(model)) == MODEL, 'wrong inference copy')
    receipt = parse((fit/'fit.json').read_bytes())
    raw = load((fit/'raw.json').read_bytes(), receipt['raw'])
    info = receipt['support']
    prior = math.log(info['expired']/info['arrived'])
    table, output = {}, []
    for split in ('train','validation','replay-only'):
        games = train if split == 'train' else examples(root, data, MANIFEST, split)
        table[split], rows = report(model, raw, games, prior)
        output.extend(dict(split=split, **r) for r in rows)
    predictions = b''.join(map(dump,output))
    return dict(model=MODEL, predictions=sha(predictions), splits=table), predictions


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('archive', type=Path)
    p.add_argument('run', type=Path)
    args = p.parse_args()
    with parent(args.archive) as (root, _):
        report_data, predictions = evaluate(root, args.run/'opportunities', args.run/'fit')
    with (args.run/'predictions.jsonl').open('xb') as f:
        f.write(predictions)
    with (args.run/'scores.json').open('xb') as f:
        f.write(dump(report_data))
    print(dump(report_data).decode())
