"""N8 controller. Its only subprocess is a read-only Python contract check.

The sole entry for a window is run(plan, edge). The edge owns I/O, isolation,
the single-use lock and the watchdog. An offline receipt never authorizes a host.
"""
import json
from hashlib import sha256
from math import isfinite
from pathlib import Path
import subprocess
import sys

from harness import n8_intake as intake
from harness.experience import encode, key
from patrol.n8_listeners import verify_mods

ISOLATION = frozenset(('closed complete dependencies files identity overlap runtime_config tcp '
                       'udp udp_rx_denied udp_tx_denied unused_port').split())
SMOKE = Path(__file__).resolve().parents[1] / 'tests/test_n8_controller.py'
PHASES = {
    'game_status': ('binding', 'lobby', 'ready', 'setup', 'play', 'closing'),
    'list_mods': ('lobby', 'closing'),
    'start_sub_test': ('ready',),
    'pause_game': ('setup',),
    'step_frames': ('setup', 'play'),
    'run_console_command': ('setup', 'play', 'closing'),
    'end_round': ('closing',),
}


class Refusal(ValueError):
    """Static reason code. Never include a response body, argv or user input."""


class AuditFault(RuntimeError):
    pass


def require(ok, reason):
    if not ok:
        raise Refusal(reason)


def preflight(plan):
    # Same child and assertions for a fixture or a future isolated adapter.
    challenge = dict(plan=key(plan), core=sha256(Path(__file__).read_bytes()).hexdigest())
    p = subprocess.run([sys.executable, '-I', '-B', str(SMOKE), 'preflight'],
                       input=encode(challenge), capture_output=True, timeout=20)
    require(p.returncode == 0 and not p.stderr, 'preflight process')
    reply = json.loads(p.stdout)
    require(reply == dict(challenge, checks=['status', 'status-client', 'mods-client'],
                          isolated=True, transport=[1, 0, 0]), 'preflight receipt')
    return reply


def registration(job, pid, actors, source):
    ids = [int(a['id']) for a in actors]
    require(len(ids) == len(set(ids)) == 3 and min(ids) > 0 and ids[0] < ids[1]
            and [a['team'] for a in actors] == ['0','0','1']
            and [{k:v for k,v in a.items() if k != 'id'} for a in actors] == job['profile'], 'roster')
    g = dict(game=job['episode'], opening=job['opening'], geometry=job['geometry'],
             hunters=ids[:2], entrant=ids[2], source=source)
    if source == 'synthetic':
        return dict(g, version=intake.r93.VERSION)
    g.update(version=intake.SOURCE, pid=pid, job=key(job))
    intake.bound(g, job, pid)
    return g


def review(plan, job, pid, packet):
    """Pure receiver, also callable by an isolated post-run reader. No transport."""
    g = registration(job, pid, packet['actors'], plan['source'])
    require(packet['registration'] == g and packet['job'] == key(job), 'registration')
    polls, raw, ref = packet['polls'], packet['runtime'], packet['referee']
    ids = g['hunters'] + [g['entrant']]
    if plan['round']==107 and ref['source']=='N8-removed-unanimity/1':
        from harness import raid_audit
        cert=raid_audit.certify(job,pid,g,packet['slices'],polls,ref,g['source']=='synthetic')
        require(cert['diagnostic'] and cert==packet['certificate'],'diagnostic proof')
        require(packet['sidecars']=={c:key([r['data'] for r in raw if r['channel']==c])
                                    for c in intake.CHANNELS},'independent sidecars')
        _,report=raid_audit.diagnostic_events(g,raw,ref)
        return dict(report,registration=key(g),polls=key(polls),source=g['source'],job=key(job))
    h0, h1, e = map(str, ids)
    require(1 < len(polls) <= 181, 'sample count')
    for i, p in enumerate(polls):
        t = 30*i
        f = p['states']
        require(p['pid'] == pid and p['episode'] == g['game'] and p['ticks'] == t
                and abs(p['seconds'] - t/60) < .015 and set(f) == {h0,h1,e}, 'poll binding')
        require(all(type(s['down']) is type(s['dead']) is bool and type(s['lastattacker']) is int
                    for s in f.values()), 'poll fields')
        if not i:
            rooms = [f[k]['hull'] for k in (h0,h1,e)]
            require(rooms == job['rooms'] and not any(s['dead'] or s['down'] or s['lastattacker']
                                                      for s in f.values()), 'initial state')
        win = (f[e]['dead'] or f[e]['down']) and f[e]['lastattacker'] in ids[:2]
        terminal = win or f[e]['dead'] or (f[h0]['dead'] and f[h1]['dead']) or t == 5400
        require(terminal == (i == len(polls)-1), 'first terminal')
    expected = dict(episode=g['game'], hunters=ids[:2], entrant=ids[2], at90=dict(ticks=t, final=f, win=win))
    require(key(ref['judge']) == key(expected) and ref['registration'] == key(g), 'at90 binding')
    require(raw and raw[0]['data']['ids'] == ids[:2] and
            [a[3] for a in raw[0]['data']['initial']] == (rooms if g['source']=='native-development' else rooms[:2]), 'initial seats')
    require(packet['sidecars'] == {c:key([r['data'] for r in raw if r['channel']==c])
                                    for c in intake.CHANNELS}, 'independent sidecars')
    if g['source'] == 'synthetic':
        require(ref['source'] == 'independent-synthetic-at90/1', 'fixture source')
        final, decoder = ref, intake.r93.episode
    else:
        # Retain the already pinned native dialect and its stronger profile checks.
        final, decoder = intake.judge(g, job, ref, polls), intake.native_receiver()
    _, report = intake.audit(g, raw, final, decoder)
    require(report['episode'] == g['game'] and report['at90'] == dict(win=win,ticks=t)
            and report['valid_with_endpoint'] == report['counts'].get('valid',0), 'unsigned episode')
    return dict(report, registration=key(g), polls=key(polls), source=g['source'], job=key(job))


