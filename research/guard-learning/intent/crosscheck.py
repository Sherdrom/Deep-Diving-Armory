"""Check all host observations and logits. No game or optimizer is needed."""
import argparse
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = 'intent'

from .bank import read
from .model import check, dump, finite, load, parse, sha, sigmoid
from .session import Access, LEGACY, Session
from .stall import HEAD, THRESHOLD


def error(expected, actual):
    check(len(expected) == len(actual) and all(finite(v) for v in actual), 'output shape or value')
    return max(abs(a-b) for a, b in zip(expected, actual))


def compare(games, model, lines):
    total = 0
    worst = dict(x=0., h=0., logits=0.)
    split = [0, 0, 0]
    resets = 0
    heads = sorted(model['heads'])
    for game in games:
        session = Session(game.key, model)
        for obs, result in game.calls:
            total += 1
            row = parse(next(lines, b'{}'))
            check(type(row) is dict and set(row) == {'game', 'seat', 'frame', 'call', 'x', 'h', 'logits'}
                  and type(row['frame']) is type(row['call']) is int and
                  [row[k] for k in ('game', 'seat', 'frame', 'call')] == list(obs[:4]),
                  f'row {total} identity')
            decision = session.begin(obs)
            check(session.action(decision, Access(True, True)) == LEGACY, 'shadow must not take control')
            expected = dict(decision.scores)
            check(sorted(row['logits']) == heads, 'changed heads')
            dx = error(decision.x, row['x'])
            dh = error(decision.hidden, row['h'])
            dl = error([expected[k] for k in heads], [row['logits'][k] for k in heads])
            check(dx == 0. and max(dh, dl) <= 2e-12, f'row {total} forward error {dx} {dh} {dl}')
            check(all(trigger(k, expected[k]) == trigger(k, row['logits'][k]) for k in heads),
                  f'row {total} threshold disagreement')
            for key, value in (('x', dx), ('h', dh), ('logits', dl)):
                worst[key] = max(worst[key], value)
            if obs.call == 1:
                resets += 1
                check(not any(row['x']), 'role not reset')
            split[2 if game.wave is None else int(game.wave > 20)] += 1
            session.complete(decision, result)
        session.end()
    check(next(lines, None) is None, 'surplus host output')
    return dict(rows=total, games=len(games), roleStarts=resets, train=split[0], validation=split[1],
                replayOnly=split[2], thresholds=total*len(heads), maxAbs=worst)


def trigger(name, score):
    return sigmoid(score) >= THRESHOLD if name == HEAD else score >= 0.


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('data', type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--transfer', action='store_true')
    mode.add_argument('--quad', action='store_true')
    parser.add_argument('manifest_sha')
    parser.add_argument('model', type=Path)
    parser.add_argument('model_sha')
    parser.add_argument('output', type=Path, help='JSON lines from the C# driver')
    args = parser.parse_args()
    model = load(args.model.read_bytes(), args.model_sha)
    if args.transfer:
        from .transfer import replay_bank, FROZEN
        check(args.model_sha == FROZEN, 'transfer model')
        games = replay_bank(args.data, args.manifest_sha)
    elif args.quad:
        from .check_stall import QUAD, quad_bank
        check(args.manifest_sha == QUAD and HEAD in model['heads'], 'quad model or data')
        games = quad_bank(args.data)
    else:
        games = read(args.data, args.manifest_sha, 'all')
    raw = args.output.read_bytes()
    result = compare(games, model, iter(raw.splitlines()))
    print(dump(dict(schema='intent-port-check/1', manifest=args.manifest_sha, model=args.model_sha,
                    output=sha(raw), **result)).decode(), end='')


if __name__ == '__main__':
    main()
