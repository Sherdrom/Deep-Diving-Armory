"""Single-use native-development edge for the N8 controller. No default MCP transport."""
import re
import traceback
import signal
from contextlib import contextmanager
from patrol import n8_ready as ready
from types import SimpleNamespace
from harness import n8_intake as intake
from harness.native import parse_states, MCP
from harness import raid_wire as wire
from harness.experience import encode
from patrol import n8_controller as core
from patrol.n8_session import receive, servers
from patrol.n8_103 import (OUT, WORK, GAME, EXE, CAP, SETTINGS, WD, PROFILE, HOST, copy, ch, listeners,
                          Path, os, time, sys, ET, subprocess, secrets, json, need, read, save, key, sha)
from perception.obstacle_transfer import configure as configure_duties


def log(path,entry):
    with path.open('ab') as f:
        f.write(encode(entry))


def failure(exc):
    # Never serialize the exception body of an MCP or command failure.
    reason=str(exc) if type(exc) in (core.Refusal, ValueError) else ''
    return dict(error=type(exc).__name__, reason=reason if re.fullmatch('[a-zA-Z0-9 /_.-]{1,75}',reason) else None,
                trace=[[Path(f.filename).name,f.name,f.lineno] for f in traceback.extract_tb(exc.__traceback__)])


def state_reply(body,ids):
    lines=[s for s in body.splitlines() if 'DDARAID ' in s]
    need(len(lines)==len(ids) and all(all(k+'=' in s for k in ('id','hull','dead','down','lastattacker'))
                                     for s in lines),'state fields')
    return {str(k):v for k,v in parse_states(body,ids).items()}


def place(job,command,step):
    f=job['fixture']
    need(command('ddaai stage begin').strip()=='DDASTAGE begun','stage ack')
    for kind,kit,room,offset in [('hunter',f['hunterKit'],f['home'],-f['side']*x) for x in (70,30)]+[
            ('crewkit',f['entrantKit'],f['target'],f['side']*100)]:
        need('DDAFIXTURE queued' in command(f'ddaai fixture {kind} {kit} {room} {offset}'),'placement')
    def roster(kind):
        return sorted(map(int,re.findall(r'DDACAST id=(\d+)',command('ddaai roster '+kind))))
    for _ in range(15):
        step(3)
        h,e=roster('deep_ghost_hunter_elite 0'),roster('ddacrew 1')
        if len(h)==2 and len(e)==1:break
    else:raise ValueError('roster size')
    ids=h+e
    def initial():
        s=command('ddaai raidstate '+' '.join(map(str,ids)))
        need(not any(x[k] for x in s.values() for k in ('lastattacker','down','dead','captured','removed')),'early event')
        return [s[str(a)]['hull'] for a in ids]==job['rooms']
    for _ in range(12):
        if initial():break
        step(1)
    else:raise ValueError('initial rooms')
    for _ in range(3):step(60)
    for _ in range(51):
        rows=[dict(re.findall(r'(\w+)=([\w.-]+)',s)) for s in command('ddaai stage status').splitlines() if 'DDASTAGED' in s]
        indexed={int(x['id']):x for x in rows}
        if len(rows)==3 and set(indexed)==set(ids) and all(
                x['live']==x['held']==x['body']=='True' and int(x['inGun'])>0 for x in rows):
            need(initial(),'profile rooms')
            return [indexed[i] for i in ids]
        step(6)
    raise ValueError('profile not ready')


