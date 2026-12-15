"""Additional read-only replay on a different development layout. Never enter the optimizer."""
import argparse
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = 'intent'

from .assess import summarize
from .bank import project, rates, read
from .model import ROUTE, check, dump, load, parse, sha

FROZEN = '8b16d16080d354834cb10cc9b8fffa353e7f7d11093eba863945cbf1894f3f95'
ORIGINAL = '1d9afb66a0dc6aa431e81604a5f0b7af33a73e216221bb34a778d88af4e56672'
OPENINGS = (210058, 210398, 210442, 211159, 211450, 211287)


def replay_bank(folder, pin):
    raw = (folder/'manifest.json').read_bytes()
    check(sha(raw) == pin, 'transfer manifest digest')
    manifest = parse(raw)
    check(manifest['schema'] == 'intent-transfer/1' and manifest['split'] == 'replay-only',
          'transfer input only')
    source = manifest['source']
    check(source['sha256'] == '59af987a085a073f3a327efd8a6566bdf9e840416982ff036b5280a246bb2177'
          and source['layout'] == 'deep_meet_on_the_battleground1'
          and source['step'] == 219 and source['policy']['model'] == ROUTE, 'transfer identity')
    entries = manifest['games']
    expected = {(seed, series, repeat) for seed in OPENINGS
                for series in ('wk17n', 'wk17l', 'wk17f') for repeat in (1, 2)}
    check(len(entries) == len({e['game'] for e in entries}) == 36 and
          {(e['opening'], e['series'], e['repeat']) for e in entries} == expected, 'layout games')
    return replay_games(folder, manifest)


def replay_games(folder, manifest):
    entries = manifest['games']
    data = (folder/'events.jsonl').read_bytes()
    rows = data.splitlines()
    check(manifest['events'] == dict(file='events.jsonl', sha256=sha(data), rows=len(rows)),
          'transfer event stream')
    games, offset = [], 0
    for e in entries:
        check(e['split'] == 'replay-only' and e['firstLine'] == offset+1, 'non-replay or wrong start')
        count = e['rows']
        check(type(count) is int and 0 <= count <= len(rows)-offset, 'invalid length')
        g = project(e['game'], None, (parse(line) for line in rows[offset:offset+count]))
        bounds = [g.calls[j][0].frame for j in (0,-1)] if count else None
        check(e['frameRange'] == bounds and e['seats'] == {s:len(seq) for s,seq in g.sequences.items()},
              'transfer roles or frames')
        games.append(g)
        offset += count
    check(offset == len(rows), 'trailing transfer input')
    return games


def assess(original, transfer, pin, model):
    check(sha(dump(model)) == FROZEN, 'frozen intent weight')
    train = read(original, ORIGINAL, 'train')
    rows = replay_bank(transfer, pin)
    check({g.key for g in train}.isdisjoint(g.key for g in rows), 'training collision')
    return dict(schema='intent-replay-only/1', manifest=pin, model=FROZEN,
                **summarize(rates(train), rows, model))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('original_data', type=Path)
    p.add_argument('transfer_data', type=Path)
    p.add_argument('transfer_sha')
    p.add_argument('model', type=Path)
    args = p.parse_args()
    frozen = load(args.model.read_bytes(), FROZEN)
    print(dump(assess(args.original_data, args.transfer_data, args.transfer_sha, frozen)).decode(), end='')
