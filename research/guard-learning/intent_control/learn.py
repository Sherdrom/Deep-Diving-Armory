"""One predetermined shared-GRU fine-tune. Only training examples reach the optimizer."""
import argparse
import math
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from intent.bank import flatten
from intent.model import ZERO, attach, check, dump, forward, load, parse, sha, tensors
from intent.optimize import check_slots, train_batch
from intent.transfer import FROZEN
from intent_control.examples import PARENT, PLAN, TARGET, examples, parent

LOSSES = {TARGET: 1., 'renew': .15, 'move': .15}
CONFIG = dict(losses=LOSSES, rate=.003, epochs=8, waves=20, games=80)


def stream(model, games):
    for game in games:
        state = {seat:ZERO for seat in game.sequences}
        for obs, _ in game.calls:
            sample = game.sequences[obs.seat][obs.call-1]
            # Neither the target nor the call's result goes into the network.
            step = forward(model, sample.x, state[obs.seat])
            state[obs.seat] = step.hidden
            if TARGET in sample.labels:
                yield dict(game=game.key, seat=obs.seat, call=obs.call, frame=obs.frame,
                           y=sample.labels[TARGET], score=step.logits[TARGET])


def check_train(games):
    check(len(games) == 80 and all(g.wave == i//4+1 for i, g in enumerate(games)), 'training waves')
    labels = [s.labels[TARGET] for seq in flatten(games) for s in seq if TARGET in s.labels]
    check(1 in labels and 0 in labels, 'requires observed arrivals and timeouts')
    return dict(arrived=labels.count(0), expired=labels.count(1), censored=labels.count(None))


def center(model, games):
    check_train(games)
    scores = [row['score'] for row in stream(model, games)]
    threshold = median(scores)
    check(math.isfinite(threshold) and min(scores) < threshold < max(scores), 'constant training output')
    model['heads'][TARGET][0][-1] -= threshold
    return threshold


def check_state(model, slots, log):
    check_slots(model, slots)
    check(set(slots) == set(tensors(model)) and len(log) == 160
          and log[-1]['model'] == sha(dump(model)), 'optimizer or raw checkpoint')
    for i, row in enumerate(log):
        check(row['epoch'] == i//20+1 and row['wave'] == i%20+1 and row['support']['renew'] > 0,
              'wrong chronology')
        check(set(row['updated']) == set(tensors(model)) - {k for k,n in row['support'].items() if not n},
              'update without supervision')
    for k in slots:
        check(slots[k]['step'] == sum(k in row['updated'] for row in log), 'optimizer clock')


def fit(model, games, manifest, out):
    support = check_train(games)
    check(sha(dump(model)) == FROZEN, 'parent model')
    attach(model, TARGET)
    batches = [flatten(games[i:i+4]) for i in range(0, 80, 4)]
    out.mkdir(mode=0o700)
    slots, log = {}, []
    for epoch in range(1, 9):
        for wave, batch in enumerate(batches, 1):
            step = train_batch(model, slots, batch, LOSSES, rate=CONFIG['rate'])
            log.append(dict(epoch=epoch, wave=wave, model=sha(dump(model)), **step))
        print('epoch', epoch, log[-1]['model'][:16], flush=True)
    check_state(model, slots, log)
    raw = dump(model)
    state = dump(dict(schema='raw-reconsider-checkpoint/1', parent=FROZEN, manifest=manifest,
                      plan=PLAN, settings=CONFIG, model=sha(raw), slots=slots))
    history = b''.join(dump(row) for row in log)
    # Center only the inference copy. Future continuation consumes raw.json and its matching moments.
    threshold = center(model, games)
    output = dump(model)
    proof = dict(schema='intent-decider/1', plan=PLAN, archive=PARENT, parent=FROZEN, manifest=manifest,
                 support=support, settings=CONFIG, updates=len(log), steps=sha(history), raw=sha(raw),
                 state=sha(state), median=threshold, model=sha(output))
    for name, data in [('raw.json',raw),('state.json',state),('steps.jsonl',history),
                       ('model.json',output),('fit.json',dump(proof))]:
        (out/name).write_bytes(data)
    return proof


def reload(folder, games, manifest, pin):
    raw, state, history, proof, model = [(folder/k).read_bytes() for k in (
        'raw.json', 'state.json', 'steps.jsonl', 'fit.json', 'model.json')]
    check(sha(proof) == pin, 'fit receipt')
    receipt = parse(proof)
    child = load(raw, receipt['raw'])
    slots = parse(state)['slots']
    check(state == dump(dict(schema='raw-reconsider-checkpoint/1', parent=FROZEN, manifest=manifest,
                             plan=PLAN, settings=CONFIG, model=sha(raw), slots=slots)), 'resume binding')
    check_state(child, slots, [parse(row) for row in history.splitlines()])
    check(proof == dump(dict(schema='intent-decider/1', plan=PLAN, archive=PARENT, parent=FROZEN,
                             manifest=manifest, support=check_train(games), settings=CONFIG, updates=160,
                             steps=sha(history), raw=sha(raw), state=sha(state), median=center(child,games),
                             model=sha(model))) and model == dump(child), 'training centering or chain')
    return load(model, receipt['model'])


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('archive', type=Path)
    p.add_argument('data', type=Path)
    p.add_argument('pin')
    p.add_argument('out', type=Path)
    args = p.parse_args()
    check(Path(__file__).resolve().parents[3] not in args.out.resolve().parents, 'external run only')
    with parent(args.archive) as (root, model):
        result = fit(model, examples(root, args.data, args.pin, 'train'), args.pin, args.out)
    print(dump(result).decode(), sha(dump(result)))
