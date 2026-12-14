"""R94 one-shot private host. The only launch request is protected by exclusive creation."""
import ctypes
import json
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import subprocess
import sys
import time
import traceback
from xml.etree import ElementTree as ET

from harness.n8_intake import CHANNELS,SOURCE,JUDGE,load,bound
from harness.experience import check,encode,key
from harness.native import parse_states
from patrol import action_smoke as sm, failure_timeline as ft
from patrol.n8_copy import DDA,HOST,DLL,sha,put,baseline,sources

PORT=39844
SDK='/usr/local/share/dotnet'
ROOT=Path('/private/tmp/dda-n94.FFEyBRNO')
PACK=ROOT/'pack'
GAME=ROOT/'game'
MOD=GAME/DDA
WD=MOD/'research/guard-learning/duties'
CAP=ROOT/'capture'
EXE=GAME/'DedicatedServer'


def clean_env():
    home=str(ROOT/'home')
    return dict(PATH=SDK+':/usr/bin:/bin:/usr/sbin:/sbin',DOTNET_ROOT=SDK,
        DOTNET_EnableDiagnostics='0',DOTNET_CLI_TELEMETRY_OPTOUT='1',PYTHONDONTWRITEBYTECODE='1',
        DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1',HOME=home,CFFIXED_USER_HOME=home,DOTNET_CLI_HOME=home,
        XDG_DATA_HOME=home,XDG_CONFIG_HOME=home,XDG_CACHE_HOME=home,TMPDIR=str(ROOT/'tmp')+'/',
        BAROTRAUMA_GAME_DIR=str(GAME),BAROTRAUMA_MCP_SERVER_PORT=str(PORT+2),
        BAROTRAUMA_MCP_SERVER_URL=f'http://127.0.0.1:{PORT+2}',N8_RESEARCH_OUTPUT=str(CAP),
        NO_PROXY='*',LANG='en_US.UTF-8')


def path(pid):
    buf=ctypes.create_string_buffer(4096)
    n=ctypes.CDLL('/usr/lib/libproc.dylib').proc_pidpath(int(pid),buf,len(buf))
    return Path(os.fsdecode(buf.value)).resolve() if n>0 else None


def servers():
    r=subprocess.run(['/usr/bin/pgrep','-x','DedicatedServer'],capture_output=True)
    check(r.returncode in (0,1),'pid probe')
    return {int(x) for x in r.stdout.split()}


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


def log(file,row):
    with file.open('ab') as out:
        out.write(encode(row))


def fail(dest,ex,phase):
    # Never print exceptions containing server output, console text or configuration.
    report=dict(stage=phase,error=type(ex).__name__,
                trace=[[Path(x.filename).name,x.name,x.lineno] for x in traceback.extract_tb(ex.__traceback__)[-12:]])
    if type(ex) is ValueError and re.fullmatch('[a-zA-Z0-9_ /-]{1,64}',str(ex)):
        report['check']=str(ex)
    put(dest,report)
    print(report,flush=True)


def control(jobs,run,shutdown):
    try:
        for index,job in enumerate(jobs,1):
            report=run(index,job)
            check(report['episode']==job['episode'] and report['at90']['win'] is not None
                  and report['valid_with_endpoint']==report['counts'].get('valid',0),'unsigned episode')
    finally:
        shutdown()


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


def identity(job,pid,actors):
    g=dict(game=job['episode'],opening='dda-duty-'+str(job['seed']),geometry=job['geometry'],
           hunters=sorted(int(x['id']) for x in actors if x['team']=='0'),
           entrant=next(int(x['id']) for x in actors if x['team']=='1'),version=SOURCE,
           source='native-development',pid=pid,job=key(job))
    bound(g,job,pid)
    return g


def collect_files(folder,offset):
    for name in ('runtime',*CHANNELS):
        f=CAP/(name+'.jsonl')
        blob=f.read_bytes() if f.exists() else b''
        check(len(blob)>=offset.get(f,0),'truncated stream')
        with (folder/f.name).open('xb') as target:
            target.write(blob[offset.get(f,0):])


