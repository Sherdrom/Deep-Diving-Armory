"""Only the host may update the policy after both slots have reported."""
import json
import threading
import time
from pathlib import Path
import controller as queue
import hot
import learner

need = hot.need


class Broker:
    def __init__(self, t, request):
        self.t = t
        self.request = request
        self.keys = request['table']
        self.pairs = [g for g in request['groups'] for _ in range(request['cap'])]
        self.arrived = [set() for _ in self.pairs]
        self.loaded = {}
        self.cleared = {}
        self.condition = threading.Condition()
        self.failure = None
        self.current = -1
        self.cp = queue.read(t/'pending/fork.json', request['fork'])
        self.plan = dict(parent=hot.anchor(self.cp), batches=len(self.pairs),
                         seconds=900, scope='disposable-validation', release=hot.key(request))
        self.lease = None
        if request['schema'] == 'resident-training/1':
            import lease
            self.lease = lease.Lease(request)
            self.plan['scope'] = 'resident-training'
        self.dispatch = queue.Dispatcher(t/'hot', self.plan, self)
        self.thread = threading.Thread(target=self.run, daemon=True, name='pair-dispatcher')
        self.thread.start()

    def authorize(self):
        need(not self.failure and not (self.t/'revoked').exists(), 'cancelled')
        if self.lease:
            self.lease.check()

    def check_code(self):
        self.authorize()
        for f in ('broker.py', 'learner.py', 'controller.py', 'hot.py', 'head.py'):
            p = Path(__file__).parent/f
            need(queue.digest(p.read_bytes()) == self.request['files']['source/'+f], 'changed '+f)

    def abort(self, exc):
        with self.condition:
            self.failure = self.failure or str(exc)[:220] or 'aborted'
            self.condition.notify_all()

    def run(self):
        try:
            result = self.dispatch.drive()
            need(result['phase'] == 'COMPLETE', 'dispatch '+result['phase'])
            with self.condition:
                self.current = len(self.pairs)
                self.condition.notify_all()
        except BaseException as exc:
            self.abort(exc)

    def wait(self, n, seconds=15, poll=None):
        end = time.monotonic()+seconds
        while True:
            with self.condition:
                need(not self.failure, self.failure)
                if self.current == n:
                    return
                need(self.current < n and time.monotonic() < end, 'pair rendezvous timeout')
                self.condition.wait(.15)
            if poll:
                poll()

    def prepare(self, parent, n):
        need(hot.anchor(self.cp) == parent, 'replacement parent')
        names = self.pairs[n]
        return dict(window=dict(state=parent['state'], model=parent['model'], step=parent['step'],
                    start=parent['cursor'], batch=f'pair-{n}', n=n, names=names,
                    games=[self.keys[k]['keys'][n%2] for k in names]))

    def deliver(self, host, i):
        n = self.request['groups'].index(
            next(g for g in self.request['groups'] if host.name in g))*2+i
        self.wait(n)
        self.authorize()
        with self.condition:
            slot = self.pairs[n].index(host.name)
            game = self.keys[host.name]['keys'][i]
            a = hot.packet(self.cp, game, i, slot)
            need(self.current == n and game == host.jobs[i]['episode'], 'stale delivery')
            queue.save(host.p/f'packet{i}.json', a)
            # For official runs the private first packet doubles as the start signal.
            # It must not exist while the other worker is still inside Boot().
            if i or not self.lease:
                queue.save(host.w/f'packet{i}.json', a)

    def start_ready(self, host):
        """Nonblocking. Called from the normal identity/resource poll before first stage."""
        if not self.lease or getattr(host, 'joined', False):
            return True
        private = host.w/'packet0.json'
        need(not private.exists() and not private.is_symlink(), 'premature packet')
        tape = host.w/'capture/events.jsonl'
        if not tape.is_file():
            return False
        raw = tape.read_bytes()
        if not raw.endswith(b'\n') or b'"kind":"ready"' not in raw:
            return False
        ev = [json.loads(line) for line in raw.splitlines()]
        need([x['kind'] for x in ev] == ['boot','hook','hook','content','ready'] and
             all(x['pid']==host.pid and not x['game'] and x['tick']==0 for x in ev), 'boot sequence')
        ready = ev[-1]['data']
        need(ready['peer'] is None and ready['started'] is False and ready['steam'] is False
             and ready['clients']==0 and ready['errors']==[], 'offline condition')
        self.authorize()
        with self.condition:
            status = host.status
            now = time.clock_gettime(time.CLOCK_MONOTONIC)
            last = status['samples'][-1]
            need(status['pid']==host.pid==last['pid'] and last['exe']==host.exe
                 and last['kind']=='live' and status['staged'] is None
                 and ev[-1]['mono']<=now<status['cold'], 'cold identity or deadline')
            pair = self.pairs[0]
            need(self.current==0 and host.name in pair and not self.failure, 'stale start')
            proof = dict(pid=host.pid, prefix=queue.digest(raw), ready=ev[-1]['mono'])
            need(self.loaded.setdefault(host.name, proof)==proof, 'boot prefix changed')
            if set(self.loaded) != set(pair):
                return False
            need(len(set(x['pid'] for x in self.loaded.values()))==2, 'boot PID reuse')
            packet = queue.read(host.p/'packet0.json')
            need(packet==hot.packet(self.cp, host.jobs[0]['episode'], 0, pair.index(host.name)),
                 'changed cold packet')
            queue.save(host.p/'cold-join.json', dict(workers=self.loaded,at=now,
                       sample=len(status['samples']), packet=hot.key(packet)))
            queue.save(private, packet)
            host.joined = True
            return True

    def clear_ready(self, host, cwd):
        """Keep polling both children while they finish their independent cleanup.

        Synchronize before the native offer starts its existing 25s clock. No
        write to gate0.ack occurs here. Full review still runs on both prefixes.
        """
        if getattr(host, 'paired', False):
            return True
        marker, answer = cwd/'pair.ready', cwd/'pair.open'
        for path in (answer, cwd/'gate0.ready', cwd/'gate0.ack'):
            need(not path.exists() and not path.is_symlink(), 'early pair release')
        need(not marker.is_symlink(), 'linked peer marker')
        if not marker.exists():
            need(host.name not in self.cleared, 'lost peer marker')
            return False
        self.authorize()
        s = host.status
        game = host.jobs[0]['episode']
        stamp = queue.digest(f"{host.pid}:{s['nonce']}:{game}".encode())
        need(marker.is_file() and marker.stat().st_nlink==1 and marker.read_bytes()==stamp.encode(),
             'peer marker identity')
        with self.condition:
            now = time.clock_gettime(time.CLOCK_MONOTONIC)
            sample = s['samples'][-1]
            names = self.pairs[0]
            need(self.lease and self.request['cap']==2 and self.current==0 and
                 host.name in names and not self.failure and host.joined and
                 s['pid']==host.pid==sample['pid'] and sample['exe']==host.exe and
                 sample['kind']=='live' and s['stageSend']<=sample['at']<=now<s['hard'],
                 'peer identity or deadline')
            if host.name not in self.cleared:
                raw = (host.w/'capture/events.jsonl').read_bytes()
                need(raw.endswith(b'\n'), 'torn cleanup')
                end = json.loads(raw.splitlines()[-1])
                need(end['kind']=='retention' and end['game']==game and end['pid']==host.pid
                     and end['data']['index']==0 and s['stageSend']<=end['mono']<=now,
                     'unbound cleanup')
                self.cleared[host.name] = dict(pid=host.pid, stamp=stamp, prefix=queue.digest(raw),
                                               ready=end['mono'])
            need(now-min(d['ready'] for d in self.cleared.values()) < 120, 'peer cleanup timeout')
            if set(self.cleared) != set(names):
                return False
            need(len({d['pid'] for d in self.cleared.values()})==2, 'peer PID reuse')
            queue.save(host.p/'clear-join.json',dict(workers=self.cleared, at=now, sample=len(s['samples'])))
            queue.save(answer, stamp)
            host.paired = True
            return True

    def barrier(self, host, i, records, sample, status):
        with self.condition:
            n = self.current
            need(0 <= n < len(self.pairs) and n%2 == i and host.name in self.pairs[n]
                 and host.name not in self.arrived[n], 'late or duplicate gate')
            need(queue.read(host.p/f'decision{i}.json') == records[-1], 'decision changed')
            self.arrived[n].add(host.name)
            self.condition.notify_all()
        if i == 0 and self.request['cap'] == 2:
            # Keep monitoring while the other slot and the update complete.
            def poll():
                host.check('host.before_sample')
                sample()
            self.wait(n+1, 20, poll)
            self.deliver(host, 1)
            import verify115
            verify115.live(sample(), status, host.exe)
            host.guard = host.check('gate.send')

    def execute(self, proposal, job, before):
        before()
        w = proposal['window']
        n, i = w['n'], w['n'] % 2
        if self.lease:
            self.lease.reserve(w, job)
        with self.condition:
            need(self.current == n-1, 'skipped batch')
            self.current = n
            self.condition.notify_all()
            while not self.failure and self.arrived[n] != set(w['names']):
                need(time.monotonic() < self.dispatch.limit, 'dispatch deadline')
                self.condition.wait(.5)
        self.authorize()
        dirs = [self.t/'output'/name for name in w['names']]
        packets = [queue.read(p/f'packet{i}.json') for p in dirs]
        ds = [queue.read(p/f'decision{i}.json') for p in dirs]
        episodes = hot.validate_pair(self.cp, w['games'], packets, ds)
        need(all(d['index'] == i for d in ds), 'wrong ordinal')
        path = job/'input.json'
        queue.save(path, dict(episodes=episodes, packets=list(map(hot.key, packets)),
                              decisions=list(map(hot.key, ds)), valid=sum(d['stats']['valid'] for d in ds)))
        return path

    def verify(self, item, job):
        data = queue.read(job/'input.json', item['hash'])
        if self.lease:
            self.lease.consume(item['window'], job, item['hash'])
        child, audit = learner.advance(self.cp, data['episodes'])
        need(audit['updated'] and child['policy'] != self.cp['policy'], 'no update signal')
        queue.save(job/'child.json', child)
        queue.save(job/'metrics.json', audit)
        self.cp = queue.read(job/'child.json', audit['childState'])
        return dict(status=audit['status'], previous=audit['parentState'], start=audit['start'],
                    child=hot.anchor(child), draws=audit['draws'], retired=len(audit['skipped']),
                    batch=item['window']['batch'], multi=sum(audit['multi']), valid=data['valid'],
                    inputs=item['hash'], metrics=hot.key(audit))

    def done(self):
        self.wait(len(self.pairs))
        self.thread.join(5)
        need(not self.thread.is_alive(), 'dispatcher exit')
        state = queue.read(self.dispatch.file)
        need(self.dispatch.drive() == state, 'non-idempotent re-entry')
        queue.save(self.t/'hot/result.json', queue.summary(state))
