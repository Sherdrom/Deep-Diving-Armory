"""One ephemeral gate reader per owned process. Never used to sign the archive."""
import hashlib
import json
import stat

from contract import encode, key, need, pin, read, strict
from judge107 import CHANNELS

TAPES = ('events', 'runtime', *CHANNELS)
EMPTY = hashlib.sha256().hexdigest()


def _file(path):
    st = path.lstat()
    need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, 'linked or non-regular capture')
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def _digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def _append(src, dst, previous):
    """Rehash the old native bytes. Append once and read back the entire host copy."""
    old, expected = previous or (0, EMPTY)
    before = _file(src)
    need(before[2] >= old, 'truncated capture')
    if previous:
        need(_file(dst)[2] == old, 'host prefix length')
    h = hashlib.sha256()
    with src.open('rb') as stream:
        left = old
        while left:
            part = stream.read(min(1 << 20, left))
            need(part, 'truncated prefix')
            h.update(part)
            left -= len(part)
        need(h.hexdigest() == expected, 'native prefix rewrite')
        extra = stream.read()
    need(_file(src) == before and len(extra) == before[2]-old, 'moving capture')
    if not previous or extra:
        with dst.open('ab' if previous else 'xb') as out:
            need(out.write(extra) == len(extra), 'partial mirror')
    h.update(extra)
    after = _file(dst)
    need(after[2] == before[2] and _digest(dst) == h.hexdigest() and after == _file(dst),
         'host prefix rewrite')
    return (after[2], h.hexdigest()), extra


def parse(body):
    if not body:
        return []
    need(body.endswith(b'\n'), 'torn suffix')
    decode = json.JSONDecoder(object_pairs_hook=strict).decode
    return [decode(line.decode('utf-8')) for line in body.splitlines()]