def receive(folder):
    result=subprocess.run([sys.executable,'-B','-m','harness.n8_intake',str(folder)],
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


class Private(ft.route_native.TrialServer):
    def __init__(self,plan):
        self.plan=plan
        self.seq=0
        self.pid=None
        self.active=False
        self.job=None
        self.proc=subprocess.Popen(['/usr/bin/sandbox-exec','-f',str(ROOT/'restrict.sb'),
            SDK+'/dotnet',str(GAME/HOST)],cwd=GAME,env=clean_env(),start_new_session=True,
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
        self.request('initialize',dict(protocolVersion='2025-06-18',capabilities={},
            clientInfo=dict(name='n8-isolated-capture',version='1')))
        self.request('notifications/initialized',{},notify=True)

    def status(self):
        s=super().call('game_status')
        h=s.get('health')
        if h:
            check(s['online'] and s['pids']==[h['pid']] and path(h['pid'])==EXE and
                  self.pid in (None,h['pid']) and h['clientCount']==0,'pid or connection')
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
            put(self.folder/'referee.json',dict(episode=job['episode'],judge=ref,source=JUDGE,
                registration=key(self.g),pid=self.pid,mode='N',actors=record['hunters'],frames=self.frames,
                verified=verified,profile=ft.profile(record),build=record['build'],fixture=record['fixture'],
                polls=key(self.polls),seed=record['seed']))
        finally:
            collect_files(self.folder,offset)
        self.health()
        check(verify_loaded(self.call('list_mods'),self.plan)==load(PACK/'loaded.json'),'loaded identity')
        report=receive(self.folder)
        print('Independent audit',i,'ticks',self.frames,'nonempty',report['counts'].get('nonempty',0),flush=True)
        return report

    def shutdown(self):
        try:
            if self.pid and path(self.pid)==EXE:
                check(super().call('stop_game')['running'] is False,'stop ack')
            print('Shutdown requested for owned server only',flush=True)
        finally:
            try: self.close()
            except Exception:
                if self.proc.poll() is None: self.proc.kill()
                self.proc.wait(timeout=5)

    def once(self):
        check(not servers() and free(),'occupied')
        private_settings()
        self.begin=time.monotonic()
        put(PACK/'launch.json',dict(attempt=1,ports=[PORT,PORT+1,PORT+2],exe=str(EXE),target='server',
            host=self.proc.pid,settings='private/password-256/no-upnp/no-restart',started=self.begin))
        print('Single private launch request',flush=True)
        check(super().call('launch_game',wait_ready_seconds=0)['launchRequested'],'launch ack')
        self.wait_empty_lobby()
        check(owned()=={self.pid},'owned process')
        put(PACK/'identity.json',dict(pid=self.pid,path=str(path(self.pid)),server=sha(EXE)))
        put(PACK/'loaded.json',verify_loaded(self.call('list_mods'),self.plan))
        print('Empty private lobby, loaded identity confirmed',self.pid,flush=True)


def worker(dry):
    plan=load(PACK/'plan.json')
    check(Path.cwd()==WD and sm.MOD==MOD and MOD.resolve()==MOD and sha(MOD/DLL)==plan['build'] and
          not any(CAP.iterdir()) and not servers() and free() and path(os.getpid()) is not None,'worker guard')
    hunt=sm.load_hunt(ROOT)
    ft.configure(hunt)
    hunt.wing.BUILD=sha(MOD/DLL)
    for job in plan['jobs']:
        check(job['fixture']==hunt.opening(job['seed']) and
              job['sub']==sha(MOD/'sub'/(job['fixture']['layout']+'.sub')),'frozen driver')
    m=Private(plan)
    m.hunt=hunt
    if dry:
        # Handshake only. Never contact an HTTP endpoint in this check.
        try:
            names={t['name'] for t in m.request('tools/list',{})['tools']}
            check({'game_status','start_sub_test','stop_game','launch_game','list_mods',
                   'pause_game','step_frames','end_round','run_console_command'}<=names,'host tools')
            print('Isolated stdio initialization, driver, ports and local tool contracts passed',flush=True)
        finally: m.close()
        return
    try: m.once()
    except BaseException:
        m.shutdown()
        raise
    control(plan['jobs'],m.run_one,m.shutdown)


def supervise():
    check(ROOT.resolve()==ROOT and not servers() and free() and not (PACK/'launch.json').exists()
          and not (GAME/'serversettings.xml').exists(),'one-shot guard')
    check(load(PACK/'origin.json')==baseline() and sources(PACK)==load(PACK/'plan.json')['jobs'],'pre-state')
    from patrol.n8_receipt import sealed
    seal=sealed(PACK)
    for rel,h in load(PACK/'prebound.json')['deps'].items():
        check(sha(ROOT/rel)==h,'bound dependency')
    check(sha(GAME/'Data/approvedassemblies.xml')==load(PACK/'origin.json')['trust'],'private copy')
    put(PACK/'locked.json',dict(seal=seal))
    start=time.monotonic()
    for sig in (signal.SIGTERM,signal.SIGHUP): signal.signal(sig,lambda *_:sys.exit(2))
    proc=None
    ok=False
    try:
        proc=subprocess.Popen([sys.executable,'-B','-m','patrol.n8_session','worker'],cwd=WD,env=clean_env(),
                              start_new_session=True)
        ok=proc.wait(timeout=780)==0
    finally:
        if proc and proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
        # Watchdog budget starts before launch. A port alone never confers ownership.
        killed=[]
        if (PACK/'launch.json').exists():
            for sig in (signal.SIGTERM,signal.SIGKILL):
                for pid in owned():
                    if path(pid)==EXE:
                        os.kill(pid,sig)
                        killed.append([pid,int(sig)])
                for _ in range(30):
                    if not owned(): break
                    time.sleep(.2)
        clear=not owned()
        if clear and (GAME/'serversettings.xml').exists():
            (GAME/'serversettings.xml').write_bytes((ROOT/'server-template.xml').read_bytes())
        ports=False
        for _ in range(20):
            try:
                ports=free()
                break
            except OSError: time.sleep(.3)
        elapsed=round(time.monotonic()-start,3)
        after=baseline()
        clean=dict(worker_ok=ok,seconds=elapsed,owned_absent=clear,ports_free=ports,
                   fallback=killed,originals_unchanged=after==load(PACK/'origin.json'),after=after)
        put(PACK/'cleanup.json',clean)
        print('Shutdown check', {k:v for k,v in clean.items() if k!='after'},flush=True)
    check(ok and clear and ports and clean['originals_unchanged'] and elapsed<900,'supervised result')


if __name__=='__main__':
    mode=sys.argv[1]
    if mode=='handshake': worker(True)
    else:
        try:
            if mode=='once': supervise()
            elif mode=='worker' and (PACK/'locked.json').is_file(): worker(False)
            else: raise ValueError('no authorization')
        except BaseException as ex:
            fail(PACK/(mode+'-failure.json'),ex,mode)
            sys.exit(1)
