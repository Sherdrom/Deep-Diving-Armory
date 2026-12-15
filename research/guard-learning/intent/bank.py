"""Projection of the signed, chronological 100-game development bank into personal sequences."""
from pathlib import Path
from typing import NamedTuple

from .model import check, parse, sha
from .optimize import Sample
from .perception import History, Observation, Outcome, SEATS

PUBLICATION = 'd16036959e45b8dff9cd570c904ad2f9548f252bb48d28e99abd2f2ed1f4efe0'
PROOF = 'f9513a652a0abe31ce7f8f578ae205beafd5ea3f14e9bad51fd79e075a6abed5'


class Game(NamedTuple):
    key: str
    wave: int
    sequences: dict
    calls: list


def project(key, wave, rows):
    """Construct feature vectors before interpreting the corresponding return fields."""
    histories = {seat: History() for seat in SEATS}
    sequences = {seat: [] for seat in SEATS}
    calls = []
    frame = -1
    for row in rows:
        check(set(row) == set(Observation._fields + Outcome._fields), 'event columns')
        obs = Observation(*(row[k] for k in Observation._fields))
        check(obs.game == key and obs.seat in SEATS and obs.frame >= frame, 'event identity or order')
        frame = obs.frame
        history = histories[obs.seat]
        x = history.enter(obs)
        outcome = Outcome(*(row[k] for k in Outcome._fields))
        histories[obs.seat] = history.complete(obs, outcome)
        seq = sequences[obs.seat]
        if seq:
            seq[-1].labels['move'] = int(obs.origin != history.room)
        seq.append(Sample(x, dict(renew=int(outcome.ranked))))
        calls.append((obs, outcome))
    return Game(key, wave, sequences, calls)


def read(folder, manifest_sha, split):
    if isinstance(folder, str):
        folder = Path(folder)
    raw = (folder / 'manifest.json').read_bytes()
    check(sha(raw) == manifest_sha and split in ('train', 'validation', 'all'), 'manifest digest or split')
    manifest = parse(raw)
    source = manifest['source']
    check(manifest['schema'] == 'intent-data/1' and source['publicationSHA256'] == PUBLICATION
          and source['sha256'] == PROOF and source['firstBatch'] == 299 and source['lastBatch'] == 348,
          'historical source')
    data = (folder / 'events.jsonl').read_bytes()
    lines = data.splitlines()
    check(manifest['events'] == dict(file='events.jsonl', rows=len(lines), sha256=sha(data)), 'stream digest')
    entries = manifest['games']
    check(len(entries) == 100 and len({entry['game'] for entry in entries}) == 100, 'game census')
    result = []
    offset = 0
    for i, meta in enumerate(entries):
        wave, label = i // 4 + 1, 'train' if i < 80 else 'validation'
        check((meta['wave'], meta['slot'], meta['index'], meta['batch'], meta['split'], meta['firstLine'])
              == (wave, 'ab'[(i//2) % 2], i % 2, 297+2*wave+i%2, label, offset+1), 'chronology')
        size = meta['rows']
        check(type(size) is int and 0 <= size <= len(lines)-offset, 'record length')
        if split in ('all', label):
            game = project(meta['game'], wave, (parse(line) for line in lines[offset:offset+size]))
            check(meta['seats'] == {s: len(seq) for s, seq in game.sequences.items()}, 'role census')
            bounds = [game.calls[j][0].frame for j in (0, -1)] if size else None
            check(meta['frameRange'] == bounds, 'frame range')
            result.append(game)
        offset += size
    check(offset == len(lines), 'unassigned events')
    return result


def flatten(games):
    return [seq for game in games for seq in game.sequences.values()]


def rates(games):
    samples = [s for seq in flatten(games) for s in seq]
    result = {}
    for name in ('move', 'renew'):
        labels = [s.labels[name] for s in samples if name in s.labels]
        result[name] = dict(positive=sum(labels), total=len(labels))
    return result
