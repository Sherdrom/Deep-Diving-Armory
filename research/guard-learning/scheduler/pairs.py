"""Production training adapter and immutable, launch-free replays of past batches."""
from pathlib import Path
import os
import re
import subprocess
import sys
import tempfile
from pool import training_wave

from controller import digest, encode, read, require, save, sync

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'batch_review'))
import propose as review

ARCH = review.resume.ARCH
PY = [sys.executable, '-I', '-B', '-S']
HISTORY = [
    ('139V-W8TcVDr5', '4df37fc1c963ec2f3baebb2b7c95fe97cec665f835f73193b3f626408cb91832'),
    ('140V-ttiZVdGb', '0af39269622a1aa4518c6b9b4429f94ee98c1fec01bd3fd8163569aaf5bff92a'),
    ('141V-B68gkHZ5', 'd0baf09efc08612d0aab42896621df838657f4d5f56bfa150ef44389577190b6'),
    ('142V-yPgQgaF6', 'b0cbc7f205d8dcb83755b26014a5461291db3ae49bf0be4c694a50da0dcab301'),
]


def source_pin():
    files = ['batch_review/propose.py', 'resident/run.py']
    for folder in ('probe129', 'validation132', 'validation134', 'validation135', 'scheduler'):
        files.extend(str(p.relative_to(ROOT)) for p in (ROOT/folder).iterdir()
                     if p.suffix in ('.py', '.cs', '.json', '.sh', '.md') and p.is_file())
    return digest(encode({name: digest((ROOT/name).read_bytes()) for name in files}))


def reference(name, pin):
    require(re.fullmatch(r'finished-[0-9]+V-[a-zA-Z0-9]{8}\.json', name), 'outer receipt name')
    f = read(ARCH/name, pin)
    require(f['status'] == 'PASS' and f['externalReadback']['updatesInReview'] == 0, 'parent status')
    with review.archive(ARCH, dict(file=f['proof'], sha256=f['proofSHA'])) as z:
        raw = z.read('evidence/receipt.json')
        r = review.canon(raw)
        require(digest(raw) == f['receipt'] and r['updates'] == 1, 'parent receipt')
    return dict(file=name, pin=pin, state=f['checkpoint'], model=f['model'],
                cursor=f['next'], step=r['step'], receipt=f['receipt'])


def propose(parent, replay):
    require(reference(parent['file'], parent['pin']) == parent, 'checkpoint')
    p = review.propose(ARCH/parent['file'], parent['pin'], replay=replay)
    require(p['finished'] == parent['pin'] and p['parentReceipt'] == parent['receipt']
            and p['windowSHA'] == digest(encode(p['window'])), 'successor binding')
    return p


def independent(path, pin, f):
    import json
    raw = subprocess.run(PY+[review.READER, path, pin], check=True, stdout=subprocess.PIPE,
                         timeout=600).stdout
    result = json.loads(raw)
    require(result['verified'] == f['batch'] and result['receipt'] == f['receipt']
            and result['updatesInReview'] == 0, 'independent readback')
    return result


def inspect(item, path):
    w = item['window']
    f = read(path, item['hash'])
    require(f['batch'] == w['batch'] and f['status'] in ('PASS', 'SKIP'), 'different batch')
    match = re.fullmatch(r'proof-([0-9]+)V-([a-zA-Z0-9]{8})\.zip', f['proof'])
    require(match and int(match[1]) == w['round'] and
            f['collection'] == 'probe'+match[1]+'-pass-'+match[2]+'.zip', 'bundle names')
    tag = match[1]+'V-'+match[2]
    passed = f['status'] == 'PASS'
    require((passed and f['update']['file'] == 'native-pair-'+tag+'.zip')
            or (not passed and f['update'] is None), 'child file')
    with review.archive(path.parent, dict(file=f['proof'], sha256=f['proofSHA'])) as z:
        def get(k):
            return review.canon(z.read('evidence/'+k+'.json'))
        r, seal, consumed = get('receipt'), get('sealed-capture'), get('consumed')
        require(get('window') == w and r['previous'] == w['state'] and r['parent'] == w['model']
                and r['priorReceipt'] == item['parent']['receipt'] and r['start'] == w['start']
                and r['games'] == w['games'] and r['plan'] == w['plan'] and r['seed'] == w['seed']
                and r['denominator'] == 2 and r['domain'] == 'native' and r['promotion'] is False
                and r['activeAuthorization'] is False and r['reentryUpdates'] == 0
                and r['updates'] == int(passed) and r['step'] == w['step']+int(passed)
                and r['status'] == f['status'] and digest(encode(r)) == f['receipt']
                and r['checkpoint'] == f['checkpoint'] and r['cursor'] == f['next']
                and r['model'] == f['model'], 'update binding')
        rows = training_wave(w['games'], r['stats'], seal['cleanup'])
        locks = dict(seal['locks'])
        locks['dda-pair-update-'+w['state']] = consumed['claim']
        require(set(locks) == review.lock_names(w) and consumed['remainingAuthorization'] == 0,
                'six locks')
        counts = [s['draws'] for s in rows]
        require(sum(counts) == r['draws'] and r['cursor'] == w['start']+2*max(counts)
                and r['draws']+len(r['retired']) == r['cursor']-r['start'], 'stripe')
        if passed:
            hop = get('hop')
            require(hop['source']['counts'] == counts and hop['source']['next'] == r['cursor']
                    and hop['update']['state'] == r['checkpoint'], 'hop')
            review.check_ledger(hop['source'], consumed, get('reentry'))
        else:
            require(r['model'] == w['model'] and not any(s['multi'] for s in rows)
                    and all(get('reentry')[k] == 0 for k in ('consumed','forwards','updates')),
                    'skip changed policy')
    result = dict(status=f['status'], batch=w['batch'], previous=w['state'], start=w['start'],
                  child=dict(file='finished-'+tag+'.json', pin=item['hash'], receipt=f['receipt'],
                             model=f['model'], state=f['checkpoint'], step=r['step'], cursor=r['cursor']),
                  draws=r['draws'], retired=len(r['retired']), multi=sum(s['multi'] for s in rows),
                  valid=sum(s['valid'] for s in rows), frames=sum(s['ticks'] for s in rows),
                  outcomes=[s['reward'] for s in rows], locks=locks)
    return f, result


