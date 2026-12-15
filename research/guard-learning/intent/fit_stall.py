"""Train a separate one-row extension on 80 old development games. No original tensor is updated."""
import argparse
from collections import Counter
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = 'intent'

from .bank import read
from .head import Head
from .model import check, dump, load, sha
from .stall import HEAD, windows
from .transfer import FROZEN, ORIGINAL

PLAN = '36e40413fcf86377cfad302daed3ea8acd1701738e6861cb8c05f30ce31deab0'


def train(data, base, dest):
    check(sha(Path(__file__).with_name('STALL.md').read_bytes()) == PLAN, 'extension plan')
    check(Path(__file__).resolve().parents[3] not in (dest, *dest.parents), 'outside repository only')
    model = load(base.read_bytes(), FROZEN)
    games = read(data, ORIGINAL, 'train')
    batches = [[] for _ in range(20)]
    labels, status = [], Counter()
    for game in games:
        sequences, refs = windows(game)
        batches[game.wave-1].extend(sequences)
        status.update(w.status for w in refs)
        labels.extend(w.label for w in refs if w.label is not None)
    check(0 < sum(labels) < len(labels), 'no supervised contrast')
    branch = Head(model, HEAD)
    log, updates = [], 0
    dest.mkdir(mode=0o700)
    for epoch in range(1, 9):
        for i, batch in enumerate(batches):
            result = branch.train(batch)
            updates += int(bool(result['updated']))
            log.append(dump(dict(epoch=epoch, wave=i+1, digest=sha(branch.save()), **result)))
    added, full = branch.save(), branch.export()
    check(sha(dump(branch.detach())) == FROZEN and
          Head.restore(model, added, sha(added)).export() == full, 'detachment or reload')
    files = {'stall.json': added, 'expanded.json': full, 'log.jsonl': b''.join(log)}
    for name, blob in files.items():
        (dest/name).write_bytes(blob)
    evidence = dict(schema='intent-stall/1', base=FROZEN, data=ORIGINAL, plan=PLAN, games=len(games),
                    statuses=status, positive=sum(labels), total=len(labels),
                    steps=updates, skipped=len(log)-updates,
                    files={n: sha(b) for n, b in files.items()}, active=False)
    (dest/'fit.json').write_bytes(dump(evidence))
    return evidence


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('data', type=Path)
    p.add_argument('base', type=Path)
    p.add_argument('out', type=Path)
    args = p.parse_args()
    print(dump(train(args.data, args.base, args.out.resolve())).decode(), end='')
