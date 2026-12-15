"""Offline only: python3 -I -B -S test_cold.py. No engine or training imports."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile


def encode(x):
    return (json.dumps(x, sort_keys=True, separators=(',', ':')) + '\n').encode()


def digest(b):
    return hashlib.sha256(b).hexdigest()


def write(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_bytes(encode(data))
    return digest(path.read_bytes())


def read(path):
    return json.loads(path.read_bytes())


def standin():
    """The only file executed in child processes is a temporary copy of this test."""
    mode, dest, slot, pin = sys.argv[1:]
    out, work = Path(dest), Path(slot)
    here = Path(__file__).resolve().parent
    root = here.parents[1]
    meta = read(root / 'meta.json')
    fault = meta['fault']
    w = read(here / 'window.json')
    assert sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site
    assert here == Path.cwd() and read(root / 'paths.json') == dict(out=dest, work=slot)
    assert (here.parent / 'probe129').resolve() == Path(meta['dep'])
    assert (here / 'README.md').read_bytes() == b'mock README\n'
    assert not list(work.iterdir()) and pin == digest(encode(w))
    with (root / 'order').open('a') as trace:
        print(mode, file=trace)
    print(mode, 'stdout')
    print(mode, 'stderr', file=sys.stderr)
    if fault == mode:
        write(out / 'STOP.json', dict(phase=mode))
        raise SystemExit(73)
    source = {n: digest((here / n).read_bytes()) for n in ('run.py', 'README.md', 'window.json')}
    identity = dict(source=source, gate=meta['gate'], proof=meta['proof'], pin=pin,
                    slot=work.name, out=out.name)
    if mode == 'test':
        assert not list(out.iterdir())
        if fault == 'test-identity':
            identity['slot'] = 'foreign'
        gate = write(out / 'gate.json', dict(native=0, review=w['review'], window=pin))
        write(out / 'test-clock.json', dict(identity=identity, gate=gate))
        return
    assert mode == 'run' and (root / 'order').read_text() == 'test\ncallback\nrun\n'
    assert read(out / 'test-clock.json')['identity'] == identity
    write(out / 'dispatch.json', dict(identity=identity))
    for name in ('admission-home', 'preflight'):
        write(out / name / 'scratch', {})
    write(work / 'old' / 'scratch', {})
    cleanup = []
    for i, name in enumerate(('P1', 'P2')):
        pid = 100 + i
        d = out / 'evidence/native' / name
        watch = write(d / 'watch.json', dict(pid=pid, waitPid=100 if fault == 'wait' else pid,
                                             gone=True, deleted=True, exit=0, fault=None, trust='mock'))
        baseline = dict(trust='mock')
        finish = write(d / 'finish.json', dict(pid=pid, deleted=True, absent=dict(procErrno=3), baseline=baseline))
        write(d / 'receipt.json', dict(pid=pid, activeTablesEmpty=True, episodes=[dict(clearedTables=True)]))
        cleanup.append(dict(slot=name, pid=pid, watch=watch, finish=finish, exited=0,
                            absent=True, deleted=True, baseline=digest(encode(baseline))))
    if fault == 'active':
        (work / 'P2').mkdir()
    locks = {str(i): 'mock' for i in range(5)}
    write(out / 'evidence/audit/cleanup.json', cleanup)
    write(out / 'evidence/audit/locks.json', locks)
    tx = out / 'transaction'
    write(tx / 'metrics.json', dict(attempts=1, approved=2, engineStarts=2))
    claim = write(tx / 'claim.json', dict(dummy=True))

    def archive(name, folder=None):
        with ZipFile(out / name, 'x') as z:
            if folder:
                for f in folder.rglob('*.json'):
                    z.write(f, 'evidence/' + f.relative_to(folder).as_posix())
        return digest((out / name).read_bytes())

    pins = dict(receipt='capture-receipt', **{k: w[k] for k in ('plan', 'permit', 'approval')})
    scope = dict(pins=pins, **{k: w[k] for k in ('batch', 'games', 'start', 'review', 'step')})
    cap = archive('capture.zip', out / 'evidence')
    write(out / 'sealed-capture.json', dict(scope=scope, cleanup=cleanup, locks=locks,
                                            name='capture.zip', sha256=cap))
    count = int(fault != 'skip')
    status = 'PASS' if count else 'SKIP'
    rc = dict(schema='striped-update/132', domain='native', batch=w['batch'], games=w['games'],
              seed=110, start=w['start'], plan=w['plan'], previous=w['state'], parent=w['model'],
              step=w['step'] + count, updates=count, reentryUpdates=0, activeAuthorization=False,
              model='child' if count else w['model'], cursor=w['start'] + 2, checkpoint='new',
              source=cap, status=status)
    receipt = write(tx / 'receipt.json', rc)
    write(out / 'consumed.json', dict(claim=claim, receipt=receipt, remainingAuthorization=0))
    for name in ('consumed.json', 'sealed-capture.json'):
        (tx / name).write_bytes((out / name).read_bytes())
    proof = archive('proof.zip', tx)
    update = dict(file='update.zip', sha256=archive('update.zip')) if count else None
    check = dict(verified=w['batch'], updatesInReview=0, receipt=receipt)
    result = dict(status=status, batch='other' if fault == 'batch' else w['batch'], externalReadback=check,
                  receipt=receipt, captureReceipt=pins['receipt'], proofSHA=proof, proof='proof.zip',
                  update=update, model=rc['model'], checkpoint='new', next=rc['cursor'],
                  collection='capture.zip', capture=cap)
    signed = write(out / 'finished.json', result)
    phases = [dict(stage=s, code=0) for s in ('prepare', 'native-window', 'finish')]
    write(out / 'clock.json', dict(identity=identity, finishedSHA=signed, stages=phases))
    if fault == 'missing':
        (out / 'proof.zip').unlink()
    if fault == 'clock':
        (out / 'finished.json').write_bytes(b'{}')
    if fault == 'loose':
        path = out / 'evidence/native/P2/receipt.json'
        write(path, dict(read(path), extra=True))


if __name__ == '__main__' and Path(__file__).name == 'run.py':
    standin()
    sys.exit(0)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cold


class Adapter(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        root, lib = self.home / 'fake', self.home / 'archives'
        src = root / 'validation135'
        src.mkdir(parents=True)
        (src / 'run.py').write_bytes(Path(__file__).read_bytes())
        (src / 'README.md').write_bytes(b'mock README\n')
        (src / 'window.json').write_bytes(b'original\n')
        self.src = src
        self.job = self.home / 'job'
        self.job.mkdir(mode=0o700)
        self.meta = dict(fault=None, gate=cold.GATE, proof=cold.PROOF, dep=str(root / 'probe129'))
        write(self.job / 'meta.json', self.meta)
        # Deliberately non-production tree, hashes and review. Nothing in the
        # temporary approval store can authorize the actual engine.
        srcpin = {n: digest((src / n).read_bytes()) for n in ('run.py', 'README.md')}
        code = {'empty': digest(b'')}
        cp = digest(encode(code))
        deps = {d: (cp, 'empty') for d in cold.DEPS}
        for d in deps:
            (root / d).mkdir()
            (root / d / 'empty').touch()
        self.template = dict(depth=3, jobs=[dict(opening='dda-duty-27255', arm='L') for _ in range(2)])
        mock = patch.multiple(cold, ROOT=root, TEMP=self.home, LIB=lib, RUNNER=srcpin, CODE=cp,
                              DEPS=deps, _template=lambda: json.loads(encode(self.template)))
        mock.start()
        self.addCleanup(mock.stop)
        batch, games = 'mock-27255', ['mock-27255-P1-L', 'mock-27255-P2-L']
        u = dict(kind='native', state='1'*64, policy='2'*64, step=20, seed=110, updates=1,
                 next=333, parent='old-policy', previous='old-state')
        jobs = [dict(episode=g, arm='L', opening='dda-duty-27255', model=u['policy'], pair=batch,
                     stream=dict(slot=i, seed=110, stride=2, start=333)) for i, g in enumerate(games)]
        plan = digest(encode(dict(batch=batch, jobs=jobs, model=u['policy'], state=u['state'], step=20,
                                  cursor=333, previous='old-state', parent='old-policy', lineage='mock', depth=4)))
        r = dict(schema='pair-review/1', code=code, lineage='mock', plan=plan, permit='3'*64,
                 request=dict(scope='native', batch=batch, episodes=games, pairs=[{}]), hops=[dict(update=u)])
        review = digest(encode(r))
        write(lib / 'probe129-reviews' / (review + '.json'), r)
        self.approval = lib / 'probe129-approvals' / (review + '.json')
        a = dict(schema='pair-approval/1', review=review, scope='native', code=cp, permit=r['permit'],
                 plan=plan, training=False, engineStarts=2, retries=0)
        self.window = dict(schema='training-window/1', algorithm='132-V', batch=batch, games=games,
                           limit=1, update='both-accepted-clean-sealed-and-recomputed-only', round=900,
                           start=333, seed=110, step=20, model=u['policy'], state=u['state'], code=cp,
                           permit=r['permit'], plan=plan, review=review, approval=write(self.approval, a))

    def paths(self):
        data = read(self.job / 'paths.json')
        self.assertEqual(set(data), {'work', 'out'})
        return Path(data['out']), Path(data['work'])

    def barrier(self):
        out, work = self.paths()
        for p in (out, work):
            self.assertEqual(p.stat().st_mode & 0o777, 0o700)
        self.assertRegex(out.name, r'^batch900\.[a-zA-Z0-9]{8}$')
        self.assertRegex(work.name, r'^dda-probe129\.[a-zA-Z0-9]{8}$')
        with (self.job / 'order').open('a') as f:
            print('callback', file=f)

    def execute(self, fault=None, callback=None):
        write(self.job / 'meta.json', dict(self.meta, fault=fault))
        return cold.execute(self.window, self.job, callback or self.barrier)

    def test_success(self):
        result = self.execute()
        out, work = self.paths()
        self.assertEqual(result, out / 'finished.json')
        self.assertTrue(result.is_absolute())
        self.assertEqual((self.job / 'order').read_text(), 'test\ncallback\nrun\n')
        self.assertFalse(work.exists())
        for folder in ('transaction', 'evidence', 'preflight', 'admission-home'):
            self.assertFalse((out / folder).exists())
        for n in ('metrics', 'receipt', 'claim', 'locks', 'cleanup', 'finished', 'clock', 'consumed'):
            self.assertTrue((out / (n + '.json')).is_file())
        self.assertEqual(len(list(out.glob('*.zip'))), 3)
        self.assertEqual((self.src / 'window.json').read_bytes(), b'original\n')
        for mode in ('test', 'run'):
            for stream in ('stdout', 'stderr'):
                log = self.job / 'cold' / (mode + '.' + stream)
                self.assertEqual(log.read_text(), mode + ' ' + stream + '\n')
                self.assertEqual(log.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FileExistsError):
            self.execute()
        self.assertEqual(self.paths(), (out, work))

    def test_skip(self):
        self.assertEqual(read(self.execute('skip'))['status'], 'SKIP')
        self.assertFalse(self.paths()[1].exists())

    def test_callback_cancel(self):
        def cancel():
            self.barrier()
            raise RuntimeError('revoked')
        with self.assertRaisesRegex(RuntimeError, 'revoked'):
            self.execute(callback=cancel)
        self.assertEqual((self.job / 'order').read_text(), 'test\ncallback\n')
        self.assertTrue(self.paths()[1].is_dir())
        self.assertEqual(read(self.job / 'cold/error.json')['phase'], 'before_native')

    def test_approval_removed(self):
        with self.assertRaises(ValueError):
            self.execute(callback=self.approval.unlink)
        self.assertEqual((self.job / 'order').read_text(), 'test\n')

    def test_approval_changed_even_with_updated_digest(self):
        for change in (dict(training=True), dict(engineStarts=3), dict(retries=1), dict(extra=True)):
            record = read(self.approval)
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, 'approval'):
                pin = write(self.approval, dict(record, **change))
                cold._authorize(dict(self.window, approval=pin))
            write(self.approval, record)

    def test_stage_changed_at_barrier(self):
        def change():
            self.barrier()
            write(self.job / 'cold/validation135/window.json', dict(self.window, limit=2))
        with self.assertRaisesRegex(ValueError, 'digest window.json'):
            self.execute(callback=change)
        self.assertEqual((self.job / 'order').read_text(), 'test\ncallback\n')

    def test_source_changed(self):
        (self.src / 'run.py').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'digest run.py'):
            self.execute()
        self.assertFalse((self.job / 'order').exists())

    def test_other_opening(self):
        self.template['jobs'][1]['opening'] = 'other'
        with self.assertRaisesRegex(ValueError, 'striped plan'):
            self.execute()
        self.assertFalse((self.job / 'paths.json').exists())

    def test_bad_window(self):
        for change in (dict(limit=True), dict(limit=2), dict(games=['x', 'x']), dict(seed=111),
                       dict(games=self.window['games'][::-1]), dict(command='ignored'),
                       dict(model='f'*64), dict(start=334), dict(approval='0'*64)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                cold._authorize(dict(self.window, **change))

    def test_existing_paths(self):
        write(self.job / 'paths.json', {'other': True})
        with self.assertRaises(ValueError):
            self.execute()
        self.assertEqual(read(self.job / 'paths.json'), {'other': True})

    def test_private(self):
        self.job.chmod(0o755)
        with self.assertRaisesRegex(ValueError, 'private directory'):
            self.execute()

    def test_test_identity(self):
        with self.assertRaisesRegex(ValueError, 'test identity'):
            self.execute('test-identity')
        self.assertEqual((self.job / 'order').read_text(), 'test\n')

    def test_subprocess_failure(self):
        for mode, expected in [('test', 'test\n'), ('run', 'test\ncallback\nrun\n')]:
            self.job = self.home / mode
            self.job.mkdir(mode=0o700)
            with self.subTest(mode=mode), self.assertRaises(subprocess.CalledProcessError) as error:
                self.execute(mode)
            self.assertEqual(error.exception.returncode, 73)
            out, work = self.paths()
            self.assertTrue(work.exists())
            self.assertEqual(read(out / 'STOP.json')['phase'], mode)
            self.assertEqual(read(self.job / 'cold/error.json')['phase'], mode)
            self.assertEqual((self.job / 'order').read_text(), expected)

    def test_refused_readback_retains_evidence(self):
        for fault in ('wait', 'active', 'missing', 'clock', 'batch', 'loose'):
            self.job = self.home / fault
            self.job.mkdir(mode=0o700)
            with self.subTest(fault=fault), self.assertRaises(ValueError):
                self.execute(fault)
            out, work = self.paths()
            self.assertEqual(read(self.job / 'cold/error.json')['phase'], 'readback')
            self.assertTrue((work / 'old/scratch').exists())
            self.assertTrue((out / 'evidence').exists())
            self.assertTrue((out / 'transaction/receipt.json').exists())


if __name__ == '__main__':
    unittest.main()
