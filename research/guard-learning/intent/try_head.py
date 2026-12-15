"""Exercise head-only learning and removal on four training waves, without changing the two-head run."""
import argparse
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = 'intent'

from .bank import read
from .head import Head
from .model import ZERO, check, dump, forward, load, sha
from .optimize import Sample

NAME = 'arrival'


def arrival_sequences(games):
    """Does the next observation reach the previously assigned, still outstanding room?"""
    sequences = []
    for game in games:
        for seat, seq in game.sequences.items():
            calls = [(obs, result) for obs, result in game.calls if obs.seat == seat]
            labelled = []
            for i, sample in enumerate(seq):
                labels = {}
                if sample.x[2] and not sample.x[3] and sample.x[8] and i+1 < len(seq):
                    labels[NAME] = int(calls[i+1][0].origin == calls[i-1][1].goal)
                labelled.append(Sample(sample.x, labels))
            sequences.append(labelled)
    return sequences


def demonstrate(parent, games):
    check(len(games) == 16 and all(g.wave == i//4+1 for i, g in enumerate(games)), 'first four waves only')
    head = Head(parent, NAME)
    batches = [arrival_sequences(games[i:i+4]) for i in range(0, 16, 4)]
    updates = []
    for i, batch in enumerate(batches):
        if i == 2:
            halfway = head.save()
            restored = Head.restore(parent, halfway, sha(halfway))
        result = head.train(batch)
        check(result['updated'] == [NAME], 'wrong update scope')
        updates.append(result['support'][NAME])
        if i >= 2:
            restored.train(batch)
            check(head.save() == restored.save(), 'head restart')
    raw = head.export()
    expanded = load(raw, sha(raw))
    changed = steps = 0
    for batch in batches:
        for seq in batch:
            old = new = ZERO
            for item in seq:
                a, b = forward(parent, item.x, old), forward(expanded, item.x, new)
                old, new = a.hidden, b.hidden
                check(old == new and all(b.logits[k] == v for k, v in a.logits.items()), 'parent output drift')
                steps += 1
                changed += int(b.logits[NAME] != 0.)
    check(changed and dump(head.detach()) == dump(parent), 'unload or inactive head')
    return dict(registered=NAME, parent=head.parent, augmented=sha(raw), extension=sha(head.save()),
                support=updates, steps=steps, nonzero=changed, originalLogitsChanged=0,
                hiddenChanged=0, resume='MATCH', detach='MATCH', control=False)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('data')
    p.add_argument('manifest_sha')
    p.add_argument('model', type=Path)
    p.add_argument('model_sha')
    args = p.parse_args()
    frozen = load(args.model.read_bytes(), args.model_sha)
    print(dump(demonstrate(frozen, read(args.data, args.manifest_sha, 'train')[:16])).decode(), end='')