class Window:
    """One owner, at most two jobs. External effects reside on the injected edge."""
    def __init__(self, plan, edge):
        self.plan = json.loads(encode(plan))
        self.edge = edge
        self.pid = self.job = self.host = self.pending = self.checked = None
        self.phase = 'new'
        self.fault = self.closed = self.seen_online = False
        self.ready_state = None
        self.loading = False
        self.done = []
        self.frames = 0
        self.begin = edge.now()
        self.stamp = key(self.plan)
        jobs = self.plan['jobs']
        require(edge.source == plan['source'] in ('synthetic','native-development')
                and plan['task'] and type(plan['round']) is int
                and len(jobs) == len({j['episode'] for j in jobs}) == 2
                and all(j['mode']=='N' and j['tier']==8 and j['build']==plan['build']
                        and j['start']==dict(mode='sandbox',level_seed=j['opening'],
                            sub_path='LocalMods/'+plan['packages']['Deep-Diving-Armory']+
                            '/sub/'+j['fixture']['layout']+'.sub')
                        and (edge.source=='synthetic' or (j['opening']=='dda-duty-'+str(j['seed'])
                             and j['rooms']==[j['fixture']['home']]*2+[j['fixture']['target']]))
                        for j in jobs), 'plan')

    def note(self, event, **safe):
        try:
            self.edge.log(dict(event=event, phase=self.phase, frame=self.frames,
                               episode=self.job and self.job['episode'], **safe))
        except Exception as exc:
            self.fault = True
            raise AuditFault('audit unavailable') from exc

    def check_owner(self):
        require(type(self.pid) is int and self.pid > 0, 'unbound')
        require(self.edge.owner() == self.owner, 'owner')
        require(key(self.plan)==self.stamp, 'plan drift')
        require(0 <= self.edge.now() - self.begin < 720, 'reserve')

    def call(self, name, *, target='server', episode=None, **args):
        """All requests, including status, have the same pre-send gate."""
        op = name if name in PHASES else 'unknown'
        if self.fault:
            raise AuditFault('audit unavailable')
        try:
            require(not self.closed, 'closed')
            require(target == 'server', 'target')
            require(name in PHASES, 'operation')
            self.check_owner()
            require(episode == (self.job and self.job['episode']), 'episode')
            require(self.phase in PHASES[name], 'phase')
            if name == 'start_sub_test':
                require(args == self.job['start'] and args['level_seed']==self.job['opening']
                        and args['mode']=='sandbox', 'start binding')
            elif name == 'step_frames':
                n = args.get('frames')
                require(type(n) is int and args==dict(frames=n,accelerated=True) and
                        (n in (1,3,6,60) if self.phase=='setup' else n==30 and self.frames+n<=5400), 'frames')
            elif name == 'run_console_command':
                require(self.pending is not None and args=={'command':self.pending}, 'command')
            else:
                require(args == (dict(paused=True) if name=='pause_game' else {}), 'arguments')
            self.note('send', op=op)
            result = self.edge.send(name, target='server', **args)
            if name == 'game_status' and self.plan['source']=='native-development':
                from patrol.n8_ready import classify, redact
                state=classify(redact(result), self.pid, self.phase=='binding', self.seen_online,
                               self.phase=='setup' and self.loading)
                if state=='active':self.loading=False
                self.seen_online |= result['online']
                self.ready_state=state
            elif name == 'game_status':
                require(result.get('online') is True and isinstance(result.get('health'),dict),'health')
                h = result['health']
                require(result['online'] is True and result['pids']==[self.pid] and h['pid']==self.pid
                        and h['clientCount']==0 and type(h['inRound']) is bool, 'health')
            self.note('return', op=op)
            return result
        except AuditFault:
            raise
        except Exception as original:
            try:
                self.note('reject', op=op, cause=type(original).__name__)
            except AuditFault as audit:
                raise original from audit
            raise

    def request(self, op, **args):
        return self.call(op, episode=self.job and self.job['episode'], **args)

    def _command(self, command):
        require(isinstance(command,str) and not set('\r\n\x00').intersection(command), 'command line')
        self.pending = command
        try:
            return self.request('run_console_command', command=command)
        finally:
            self.pending = None

    def status(self, playing):
        h = self.request('game_status')['health']
        require(h['inRound'] is playing, 'round state')
        if self.plan['source']=='native-development' and not playing:
            require(self.ready_state=='lobby','empty lobby')

    def plugins(self):
        snapshot = self.edge.snapshot(self.request('list_mods'))
        require(snapshot['expected']==self.plan['packages'] and self.edge.build()==self.plan['build'], 'build')
        verify_mods(snapshot)
        self.note('plugins', digest=key(snapshot))

    def open(self):
        require(self.phase=='new' and not self.closed and not self.fault, 'not fresh')
        if self.plan['source'] != 'synthetic':
            require(self.checked == self.stamp, 'missing preflight')
        proof = self.edge.isolation()
        require(proof['source']==self.plan['source'] and proof['plan']==self.stamp and
                set(proof['checks'])==ISOLATION and all(v is True for v in proof['checks'].values()),
                'isolation')
        self.phase = 'binding'
        self.note('initialize', plan=key(self.plan), isolation=key(proof))
        self.host = self.edge.prepare(json.loads(encode(self.plan)))
        require(self.host['path']==self.plan['host'] and self.host['isolated'] is True
                and self.host['plan']==key(self.plan) and self.host['exclusive'] is True, 'host')
        self.note('launch-intent')
        require(self.edge.send('launch_game', target='server', wait_ready_seconds=0)['launchRequested']
                is True, 'launch')
        witness = self.edge.bind(self.host)
        self.owner = dict(pid=witness['pid'], path=self.plan['server'], group=self.host['group'], host=self.host['pid'])
        require(witness == self.owner and type(witness['pid']) is int and witness['pid']>0, 'binding')
        self.pid = witness['pid']
        if self.plan['source']=='native-development':
            from patrol.n8_ready import MAX_QUERIES, WAIT
            for number in range(1, MAX_QUERIES+1):
                self.request('game_status')
                if self.ready_state=='lobby':break
                require(self.ready_state in WAIT and number<MAX_QUERIES,'readiness limit')
                self.edge.wait_pending()
            require(self.ready_state=='lobby','not ready')
        else:
            self.status(False)
        require(self.edge.attest(self.owner.copy()) == key(self.owner), 'ownership witness')
        self.phase = 'lobby'
        self.plugins()
        self.note('empty')

    def step(self, n):
        actual = self.request('step_frames', frames=n, accelerated=True)
        t = actual['roundTime']
        require(actual['paused'] is True and actual['frames']==n and isfinite(t)
                and abs(t-self.sim-n/60)<.003, 'clock')
        self.sim = t

    def play(self, job):
        require(self.phase=='lobby' and len(self.done)<2 and job==self.plan['jobs'][len(self.done)], 'sequence')
        self.status(False)
        require(self.edge.now()-self.begin<480 and self.edge.inputs(job)==(job['build'],job['sub']), 'dispatch')
        if self.plan['source']=='native-development':
            require(self.edge.now()-self.begin<480 and 720-(self.edge.now()-self.begin)>=
                    self.plan['limits']['dispatchReserve'],'dispatch reserve')
        self.phase, self.job, self.frames = 'ready', job, 0
        self.note('dispatch', job=key(job))
        reply = self.request('start_sub_test', **job['start'])
        self.phase = 'setup'
        if self.plan['source']=='native-development':
            from patrol import n8_ready
            ack=n8_ready.acceptance(reply,job,Path(self.plan['server']).parent)
            n8_ready.check_ack(ack)
            self.loading=not ack['inRound']
            self.note('admitted', binding=key(job), inRound=ack['inRound'])
            self.edge.wait_round(self.pid, True, lambda: self.request('game_status').get('health'))
            require(not self.loading and self.ready_state=='active','round confirmation')
            self.note('entered', binding=key(job))
        else:
            self.edge.wait_round(self.pid, True, lambda: self.request('game_status')['health'])
        self.status(True)
        if self.plan['source']=='native-development':
            self.setup_command('enablecheats')
        self.sim = self.request('pause_game', paused=True)['roundTime']
        # Native fixture placement and observation use the guarded setup calls.
        actors = self.edge.stage(job, self.setup_command, self.step)
        g = registration(job, self.pid, actors, self.plan['source'])
        self.edge.register(json.loads(encode(g)))
        self.note('registered', digest=key(g))
        require(self._command('ddaai stage actions '+g['game']+' N').strip()=='DDAACTIONS '+g['game'], 'arm')
        release = self._command('ddaai stage release 3')
        if self.plan['source']=='native-development':
            require(release.strip()=='DDASTAGE released 3', 'release ack')
        roles = self.edge.configure(g['hunters'][:], self.setup_command)
        require(roles==[dict(id=i,tier=8,station='Hunter',route=6,executor='registered',barrier='None')
                        for i in g['hunters']], 'N8 duties')
        self.note('duties', digest=key(roles))
        self.phase = 'play'
        zero, polls = self.sim, []
        ids = g['hunters']+[g['entrant']]
        while True:
            self.status(True)
            states = self._command('ddaai raidstate '+' '.join(map(str, ids)))
            polls.append(dict(episode=g['game'],pid=self.pid,ticks=self.frames,
                              seconds=self.sim-zero,states=states))
            self.note('sample', digest=key(polls[-1]))
            h, k, e = [states[str(i)] for i in ids]
            if self.plan['round']==107:
                from harness.raid_wire import verdict
                if verdict(states,ids,self.frames)[1]:break
            elif (e['dead'] or (e['down'] and e['lastattacker'] in ids[:2])
                    or (h['dead'] and k['dead']) or self.frames==5400):
                break
            self.step(30)
            self.frames += 30
        self.phase = 'closing'
        self.status(True)
        require(self._command('ddaai stage actionend').strip()=='DDAACTIONS ended', 'close ack')
        self.request('end_round')
        self.edge.wait_round(self.pid, False, lambda: self.request('game_status')['health'])
        self.status(False)
        self.plugins()
        self.note('cleared')
        evidence = self.edge.collect(job)
        expected={'runtime','referee','sidecars'}
        if self.plan['round']==107 and evidence['referee']['source']=='N8-removed-unanimity/1':
            expected.update(('slices','certificate'))
        require(set(evidence)==expected,'collection fields')
        packet = dict(evidence, actors=actors, registration=g, job=key(job), polls=polls)
        report = review(self.plan, job, self.pid, packet)
        self.note('accepted', digest=key(report))
        self.done.append(report)
        self.phase, self.job = 'lobby', None

    def setup_command(self, text):
        require(self.phase=='setup' and (text=='enablecheats' or text.startswith('ddaai '))
                and not text.startswith(('ddaai stage release','ddaai stage actions','ddaai stage actionend')),
                'setup command')
        return self._command(text)

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            if self.pid and self.edge.owner()==self.owner:
                require(self.edge.send('stop_game',target='server')['running'] is False, 'stop ack')
            elif self.pid:
                raise Refusal('shutdown ownership')
        finally:
            self.phase = 'closed'
            if self.host is not None:
                require(self.edge.reap(self.host) is True, 'unverified cleanup')


def run(plan, edge):
    """Only public orchestration entry. No host acquisition before child preflight."""
    window = Window(plan, edge)
    ticket = preflight(window.plan)
    window.checked = ticket['plan']
    window.note('preflight', ticket=ticket)
    try:
        window.open()
        for job in window.plan['jobs']:
            window.play(job)
    except Exception as original:
        if plan['source']=='native-development':
            edge.record_failure('business', original, window.phase)
        if not window.fault:
            try:
                window.note('abort', cause=type(original).__name__)
            except AuditFault as audit:
                raise original from audit
        raise
    finally:
        first=sys.exc_info()[1]
        try:
            window.close()
        except Exception as closing:
            if plan['source']=='native-development':
                edge.record_failure('shutdown',closing,'closing')
            if first is None:raise
            raise first from closing
    window.note('closed', count=len(window.done))
    return window.done
