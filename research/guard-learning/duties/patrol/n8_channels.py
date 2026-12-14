"""One sealed R100 positive gate. No game/host API. Run from duties."""
from pathlib import Path
from zipfile import ZipFile
import difflib, json, os, secrets, shutil, signal, socket, subprocess, sys, time
from patrol import runtime_precheck as dep, n8_copy as prior
from patrol.runtime_precheck import sha,read,save,need,inventory,SDK,BASE
from patrol.n8_session import path
from tests.check_n8_channels import verify_design,evaluate

ROOT=Path('/private/tmp/dda-n100.YPOK5e2P')
OUT=ROOT/'pack'
WORK=ROOT/'window'
GAME=WORK/'game'
TMP=WORK/'tmp'
EMPTY=ROOT/'blank'
HCONFIG=Path(prior.HOST).with_suffix('.runtimeconfig.json')
PORTS=('UDP:39904','UDP:39905','TCP:39906','UDP:39907')
HOST=SDK/'dotnet'
TAG='lidgrenSocketBind'
FILES=['patrol/n8_channels.py','tests/N8Channels.cs.in','tests/check_n8_channels.py']
POLICY="""(deny network-outbound (remote ip "*:*"))
(deny network-inbound (local ip "*:*"))
(deny network-bind (local ip "*:*"))
(allow network-outbound (remote tcp4 "localhost:39906"))
(allow network-inbound (local tcp4 "localhost:39906"))
(allow network-bind (local tcp4 "localhost:39906") (local udp4 "*:39904"))
"""
CHANNELS='parent peer switches inside outside mkstemp mutex game unrelated listener rx tx connection peerHttp http done fault-8 fault-11'.split()


def sources():
    src=ROOT/'source'
    loc=src/'97'
    old=src/'96'
    gate=src/'95/evidence/research/guard-learning/duties'
    pins=read(loc/'sources.json')
    need(sha(prior.STORE/'bind-window-20261214-RKAY1uyg.zip')==
         'b477e8ef286984aa2a6a3d16823cc05dc62e1e89e8089cc89274c555ae4769b3','R97')
    for local,archive in [(loc,'bind-window-20261214-RKAY1uyg.zip'),
                          (old,'native-window-20261214-p3T9Rvzg.zip'),(src/'95','runtime-gate-20261214-ukhvkco.zip')]:
        if local!=loc:need(sha(prior.STORE/archive)==pins['archives'][archive],'archive')
        with ZipFile(prior.STORE/archive) as z:
            need(all(n.endswith('/') or z.read(n)==(local/n).read_bytes() for n in z.namelist()),'local archive')
    need(tuple(map(sha,(prior.PREV.with_suffix('.zip'),prior.PREV/'sealed.sha256',prior.PREV/'receipt.json')))==prior.IDENTITY,'R93')
    prior.st.old.verify_sources(prior.PREV,prior.IDENTITY[1])
    need(prior.build.verify_build(prior.PREV)==pins['build93'],'N8 build')
    need([sha(gate/n) for n in ['design.json','receipt.json']]==pins['gate_pins'] and
         read(gate/'receipt.json')['status']=='DEPENDENCIES_ONLY','R95')
    need(sha(old/'sealed.sha256')==pins['old_seal'] and sha(old/'receipt.json')==pins['old_receipt']
         and read(old/'receipt.json')==pins['prior'] and pins['prior']['clean'] and
         all(read(old/'shutdown-verified.json').values()),'R96')
    need(sha(loc/'design.json')==read(loc/'receipt.json')['seal']==read(loc/'locked.json')['seal']
         and all(sha(loc/n)==h for n,h in read(loc/'design.json').items()) and read(loc/'receipt.json')['cleanup']
         and all(read(loc/'release.json')['ports_absent'].values()),'R97 seal')
    for name,h in pins['files'].items(): need(sha(BASE/name)==h,'mismatched local '+name)
    need(prior.baseline()==read(old/'origin.json'),'originals')
    bridge=BASE/'LocalMods/BarotraumaMCP/Source/SharedProject/SharedSource/Plugin/HttpBridge.cs'
    need('new TcpListener(IPAddress.Loopback, port)' in bridge.read_text(),'listener')
    cs=BASE/'LocalMods/BarotraumaMCP/Source/HostProject/HostSource/GameHost.cs'
    need(all(x in cs.read_text() for x in ['UseProxy = false, AllowAutoRedirect = false','http.SendAsync(request, token)',
         '"/health"','BAROTRAUMA_MCP_SERVER_URL']),'control')
    sockets=SDK/'shared/Microsoft.NETCore.App/11.0.1/System.Net.Sockets.dll'
    need('System.Net.DisableIPv6'.encode('utf-16le') in sockets.read_bytes() and
         sha(HOST)==read(loc/'plan.json')['host'] and sha(dep.CSC)==pins['compiler'],'runtime')
    for name in ['calls.txt','host.json']:shutil.copyfile(loc/name,OUT/name)
    save(OUT/'origin.json',prior.baseline())
    save(OUT/'source.json',dict(archives={**pins['archives'],prior.PREV.with_suffix('.zip').name:prior.IDENTITY[0],
         'bind-window-20261214-RKAY1uyg.zip':sha(prior.STORE/'bind-window-20261214-RKAY1uyg.zip')},
         build=pins['build93'],runtime=pins['files'],serverHttp=sha(bridge),hostSocket=sha(sockets),
         deps=read(gate/'receipt.json')['status'],old96=read(old/'receipt.json'),old97=read(loc/'receipt.json'),
         ids={k:[sha(d/n) for n in (name,'receipt.json')] for k,d,name in [
         ('93',prior.PREV,'sealed.sha256'),('95',gate,'design.json'),('96',old,'sealed.sha256'),('97',loc,'design.json')]}))


