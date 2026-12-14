"""Single R96 server-only session. No control channel to a client or existing host."""
import json, os, re, secrets, signal, socket, subprocess, sys, time
from pathlib import Path
from xml.etree import ElementTree as ET
from harness.experience import check,encode,key
from harness.n8_intake import CHANNELS,load,JUDGE
from harness.native import parse_states
from patrol import action_smoke as sm, failure_timeline as ft
from patrol.n8_session import path, servers, log, fail, control, identity
from patrol.n8_window import (ROOT,PACK,GAME,CAP,WD,MOD,PORT,EXE,HOSTDLL,SDK,PROFILE,DDA,
    DLL,environment,sha,put)


def owned():
    return {pid for pid in servers() if path(pid)==EXE}


def free():
    for i in range(3):
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM if i==2 else socket.SOCK_DGRAM) as s:
            if i==2:
                s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            s.bind(('0.0.0.0',PORT+i))
            if i==2: s.listen(1)
    return True


def private_settings():
    f=GAME/'serversettings.xml'
    tree=ET.parse(ROOT/'server-template.xml')
    a=tree.getroot().attrib
    check(a['IsPublic']==a['RequireAuthentication']==a['AutoRestart']=='False' and
          a['enableupnp']=='false' and not a['password'],'private template')
    a.update(password=secrets.token_hex(32),port=str(PORT),queryport=str(PORT+1))
    with f.open('xb') as sink:
        tree.write(sink,encoding='utf-8',xml_declaration=True)
    check(ET.parse(f).getroot().attrib==a,'settings round trip')


def verify_loaded(mods,plan):
    dirs={k:(GAME/'LocalMods'/v) for k,v in plan['packages'].items()}
    pkg={x['name']:(GAME/x['path']).resolve().parent for x in mods['packages'] if not x['core']}
    check(pkg==dirs and all((GAME/x['path']).resolve().is_relative_to(GAME) for x in mods['packages']),
          'enabled package roots')
    names={'BarotraumaMCP':'BarotraumaMCPServer','Deep-Diving-Armory':'Deep-Diving-ArmoryServer',
           'Vanilla_Components_Expanded':'VanillaComponentsExpandedServer'}
    for name,asm in names.items():
        check(any(x['package']==name and Path(x['path']).resolve()==dirs[name] and x['assembly']==asm
                  for x in mods['plugins']),'loaded Mac server plugin')
    check(sha(MOD/DLL)==plan['build'],'loaded DLL')
    return dict(plugins=names,packages=plan['packages'],dll=plan['build'],path=str(MOD/DLL))


def collect_files(folder,offset):
    for name in ('runtime',*CHANNELS):
        f=CAP/(name+'.jsonl')
        blob=f.read_bytes() if f.exists() else b''
        check(len(blob)>=offset.get(f,0),'truncated stream')
        with (folder/f.name).open('xb') as target:
            target.write(blob[offset.get(f,0):])


def receive(folder):
    result=subprocess.run([sys.executable,'-B','-m','harness.n8_recheck','review',str(folder)],
                          capture_output=True,timeout=35)
    if result.returncode:
        lines=result.stderr.decode().splitlines()
        stamps=[m.groups() for s in lines if (m:=re.search(r'/([\w.]+)", line (\d+), in (\w+)',s))]
        error=lines[-1] if lines and re.fullmatch(r'ValueError: [a-zA-Z0-9_ /-]{1,64}',lines[-1]) else 'rejected'
        put(folder/'rejected.json',dict(trace=stamps,message=error))
        raise ValueError('independent audit')
    x=json.loads(result.stdout)
    with (folder/'personal.jsonl').open('xb') as sink:
        sink.writelines(map(encode,x['events']))
    put(folder/'audit.json',x['report'])
    return x['report']