def publish(src, dest, pin):
    """No overwrite, including on re-entry. The completed index is published last."""
    require(src.is_file() and not src.is_symlink(), 'source')
    if not os.path.lexists(dest):
        raw = src.read_bytes()
        require(digest(raw) == pin, 'unsealed '+src.name)
        fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix='.sealed-')
        try:
            with os.fdopen(fd, 'wb') as out:
                out.write(raw)
                out.flush()
                os.fsync(out.fileno())
            os.link(tmp, dest)
            sync(dest.parent)
        finally:
            Path(tmp).unlink(missing_ok=True)
    require(not dest.is_symlink() and dest.is_file() and digest(dest.read_bytes()) == pin,
            'archive collision '+dest.name)


def verify(item, job, replay=False):
    path = Path(item['path'])
    if not replay:
        require(path == Path(read(job/'paths.json')['out'])/'finished.json'
                and path.parent.parent == Path('/private/tmp') and path.resolve() == path,
                'unexpected work directory')
    f, result = inspect(item, path)
    if not replay:
        for name, pin in result['locks'].items():
            lock = Path('/private/tmp')/name
            require(not lock.is_symlink() and lock.is_file() and digest(lock.read_bytes()) == pin,
                    'consumption lock')
    result['reviewSeconds'] = independent(path, item['hash'], f)['seconds']
    if not replay:
        blobs = [(f['collection'], f['capture']), (f['proof'], f['proofSHA'])]
        if f['update']:
            blobs.append((f['update']['file'], f['update']['sha256']))
        for name, pin in blobs:
            publish(path.parent/name, ARCH/name, pin)
        # Keep stage times outside the short-lived worker directory. Never import raw logs.
        for name in ('clock.json', 'test-clock.json'):
            src = path.parent/name
            clock = read(src)
            require(clock['identity']['pin'] == digest(encode(item['window'])), 'clock identity')
            if name == 'clock.json':
                require(clock['finishedSHA'] == item['hash'], 'clock receipt')
            publish(src, job/name, digest(encode(clock)))
        publish(path, ARCH/result['child']['file'], item['hash'])
    return result


class Training:
    def __init__(self, plan, grant_pin):
        self.plan = plan
        self.grant_pin = grant_pin
        self.pin = digest(encode(plan))

    def check_code(self):
        require(self.plan['code'] == source_pin(), 'implementation changed')

    def authorize(self):
        import time
        self.check_code()
        folder = ARCH/'scheduler-approvals'
        require(not folder.is_symlink() and not os.path.lexists(folder/(self.pin+'.revoked')),
                'revoked')
        grant = read(folder/(self.pin+'.json'), self.grant_pin)
        require(type(grant.get('expires')) == int and grant['expires'] > time.time()
                and grant == dict(schema='bounded-pair-approval/1', plan=self.pin,
                                  expires=grant['expires'], scope='collect-and-update-only'),
                'approval or expiry')

    def prepare(self, parent, index):
        require(not os.path.lexists(ARCH/'scheduler-claims'/(parent['state']+'.json')),
                'already reserved by resident scheduler')
        return propose(parent, False)

    def execute(self, proposal, job, before_native):
        import cold
        w, doc = proposal['window'], proposal['proposal']
        approval = review.resume.approval(doc)
        require(proposal['status'] == 'UNAPPROVED' and w == review.window(
            w['round'], doc, w['state'], w['model'], w['start'], w['step']), 'live proposal')
        review.check_successor(ARCH, w, doc, False)
        before_native()
        for folder, data in [('probe129-reviews', doc), ('probe129-approvals', approval)]:
            save(ARCH/folder/(w['review']+'.json'), data)
        review.resume.gate(doc, ARCH/'probe129-approvals')
        return cold.execute(w, job, before_native)

    def verify(self, item, job):
        return verify(item, job)


class Replay:
    """Only pinned archival successors. No registrations, locks, training or game execution."""
    def check_code(self):
        pass

    authorize = check_code

    def prepare(self, parent, index):
        p = propose(parent, True)
        require(p['status'] == 'REPLAY_ONLY' and 'proposal' not in p, 'replay')
        name, pin = HISTORY[index+1]
        p['target'] = reference('finished-'+name+'.json', pin)
        return p

    def execute(self, proposal, job, before_native):
        import cold
        window = proposal['window']
        cold._authorize(window)
        # Check the real 135 runner and all dependencies in a private staging tree.
        # No test/run child, approval or native claim is needed for this check.
        with tempfile.TemporaryDirectory(dir=job) as tmp:
            runner = cold._stage(Path(tmp).resolve(), encode(window))
            source = dict(cold.RUNNER, **{'window.json': proposal['windowSHA']})
            cold._check_stage(runner, dict(source=source))
        return ARCH/proposal['target']['file']

    def verify(self, item, job):
        name, pin = HISTORY[item['identity']['index']]
        require(item['hash'] == pin and Path(item['path']) == ARCH/('finished-'+name+'.json'),
                'replay target')
        return verify(item, job, replay=True)
