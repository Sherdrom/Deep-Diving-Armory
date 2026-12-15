"""Offline byte accounting. Always start from raw files, never from a live reader."""
import hashlib
import json

from contract import need, read, strict, encode


def rows(path):
    # One decoder per file. Object-pairs verification also applies to nested keys.
    decode = json.JSONDecoder(object_pairs_hook=strict).decode
    data = []
    with path.open('rb') as stream:
        for line in stream:
            need(line.endswith(b'\n'), 'incomplete line')
            data.append(decode(line.decode('utf-8')))
    need(data, 'empty tape')
    return data


PHASES = frozenset(('binding','load','loaded','stage','life_endpoint','before_clear','clear',
                    'retention','round_end','ack','between_check','between','final_check','final'))


def joins(p, phases):
    """Validate every PID and clock while retaining only absolute phase indices."""
    h = hashlib.sha256()
    decode = json.JSONDecoder(object_pairs_hook=strict).decode
    pid = read(p/'manifest.json')['pid']
    pending = None
    last = None
    with (p/'capture/events.jsonl').open('rb') as tape:
        for i,line in enumerate(tape,1):
            need(line.endswith(b'\n'), 'incomplete phase')
            h.update(line)
            e = decode(line.decode('utf-8'))
            need(e['pid']==pid and (last is None or last <= e['mono']), 'clock or PID')
            last = e['mono']
            if e['kind'] in PHASES:
                phases.append((i,e))
            if pending:
                need(e['kind']=='round_end', 'cleanup order')
                yield pending, e, digest
                pending = None
            if e['kind'] == 'retention':
                digest = h.hexdigest()
                pending = e
    need(pending is None, 'unpaired cleanup')


class Prefixes:
    """Recompute offsets and cumulative offers in a single forward pass per file."""
    def __init__(self, folder):
        self.folder = folder
        self.counts = {k:(0,0,hashlib.sha256()) for k in ('events','runtime')}

    def _until(self, k, last):
        first, start, h = self.counts[k]
        need(last > first, 'empty gate')
        with (self.folder/(k+'.jsonl')).open('rb') as f:
            f.seek(start)
            for _ in range(last-first):
                line = f.readline()
                need(line.endswith(b'\n'), 'prefix boundary')
                h.update(line)
            end = f.tell()
        self.counts[k] = last, end, h
        return dict(start=start,end=end,first=first,rows=last-first)

    def until(self, index, a, b):
        proof = dict(events=self._until('events', a), runtime=self._until('runtime', b))
        m = read(self.folder.parent/f'prefix{index}.json')
        need(m['total'] == a and encode(m['delta']) == encode(proof), 'unverified row or byte bounds')
        hashes = {k:v[2].hexdigest() for k,v in self.counts.items()}
        need(all(m[k] == hashes[k] for k in hashes), 'unverified prefix digest')
        return hashes
