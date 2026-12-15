"""Join pre-call histories to a signed label table. No simulator or native dispatch."""
from contextlib import contextmanager
from pathlib import Path
import sys
import zipfile

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from intent.bank import read
from intent.model import check, load, parse, sha
from intent.transfer import FROZEN, ORIGINAL, replay_bank

PARENT = 'fd2cc4035cc966aca6ecd128691c1817d3249514d0f46534f81bbf7727a9f36f'
REPLAY = '21a8780a8536060e7b27cf7b2d02240c7280b82fcbc0b2e30269d478ce3d3bbf'
PLAN = '37ebd18bda349dcc8c9986ae11cd73e471befdbc7d74b808a25eeb4c09341a04'
TARGET = 'reconsider'


@contextmanager
def parent(path):
    check(sha(Path(__file__).with_name('PLAN.md').read_bytes()) == PLAN, 'protocol drift')
    with path.open('rb') as handle:
        check(sha(handle.read()) == PARENT, 'high-level parent archive')
        handle.seek(0)
        with zipfile.ZipFile(handle) as z:
            root = zipfile.Path(z)
            yield root, load((root / 'fit/model-8.json').read_bytes(), FROZEN)


def label(row):
    y = {('completed', 'entered'): 0, ('failed', 'native_deadline'): 1}.get(
        (row['outcome'], row['reason']))
    check(row['label'] is None if y is None else type(row['label']) is int and row['label'] == y,
          'closure is not a label')
    return y


def annotate(game, meta, rows):
    """Addresses are never features. The original immutable tuples have already been projected."""
    check(meta['eventRows'] == len(game.calls) and meta['game'] == game.key, 'different source game')
    offsets = {}
    for i, (obs, outcome) in enumerate(game.calls, meta['eventFirstLine']):
        offsets[obs.seat, obs.call] = (i, obs, outcome)
    used = set()
    for r in rows:
        seat, call = r['seat'], r['call']
        key = (seat, r['seq'])
        start, origin, old = offsets[seat, r['rankCall']]
        end, now, cached = offsets[seat, call]
        check(meta['split'] == r['split'] and r['bank'] == meta['bank']
              and all(r[k] == v for k, v in now._asdict().items())
              and start == r['rankEventLine'] and end == r['eventLine']
              and start < end and key not in used and now.origin > 0
              and old.ranked and not cached.ranked and r['goal'] == old.goal == cached.goal
              and r['goal'] > 0 and now.origin != r['goal']
              and origin.frame == r['start'] <= r['issued'] <= now.frame
              and now.frame - origin.frame >= 60
              and (r['end'] is None or now.frame <= r['end']), 'opportunity identity')
        used.add(key)
        sequence = game.sequences[seat]
        check(not any(s.labels['renew'] for s in sequence[r['rankCall']:call-1]),
              'superseded goal')
        sample = sequence[call-1]
        check(TARGET not in sample.labels, 'duplicate label')
        sample.labels[TARGET] = label(r)


def examples(root, folder, manifest_sha, split):
    raw = (folder / 'manifest.json').read_bytes()
    check(sha(raw) == manifest_sha, 'opportunity digest')
    m = parse(raw)
    check(m['schema'] == 'intent-opportunities/1' and m['minAgeFrames'] == 60
          and m['source']['sha256'] == PARENT and len(m['games']) == 136, 'source or opportunity rule')
    payload = (folder / 'opportunities.jsonl').read_bytes()
    lines = payload.splitlines()
    check(m['opportunities'] == dict(file='opportunities.jsonl', sha256=sha(payload), rows=len(lines)),
          'opportunity stream')
    if split == 'replay-only':
        games = replay_bank(root/'transfer', REPLAY)
    else:
        check(split in ('train', 'validation'), 'split')
        games = read(root/'data', ORIGINAL, split)
    pos = n = 0
    for i, item in enumerate(m['games']):
        expected = 'train' if i < 80 else 'validation' if i < 100 else 'replay-only'
        size = item['rows']
        check(item['firstLine'] == pos+1 and item['split'] == expected
              and type(size) is int and 0 <= size <= len(lines)-pos, 'game offset or partition')
        if expected == split:
            annotate(games[n], item, (parse(line) for line in lines[pos:pos+size]))
            n += 1
        pos += size
    check(pos == len(lines) and n == len(games), 'unclaimed data')
    return games
