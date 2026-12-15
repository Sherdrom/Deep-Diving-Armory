"""Train only on the first 20 historical waves. No native launcher or reward writeback."""
import argparse
from pathlib import Path
import random
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = 'intent'

from .bank import flatten, rates, read
from .model import check, dump, initialize, load, parse, sha, tensors
from .optimize import check_slots, train_batch

PLAN = dict(seed=20261215, losses=dict(renew=1., move=.35), rate=.01, waves=20, epochs=8)
PLAN_SHA = 'bc6c74d6ab7c5a40db86ef799b53168b4a1e15f25900ef156aec9234c9de7240'


def checkpoint(data_sha, model, slots, epoch):
    return dict(schema='intent-checkpoint/1', plan=PLAN, contract=PLAN_SHA, data=data_sha,
                model=sha(dump(model)), epoch=epoch, slots=slots)


def resume(state_bytes, model_bytes, state_sha, data_sha):
    check(sha(state_bytes) == state_sha, 'checkpoint digest')
    state = parse(state_bytes)
    model = load(model_bytes, state['model'])
    epoch, slots = state['epoch'], state['slots']
    check(type(epoch) is int and 1 <= epoch <= PLAN['epochs'] and
          set(model['heads']) == set(PLAN['losses']) and set(slots) == set(tensors(model))
          and dump(checkpoint(data_sha, model, slots, epoch)) == state_bytes, 'checkpoint binding')
    check_slots(model, slots)
    check(all(s['step'] == epoch * PLAN['waves'] for s in slots.values()), 'optimizer step')
    return model, slots, epoch


def fit(games, data_sha, out, restored=None):
    check(len(games) == 80 and all(g.wave == i//4+1 for i, g in enumerate(games)), 'training waves only')
    batches = [flatten(games[i:i+4]) for i in range(0, 80, 4)]
    model, slots, start = restored if restored else (initialize(PLAN['seed']), {}, 0)
    check(start < PLAN['epochs'], 'already complete')
    out.mkdir(mode=0o700)
    log = []
    for epoch in range(start+1, PLAN['epochs']+1):
        order = list(range(len(batches)))
        random.Random(PLAN['seed'] + epoch).shuffle(order)
        for i in order:
            record = train_batch(model, slots, batches[i], PLAN['losses'], rate=PLAN['rate'])
            check(set(record['updated']) == set(tensors(model)), 'unexpected empty training wave')
            log.append(dict(epoch=epoch, wave=i+1, model=sha(dump(model)), **record))
        if epoch in (PLAN['epochs']//2, PLAN['epochs']):
            state = checkpoint(data_sha, model, slots, epoch)
            (out / f'state-{epoch}.json').write_bytes(dump(state))
            (out / f'model-{epoch}.json').write_bytes(dump(model))
        print(f"epoch {epoch}  {sha(dump(model))[:12]}", flush=True)
    steps = b''.join(dump(row) for row in log)
    (out / 'steps.jsonl').write_bytes(steps)
    summary = dict(schema='intent-fit/1', manifest=data_sha, split='train', train=rates(games),
                   games=len(games), plan=PLAN, contract=PLAN_SHA, fromEpoch=start, updates=len(log),
                   log=sha(steps), model=sha(dump(model)), state=sha(dump(state)))
    (out / 'fit.json').write_bytes(dump(summary))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('data', type=Path)
    parser.add_argument('manifest_sha')
    parser.add_argument('out', type=Path)
    parser.add_argument('--resume', type=Path, metavar='EPOCH4_DIR')
    parser.add_argument('--state-sha')
    args = parser.parse_args()
    check(sha(Path(__file__).with_name('PLAN.md').read_bytes()) == PLAN_SHA, 'experiment plan')
    check(bool(args.resume) == bool(args.state_sha), 'resume needs both flags')
    path = args.out.resolve()
    check(Path(__file__).resolve().parents[3] not in (path, *path.parents), 'use an external output directory')
    restored = None
    if args.resume:
        restored = resume((args.resume / 'state-4.json').read_bytes(),
                          (args.resume / 'model-4.json').read_bytes(), args.state_sha, args.manifest_sha)
    games = read(args.data, args.manifest_sha, 'train')
    print(dump(fit(games, args.manifest_sha, path, restored)).decode(), end='')


if __name__ == '__main__':
    main()
