"""Run one externally pinned 2 x 2 native throughput experiment. No approval writer."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from limits import (CAP, DELAY, MAX_RSS, PRESSURE, REGISTRY, TOTAL, Samples, check, decide, encode,
                    now, pin, pressure_guard, private, read, sample, sha, unique_workers, write)

PARENT = 'ed1941ef1ecc048314d64cee5c21f9b9f4351aca91bca5e33d15acf71cbd2393'
PUBLICATION = 'd16036959e45b8dff9cd570c904ad2f9548f252bb48d28e99abd2f2ed1f4efe0'
PUBLIC_FILE = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives/resident-finished-0348-bacca8d8af84b586.json'
MODEL = 'a4f838220c3c1df13d6622e856d9784f4bf8fd16bc4ab4cb4f4093c25294e91e'
DATA = ('A', 'B')
PY = [sys.executable, '-I', '-B', '-S']


def sources():
    return dict({k: pin(HERE/k) for k in ('coordinator.py', 'limits.py', 'trial.py', 'PRESET.md')},
                clock=pin(HERE.parent/'prefix_delta/phase_time.py'), pressure=PRESSURE)


def lane(t, audit):
    private(t.parent, True)
    private(t, True)
    check(t.parent.parent == Path('/private/tmp') and
          re.fullmatch(r'dda-resident\.[A-Za-z0-9]{8}', t.parent.name) and
          re.fullmatch('en[0-9a-f]{12}', t.name), 'unrecognized trial root')
    p = t/'pending'
    v = read(p/'request.json', audit['request'])
    s = read(p/'study.json', audit['study'])
    cp = read(p/'fork.json', audit['fork'])
    check(str(t) == v['root'] == audit['root'] and s['run'] == t.name and
          audit['study'] == v['study'] and audit['code'] == s['code'] and
          audit['fork'] == v['fork'] and audit['table'] == v['table'] and audit['authorized'] is False and
          audit['runner'] == v['files']['source/run.py'] == pin(p/'source/run.py') and
          v['files']['source/macos_pressure.py'] == PRESSURE and
          v['groups'] == s['groups'] == [['a', 'b']] and v['schema'] == 'endurance/1' and
          v['mode'] == 'series' and v['cap'] == s['cap'] == CAP and
          v['privateUpdates'] == s['privateUpdates'] == CAP and
          v['delay'] == s['delay'] == DELAY and v['updates'] == v['officialUpdates'] == 0 and
          v['training'] is False and s['training'] is False and s['holdout'] is False and
          s['officialUpdates'] == s['retries'] == 0 and s['games'] == CAP*2 and
          s['opening'] == 27255 and s['engineStarts'] == 2 and
          s['publication'] == PUBLICATION and s['model'] == MODEL and
          s['parent'] == v['parent'] == PARENT == sha(encode(dict(cp, cursor=12441))) and
          cp['cursor'] == s['cursor'] and s['domain'] == audit['domain'] == 'endurance/1/'+t.name and
          s['limits']['process'] == 1500 and s['limits']['total'] == TOTAL, 'scope drift')
    return dict(run=t.name, root=str(t), request=audit['request'], study=v['study'], runner=audit['runner'],
                code=s['code'], fork=v['fork'], cursor=cp['cursor'], domain=s['domain'],
                keys=[k for slot in 'ab' for k in v['table'][slot]['keys']])


def disjoint(lanes):
    check(len(lanes) == 2, 'two controllers required')
    a, b = lanes
    check(a['code'] == b['code'] and abs(a['cursor']-b['cursor']) >= 2**23, 'overlapping capacity')
    for field in ('root', 'run', 'request', 'study', 'fork', 'domain'):
        check(a[field] != b[field], 'shared '+field)
    check(Path(a['root']).parent != Path(b['root']).parent and
          all(len(x['keys']) == 2*CAP for x in lanes) and
          len(set(a['keys']+b['keys'])) == 4*CAP, 'shared games or trees')


def plan(folder):
    lanes = []
    for name in DATA:
        reviewed = read(folder/(name+'.inspect.json'))
        lanes.append(lane(Path(reviewed['root']), reviewed))
    disjoint(lanes)
    check(pin(PUBLIC_FILE) == PUBLICATION, 'published state drift')
    return dict(schema='quad-endurance/1', controllers=lanes, source=sources(),
                engines=4, cap=CAP, games=4*CAP, pairsPerChain=CAP, privateUpdates=2*CAP,
                officialUpdates=0, retries=0, delay=DELAY, rss=MAX_RSS, wall=TOTAL,
                publication=PUBLICATION, parent=PARENT, clock='CLOCK_MONOTONIC')


def validate_grants(v, digest, expected, root, current_time):
    private(root, True)
    lanes = v['controllers']
    check(len(expected) == 2 and expected[0] != expected[1] and
          sha(encode(v)) == digest, 'approval binding')
    seals = []
    for i, c in enumerate(lanes):
        grant = root/(c['run']+'.json')
        ticket = root/(c['run']+'.quad.json')
        private(grant)
        private(ticket)
        g = read(grant, expected[i])
        check(type(g['expires']) is int and g['expires'] > current_time+TOTAL and
              encode(g) == encode(dict(schema='endurance-approval/1', request=c['request'],
               study=c['study'], run=c['run'], parent=PARENT, fork=c['fork'],
               engineStarts=2, cap=CAP, games=CAP*2, delay=DELAY, retries=0,
               privateUpdates=CAP, process=1500, total=TOTAL, officialUpdates=0,
               training=False, expires=g['expires'])), 'grant fields or expiry')
        binding = read(ticket)
        check(binding == dict(schema='endurance-pair/1', run=c['run'], request=c['request'],
                              peer=lanes[1-i]['run'], approval=expected[i], quad=digest), 'pair proof')
        check(not any(os.path.lexists(root/(c['run']+suffix)) for suffix in ('.spent.json','.revoked'))
              and not any(os.path.lexists(Path(c['root'])/k) for k in
                          ('claim.json','spent.json','complete.json','revoked','hot','wave-a-b',
                           'unit-a','unit-b','failed.json')), 'used or revoked')
        seals.append(sha(encode(binding)))
    return seals


@contextmanager
def registry_lock():
    private(REGISTRY, True)
    fd = os.open(REGISTRY/'dispatcher.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def revoke(roots):
    errors = []
    for t in roots:
        try:
            if not os.path.lexists(t/'revoked'):
                write(t/'revoked', dict(reason='quad cancellation', at=now()))
        except OSError as ex:
            errors.append([t.name, ex.errno])
    return errors


def joinable(born, samples, at):
    return (born is not None and born['at'] > 0 and samples.ready(born['at'], at)
            and born['pid'] == samples.pids[1])


def launch(root, name, c, approval):
    t = Path(c['root'])
    entry = t/'pending/source/run.py'
    check(pin(entry) == c['runner'] and pin(t/'pending/request.json') == c['request'], 'runner drift')
    with (root/(name+'.out')).open('xb') as out:
        return subprocess.Popen([*PY, entry, c['request'], approval], stdin=subprocess.DEVNULL,
                                stdout=out, stderr=subprocess.STDOUT, close_fds=True)


def run(root, digest, grants):
    private(root, True)
    v = read(root/'quad.json', digest)
    check(v == plan(root), 'quad source or plan drift')
    lanes = v['controllers']
    ts = [Path(c['root']) for c in lanes]
    streams = [Samples(), Samples()]
    monitor = pressure_guard()
    previous = '0'*64
    processes = []
    start = now()
    ticks = 0
    peak = warnings = full = 0

    def abort(sig, frame):
        raise InterruptedError('parent signal '+str(sig))

    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, abort)

    with registry_lock():
        seals = validate_grants(v, digest, grants, REGISTRY, time.time())
        claim = dict(quad=digest, approvals=grants, bindings=seals, at=now(), owner=os.getpid())
        write(REGISTRY/('quad-'+digest+'.spent.json'), claim)
        write(root/'quad.claim.json', claim)
        try:
            with (root/'host.jsonl').open('xb') as log:
                while True:
                    for i, proc in enumerate(processes):
                        t = ts[i]
                        check(not any(os.path.lexists(t/p) for p in
                              ('failed.json','revoked','wave-a-b/first.json','output/a/first.json',
                               'output/b/first.json')), DATA[i]+' worker failure or revoked')
                        code = proc.poll()
                        check(code in (None,0), DATA[i]+' controller exit '+str(code))
                        streams[i].tail(t/'wave-a-b/resources.jsonl', final=code == 0)
                        if code == 0:
                            check(len(processes) == 2 and (t/'complete.json').is_file(),
                                  'premature exit')
                    born = ts[0]/'output/b/created.json'
                    head = read(born) if len(processes) == 1 and born.is_file() and streams[0].ready(0, now()) else None
                    host = sample(root)
                    at = now()
                    site = 'dispatch' if not processes or joinable(head, streams[0], at) else 'watch'
                    used = sum(x.amount() for x in streams)
                    category, issues = decide(monitor, site, at, host, used)
                    ticks += 1
                    peak = max(peak,used)
                    warnings += category == 'warning'
                    full += sum(len(s.latest) for s in streams) == 4
                    row = dict(n=ticks, previous=previous, at=at, raw=host, site=site, rss=used,
                               positions=[s.seq for s in streams], choice=category, hit=issues)
                    line = encode(row)
                    log.write(line)
                    log.flush()
                    os.fsync(log.fileno())
                    previous = sha(line)
                    check(not issues, 'quad resource stop '+str(issues))
                    unique_workers(streams)
                    check(at-start < TOTAL, 'quad wall limit')
                    if len(processes) == 1:
                        check(at-start < 180, 'second release deadline')
                    if site == 'dispatch':
                        i = len(processes)
                        check(i < 2 and all(p.poll() is None for p in processes), 'controller exit')
                        proc = launch(root, DATA[i], lanes[i], grants[i])
                        processes.append(proc)
                        write(root/(DATA[i]+'.launch.json'), dict(pid=proc.pid, request=lanes[i]['request'],
                              at=now(), n=ticks, previous=previous))
                    if len(processes) == 2 and all(p.returncode == 0 for p in processes):
                        break
                    time.sleep(0.15)
            check(full > 0 and len(unique_workers(streams)) == 4 and pin(PUBLIC_FILE) == PUBLICATION,
                  'missing four-way sampling or published state changed')
            for j,t in enumerate(ts):
                check(pin(t/'claim.json') == pin(REGISTRY/(t.name+'.spent.json'))
                      and read(t/'claim.json')['approval'] == grants[j], 'spent mismatch')
            write(root/'complete.json', dict(quad=digest, ticks=ticks, warnings=warnings,
                  allFour=full, peak=peak, last=previous, digest=pin(root/'host.jsonl'),
                  controllers=[p.pid for p in processes], begin=start, end=now()))
        except BaseException as exc:
            for sig in (signal.SIGTERM, signal.SIGINT):
                signal.signal(sig, signal.SIG_IGN)
            stamp = now()
            problems = revoke(ts)
            failure = dict(quad=digest, at=stamp, n=ticks, kind=type(exc).__name__,
                           reason=str(exc)[:350].replace(str(Path.home()), '$HOME'),
                           cancellationErrors=problems, controllers=[p.pid for p in processes])
            try:
                write(root/'first.json', failure)
            finally:
                # The owners retain their wait4, process identity and teardown responsibilities.
                # Never signal a game PID obtained from a file.
                remaining = []
                for p in processes:
                    try:
                        p.wait(timeout=max(30, start+TOTAL+30-now()))
                    except subprocess.TimeoutExpired:
                        remaining.append(p.pid)
                write(root/'recovery.json', dict(at=now(), unresolved=remaining,
                      codes=[p.poll() for p in processes]))
            raise


if __name__ == '__main__':
    os.umask(0o077)
    run(Path(sys.argv[1]), sys.argv[2], sys.argv[3:])
