"""Limits outside the two original pair controllers. No game or optimizer imports."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time

HERE = Path(__file__).resolve().parent
PRESSURE = '4e922531499faae19953d3b31d850bfd21c10ea2de7e6105bc6ed99a82b4a95e'
REGISTRY = Path('/private/tmp/dda-endurance-approvals')
MAX_RSS = 4 * 2**30
MIN_PHYSICAL = 12 * 2**30
MIN_DISK = 12 * 2**30
TOTAL = 2100
DELAY = 4
CAP = 25


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def encode(x):
    return (json.dumps(x, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n').encode()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def pin(f):
    check(not f.is_symlink() and f.is_file() and f.stat().st_nlink == 1, 'not a regular file '+f.name)
    with f.open('rb') as stream:
        h = hashlib.sha256()
        for block in iter(lambda: stream.read(1048576), b''):
            h.update(block)
        return h.hexdigest()


def read(f, expected=None):
    check(not f.is_symlink() and f.is_file(), 'absent or linked '+f.name)
    b = f.read_bytes()
    value = json.loads(b)
    check(b == encode(value) and (expected is None or sha(b) == expected), 'changed '+f.name)
    return value


def write(f, data):
    with f.open('xb') as stream:
        stream.write(encode(data))
        stream.flush()
        os.fsync(stream.fileno())


def private(path, folder=False):
    st = path.stat()
    check(path == path.resolve() and st.st_uid == os.getuid() and
          (path.is_dir() and st.st_mode & 0o777 == 0o700 if folder else
           path.is_file() and st.st_mode & 0o777 == 0o600 and st.st_nlink == 1), 'private '+path.name)


def now():
    return time.clock_gettime(time.CLOCK_MONOTONIC)


def mac_value(name, typ):
    val = typ()
    size = ctypes.c_size_t(ctypes.sizeof(val))
    status = ctypes.CDLL(None, use_errno=True).sysctlbyname(
        name, ctypes.byref(val), ctypes.byref(size), None, 0)
    if status or size.value != ctypes.sizeof(val):
        raise OSError(ctypes.get_errno(), 'unavailable resource '+name.decode())
    return val.value


def sample(root):
    return dict(disk=shutil.disk_usage(root).free, physical=mac_value(b'hw.memsize', ctypes.c_uint64),
                pressure=mac_value(b'kern.memorystatus_vm_pressure_level', ctypes.c_int))


def pressure_guard():
    location = HERE.parent/'host_guard'
    check(pin(location/'macos_pressure.py') == PRESSURE, 'pressure source')
    sys.path.insert(0, str(location))
    try:
        from macos_pressure import PressureGuard
        return PressureGuard()
    finally:
        sys.path.pop(0)


def decide(guard, site, at, host, rss):
    choice = guard.observe(host['pressure'], at, site)
    issues = []
    if choice not in ('normal', 'warning', 'critical-grace'):
        issues.append('pressure')
    for k, low in [('physical', MIN_PHYSICAL), ('disk', MIN_DISK)]:
        if type(host[k]) is not int or host[k] < low:
            issues.append(k)
    if type(rss) is not int or not 0 <= rss <= MAX_RSS:
        issues.append('rss')
    return choice, issues


class Samples:
    """Each lane appends one fsynced resource log. Never consume a partial final record."""
    def __init__(self):
        self.seq = 0
        self.offset = 0
        self.prev = '0'*64
        self.last = 0
        self.latest = {}
        self.pids = {}
        self.peaks = {}
        self.identity = None

    def accept(self, item):
        x = item['data']
        check(item['kind'] == 'guard' and x['seq'] == self.seq+1 and x['previous'] == self.prev
              and x['at'] >= self.last and x['scope'] == 'wave-a-b' and not x['injected'],
              'broken resource stream')
        check(not x['hit'] and not x['errors'], 'lane resource refusal')
        i, pid = x['ordinal'], x['pid']
        if x['site'] in ('host.account', 'peer.account', 'wait4.peak'):
            check(i in (0, 1) and type(pid) is int and pid > 1 and i not in self.peaks and
                  type(x['one']) is int and 0 < x['one'] <= 1536*2**20, 'lane sample')
            check(self.pids.setdefault(i, pid) == pid and
                  len(set(self.pids.values())) == len(self.pids), 'lane identity')
            if x['site'] == 'wait4.peak':
                check(i in self.latest, 'missing live sample')
                self.peaks[i] = x['one']
                del self.latest[i]
            else:
                self.latest[i] = (x['one'], x['at'])
        self.seq += 1
        self.last = x['at']
        self.prev = sha(encode(x))

    def tail(self, path, final=False):
        if not path.exists():
            check(not final and not self.seq, 'missing resource journal')
            return
        st = path.stat()
        check(st.st_size >= self.offset and not path.is_symlink(), 'truncated resource journal')
        if self.identity is None:
            self.identity = (st.st_dev, st.st_ino)
        check(self.identity == (st.st_dev, st.st_ino), 'resource journal replaced')
        with path.open('rb') as f:
            f.seek(self.offset)
            for b in f:
                if not b.endswith(b'\n'):
                    check(not final, 'partial resource row')
                    break
                self.accept(json.loads(b))
                self.offset += len(b)
        if final:
            check(len(self.peaks) == 2 and not self.latest and self.seq > 0, 'missing reaping samples')

    def amount(self):
        return sum(v[0] for v in self.latest.values())

    def ready(self, second_at, t):
        return (t >= second_at+DELAY and len(self.latest) == 2 and
                all(0 <= t-v[1] < 2 for v in self.latest.values()))


def unique_workers(streams):
    pids = [pid for s in streams for pid in s.pids.values()]
    check(len(pids) == len(set(pids)), 'duplicate engine PID')
    return pids