class Window(ft.route_native.TrialServer):
    def __init__(self,plan):
        self.plan=plan
        self.seq=0
        self.pid=self.job=self.witness=None
        self.active=False
        self.proc=subprocess.Popen(['/usr/bin/sandbox-exec','-f',PROFILE,SDK+'/dotnet',HOSTDLL],
            cwd=GAME,env=environment(),stdin=subprocess.PIPE,stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,text=True)
        put(PACK/'stdio.json',dict(pid=self.proc.pid,driver=os.getpid(),host=sha(HOSTDLL)))

    def handshake(self):
        self.request('initialize',dict(protocolVersion='2025-06-18',capabilities={},
            clientInfo=dict(name='n8-development-window',version='96')))
        self.request('notifications/initialized',{},notify=True)
        tools={v['name'] for v in self.request('tools/list',{})['tools']}
        check({'launch_game','stop_game','game_status','start_sub_test','end_round','list_mods',
               'pause_game','step_frames','run_console_command'}<=tools,'stdio contract')
        check(path(self.proc.pid)==Path(SDK+'/dotnet').resolve(),'host path')

    def launch(self):
        self.handshake()
        check(not servers() and free() and not any(CAP.iterdir()),'occupied')
        private_settings()
        self.begin=time.monotonic()
        put(PACK/'launch.json',dict(attempt=1,ports=self.plan['ports'],exe=str(EXE),target='server',
            host=self.proc.pid,settings='private/password-256/no-upnp/no-restart',started=self.begin))
        print('Single server-only launch requested',flush=True)
        check(super().call('launch_game',wait_ready_seconds=0)['launchRequested'],'launch ack')
        self.wait_empty_lobby()
        check(owned()=={self.pid},'owned process')
        put(PACK/'identity.json',dict(pid=self.pid,path=str(path(self.pid)),server=sha(EXE)))
        put(PACK/'lobby.json',dict(pid=self.pid,clients=0,inRound=False))
        put(PACK/'loaded.json',verify_loaded(self.call('list_mods'),self.plan))
        print('Private lobby and plugin identity verified',self.pid,flush=True)

    def status(self):
        if not self.pid:
            candidates=servers()
            check(len(candidates)<=1,'second service')
            if candidates:
                pid,=candidates
                check(path(pid)==EXE and os.getpgid(pid)==os.getpgrp() and
                      self.witness in (None,pid),'foreign service')
                if not self.witness:
                    self.witness=pid
                    put(PACK/'observed.json',dict(pid=pid,path=str(path(pid)),group=os.getpgrp()))
            else:
                check(not self.witness,'server exited')
        s=super().call('game_status')
        h=s.get('health')
        check(not self.pid or h,'lost server witness')
        if h:
            check(s['online'] and s['pids']==[h['pid']] and path(h['pid'])==EXE and
                  self.pid in (None,h['pid']) and self.witness in (None,h['pid']) and h['clientCount']==0,'pid or connection')
            self.pid=h['pid']
            log(PACK/'health.jsonl',dict(pid=self.pid,clients=h['clientCount'],round=h['inRound'],
                job=self.job and self.job['episode']))
        return s

    def call(self,name,**args):
        if name=='game_status':
            return self.status()
        check(name in ('list_mods','pause_game','step_frames','get_console_logs','start_sub_test',
              'run_console_command','end_round') and 'target' not in args and self.pid and
              path(self.pid)==EXE,'target guard')
        if name=='start_sub_test':
            j=self.job
            check(not self.started and args==dict(sub_path=DDA+'/sub/'+j['fixture']['layout']+'.sub',
                  level_seed='dda-duty-'+str(j['seed']),mode='sandbox'),'start binding')
            self.started=True
            put(self.folder/'dispatch.json',dict(job=j,pid=self.pid,args=args))
        if name=='end_round' and self.active:
            self.active=False
            try:
                self.health()
                check(self.command('ddaai stage actionend').strip()=='DDAACTIONS ended','close ack')
            finally:
                super().call(name,**args)
            return
        return super().call(name,**args)

    def step(self,n):
        check(time.monotonic()-self.begin<720,'shutdown reserve')
        if self.active:
            check(n==30 and self.frames+n<=5400,'frame budget')
            self.health()
        super().step(n)
        if self.active:
            self.frames+=n

    def command(self,c):
        check(c=='enablecheats' or c.startswith('ddaai '),'unexpected command')
        if c=='ddaai stage status' and not self.settled:
            for _ in range(3): self.step(60)
            self.settled=True
        if c.startswith('ddaai stage release '):
            check(self.started and not self.active and c=='ddaai stage release 3','release guard')
            self.g=identity(self.job,self.pid,self.actors)
            put(self.folder/'registration.json',self.g)
            tag=self.g['game']
            put(CAP/(tag+'.registration'),{k:self.g[k] for k in ('game','opening','geometry')})
            ack=super().command('ddaai stage actions '+tag+' N')
            check(ack.strip()=='DDAACTIONS '+tag,'arm ack')
            self.active=True
            self.zero=self.sim_time
            self.frames=0
        body=super().command(c)
        if c=='ddaai stage status':
            self.actors=[dict(re.findall(r'(\w+)=([\w.-]+)',line)) for line in body.splitlines() if 'DDASTAGED' in line]
        if self.active and c.startswith('ddaai raidstate '):
            ids=self.g['hunters']+[self.g['entrant']]
            check(list(map(int,c.split()[2:]))==ids and self.frames==30*len(self.polls),'poll participants')
            poll=dict(episode=self.g['game'],pid=self.pid,ticks=self.frames,
                      seconds=self.sim_time-self.zero,states=parse_states(body,ids))
            # Cast native integer keys once at the storage boundary.
            poll=json.loads(encode(poll))
            self.polls.append(poll)
            log(self.folder/'polls.jsonl',poll)
        return body

    def run_one(self,i,job):
        check(time.monotonic()-self.begin<480,'dispatch reserve')
        self.wait_empty_lobby()
        check(sha(MOD/DLL)==job['build'] and sha(MOD/'sub'/(job['fixture']['layout']+'.sub'))==job['sub'],'match inputs')
        self.job=job
        self.folder=PACK/('episode%d'%i)
        self.folder.mkdir()
        self.started=self.settled=False
        self.polls=[]
        offset={f:f.stat().st_size for f in CAP.glob('*.jsonl')}
        try:
            data=self.hunt.play(self,job['seed'],'station',{'tables':[None,None]})
            record=json.loads(encode(data))
            # The bound controller owns the episode before start, throughout polling, and at verdict creation.
            ref=dict(episode=job['episode'],hunters=record['hunters'],entrant=record['entrant'],at90=record['at90'])
            verified=self.hunt.verify(record,{},seeds=[job['seed']])==ref['at90']['win']
            put(self.folder/'clock.json',dict(episode=job['episode'],clock='60Hz',origin='release',
                      samples=len(self.polls),ticks=self.frames))
            put(self.folder/'referee.json',dict(episode=job['episode'],judge=ref,source=JUDGE,
                registration=key(self.g),pid=self.pid,mode='N',actors=record['hunters'],frames=self.frames,
                verified=verified,profile=ft.profile(record),build=record['build'],fixture=record['fixture'],
                polls=key(self.polls),seed=record['seed']))
        finally:
            collect_files(self.folder,offset)
        end=time.monotonic()+30
        while self.health()['inRound']:
            check(time.monotonic()<end,'round cleanup deadline')
            time.sleep(.2)
        check(verify_loaded(self.call('list_mods'),self.plan)==load(PACK/'loaded.json'),'loaded identity')
        report=receive(self.folder)
        print('Independent audit',i,'ticks',self.frames,'nonempty',report['counts'].get('nonempty',0),flush=True)
        return report

    def shutdown(self):
        try:
            if self.pid and path(self.pid)==EXE and owned()=={self.pid}:
                check(super().call('stop_game')['running'] is False,'stop ack')
            print('Shutdown requested for owned server only',flush=True)
        finally:
            try: self.close()
            except Exception:
                if self.proc.poll() is None: self.proc.kill()
                self.proc.wait(timeout=5)

