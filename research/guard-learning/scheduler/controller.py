"""A bounded, single-writer dispatcher. Only a sealed batch can be recovered in place."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time


def require(test, message):
    if not test:
        raise ValueError(message)


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n').encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path, pin=None):
    require(not path.is_symlink() and path.is_file(), 'missing or linked '+path.name)
    raw = path.read_bytes()
    require(pin is None or digest(raw) == pin, 'changed '+path.name)
    value = json.loads(raw)
    require(encode(value) == raw, 'noncanonical '+path.name)
    return value


def sync(directory):
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def save(path, value, *, replace=False):
    """Atomic publish. Even on a crash no reader sees half of a registration."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.writing-')
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(encode(value))
            f.flush()
            os.fsync(f.fileno())
        if replace:
            os.replace(tmp, path)
        else:
            os.link(tmp, path)
        sync(path.parent)
    finally:
        Path(tmp).unlink(missing_ok=True)


@contextmanager
def exclusive(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(not root.is_symlink(), 'linked run root')
    fd = os.open(root/'dispatcher.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def control(folder, command):
    require(folder.is_dir() and not folder.is_symlink(), 'unknown run')
    if command == 'resume':
        (folder/'pause').unlink(missing_ok=True)
        sync(folder)
    else:
        require(command in ('pause', 'stop'), 'bad control')
        if not (folder/command).exists():
            save(folder/command, dict(at=time.time()))


class Dispatcher:
    """backend.prepare is read-only. execute consumes one window. verify never launches."""
    def __init__(self, root, plan, backend, *, wait_paused=False):
        self.root = root
        self.plan = plan
        self.backend = backend
        self.pin = digest(encode(plan))
        self.folder = root/self.pin
        self.file = self.folder/'state.json'
        self.active = root/'in-flight.json'
        self.interrupted = False
        self.wait_paused = wait_paused

    def record(self, phase, **changes):
        now = time.time()
        data = dict(self.state, phase=phase, changed=now, **changes)
        save(self.file, data, replace=True)
        self.state = data

    def start(self):
        self.folder.mkdir(mode=0o700, exist_ok=True)
        require(not self.folder.is_symlink(), 'linked run')
        if self.file.exists():
            self.state = read(self.file)
            require(self.state['id'] == self.pin and read(self.folder/'plan.json', self.pin)
                    == self.plan, 'different run')
            require(self.state['grant'] == getattr(self.backend, 'grant_pin', None),
                    'changed approval')
            parent = self.plan['parent']
            require(len(self.state['history']) <= self.plan['batches'], 'excess history')
            for index, row in enumerate(self.state['history'], 1):
                window = read(self.folder/('batch-%05d' % index)/'window.json', row['window'])
                require(parent['state'] == row['previous'] == window['state'] and
                        parent['cursor'] == row['start'] == window['start'] and
                        parent['model'] == window['model'] and row['batch'] == window['batch']
                        and parent['step'] == window['step'], 'history drift')
                parent = row['child']
            require(parent == self.state['parent'], 'head drift')
            if self.state['phase'] in ('RUNNING','SEALED'):
                pending = self.state['pending']
                count = len(self.state['history'])
                require(count < self.plan['batches'] and pending['parent'] == parent
                        and pending['name'] == 'batch-%05d' % (count+1)
                        and pending['identity'] == dict(run=self.pin, index=count+1,
                            window=digest(encode(pending['window']))), 'pending drift')
            return
        if (self.folder/'plan.json').exists():
            require(read(self.folder/'plan.json', self.pin) == self.plan, 'changed plan')
        else:
            save(self.folder/'plan.json', self.plan)
        now = time.time()
        self.state = dict(id=self.pin, grant=getattr(self.backend, 'grant_pin', None),
                          started=now, deadline=now+self.plan['seconds'],
                          parent=self.plan['parent'], history=[], pending=None)
        self.record('READY')

    def requested(self):
        if self.interrupted or (self.folder/'stop').exists():
            return 'STOPPED'
        if time.monotonic() >= self.limit or time.time() >= self.state['deadline']:
            return 'EXPIRED'
        if (self.folder/'pause').exists():
            return 'PAUSED'
        return None

    def boundary(self):
        reason = self.requested()
        if reason == 'PAUSED' and self.wait_paused:
            self.record('PAUSED')
            while reason == 'PAUSED':
                time.sleep(0.5)
                reason = self.requested()
            if not reason:
                self.record('READY')
        return reason

    def before_native(self):
        # An in-flight pause drains one batch. Revocation/stop/expiry blocks a new engine.
        require(self.requested() in (None, 'PAUSED'), 'withdrawn before launch')
        self.backend.authorize()

    def release(self, identity):
        require(read(self.active) == identity, 'wrong active batch')
        self.active.unlink()
        sync(self.root)

    def finish(self):
        item = self.state['pending']
        job = self.folder/item['name']
        self.backend.check_code()
        verified = self.backend.verify(item, job)
        parent = self.state['parent']
        child = verified['child']
        require(verified['status'] in ('PASS', 'SKIP') and verified['batch'] ==
                item['window']['batch'] and verified['previous'] == parent['state']
                and verified['start'] == parent['cursor'], 'unexpected result')
        passed = verified['status'] == 'PASS'
        width = self.plan.get('pairsPerWindow', 1)
        if 'pairBatches' in self.plan:
            width = min(width, self.plan['pairBatches']-width*len(self.state['history']))
        require(verified.get('pairs', 1) == width and (width == 1 or passed), 'partial window')
        require(child['step'] == parent['step'] + width * int(passed)
                and child['cursor'] == parent['cursor'] + verified['draws'] + verified['retired']
                and (not passed or child['state'] != parent['state']), 'invalid advancement')
        end = time.time()
        row = dict(verified, began=item['began'], sealed=item['sealed'], ended=end,
                   window=digest(encode(item['window'])), prepared=item['prepared'])
        history = self.state['history']+[row]
        # Save the next parent before removing the global in-flight fence.
        self.record('READY' if passed else 'SKIPPED', history=history, pending=None,
                    parent=child, completed=item['identity'])
        self.release(item['identity'])

    def drive(self):
        with exclusive(self.root):
            self.start()
            if self.active.exists():
                owner = read(self.active)
                require(owner['run'] == self.pin, 'unresolved batch in another run')
                if self.state.get('completed') == owner:
                    self.release(owner)
                elif self.state['phase'] == 'RUNNING':
                    self.record('UNCERTAIN', error='interrupted after dispatch intent; inspect original locks')
                    return self.state
                else:
                    require(self.state['phase'] in ('FAILED','UNCERTAIN','SEALED'),
                            'orphaned batch')
            if self.state['phase'] not in ('READY', 'RUNNING', 'SEALED', 'PAUSED'):
                return self.state
            if self.state['phase'] == 'PAUSED' and not (self.folder/'pause').exists():
                self.record('READY')
            self.limit = time.monotonic()+min(self.plan['seconds'], self.state['deadline']-time.time())
            try:
                if self.state['phase'] == 'RUNNING':
                    raise ValueError('missing dispatch fence')
                if self.state['phase'] == 'SEALED':
                    require(read(self.active) == self.state['pending']['identity'], 'lost sealed fence')
                    self.finish()
                while self.state['phase'] != 'SKIPPED':
                    count = len(self.state['history'])
                    reason = 'COMPLETE' if count >= self.plan['batches'] else self.boundary()
                    if reason:
                        self.record(reason)
                        break
                    self.backend.authorize()
                    began = time.time()
                    parent = self.state['parent']
                    proposal = self.backend.prepare(parent, count)
                    w = proposal['window']
                    require((w['state'], w['model'], w['start'], w['step']) ==
                            (parent['state'], parent['model'], parent['cursor'], parent['step']),
                            'parent drift')
                    reason = self.requested()
                    if reason == 'PAUSED' and self.wait_paused:
                        continue  # Discard a stale draft and re-check the parent on resume.
                    if reason:
                        self.record(reason)
                        break
                    self.before_native()
                    job = self.folder/('batch-%05d' % (count+1))
                    job.mkdir(mode=0o700)
                    identity = dict(run=self.pin, index=count+1, window=digest(encode(w)))
                    save(job/'window.json', w)
                    item = dict(name=job.name, identity=identity, window=w, began=began,
                                prepared=time.time(), parent=parent)
                    self.record('RUNNING', pending=item)
                    save(self.active, identity)
                    path = self.backend.execute(proposal, job, self.before_native)
                    sealed = dict(item, path=str(path), hash=digest(path.read_bytes()), sealed=time.time())
                    self.record('SEALED', pending=sealed)
                    self.finish()
            except Exception as exc:
                # Never clear an unresolved fence or issue a substitute batch.
                self.record('FAILED', error=type(exc).__name__+': '+str(exc),
                            failurePhase=self.state['phase'])
                raise
            return self.state


def summary(state):
    results = state['history']
    batches = sum(r.get('pairs', 1) for r in results)
    elapsed = results[-1]['ended'] - results[0]['began'] if results else 0
    return dict(id=state['id'], phase=state['phase'], parent=state['parent'],
                current=state['pending']['window']['batch'] if state['pending'] else None,
                started=state['started'], deadline=state['deadline'],
                error=state.get('error'), batches=batches, accepted=2*batches,
                seconds=elapsed, updates=sum(r.get('pairs', 1) for r in results if r['status']=='PASS'),
                draws=sum(r['draws'] for r in results), retired=sum(r['retired'] for r in results),
                multi=sum(r['multi'] for r in results), valid=sum(r['valid'] for r in results),
                reviewSeconds=sum(r.get('reviewSeconds', 0) for r in results),
                gapSeconds=[b['prepared']-a['ended'] for a,b in zip(results,results[1:])])
