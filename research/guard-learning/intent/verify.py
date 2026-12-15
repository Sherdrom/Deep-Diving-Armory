"""Verify a pinned offline bundle. Use only the local reader and in-memory ZIP paths."""
import argparse
import io
from pathlib import Path
import sys
import zipfile

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = 'intent'

from . import assess, check_stall, crosscheck, fit, transfer
from .bank import rates, read
from .fit_stall import PLAN as STALL_PLAN
from .model import check, dump, parse, sha
from .transfer import FROZEN, ORIGINAL

TRANSFER = '21a8780a8536060e7b27cf7b2d02240c7280b82fcbc0b2e30269d478ce3d3bbf'
SANDBOX = 'b63dfc64c66d05abfbdd9b89fc952f8f8079ca887fa83fa87938d28e05c2b73c'


def training(root, counts):
    base = root/'fit'
    raw = (base/'steps.jsonl').read_bytes()
    log = list(map(parse, raw.splitlines()))
    model = None
    check(len(log) == 160, 'training length')
    for epoch in range(1, 9):
        chunk = log[(epoch-1)*20:epoch*20]
        check(sorted((row['epoch'], row['wave']) for row in chunk) ==
              [(epoch, wave) for wave in range(1, 21)], 'training coverage')
        check(all(sum(row['support'][k] for row in chunk) == v['total']
                  for k, v in counts.items()), 'training support')
    for epoch in (4, 8):
        state = (base/f'state-{epoch}.json').read_bytes()
        blob = (base/f'model-{epoch}.json').read_bytes()
        model, _, number = fit.resume(state, blob, sha(state), ORIGINAL)
        check(epoch == number and sha(blob) == log[20*epoch-1]['model'], 'checkpoint step')
    check(sha(blob) == FROZEN and (base/'fit.json').read_bytes() == dump(dict(
        schema='intent-fit/1', manifest=ORIGINAL, split='train', train=counts, games=80,
        plan=fit.PLAN, contract=fit.PLAN_SHA, fromEpoch=0, updates=len(log),
        log=sha(raw), model=FROZEN, state=sha(state))), 'training metadata')
    check((root/'resumed'/'steps.jsonl').read_bytes() == b''.join(map(dump, log[80:])),
          'restored trace')
    for name in ('model-8.json', 'state-8.json'):
        check((root/'resumed'/name).read_bytes() == (base/name).read_bytes(), 'restored checkpoint')
    return model


def replay(root):
    check(sha((root/'source/intent/PLAN.md').read_bytes()) == fit.PLAN_SHA and
          sha((root/'source/intent/STALL.md').read_bytes()) == STALL_PLAN, 'plan')
    games = read(root/'data', ORIGINAL, 'all')
    counts = rates(games[:80])
    model = training(root, counts)
    scores = assess.evaluate(counts, games[80:], model)
    check((root/'scores.json').read_bytes() == dump(dict(
        schema='intent-score/1', model=FROZEN, manifest=ORIGINAL, **scores)), 'temporal result')
    other = transfer.replay_bank(root/'transfer', TRANSFER)
    delayed = transfer.assess(root/'data', root/'transfer', TRANSFER, model)
    check((root/'replay.json').read_bytes() == dump(delayed), 'layout result')
    parent = root/'fit/model-8.json'
    quad = check_stall.quad_bank(root/'quad')
    check(len(set(g.key for g in games+other+quad)) == 236, 'overlapping game keys')
    expanded, _ = check_stall.checked_branch(parent, root/'stall')
    report = check_stall.evaluate(parent, root/'stall', root/'quad')
    check((root/'quad-report.json').read_bytes() == dump(report), 'frozen extension result')
    checks = []
    for name, bank, data, weights in [('main', games, ORIGINAL, model),
                                      ('replay', other, TRANSFER, model),
                                      ('quad', quad, check_stall.QUAD, expanded)]:
        stream = (root/f'{name}-port.jsonl').read_bytes()
        proof = crosscheck.compare(bank, weights, iter(stream.splitlines()))
        check((root/f'{name}-cross.json').read_bytes() == dump(dict(
            schema='intent-port-check/1', manifest=data, model=sha(dump(weights)),
            output=sha(stream), **proof)), 'port report '+name)
        checks.append(proof)
    check(sha((root/'sandbox.zip').read_bytes()) == SANDBOX, 'isolated branch archive')
    return dict(schema='intent-replay-check/1', model=FROZEN,
                games=sum(p['games'] for p in checks), calls=sum(p['rows'] for p in checks),
                starts=sum(p['roleStarts'] for p in checks),
                thresholds=sum(p['thresholds'] for p in checks),
                maxAbs={k:max(p['maxAbs'][k] for p in checks) for k in ('h','x','logits')},
                stallPassed=report['passed'], deployed=False)


def verify(raw, expected):
    check(sha(raw) == expected, 'archive digest')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = z.namelist()
        check(len(names) == len(set(names)) and 'SHA256SUMS' in names, 'members')
        sums = ''.join(f'{sha(z.read(name))}  {name}\n' for name in sorted(names)
                       if name != 'SHA256SUMS')
        check(z.read('SHA256SUMS') == sums.encode(), 'manifest')
        return replay(zipfile.Path(z))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('archive', type=Path)
    p.add_argument('sha256')
    args = p.parse_args()
    print(dump(verify(args.archive.read_bytes(), args.sha256)).decode(), end='')
