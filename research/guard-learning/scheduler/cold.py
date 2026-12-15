"""One externally approved, two-slot training-window/1 through frozen 135-V.

Only the caller may approve a window.  A job is single-use even on cancellation.
Never recover an unfinished job by rerunning it or deleting a capture/update lock.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import string
import subprocess
import sys
import tempfile
from contextlib import suppress
from typing import Callable
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
LIB = Path.home() / 'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
TEMP = Path('/private/tmp')
RUNNER = {
    'run.py': 'ac3308164c8a8be5b0035bc7e450cf2ef8edfadd37c236139d27b9666b9c7270',
    'README.md': 'cfa1b89eb35b74c1a00f0250578cd2ed22fcaa7fda211273e24a6799ce61b12d',
}
GATE = 'de482160061f7ec002d511c7322ae333337ffed5b14fd57f36c7eab334c663fd'
PROOF = 'a63977884f38a23f71190f1cf3a0ed4bbea07aef67b67c6b2bfc5967b44c8b2c'
CODE = '66b88af01396802fab3481371ce7ee1929bb15f53136f66b67986a9b372a437e'
DEPS = {
    'probe129': (CODE, 'bridge.py resume.py runtime.py stripe.cs'),
    'validation132': ('234c2d65c2791a27b16bc3ea04040d67e4aae678d570997d6a703c339a4bcd3e',
                      'pair_tx.py read_pair.py recheck.py tests.py continuation.py verify.sh'),
    'validation134': ('4a447934798c8e7d2b2edb8ccf4ec91f2afeae9add7921dd2b4f5871cc1e58cb',
                      'series.py window.json README.md batch.sh verify_bundle.sh skip.py '
                      'sealed_zip.py archive_cases.py review.py'),
}
PINS = 'review approval plan permit code model state'.split()


def _need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _encode(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode()


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _read(path, pin=None):
    _need(path.is_file() and path.resolve() == path, 'missing or linked ' + path.name)
    data = path.read_bytes()
    if pin is not None:
        _need(_sha(data) == pin, 'digest ' + path.name)
    return data


def _doc(path, pin=None):
    return json.loads(_read(path, pin))


def _publish(path, data):
    """Durable, no-replace publication. In particular, never overwrite paths.json."""
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.link(name, path)
    finally:
        os.unlink(name)


def _private(path):
    s = path.lstat()
    _need(path.resolve() == path and stat.S_ISDIR(s.st_mode) and s.st_uid == os.getuid()
          and stat.S_IMODE(s.st_mode) == 0o700, 'private directory ' + path.name)
    return s.st_dev, s.st_ino


def _new(prefix):
    # tempfile's alphabet also contains '_', which 135-V rejects.
    suffix = ''.join(secrets.choice(string.ascii_letters + string.digits) for _ in range(8))
    path = TEMP / (prefix + '.' + suffix)
    path.mkdir(mode=0o700)
    return path


def _template():
    # Verify the actual opening before dispatch, independently of the names of the games.
    with ZipFile(LIB / 'probe128-pass-20261214-27RESgwW.zip') as archive:
        data = archive.read('evidence/native/plan.json')
    _need(_sha(data) == '544e59fd13661424248d2900b6b064050052a59237500416d981d8bffd112a49',
          '128 template')
    return json.loads(data)


def _authorize(w):
    _need(set(w) == set(PINS + 'schema limit round seed step start batch games algorithm update'.split())
          and w['schema'] == 'training-window/1' and w['algorithm'] == '132-V'
          and w['update'] == 'both-accepted-clean-sealed-and-recomputed-only'
          and all(type(w[k]) is int for k in ('round', 'seed', 'step', 'start', 'limit'))
          and w['round'] > 0 and w['step'] > 0 and w['start'] >= 0 and w['seed'] == 110 and w['limit'] == 1
          and w['code'] == CODE and all(re.fullmatch('[0-9a-f]{64}', w[k]) for k in PINS), 'window')
    _need(type(w['games']) is list and len(w['games']) == 2 and
          all(re.fullmatch(r'(?!fixture-)[a-zA-Z0-9_-]{1,64}', x) for x in [w['batch'], *w['games']])
          and len(set([w['batch'], *w['games']])) == 3, 'two distinct native slots')
    name = w['review'] + '.json'
    r = _doc(LIB / 'probe129-reviews' / name, w['review'])
    a = _doc(LIB / 'probe129-approvals' / name, w['approval'])
    _need(set(a) == set('schema scope review plan permit code training engineStarts retries'.split())
          and _sha(_encode(a)) == w['approval'] and a['schema'] == 'pair-approval/1'
          and a['training'] is False and a['scope'] == 'native'
          and type(a['engineStarts']) is int and a['engineStarts'] == 2
          and type(a['retries']) is int and a['retries'] == 0
          and all(a[k] == w[k] for k in ('review', 'code', 'plan', 'permit')), 'approval')
    req = r['request']
    _need(_sha(_encode(r)) == w['review'] and r['schema'] == 'pair-review/1'
          and r['plan'] == w['plan'] and r['permit'] == w['permit'] and _sha(_encode(r['code'])) == CODE
          and req['scope'] == 'native' and req['batch'] == w['batch'] and req['episodes'] == w['games']
          and r['hops'] and len(r['hops']) == len(req['pairs']), 'review')
    u = r['hops'][-1]['update']
    _need((u['kind'], u['policy'], u['state'], u['next'], u['step'], u['seed'], u['updates']) ==
          ('native', w['model'], w['state'], w['start'], w['step'], 110, 1), 'parent')
    # Rebind the pinned template to the reviewed head. Full archive/lineage replay
    # and the pre-launch check of the external approval remain in 129/134.
    p = _template()
    p.update(batch=w['batch'], model=w['model'], state=w['state'], step=w['step'], cursor=w['start'],
             previous=u['previous'], parent=u['parent'], lineage=r['lineage'], depth=p['depth'] + len(r['hops']))
    for i, item in enumerate(p['jobs']):
        item.update(episode=w['games'][i], pair=w['batch'], model=w['model'],
                    stream=dict(slot=i, start=w['start'], seed=110, stride=2))
    _need(_sha(_encode(p)) == w['plan'], '27255 striped plan')


def _stage(folder, data):
    runner = folder / 'validation135'
    runner.mkdir(mode=0o700)
    for name, pin in RUNNER.items():
        _publish(runner / name, _read(ROOT / 'validation135' / name, pin))
    _publish(runner / 'window.json', data)
    # 135 locates these three siblings relative to its physical entry point.
    for name in DEPS:
        (folder / name).symlink_to(ROOT / name, target_is_directory=True)
    return runner


def _check_stage(runner, identity):
    for name, pin in identity['source'].items():
        _read(runner / name, pin)
    for name, (pin, files) in DEPS.items():
        root = ROOT / name
        _need((runner.parent / name).resolve(strict=True) == root and
              _sha(_encode({f: _sha(_read(root / f)) for f in files.split()})) == pin, 'source ' + name)


def _invoke(mode, runner, out, work, pin):
    with (runner.parent / (mode + '.stdout')).open('xb') as log, \
            (runner.parent / (mode + '.stderr')).open('xb') as errors:
        for f in (log, errors):
            os.fchmod(f.fileno(), 0o600)
        subprocess.run([sys.executable, '-I', '-B', '-S', str(runner / 'run.py'), mode,
                        str(out), str(work), pin], cwd=runner, check=True,
                       stdin=subprocess.DEVNULL, stdout=log, stderr=errors)


def _compare(archive, base, names):
    with ZipFile(archive) as z:
        for name in names:
            _need(z.read('evidence/' + name) == _read(base / name), 'sealed copy ' + name)


def _results(out, work, w, identity):
    """Check the signed output and both process exits before discarding any trees."""
    finished = out / 'finished.json'
    clock = _doc(out / 'clock.json')
    _need(clock['identity'] == identity and _doc(out / 'dispatch.json')['identity'] == identity
          and [(s['stage'], s['code']) for s in clock['stages']] ==
          [('prepare', 0), ('native-window', 0), ('finish', 0)], 'run identity or phases')
    result = _doc(finished, clock['finishedSHA'])
    proof = result['externalReadback']
    seal = _doc(out / 'sealed-capture.json')
    scope = seal['scope']
    _need(result['batch'] == proof['verified'] == w['batch'] and proof['updatesInReview'] == 0
          and result['receipt'] == proof['receipt'] and result['captureReceipt'] == scope['pins']['receipt']
          and seal['name'] == result['collection'] and seal['sha256'] == result['capture']
          and all(scope[k] == w[k] for k in ('batch', 'games', 'review', 'step', 'start'))
          and all(scope['pins'][k] == w[k] for k in ('approval', 'plan', 'permit')), 'finished identity')
    tx, cap = out / 'transaction', out / 'evidence'
    rc = _doc(tx / 'receipt.json', result['receipt'])
    used = _doc(out / 'consumed.json')
    metrics = _doc(tx / 'metrics.json')
    _need(rc['schema'] == 'striped-update/132' and rc['domain'] == 'native'
          and all(rc[k] == w[k] for k in ('batch', 'games', 'start', 'seed', 'plan'))
          and rc['parent'] == w['model'] and rc['previous'] == w['state']
          and rc['status'] == result['status'] in ('PASS', 'SKIP')
          and rc['updates'] == int(result['status'] == 'PASS') == int(result['update'] is not None)
          and rc['step'] == w['step'] + rc['updates'] and rc['activeAuthorization'] is False
          and rc['reentryUpdates'] == used['remainingAuthorization'] == 0 and used['receipt'] == result['receipt']
          and rc['cursor'] == result['next'] and rc['model'] == result['model']
          and rc['checkpoint'] == result['checkpoint'] and rc['source'] == result['capture']
          and metrics['engineStarts'] == metrics['approved'] == 2 and metrics['attempts'] == 1, 'transaction')
    _read(tx / 'claim.json', used['claim'])
    archives = [(result['collection'], result['capture']), (result['proof'], result['proofSHA'])]
    if result['update'] is not None:
        archives.append((result['update']['file'], result['update']['sha256']))
    for name, digest in archives:
        _need(Path(name).name == name and name.endswith('.zip'), 'archive name')
        _read(out / name, digest)
    _compare(out / result['proof'], tx, ('claim.json', 'metrics.json', 'receipt.json'))
    _compare(out / result['proof'], out, ('consumed.json', 'sealed-capture.json'))
    _compare(out / result['collection'], cap, ['audit/cleanup.json', 'audit/locks.json'] + [
        'native/' + slot + '/' + f + '.json' for slot in ('P1', 'P2') for f in ('watch', 'finish', 'receipt')])

    audit = cap / 'audit'
    rows = _doc(audit / 'cleanup.json')
    _need(rows == seal['cleanup'] and len(rows) == 2 and rows[0]['baseline'] == rows[1]['baseline']
          and rows[0]['pid'] != rows[1]['pid'] and len(seal['locks']) == 5
          and _doc(audit / 'locks.json') == seal['locks'], 'pair cleanup or locks')
    for slot, row in zip(('P1', 'P2'), rows):
        root = cap / 'native' / slot
        watch = _doc(root / 'watch.json', row['watch'])
        finish = _doc(root / 'finish.json', row['finish'])
        signed = _doc(root / 'receipt.json')
        _need(row['slot'] == slot and type(row['pid']) is int and row['pid'] > 0
              and row['pid'] == watch['pid'] == watch['waitPid'] == finish['pid'] == signed['pid']
              and row['exited'] == watch['exit'] == 0 and not watch['fault']
              and row['absent'] is row['deleted'] is watch['gone'] is watch['deleted'] is True
              and watch['trust'] == finish['baseline']['trust'] and _sha(_encode(finish['baseline'])) == row['baseline']
              and finish['deleted'] is signed['activeTablesEmpty'] is signed['episodes'][0]['clearedTables'] is True
              and finish['absent']['procErrno'] == 3 and not os.path.lexists(work / slot), 'cleanup ' + slot)
    for src in (tx / 'metrics.json', tx / 'receipt.json', tx / 'claim.json',
                audit / 'locks.json', audit / 'cleanup.json'):
        _publish(out / src.name, _read(src))
    return finished


def execute(window: dict, job: Path, before_native: Callable[[], None]) -> Path:
    """Return the absolute 135 finished.json. Any failure is terminal for this job."""
    job = Path(job).absolute()
    job = job.parent.resolve(strict=True) / job.name
    _private(job)
    folder = job / 'cold'
    folder.mkdir(mode=0o700)
    phase = 'window'
    try:
        data = _encode(window)
        w, pin = json.loads(data), _sha(data)
        _need(callable(before_native) and not os.path.lexists(job / 'paths.json'), 'callback or occupied job')
        _authorize(w)
        phase = 'paths'
        empty = []
        try:
            out = _new('batch' + str(w['round']))
            empty.append(out)
            work = _new('dda-probe129')
            empty.append(work)
            paths = _encode(dict(out=str(out), work=str(work)))
            _publish(job / 'paths.json', paths)
        except BaseException:
            for path in empty:
                with suppress(OSError):
                    path.rmdir()
            raise
        roots = {p: _private(p) for p in (job, folder, out, work)}
        identity = dict(source={**RUNNER, 'window.json': pin}, pin=pin, gate=GATE,
                        proof=PROOF, slot=work.name, out=out.name)
        phase = 'stage'
        runner = _stage(folder, data)

        def check():
            _need(all(_private(p) == key for p, key in roots.items()) and
                  _read(job / 'paths.json') == paths, 'directory identity')
            _need(not any(os.path.lexists(out / f) for f in ('failure.json', 'STOP.json')), '135 stopped')
            _check_stage(runner, identity)

        check()
        phase = 'test'
        _invoke('test', runner, out, work, pin)
        check()
        test = _doc(out / 'test-clock.json')
        gate = _doc(out / 'gate.json', test['gate'])
        _need(test['identity'] == identity and gate['native'] == 0 and gate['window'] == pin
              and gate['review'] == w['review'] and not any(work.iterdir()), 'test identity')
        phase = 'before_native'
        before_native()
        _need(_encode(window) == data, 'window changed')
        _authorize(w)
        check()
        phase = 'run'
        _invoke('run', runner, out, work, pin)
        phase = 'readback'
        check()
        finished = _results(out, work, w, identity)
        phase = 'cleanup'
        check()
        discard = [work] + [out / k for k in ('admission-home', 'preflight', 'evidence', 'transaction')]
        _need(all(p.resolve() == p and p.is_dir() for p in discard), 'unexpected cleanup path')
        for path in discard:
            shutil.rmtree(path)
        for name in DEPS:
            (folder / name).unlink()
        return finished
    except BaseException as exc:
        try:
            _publish(folder / 'error.json', _encode(dict(phase=phase, type=type(exc).__name__, reason=str(exc))))
        except Exception:
            pass  # Do not mask the original failure if evidence storage itself failed.
        raise
