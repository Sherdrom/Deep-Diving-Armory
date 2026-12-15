"""Read-only next-call prediction check on the five later historical waves."""
import argparse
import math
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = 'intent'

from .bank import rates, read
from .model import check, dump, forward, load, sha, sigmoid
from .optimize import bce
from .session import Access, LEGACY, RENEW, Session


def metrics(pairs):
    if not pairs:
        return dict(n=0)
    n = len(pairs)
    pos = sum(y for y, _ in pairs)
    predicted = sum(v >= 0. for _, v in pairs)
    tp = sum(y for y, v in pairs if v >= 0.)
    return dict(n=n, positive=pos, meanProbability=math.fsum(sigmoid(v) for _, v in pairs)/n,
                brier=math.fsum((y - sigmoid(v))**2 for y, v in pairs)/n,
                nll=math.fsum(bce(v, y) for y, v in pairs)/n, tp=tp,
                fn=pos-tp, fp=predicted-tp, tn=n-pos-predicted+tp)


def rate_logit(counts):
    return math.log(counts['positive'] / (counts['total'] - counts['positive']))


def report(items, prior):
    result = dict(model=metrics([(r['y'], r['v']) for r in items]),
                  zeroHidden=metrics([(r['y'], r['v0']) for r in items]),
                  trainingRate=metrics([(r['y'], prior) for r in items]))
    return result


def collect(games, model):
    heads = dict(move=[], renew=[])
    trace = []
    for game in games:
        session = Session(game.key, model)
        # Requests remain in original order. Read the current return only after prediction.
        for obs, result in game.calls:
            ticket = session.begin(obs)
            check(session.action(ticket, Access(True, True)) == LEGACY, 'shadow changed task')
            x = ticket.x
            scores = dict(ticket.scores)
            no_recurrence = forward(model, x).logits
            sample = game.sequences[obs.seat][obs.call-1]
            check(sample.x == x, 'training/serving features')
            state = 'noGoal' if not x[2] else ('atGoal' if x[3] else 'enRoute')
            # Deterministic diagnostic approximation; the native deadline itself is not observed.
            rule = state != 'enRoute' or (x[5] == 1. and x[6] == 1.)
            session.complete(ticket, result)
            for key, y in sample.labels.items():
                heads[key].append(dict(game=game.key, seat=obs.seat, state=state, y=y,
                                       v=scores[key], v0=no_recurrence[key], rule=rule))
            trace.append(dump([game.key, obs.seat, obs.call, ticket.scores]))
        session.end()
    return heads, sha(b''.join(trace))


def summarize(train_counts, games, model):
    heads, trace = collect(games, model)
    result = dict(trace=trace, games=len(games), eligibleForPromotion=False)
    for name, rows in heads.items():
        prior = rate_logit(train_counts[name])
        totals = report(rows, prior)
        totals['byState'] = {state: report([r for r in rows if r['state'] == state], prior)
                             for state in ('noGoal', 'atGoal', 'enRoute')}
        totals['byGame'] = [dict(game=g.key, **report([r for r in rows if r['game'] == g.key], prior))
                            for g in games]
        result[name] = totals
    ranks = heads[RENEW]
    mistakes = sum(row['rule'] != row['y'] for row in ranks)
    result['simpleRule'] = dict(mistakes=mistakes, brier=mistakes/len(ranks),
                                fp=sum(r['rule'] and not r['y'] for r in ranks),
                                fn=sum(not r['rule'] and r['y'] for r in ranks))
    return result


def evaluate(train_counts, games, model):
    check(len(games) == 20 and all(g.wave == 21 + i//4 for i, g in enumerate(games)), 'validation waves')
    return summarize(train_counts, games, model)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('data')
    parser.add_argument('manifest_sha')
    parser.add_argument('model', type=Path)
    parser.add_argument('model_sha')
    args = parser.parse_args()
    model = load(args.model.read_bytes(), args.model_sha)
    counts = rates(read(args.data, args.manifest_sha, 'train'))
    scores = evaluate(counts, read(args.data, args.manifest_sha, 'validation'), model)
    print(dump(dict(schema='intent-score/1', model=args.model_sha, manifest=args.manifest_sha,
                    **scores)).decode(), end='')


if __name__ == '__main__':
    main()
