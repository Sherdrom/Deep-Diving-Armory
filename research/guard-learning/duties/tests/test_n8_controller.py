"""In-memory external boundary and public-entry tests. Isolated Python only."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
import os
import stat
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
from patrol import n8_controller as core
from harness.experience import check, encode, key

PLUGINS = {'BarotraumaMCP':'BarotraumaMCPServer',
           'Deep-Diving-Armory':'Deep-Diving-ArmoryServer',
           'Vanilla_Components_Expanded':'VanillaComponentsExpandedServer'}
PROFILE = [dict(team='0', seat='h0'), dict(team='0', seat='h1'), dict(team='1',seat='entrant')]


def plan():
    def job(name, seed):
        opening = 'open-'+name
        return dict(episode=name, opening=opening, seed=seed, mode='N', tier=8,
                    geometry='ef8f45d9262260bd6bd43f0f0023d15eec090fc3052b742247f0e6902a38ef48',
                    fixture=dict(layout='fixture'), rooms=[101,102,109], profile=deepcopy(PROFILE),
                    build=key('synthetic plugin'), sub=key('synthetic fixture'),
                    start=dict(sub_path='LocalMods/Deep-Diving-Armory/sub/fixture.sub',
                               level_seed=opening, mode='sandbox'))
    return dict(task='N8-contract',round=102,source='synthetic',server='/fixture/server',
                host='/fixture/host',build=key('synthetic plugin'),packages={x:x for x in PLUGINS},
                jobs=[job('dev-split',17),job('dev-silent',29)])


class Edge:
    """Synthetic replies only. No native API, filesystem logger or dynamic target."""
    source = 'synthetic'

    def __init__(self, fixture=None, fault='ok'):
        self.fixture, self.fault = fixture, fault
        self.trace, self.calls, self.packets = [], [], []
        self.in_round = False
        self.elapsed = self.reaped = 0
        self.job = self.broken = None
        self.clock = 0

    def now(self):
        return self.elapsed/60

    def log(self, row):
        if self.broken == 'readonly':
            # Exercise the installed read-only hook, without creating any file.
            sys.audit('open', 'memory/steps.jsonl', 'a', os.O_WRONLY|os.O_APPEND)
            raise AssertionError('read-only guard missing')
        if self.broken == 'io' or (self.fault=='sink' and row['event']=='accepted'):
            raise OSError('fixture write failure')
        self.trace.append(row)

    def isolation(self):
        return dict(plan=key(plan()),source=self.source,checks=dict.fromkeys(core.ISOLATION,True))

    def prepare(self, p):
        self.plan = deepcopy(p)
        self.trace.append(dict(event='host'))
        return dict(path='/fixture/host',group=42,pid=43,isolated=True,exclusive=True,plan=key(p))

    def owner(self):
        return dict(pid=44,path='/fixture/server',group=42,host=43)

    def bind(self, host):
        return self.owner()

    def attest(self, expected):
        check(self.owner()==expected,'simulated witness')
        return key(self.owner())

    def build(self):
        return key('synthetic plugin')

    def inputs(self, j):
        return self.build(), key('synthetic fixture')

    def snapshot(self, data):
        return data

    def wait_round(self, pid, wanted, status):
        check(pid==44, 'wait identity')

    def stage(self, job, command, step):
        command('ddaai stage status')
        actors = [dict(x,id=str(i)) for x,i in zip(PROFILE,[31,52,88])]
        if self.fault=='identity':
            actors[1]['id']='31'
        return actors

    def configure(self, ids, command):
        return [command('ddaai duty '+str(i)) for i in ids]

    def register(self, g):
        self.g = deepcopy(g)
        check(g==self.fixture[g['game']]['registration'], 'registration wire')
        self.clock = 0
        self.samples = []

    def collect(self, job):
        x = self.fixture[job['episode']]
        ref, rows = deepcopy(x['referee']), deepcopy(x['runtime'])
        if self.fault=='receipt':
            next(r for r in rows if r['channel']=='actions')['data']['requests'] += 1
        if self.fault=='endpoint':
            ref['judge']['at90']['win'] = False
        sidecars = {c:key([r['data'] for r in rows if r['channel']==c]) for c in core.intake.CHANNELS}
        if self.fault=='sidecar':
            sidecars['actions'] = key([])
        self.packets.append(dict(registration=self.g,actors=self.actors(),job=key(job),polls=self.samples,
                                 referee=ref,sidecars=sidecars,runtime=rows))
        return dict(referee=ref,sidecars=sidecars,runtime=rows)

    @staticmethod
    def actors():
        return [dict(x,id=str(i)) for x,i in zip(PROFILE,[31,52,88])]

    def reap(self, host):
        self.reaped += 1
        self.trace.append(dict(event='reaped'))
        return True

    def send(self, op, *, target, **args):
        check(target=='server', 'external target')
        self.calls.append(op)
        self.trace.append(dict(event='transport',op=op,target=target))
        if op=='launch_game':
            return dict(launchRequested=True)
        if op=='stop_game':
            return dict(running=False)
        if op=='game_status':
            return dict(online=True,pids=[44],health=dict(pid=44,clientCount=int(self.fault=='clients'),
                                                        inRound=self.in_round))
        if op=='list_mods':
            packages = [dict(name='Core',order=0,core=True,file='Content/base.xml')]
            plugins = []
            for i,(name,asm) in enumerate(PLUGINS.items(),1):
                packages.append(dict(name=name,order=i,core=False,file='LocalMods/'+name+'/filelist.xml'))
                plugins.append(dict(name=name,assembly=asm,directory='LocalMods/'+name))
            if self.fault=='plugin':
                plugins[1]['assembly']='wrong'
            return dict(expected=self.plan['packages'],packages=packages,plugins=plugins)
        if op=='start_sub_test':
            self.job, = [j for j in self.plan['jobs'] if j['start']==args]
            self.in_round = True
            return {}
        if op=='pause_game':
            return dict(roundTime=0.0)
        if op=='step_frames':
            self.elapsed += args['frames']
            self.clock += args['frames']
            return dict(paused=True, frames=args['frames'],roundTime=self.clock/60+int(self.fault=='clock'))
        if op=='end_round':
            self.in_round = self.fault=='dirty'
            return {}
        check(op=='run_console_command','unexpected transport')
        cmd = args['command']
        if cmd=='ddaai stage actions '+self.job['episode']+' N':
            return 'DDAACTIONS '+self.job['episode']
        if cmd=='ddaai stage actionend':
            return 'DDAACTIONS ended'
        if cmd in ('ddaai duty 31','ddaai duty 52'):
            return dict(id=int(cmd.split()[-1]),tier=8,station='Hunter',route=6,executor='registered',barrier='None')
        if cmd in ('ddaai stage status','ddaai stage release 3'):
            return 'ok'
        check(cmd=='ddaai raidstate 31 52 88', 'poll roster')
        # Handwritten external observations, independent of the archived synthetic verdict.
        f = {str(i):dict(dead=False,down=False,lastattacker=0) for i in (31,52,88)}
        if self.clock==0:
            for k,hull in zip(f,[101,102,109]):
                f[k]['hull']=hull
        if self.job['episode']=='dev-split' and self.clock==600:
            f['88'].update(down=True,lastattacker=52)
        self.samples.append(dict(pid=44,episode=self.job['episode'],ticks=self.clock,
                                 seconds=self.clock/60,states=f))
        return f


def observe(w, op, error=None, reason=None, **args):
    edge = w.edge
    before = (w.pid, w.phase, w.job, w.frames, len(w.done), w.closed)
    offset = len(edge.calls)
    cause = None
    try:
        w.call(op, **args)
    except (core.Refusal, core.AuditFault) as exc:
        check(type(exc) is error and str(exc)==reason, 'wrong refusal')
        if exc.__cause__:
            cause=type(exc.__cause__).__name__
            if isinstance(exc.__cause__,core.AuditFault):
                cause += '/'+type(exc.__cause__.__cause__).__name__
    else:
        check(error is None,'accepted mutant')
    calls=edge.calls[offset:]
    check(calls==([] if error else [op]),'wrong transport count')
    check((w.pid,w.phase,w.job,w.frames,len(w.done),w.closed)==before,'state drift')
    return dict(op=op,error=error and error.__name__,reason=reason,transport=len(calls),
                cause=cause,unchanged=True)


def case(name, cls=core.Window):
    edge = Edge()
    w = cls(plan(),edge)
    check(w.job is None and w.pid is None and w.phase=='new','initialization')
    if name not in ('unbound','unbound-status'):
        w.open()
    if name.startswith('audit-'):
        edge.broken=name.split('-')[1]
    args, error, reason = {}, core.Refusal, 'target'
    op='game_status' if 'status' in name else 'list_mods'
    if name in ('status','mods'):
        error=reason=None
    elif name.startswith('unbound'):
        reason='unbound'
    elif name=='wrong-job':
        args['episode']='another'
        reason='episode'
    elif name=='unknown':
        op,reason='reload_mod','operation'
    elif name=='wrong-phase':
        op,reason='end_round','phase'
    elif name=='extra':
        args['other']=1
        reason='arguments'
    elif name=='deadline':
        edge.elapsed=720*60
        reason='reserve'
    elif name.endswith('-allow'):
        error,reason=core.AuditFault,'audit unavailable'
    else:
        args['target']='client'
    result = observe(w,op,error,reason,**args)
    if edge.broken:
        origin='RuntimeError' if edge.broken=='readonly' else 'OSError'
        check(w.fault and result['cause']==('' if name.endswith('-allow') else 'AuditFault/')+origin,
              'audit cause lost')
        result['next']=observe(w,'game_status',core.AuditFault,'audit unavailable')
    w.close()
    return result


def legacy():
    # Three independent minimal reproductions. No old window or package code is executed.
    class Partial:
        def __init__(self):
            self.pid=None
    def old_guard(op,pid,target):
        if op=='game_status':
            return 'early status'
        if op!='list_mods' or target is not None or not pid:
            raise ValueError('target guard')
    outcomes=[]
    try:
        _ = Partial().job
    except AttributeError as ex:
        check('job' in str(ex),'field cause')
        outcomes.append('AttributeError/job')
    for op,pid,target in [('list_mods',None,None),('reload_mod',44,None),('list_mods',44,'client')]:
        try:
            old_guard(op,pid,target)
        except ValueError as ex:
            check(str(ex)=='target guard','old reason')
            outcomes.append(str(ex))
    check(old_guard('game_status',44,'client')=='early status','status branch')
    try:
        try:
            old_guard('list_mods',44,'client')
        except ValueError:
            edge=Edge()
            edge.broken='readonly'
            edge.log({})
    except RuntimeError as ex:
        check(str(ex)=='read only' and type(ex.__context__) is ValueError
              and str(ex.__context__)=='target guard','masked exception')
        outcomes.append('RuntimeError/read only masks ValueError/target guard')
    check(len(outcomes)==5,'legacy illustrations')
    # Historical helper accepts either failure. Demonstrate this only, never
    # use it to decide whether a new negative specimen passed.
    seen=[]
    def rejected(error):
        seen.append(type(error).__name__)
        raise error
    for error in (ValueError('target guard'),RuntimeError('read only')):
        core.intake.reject(rejected,error)
    return outcomes+['status returned before guard']+seen


def contracts():
    class FailOpen(core.Window):
        def call(self, name, **args):
            args.pop('target',None)
            return super().call(name,**args)

    class Masked(core.Window):
        def call(self, name, **args):
            try:
                return super().call(name,**args)
            except core.Refusal as e:
                if e.__cause__:
                    raise e.__cause__
                raise

    found=[]
    for cls, test, why in [(FailOpen,'status-client','accepted mutant'),
                           (Masked,'audit-readonly','wrong refusal')]:
        try:
            case(test,cls)
        except ValueError as exc:
            check(type(exc) is ValueError and str(exc)==why,'mutation oracle')
            found.append(why)
    check(len(found)==2,'surviving mutant')
    names='mods status unbound unbound-status unknown wrong-phase extra wrong-job deadline mods-client status-client audit-io audit-readonly audit-readonly-allow audit-io-allow'.split()
    # Same public request while bound to the actual first job at the setup boundary.
    class Intercept(Edge):
        def stage(self, job, command, step):
            self.bound = [observe(w,'game_status',episode=job['episode']),
                          observe(w,'game_status',core.Refusal,'episode',episode='dev-silent'),
                          observe(w,'game_status',core.Refusal,'target',episode=job['episode'],target='client')]
            raise RefusalForFixture()
    class RefusalForFixture(Exception):
        pass
    e=Intercept()
    w=core.Window(plan(),e)
    try:
        w.open()
        w.play(plan()['jobs'][0])
    except RefusalForFixture:
        pass
    finally:
        w.close()
    check(e.calls.count('stop_game')==1 and e.calls.count('start_sub_test')==1,'single setup')
    return dict(cases={n:case(n) for n in names},legacy=legacy(),mutants=found,bound=e.bound)


def isolate():
    """No sockets, writes, or children except the preflight's fixed -I -B invocation."""
    def guard(name,args):
        if name=='subprocess.Popen':
            check(args[1]==[sys.executable,'-I','-B',str(core.SMOKE),'preflight'],'wrong child')
        if name.startswith(('socket.','os.exec','os.spawn')) or name=='os.system':
            raise RuntimeError('offline only')
        if name=='open' and args[2] & (os.O_WRONLY|os.O_RDWR|os.O_TRUNC|os.O_CREAT):
            if type(args[0]) is int and stat.S_ISFIFO(os.fstat(args[0]).st_mode):
                return
            raise RuntimeError('read only')
    sys.addaudithook(guard)