def driver():
    plan=load(PACK/'plan.json')
    check(Path.cwd()==WD and sm.MOD==MOD and MOD.resolve()==MOD and sha(MOD/DLL)==plan['build'] and
          not any(CAP.iterdir()),'driver guard')
    hunt=sm.load_hunt(ROOT)
    ft.configure(hunt)
    hunt.wing.BUILD=sha(MOD/DLL)
    for job in plan['jobs']:
        check(job['fixture']==hunt.opening(job['seed']) and
              job['sub']==sha(MOD/'sub'/(job['fixture']['layout']+'.sub')),'bound driver')
    return plan,hunt


def collect():
    check((PACK/'locked.json').is_file() and os.getppid()==load(PACK/'watch.json')['supervisor']
          and not (PACK/'stdio.json').exists() and not servers() and free(),'dispatch interlock')
    plan,hunt=driver()
    m=Window(plan)
    m.hunt=hunt
    try:
        m.launch()
    except BaseException:
        m.shutdown()
        raise
    control(plan['jobs'],m.run_one,m.shutdown)


if __name__=='__main__':
    if sys.argv[1:]==['driver-check']:
        driver()
    elif sys.argv[1:]==['collect']:
        try: collect()
        except BaseException as ex:
            fail(PACK/'aborted.json',ex,'collect')
            sys.exit(1)
    else: raise ValueError('invalid operation')