def prepare():
    os.umask(0o077)
    need(ROOT.resolve()==ROOT and not ROOT.stat().st_mode&0o077 and not WORK.exists(),'scratch')
    sources()
    for d in [WORK/'home',TMP,WORK/'capture',EMPTY,GAME/'host/fxr/8.0.0',(GAME/HCONFIG).parent]:
        d.mkdir(parents=True)
    plan=read(ROOT/'source/97/plan.json')
    tag='n100-'+secrets.token_hex(16)
    env={k:v.replace(plan['root'],str(WORK)).replace('39876','39906') for k,v in plan['env'].items()
         if not k.startswith('N97_')}
    need(env['MONOMOD_HelperDropPath']==str(TMP) and env['BAROTRAUMA_GAME_DIR']==str(GAME),'environment')
    old=(ROOT/'source/96/profile.sb').read_text()
    profile=old[:old.index('(deny network-outbound')].replace(read(ROOT/'source/96/plan.json')['work'],str(WORK))+POLICY
    need(profile.count(TAG)==2 and profile.count(str(WORK))==1,'profile scope')
    (OUT/'server.sb').write_text(profile)
    (OUT/'probe.sb').write_text(profile.replace(TAG,tag))
    (OUT/'policy.diff').write_text(''.join(difflib.unified_diff(old.splitlines(True),profile.splitlines(True),'96','100')))
    cfg=read(BASE/HCONFIG)
    cfg['runtimeOptions']['configProperties']['System.Net.DisableIPv6']=True
    save(OUT/'host.runtimeconfig.json',cfg)
    shutil.copyfile(OUT/'host.runtimeconfig.json',GAME/HCONFIG)
    depfile=read(BASE/'DedicatedServer.deps.json')
    lib=depfile['targets'][depfile['runtimeTarget']['name']][dep.PACK]
    libs=sorted(lib['runtime'])+dep.NATIVE+['libSystem.Net.Security.Native.dylib','libSystem.Globalization.Native.dylib',
        'libSystem.Security.Cryptography.Native.Apple.dylib','libSystem.IO.Compression.Native.dylib']
    need(len(lib['runtime'])==166 and all(Path(n).name==n and (n in lib['native'] or n in lib['runtime']) for n in libs),'framework')
    for n in libs: shutil.copy2(BASE/n,GAME/n)
    shutil.copy2(SDK/'x64/dotnet',GAME/'dotnet')
    shutil.copy2(GAME/'libhostfxr.dylib',GAME/'host/fxr/8.0.0/libhostfxr.dylib')
    shutil.copy2(BASE/'DedicatedServer.runtimeconfig.json',GAME/'Peer.runtimeconfig.json')
    tree=inventory(GAME)
    need({k:v for k,v in tree.items() if k!=str(HCONFIG)}=={k:v for k,v in plan['tree'].items()
         if not k.startswith('hostapp/') and k!='Peer.dll'},'original runtime inventory')
    for name in FILES:shutil.copyfile(name,OUT/Path(name).name)
    for dll,ref in [(GAME/'Peer.dll',Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0'),
                    ((GAME/HCONFIG).parent/'Parent.dll',SDK/'packs/Microsoft.NETCore.App.Ref/11.0.1/ref/net11.0')]:
        dep.compile_cs(ROOT/'meta',OUT/'N8Channels.cs.in',ref,dll)
    save(OUT/'plan.json',dict(root=str(WORK),host=sha(HOST),env=env,tag=tag,runtime=plan['runtime'],
        tree=inventory(GAME),ports=PORTS,settings=dict(dual=False,public=False,upnp=False,autoRestart=False,
        query_arg=0,target='server',password_bits=256,humans=0),episodes=[
        dict(seed=seed,key='n100-'+ROOT.suffix[1:].lower()+'-'+str(j)+'-'+str(seed),
             mode='N',tier=8,geometry=read(ROOT/'source/96/plan.json')['jobs'][j-1]['geometry'])
        for j,seed in enumerate([27255,27262],1)],limit=dict(gate=1,mutex=1,starts=1,games=2,frames=5400,
        seconds=900,cutoff=720,monitor=780),probe_host_config=str(HCONFIG)))
    save(OUT/'design.json',inventory(OUT))
    verify_design(OUT)
    print('sealed',sha(OUT/'design.json'))


def owners(channel):
    r=subprocess.run(['/usr/sbin/lsof','-nP','-i'+channel,'-Fpn'],capture_output=True,timeout=5)
    need(r.returncode in (0,1) and not r.stderr and bool(r.stdout)==(r.returncode==0),'open-file visibility')
    current=None
    found=[]
    for line in r.stdout.decode().splitlines():
        if line.startswith('p'):current=int(line[1:])
        if line.startswith('n'):found.append([current,line[1:]])
    return found


def free():
    return {k:not owners(k) for k in PORTS}


def owned(pid,group):
    try:return os.getsid(pid)==os.getpgid(pid)==group
    except ProcessLookupError:return False


def prove(seal):
    os.umask(0o077)
    p=OUT
    need(sha(p/'design.json')==seal and inventory(p)==dict(read(p/'design.json'),**{'design.json':seal})
         and all(sha(Path(f))==sha(p/Path(f).name) for f in FILES),'sealed invocation')
    d=verify_design(p)
    token=d['tag']
    need(d['root']==str(WORK) and ROOT.resolve()==ROOT and ROOT.stat().st_uid==os.getuid() and not ROOT.stat().st_mode&0o077
         and d['tree']==inventory(GAME) and sha(HOST)==d['host'] and not any(f.is_symlink() for f in WORK.rglob('*'))
         and not any(TMP.iterdir()) and not any(EMPTY.iterdir()) and EMPTY.resolve()==EMPTY,'private paths')
    need((p/'server.sb').read_text().endswith(POLICY) and
         (p/'probe.sb').read_text()==(p/'server.sb').read_text().replace(TAG,token) and
         all(f.resolve()==f and f.parent.is_dir() and not os.path.lexists(f/token) for f in dep.SHARED),'scope')
    save(p/'lock.json',dict(seal=seal,profile=sha(p/'probe.sb')))
    result=dict(before={},error=None,marker=False,held=False,ownership=False,request_count=0)
    proc=None
    try:
        result['before']=free()
        need(all(result['before'].values()) and prior.baseline()==read(p/'origin.json'),'port conflict or drift')
        args=['/usr/bin/sandbox-exec','-f',p/'probe.sb',HOST,'exec','--runtimeconfig',GAME/HCONFIG,
              (GAME/HCONFIG).parent/'Parent.dll']
        env=dict(d['env'],N100_MARK=token,N100_BLANK=str(EMPTY))
        proc=subprocess.Popen(args,cwd=GAME,env=env,start_new_session=True,stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        result.update(parent=proc.pid,request_count=1)
        def wait_for(name,timeout,early=()):
            until=time.monotonic()+timeout
            while not (TMP/name).is_file():
                if any((TMP/flag).exists() for flag in early):return False
                need(time.monotonic()<until and proc.poll() is None and
                     not any(TMP.glob('fault-*')),'incomplete '+name)
                time.sleep(.02)
            return True
        wait_for('parent',16)
        wait_for('listener',16)
        parent,child=map(int,(TMP/'parent').read_text().splitlines()[1].split())
        need(parent==proc.pid and child!=parent and owned(child,parent) and path(parent)==HOST.resolve()
             and path(child)==(GAME/'dotnet').resolve() and (TMP/'peer').read_text().splitlines()==
             [d['runtime']['Peer'],str(child)] and (TMP/'parent').read_text().splitlines()[0]==d['runtime']['Parent'],'identity')
        result.update(child=child,ownership=True)
        bound=(TMP/'game').read_text().startswith('bound ')
        listening=(TMP/'listener').read_text()=='127.0.0.1:39906'
        for channel in PORTS:
            target=channel=='UDP:39904' and bound or channel=='TCP:39906' and listening
            rows=owners(channel)
            need((not rows and not target) or (target and rows==[[child,'*:39904' if channel.startswith('UDP') else
                 '127.0.0.1:39906']]),'unexpected socket owner '+channel)
        result.update(held=bound and listening,udp_owner=bound,tcp_owner=listening)
        if bound:
            need(owned(child,parent) and path(child)==(GAME/'dotnet').resolve(),'marker ownership')
            with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as marker:
                need(marker.sendto(token.encode('ascii'),('127.0.0.1',39904))==len(token),'local witness')
            result['marker']=True
        (TMP/'checked').touch(exist_ok=False)
        if listening and wait_for('connection',15,('http','peerHttp')):
            remote,local=(TMP/'connection').read_text().split()
            need(local=='127.0.0.1:39906' and remote.startswith('127.0.0.1:') and owned(child,parent),'HTTP address')
            links=owners('TCP:39906')
            need(sorted(links)==sorted([[child,local],[child,local+'->'+remote],[parent,remote+'->'+local]]),'HTTP ownership')
            result['tcp_endpoints']=links
            (TMP/'observed').touch(exist_ok=False)
        proc.wait(timeout=18)
    except Exception as ex:
        result['error']=str(ex) if isinstance(ex,ValueError) else type(ex).__name__
    finally:
        if proc is not None:
            for sig in [signal.SIGTERM,signal.SIGKILL]:
                if not any(owned(result[k],proc.pid) for k in ('parent','child') if k in result):break
                try:os.killpg(proc.pid,sig)
                except ProcessLookupError:break
                time.sleep(.15)
                proc.poll()
            _,stderr=proc.communicate(timeout=4)
            result['exit']=proc.returncode
            result['sandbox_error']=None if not stderr else ('sandbox_apply' if b'sandbox_apply' in stderr else 'stderr:'+dep.digest(stderr))
            try:os.killpg(proc.pid,0);result['group_gone']=False
            except ProcessLookupError:result['group_gone']=True
        result['proof']={k:(TMP/k).read_text() for k in CHANNELS if (TMP/k).is_file()}
        result['released']=free()
        result['files_clean']=not any(EMPTY.iterdir()) and all(not os.path.lexists(d/token) for d in dep.SHARED)
        result['unchanged']=prior.baseline()==read(p/'origin.json')
        save(p/'observations.json',result)
        save(p/'decision.json',evaluate(d,result))
        print(json.dumps(result))


if __name__=='__main__':
    if sys.argv[1:]==['prepare']:prepare()
    elif len(sys.argv)==3 and sys.argv[1]=='prove':prove(sys.argv[2])
    else:raise ValueError('invalid request')