class Native:
    source='native-development'
    now=staticmethod(time.monotonic)
    request=MCP.request  # stdio framing only. No default constructor, host or target.

    def __init__(self,plan):
        self.plan=plan
        self.seq=self.snapshots=0
        self.proc=self.pid=self.job=self.folder=None
        self.active=False
        self.launch_time=None
        self.awaiting=self.seen_online=False
        self.queries=0
        self.transfer=None
        self.dispatched=set()
        self.business_start=None
        self.group=os.getpgrp()

    def log(self,row):
        log(OUT/'steps.jsonl',row)

    def isolation(self):
        gate=read(OUT/'decision.json')
        need(gate['passed'] and gate==ch.evaluate(read(OUT/'probe.json'),read(OUT/'observations.json')),
             'preflight gate')
        return dict(source=self.source,plan=key(self.plan),checks=gate['checks'])

    def host_ok(self):
        need(self.proc.poll() is None and ch.path(self.proc.pid)==HOST.resolve()
             and ch.owned(self.proc.pid,self.group),'host identity')

    def record_failure(self,stage,exc,phase):
        save(OUT/(stage+'-failure.json'),dict(phase=phase,**failure(exc)))

    def confirm_settings(self,stage):
        need(SETTINGS.resolve()==SETTINGS and SETTINGS.is_file() and
             SETTINGS.stat().st_nlink==1 and SETTINGS.stat().st_mode & 0o077==0,'settings scope')
        need((GAME/'serversettings.xml').samefile(SETTINGS) and
             [p.name for p in GAME.iterdir() if p.name.casefold()=='serversettings.xml']==[SETTINGS.name],
             'ambiguous settings path')
        actual=SETTINGS.read_bytes()
        policy=ready.settings(actual,self.password)
        root=ET.fromstring(actual)
        root.set('password','')
        template=WORK/'server-template.xml'
        need(sha(template)==read(OUT/'design.json')['settings'] and
             ET.tostring(root)==ET.tostring(ET.parse(template).getroot()),'template drift')
        env=read(OUT/'probe.json')['env']
        need(env['BAROTRAUMA_GAME_DIR']==str(GAME) and
             {k for k in env if k.startswith('BAROTRAUMA')}==
             {'BAROTRAUMA_GAME_DIR','BAROTRAUMA_MCP_SERVER_PORT','BAROTRAUMA_MCP_SERVER_URL'},
             'environment override')
        save(OUT/('config-'+stage+'.json'),dict(policy=policy,template=sha(template),root=str(GAME),
             filename=SETTINGS.name,only_copy=True,server_arguments={'wait_ready_seconds':0},target='server'))

    def prepare(self,plan):
        need(plan==self.plan and self.group==os.getsid(0)==os.getpid() and Path.cwd()==WD and
             read(OUT/'supervisor.json')['pid']==os.getppid() and not servers() and all(ch.free().values()),'exclusive')
        ready.settings((WORK/'server-template.xml').read_bytes())
        doc=ET.parse(WORK/'server-template.xml')
        a=doc.getroot().attrib
        need(a['IsPublic']==a['RequireAuthentication']==a['AutoRestart']=='False' and a['enableupnp']=='false'
             and not a['password'] and (a['port'],a['queryport'])==('39904','39905'),'server template')
        self.password=a['password']=secrets.token_hex(32)
        with SETTINGS.open('xb') as f:doc.write(f,encoding='utf-8',xml_declaration=True)
        self.business_start=self.now()
        self.confirm_settings('prepare')
        self.isolation_digest=read(OUT/'design.json')['materials']['server.sb']
        need(sha(PROFILE)==self.isolation_digest,'profile drift')
        save(OUT/'host-intent.json',dict(group=self.group,plan=key(plan),profile=sha(PROFILE)))
        self.proc=subprocess.Popen(['/usr/bin/sandbox-exec','-f',str(PROFILE),str(HOST),str(GAME/copy.HOST)],
                    cwd=GAME,env=read(OUT/'probe.json')['env'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,text=True)
        save(OUT/'stdio.json',dict(pid=self.proc.pid,group=self.group))
        self.request('initialize',dict(protocolVersion='2025-06-18',capabilities={},
                               clientInfo=dict(name='n8-development',version='107')))
        self.request('notifications/initialized',{},notify=True)
        names={t['name'] for t in self.request('tools/list',{})['tools']}
        need(set(core.PHASES)|{'launch_game','stop_game'} <= names,'tool set')
        self.host_ok()
        return dict(path=str(HOST.resolve()),pid=self.proc.pid,group=self.group,isolated=True,exclusive=True,plan=key(plan))

    def remaining(self):
        left=ready.MAX_SECONDS-(self.now()-self.launch_time)
        need(left>0,'readiness deadline')
        return left

    @contextmanager
    def deadline(self,remaining=None):
        def expired(*unused): raise TimeoutError('loading deadline' if remaining else 'readiness deadline')
        get_left=remaining or self.remaining
        left=get_left()
        prior=signal.signal(signal.SIGALRM,expired)
        signal.setitimer(signal.ITIMER_REAL,left)
        try:
            yield
            get_left()
        finally:
            signal.setitimer(signal.ITIMER_REAL,0)
            signal.signal(signal.SIGALRM,prior)

    def wait_pending(self):
        time.sleep(min(.5,self.remaining()))

    def bind(self,host):
        with self.deadline():return self.wait_listener()

    def wait_listener(self):
        until=self.launch_time+ready.MAX_SECONDS
        while self.now()<until:
            self.host_ok()
            pids=servers()
            if pids:
                need(len(pids)==1,'server count')
                pid=next(iter(pids))
                need(ch.owned(pid,self.group) and ch.path(pid)==EXE and self.pid in (None,pid),'binding')
                if self.pid is None:
                    self.pid=pid
                    save(OUT/'bound-server.json',self.owner())
                endpoints=ch.owners('TCP:39906')
                if endpoints:
                    need(endpoints==[[pid,listeners.LOCAL]],'control listener')
                    save(OUT/'listener-seen.json',dict(t=self.now()-self.launch_time,owner=self.owner(),rows=endpoints))
                    return self.owner()
            else:need(not self.pid,'server exited')
            time.sleep(.35)
        raise ValueError('binding timeout')

    def owner(self):
        self.host_ok()
        need(self.pid and ch.path(self.pid)==EXE and ch.owned(self.pid,self.group) and servers()=={self.pid},'server owner')
        return dict(pid=self.pid,path=str(EXE),host=self.proc.pid,group=self.group)

    def attest(self,owner,stage='native'):
        need(self.owner()==owner,'attest owner')
        listeners.check(OUT,stage,self.pid,EXE,self.proc.pid,HOST,self.group)
        return key(owner)

    def rpc(self,name,*,target,**args):
        need(target=='server' and name in set(core.PHASES)|{'launch_game','stop_game'},'server transport')
        r=self.request('tools/call',dict(name=name,arguments=dict(target=target,**args)))
        need(not r.get('isError'),'rpc '+name)
        need(len(r['content'])==1,'RPC envelope')
        return ready.strict_json(r['content'][0]['text'])

    def startup_listener(self):
        raw=listeners.observe('tcp')
        expected=dict(server=listeners.own(self.pid,str(EXE)),host=listeners.own(self.proc.pid,str(HOST)),peer=None)
        need(expected['server']['path']==str(EXE) and expected['host']['path']==str(HOST) and
             expected['server']['group']==self.group,'listener path')
        proof=listeners.decide('tcp',expected,raw,[expected['server'],expected['host']])
        log(OUT/'startup-tcp.jsonl',dict(query=self.queries,raw=raw,expected=expected,result=proof))
        need(proof['ok'],'control ownership')

    def load_left(self):
        t=self.transfer
        left=min(t['time']+ready.LOAD_SECONDS,self.business_start+720)-self.now()
        need(left>0,'loading deadline')
        return left

    def check_transfer(self):
        t=self.transfer
        need(t and t['job']==key(self.job) and self.job['episode']==t['episode'] and
             self.owner()==t['owner'],'load identity')
        need(sha(PROFILE)==t['isolation'] and sha(GAME/self.job['start']['sub_path'])==self.job['sub']
             and self.build()==self.job['build'],'load isolation')

    def accept(self,reply,instant,owner):
        proof=ready.acceptance(reply,self.job,GAME)
        row=dict(episode=self.job['episode'],job=key(self.job),rpc=self.seq,owner=owner,
                 acceptedAt=instant-self.launch_time,response=proof,accepted=False)
        try:
            ready.check_ack(proof)
            need(owner==self.owner(),'acceptance identity')
            self.transfer=dict(time=instant,owner=owner,job=key(self.job),episode=self.job['episode'],
                               seen=proof['inRound'],count=0,isolation=self.isolation_digest)
            self.check_transfer()
            row['accepted']=True
        except Exception as exc:
            row['error']=failure(exc)
            raise
        finally:
            save(self.folder/'admission.json',row)

    def poll(self,target):
        waiting=self.awaiting
        t=self.transfer
        allow=bool(t and not t['seen'])
        if waiting:
            need(self.queries<ready.MAX_QUERIES,'readiness limit')
            self.queries+=1
        row=dict(episode=self.job and self.job['episode'],startup=waiting,index=self.queries if waiting else None,
                 begin=self.now()-self.launch_time,owner=None,rechecked=False,category='transport-unconfirmed')
        if t:
            t['count']+=1
            row.update(loadQuery=t['count'],loadAt=t['time']-self.launch_time,allowTimeout=allow,
                       job=t['job'],isolation=t['isolation'])
        try:
            row['owner']=self.owner()
            if waiting:self.startup_listener()
            if t:
                self.check_transfer()
                self.load_left()
            result=self.rpc('game_status',target=target)
            row.update(ready.redact(result))
            row['category']=row['reason'] or 'invalid-status'
            if t:self.check_transfer()
            need(self.owner()==row['owner'],'owner drift')
            row['rechecked']=True
            row['category']=ready.classify(row,self.pid,waiting,self.seen_online,allow)
            if t:
                self.load_left()
                if t['seen']:need(row['category']=='active','round regressed')
                if row['category']=='active':t['seen']=True
            self.seen_online |= result['online']
            if row['category']=='lobby':self.awaiting=False
            return result
        except Exception as err:
            row['error']=failure(err)
            raise
        finally:
            row['end']=self.now()-self.launch_time
            log(OUT/'health.jsonl',row)

    def send(self,name,*,target,**args):
        need(target=='server','server target')
        if name=='launch_game':
            self.host_ok()
            need(not servers() and not self.pid and args=={'wait_ready_seconds':0},'exclusive launch')
            self.confirm_settings('launch')
            del self.password
            save(OUT/'launch.json',dict(plan=key(self.plan),target=target,host=self.proc.pid))
            self.launch_time=self.now()
            self.awaiting=True
            with self.deadline():return self.rpc(name,target=target,**args)
        if name=='game_status':
            need(not args,'status arguments')
            if self.awaiting:
                with self.deadline():return self.poll(target)
            return self.poll(target)
        self.owner()
        if name=='stop_game':
            save(OUT/'stop-intent.json',dict(target=target,owner=self.owner()))
            try:
                reply=self.rpc(name,target=target,**args)
                save(OUT/'stop-rpc.json',dict(returned=True,confirmed=reply.get('running') is False))
                return reply
            except Exception as exc:
                save(OUT/'stop-rpc.json',dict(returned=False,confirmed=False,**failure(exc)))
                raise
        if name=='start_sub_test':
            need(args==self.job['start'] and not self.transfer and self.job['episode'] not in self.dispatched
                 and self.job==self.plan['jobs'][len(self.dispatched)],'start arguments')
            self.dispatched.add(self.job['episode'])
            owner=self.owner()
            save(self.folder/'dispatch.json',dict(job=self.job,pid=self.pid,args=args))
        if name=='run_console_command':
            verb=args['command'].split()
            log(OUT/'commands.jsonl',dict(episode=self.job['episode'],kind=verb[:3] if verb[:2]==['ddaai','stage']
                  else verb[:2],binding=key(args),tick=self.frames if self.active else None))
        if name=='run_console_command' and args['command'].startswith('ddaai raidstate '):
            return self.raid(args,target)
        result=self.rpc(name,target=target,**args)
        if name=='start_sub_test':
            self.accept(result,self.now(),owner)
        if name in ('pause_game','step_frames'):
            self.sim=result['roundTime']
            if self.active:self.frames+=result['frames']
        if name!='run_console_command':return result
        cmd=args['command']
        body='\n'.join(e['text'] for e in result['entries'] if e['text']!=cmd)
        if cmd=='ddaai stage release 3':
            self.zero,self.frames,self.active=self.sim,0,True
        elif cmd=='ddaai stage actionend':self.active=False
        return body

    def raid(self,args,target):
        ids=list(map(int,args['command'].split()[2:]))
        env=dict(source=self.source,pid=self.pid,episode=self.job['episode'],job=key(self.job),ids=ids,
                 command=key(args),phase='play' if self.active else 'setup',
                 tick=self.frames if self.active else None,rpc=self.seq+1)
        try:
            data=self.rpc('run_console_command',target=target,**args)
        except Exception as exc:
            log(self.folder/'wire-error.jsonl',dict(env,error=type(exc).__name__))
            raise
        evidence=wire.capture(data,env)
        log(self.folder/'slices.jsonl',evidence)
        try:
            need(self.seq==env['rpc'] and self.owner()['pid']==self.pid,'rpc owner')
            if self.active:
                need(ids==self.g['hunters']+[self.g['entrant']] and self.frames==30*len(self.polls),'sample order')
            states=wire.parse(evidence,self.polls)
            need(evidence['seq']-evidence['entryCount']>=self.cursor,'console regression')
            self.cursor=evidence['seq']
            if self.active:
                sample=dict(episode=self.g['game'],ticks=self.frames,seconds=self.sim-self.zero,pid=self.pid,states=states)
                log(self.folder/'polls.jsonl',sample)
                self.polls.append(sample)
            return states
        except Exception as exc:
            save(self.folder/'wire-rejection.json',dict(digest=key(evidence),rpc=self.seq,**failure(exc)))
            raise

    def wait_round(self,pid,wanted,status):
        if wanted:
            need(self.transfer and pid==self.pid,'not admitted')
            with self.deadline(self.load_left):
                while True:
                    self.check_transfer()
                    self.load_left()
                    h=status()
                    self.load_left()
                    if self.transfer['seen']:
                        need(h and h['inRound'] is True and h['pid']==pid and h['clientCount']==0,'round owner')
                        self.check_transfer()
                        self.load_left()
                        break
                    self.pause_load(min(.5,self.load_left()))
            self.transfer=None
            return
        until=self.now()+40
        while self.now()<until:
            h=status()
            need(h['pid']==pid==self.pid and h['clientCount']==0,'round owner')
            if h['inRound'] is wanted and (wanted or h['mainMenu'] is True):return
            time.sleep(.35)
        raise ValueError('round timeout')

    pause_load=staticmethod(time.sleep)

    def build(self):return sha(GAME/copy.DDA/copy.DLL)

    def snapshot(self,mods):
        s=listeners.mod_snapshot(mods,GAME,self.plan['packages'])
        save(OUT/f'mods-{self.snapshots}.json',s)
        if self.snapshots:need(s==read(OUT/'mods-0.json'),'plugin change')
        self.snapshots+=1
        return s

    def inputs(self,job):
        self.job=job
        self.folder=OUT/job['episode']
        self.folder.mkdir()
        self.polls=[]
        self.cursor=0
        self.offset={p:p.stat().st_size for p in CAP.glob('*.jsonl')}
        return self.build(),sha(GAME/job['start']['sub_path'])

    def stage(self,job,command,step):
        self.actors=place(job,command,step)
        save(self.folder/'actors.json',self.actors)
        return self.actors

    def register(self,g):
        intake.bound(g,self.job,self.pid)
        self.g=g
        save(self.folder/'registration.json',g)
        save(CAP/(g['game']+'.registration'),{k:g[k] for k in ('game','geometry','opening')})

    def configure(self,hunters,command):
        e=self.g['entrant']
        ack=command(f'ddaai spararena {e} awayactive')
        need(f'DDASPAR bot={e} ' in ack and 'ship=Team2 offensive=True' in ack,'entrant settings')
        values=read(WD/'models/traversal-v7.json')
        for i in hunters:
            text=command(f'ddaai duty {i} auto adaptive')
            ctx=re.search(r'context=(\d+)',text)
            need('role=hunter' in text and ctx and f"route={7 if values[int(ctx[1])]>0 else 6} " in text,'route ack')
        result=configure_duties(SimpleNamespace(command=command),hunters,mission='hunt',arm='station')
        roles=[]
        for i,s in zip(hunters,result):
            need(all(k in s+' ' for k in (f'id={i} N8 ',' station=Hunter ',' route=6 ',' executor=registered ',' barrier=None ')),
                 'actor status')
            roles.append(dict(id=i,tier=8,station='Hunter',route=6,executor='registered',barrier='None'))
        save(self.folder/'roles.json',roles)
        return roles

    def collect(self,job):
        self.attest(self.owner(),'clear-'+str(job['seed']))
        need(not self.active and job==self.job and self.frames==self.polls[-1]['ticks'],'final clock')
        g=self.g
        states=self.polls[-1]['states']
        entrant=states[str(g['entrant'])]
        win=(entrant['dead'] or entrant['down']) and entrant['lastattacker'] in g['hunters']
        ref=dict(episode=g['game'],hunters=g['hunters'],entrant=g['entrant'],
                 at90=dict(final=states,ticks=self.frames,win=win))
        record=dict(episode=g['game'],judge=ref,source=intake.JUDGE,registration=key(g),pid=self.pid,
                actors=g['hunters'],mode='N',frames=self.frames,verified=True,build=self.build(),fixture=job['fixture'],
                profile=[{k:v for k,v in a.items() if k!='id'} for a in self.actors],polls=key(self.polls),seed=job['seed'])
        diag=any(s['dead'] is None for p in self.polls for s in p['states'].values())
        if diag:
            record['source']=wire.DIAG
            save(self.folder/'diagnostic-terminal.json',record)
        else:
            intake.judge(g,job,record,self.polls)
            save(self.folder/'referee.json',record)
        self.slice()
        cert=receive_raid(self.folder,'native')
        need(cert['diagnostic']==diag,'dialect mismatch')
        self.job=None  # the next lobby status has no active episode
        extra=dict(certificate=cert,slices=intake.lines(self.folder/'slices.jsonl')) if diag else {}
        return dict(**extra,runtime=intake.lines(self.folder/'runtime.jsonl'),referee=record,
                    sidecars={n:key(intake.lines(self.folder/(n+'.jsonl'))) for n in intake.CHANNELS})

    def slice(self):
        for n in ('runtime',*intake.CHANNELS):
            path=CAP/(n+'.jsonl')
            dest=self.folder/path.name
            if not dest.exists():
                b=path.read_bytes() if path.exists() else b''
                need(len(b)>=self.offset.get(path,0),'stream truncation')
                with dest.open('xb') as f:f.write(b[self.offset.get(path,0):])

    def reap(self,host):
        proc=self.proc
        if proc is None:return True
        if not proc.stdin.closed:proc.stdin.close()
        try:proc.wait(timeout=6)
        except subprocess.TimeoutExpired:
            need(ch.owned(proc.pid,self.group),'stdio group')
            proc.terminate()
            proc.wait(timeout=6)
        return proc.poll() is not None


def receive_raid(folder,mode):
    reader=Path(intake.__file__).with_name('raid_audit.py')
    proc=subprocess.run([sys.executable,'-I','-B',str(reader),str(folder),mode],capture_output=True,timeout=35)
    if proc.returncode:
        lines=proc.stderr.decode(errors='replace').splitlines()
        loc=[m.groups() for s in lines if (m:=re.search(r'/([\w.]+)", line (\d+), in (\w+)',s))]
        reason=lines[-1] if lines and re.fullmatch('ValueError: [a-zA-Z0-9 _/-]{1,70}',lines[-1]) else 'rejected'
        save(folder/'rejected.json',dict(trace=loc,reason=reason))
        raise ValueError('independent receiver')
    reply=json.loads(proc.stdout)
    save(folder/'certificate.json',reply['certificate'])
    save(folder/'audit.json',reply['report'])
    with (folder/'personal.jsonl').open('xb') as stream:
        stream.writelines(map(encode,reply['events']))
    return reply['certificate']


def worker(stamp):
    need(__debug__ and Path.cwd()==WD and sha(OUT/'design.json')==stamp==read(OUT/'supervisor.json')['seal']
         and read(OUT/'supervisor.json')['pid']==os.getppid(),'guard')
    edge=Native(read(OUT/'plan.json'))
    try:
        reports=core.run(edge.plan,edge)
        save(OUT/'completed.json',reports)
    except Exception as exc:
        save(OUT/'fault.json',failure(exc))
        raise
    finally:
        try:edge.reap(None)
        finally:
            if edge.folder:edge.slice()


if __name__=='__main__':
    os.umask(0o077)
    worker(sys.argv[1])