class Progress:
    """Only the boot preamble, last endpoint, decisions and small witnesses survive a gate."""

    def __init__(self, w, p):
        self.src, self.p = w/'capture', p
        self.dst = p/'capture'
        self.jobs = read(p/'jobs.json')
        self.sealed = {}
        self.files = {}
        self.counts = dict.fromkeys(TAPES, 0)
        self.accepted = []
        self.last = None
        self.done = False
        self.pending = None
        self.failed = False

    def _bind(self, path):
        _file(path)
        self.sealed[path] = pin(path)

    def snapshot(self, prior):
        """Validate the entire prefix before exposing any new row to the host."""
        need(not self.done and not self.failed and self.pending is None, 'stale delta')
        self.failed = True
        p, i = self.p, len(prior)
        need(i == len(self.accepted) <= len(self.jobs), 'lost accepted gate')
        if not i:
            for name in ('freeze.json','jobs.json','permit.json','plan.json','manifest.json',
                         'engine.json','source/route-v6.json','history/reference.json'):
                self._bind(p/name)
            self._bind(p.parent.parent/'pending/build.json')
        for path, digest in self.sealed.items():
            _file(path)
            need(pin(path) == digest, 'changed gate input '+path.name)
        need([key(r) for r in prior] == self.accepted, 'accepted decision changed')
        need(self.src.is_dir() and not self.src.is_symlink(), 'capture root')
        self.dst.mkdir(exist_ok=True)
        need(not self.dst.is_symlink() and set(x.name for x in self.dst.iterdir()) == set(self.files),
             'changed host file set')
        names = {x.name for x in self.src.iterdir()}
        registrations = {j['episode']+'.registration' for j in self.jobs[:i+1]}
        need({'events.jsonl','runtime.jsonl',*registrations} <= names and self.files.keys() <= names
             and names <= registrations | {k+'.jsonl' for k in TAPES}, 'changed native file set')
        buf = {}
        for name in sorted(names):
            old = self.files.get(name)
            self.files[name], data = _append(self.src/name, self.dst/name, old)
            if name.endswith('.jsonl'):
                need(self.files[name][0] > 0, 'empty stream')
                buf[name[:-6]] = data
            else:
                need(not old or not data, 'registration growth')
        self.pending = buf
        self.failed = False

    def prefix(self):
        need(self.pending is not None and not self.failed, 'unverified gate')
        def section(name):
            end, _ = self.files[name+'.jsonl']
            b = self.pending[name]
            return dict(start=end-len(b), end=end, first=self.counts[name], rows=b.count(b'\n'))
        stats = {k: section(k) for k in ('events','runtime')}
        return dict(events=self.files['events.jsonl'][1], runtime=self.files['runtime.jsonl'][1],
                    total=self.counts['events']+stats['events']['rows'], delta=stats)

    def diagnosis(self, events, build, index):
        import evidence, protocol
        rows = protocol.diagnoses(events, build, False, evidence.base_classify, ordinal=index)
        need(len(rows) == int(not self.done), 'diagnostic count')
        for r in rows:
            r['start'] += self.offset
            r['line'] += self.offset
            r['diagnostic']['line'] = r['line']
        return rows

    def _ack(self, ev, final, prior):
        import audit122, boundary
        i = len(prior)-1
        ack, check, end = ev[:3]
        phase = 'final' if final else 'between'
        need([x['kind'] for x in ev[:3]] == ['ack',phase+'_check',phase]
             and all((e['game'],e['worlds'],e['tick']) ==
                     (prior[i]['job'],self.last['worlds'],self.last['tick']) for e in ev[:3])
             and ack['data']['index'] == i and 0 <= ack['data']['seconds'] < 25
             and ack['data']['offer'] == prior[i]['offer'], 'unbound acknowledgement')
        audit122.empty(check['data'], False)
        boundary.table(check['data'])
        old = end['data']['old']
        need(len(old) == 6*(i+1) and not any(old), 'revived witness')
        boundary.memory(end['data']['mem'], prior[0]['guard']['heap'])

    def segment(self, p, manifest, count, complete, prior):
        """Validate exactly one new round, or the final acknowledgement and done record."""
        import audit122
        need(p == self.p and not self.failed and self.pending is not None, 'missing delta')
        self.failed = True
        i = len(prior)
        need(i == len(self.accepted) and count == i+int(not complete) and
             complete == (i == len(self.jobs)), 'out of order')
        delta = {k:parse(self.pending.get(k)) for k in TAPES}
        ev, raw = delta['events'], delta['runtime']
        for k in CHANNELS:
            need(encode([x['data'] for x in raw if x['channel'] == k]) == encode(delta[k]),
                 'sidecar '+k)
        before = self.counts.copy()
        for k, items in delta.items():
            self.counts[k] += len(items)
        names = [e['kind'] for e in ev]
        need(ev and 'fault' not in names and all(e['pid'] == manifest['pid'] for e in ev) and
             names.count('boot') == int(i == 0) and names.count('binding') == int(not complete)
             and names.count('round_end') == names.count('clear') == int(not complete)
             and names.count('ack') == int(i > 0) and names.count('done') == int(complete),
             'boot or gate identity')
        previous = self.last or ev[0]
        for e in ev:
            need(all(previous[k] <= e[k] for k in ('worlds','wall','mono')), 'non-monotone stream')
            previous = e
        if not i:
            start = names.index('binding')
            self.pre = ev[:start]
            need(names[:start] == ['boot','hook','hook','content','ready'] and
                 all(not x['game'] and x['tick'] == x['worlds'] == 0 for x in self.pre)
                 and ev[0]['data']['entry'] == manifest['entry'] and
                 ev[0]['data'].get('fixture', False) is False, 'native preamble')
        else:
            self._ack(ev, complete, prior)
            start = 3
        if complete:
            done = ev[-1]
            need(not raw and len(ev) == 4 and done['kind'] == 'done'
                 and done['game'] == self.jobs[-1]['episode'] and not done['data']['authorized']
                 and not done['data']['updates'] and done['worlds'] == done['data']['worlds'] == ev[2]['worlds'],
                 'bad final suffix')
            self.done = True
            self.last = done
            return [], ev
        part = ev[start:]
        self.offset = before['events'] + start
        need(part and names[start] == 'binding' and names[-1] == 'round_end'
             and part[0]['worlds'] == ev[start-1]['worlds'] and raw and
             raw[-1]['channel'] == 'positions' and sum(r['channel']=='positions' for r in raw) == 1,
             'incomplete segment')
        job = self.jobs[i]
        game = job['episode']
        need(read(self.dst/(game+'.registration')) == dict(game=game,opening=job['opening'],
             geometry=job['geometry']), 'registration')
        report = audit122.inspect_round(p,part,raw,self.pre,i,False,manifest)
        report.update(offset=dict(events=self.offset, runtime=before['runtime']))
        offer = dict(index=i, episode=game, pid=manifest['pid'], nonce=manifest['nonce'],
                     events=self.files['events.jsonl'][1], runtime=self.files['runtime.jsonl'][1])
        self.last = part[-1]
        return [(report,offer)], part

    def commit(self, records):
        """Bind the compact previous decision only after the original checks have succeeded."""
        if not self.done:
            i = len(self.accepted)
            need(len(records) == i+1 and records[-1]['index'] == i, 'wrong decision')
            for name in (f'gate{i}.ready',f'prefix{i}.json',f'packet{i}.json',f'decision{i}.json',
                         f'trace{i}.json'):
                self._bind(self.p/name)
            digest = key(records[-1])
            need(digest == self.sealed[self.p/f'decision{i}.json'], 'decision seal')
            self.accepted.append(digest)
        self.pending = None
        self.failed = False

    def tail(self, folder, game, pid, fixture):
        need(self.done and not self.failed and self.src == folder and not fixture
             and self.jobs[0]['episode'] == game and self.last['pid'] == pid
             and len(self.jobs) == len(self.accepted), 'unfinished stream')
        for k, (length, sha) in self.files.items():
            f = folder/k
            need(_file(f)[2] == length and _digest(f) == sha, 'changed exit stream')
        return dict(events=self.files['events.jsonl'][1],runtime=self.files['runtime.jsonl'][1],
                    boot=self.pre[0]['data']['entry'],rows=self.counts['runtime'],done=self.counts['events'],
                    end=self.last['tick'],cursor=0)