def flow(fixture, fault):
    edge=Edge(fixture,fault)
    result=[]
    failure=None
    try:
        result=core.run(plan(),edge)
    except (ValueError,core.AuditFault) as exc:
        failure=[type(exc).__name__,str(exc)]
        check(failure==EXPECT.get(fault),'unexpected rejection')
    check(failure==EXPECT[fault] and edge.reaped==1 and edge.calls.count('stop_game')==1,'exit')
    return dict(trace=edge.trace,calls=dict(Counter(edge.calls)),failure=failure,
                reports=result,packets=edge.packets,reaped=edge.reaped)


EXPECT = dict(ok=None,identity=['Refusal','roster'],clock=['Refusal','clock'],
              endpoint=['Refusal','at90 binding'],receipt=['ValueError','receipt binding'],
              sidecar=['Refusal','independent sidecars'],dirty=['Refusal','round state'],
              plugin=['ValueError','assembly identity'],clients=['Refusal','health'],
              sink=['AuditFault','audit unavailable'])


if __name__=='__main__':
    check(sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize,'process')
    mode=sys.argv[1]
    if mode=='flow':
        isolate()
        out=flow(json.load(sys.stdin),sys.argv[2])
    else:
        core.intake.guard(True)
        if mode=='preflight':
            challenge=json.load(sys.stdin)
            check(challenge['core']==sha256(Path(core.__file__).read_bytes()).hexdigest(),'identity')
            names=['status','status-client','mods-client']
            out=dict(challenge,isolated=True,checks=names,transport=[case(n)['transport'] for n in names])
        elif mode=='contracts':
            out=contracts()
        else:
            raise ValueError('mode')
    sys.stdout.buffer.write(encode(out))
