"""R103 staging, pinned for the R107 window, private staging and an exclusive, fail-closed probe-to-driver gate."""
import json, os, secrets, shutil, signal, socket, subprocess, sys, time
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile
from patrol import n8_copy as copy, n8_channels as ch, n8_listeners as listeners
from patrol.n8_session import path, servers
from patrol.runtime_precheck import SHARED, sha, save, read, inventory, need, compile_cs, SDK
from tests.check_n8_channels import evaluate
from harness.experience import key

ROOT=Path('/private/tmp/dda-n107.V8P4Knmk')
OUT=ROOT/'proof'
WORK=ROOT/'window'
GAME=WORK/'game'
HOST=SDK/'dotnet'
CONFIG=Path(copy.HOST).with_suffix('.runtimeconfig.json')
EXE=GAME/'DedicatedServer'
CAP=WORK/'capture'
PROFILE=OUT/'server.sb'
SETTINGS=GAME/'serversettings.xml'
BLANK=ROOT/'blank'
READY=ROOT/'standby'
WD=GAME/copy.DDA/'research/guard-learning/duties'
PIN={
 'n8-loading-20261214-IsNDvL3Z.zip':'c8e9cce45f475450e7aafdc05193a66768ce55c5799f914dd9b0703e6b807249',
 'n8-readiness-20261214-HFPmfZFc.zip':'a7c0ca22168f9b7783f1cd4546c35f87c38be2ef9545a037bd1804dc1af81183',
 'n8-native-edge-20261214-0l6STKKE.zip':'bbb6051644d8d5abc7905ac1746d667603eb3ef034e3a302de545388ab308d52',
 'listener-audit-20261214-0EdEWHff.zip':'892f7ed6356aac61c6279a32abdd60bf21da5e5154f37839f78f11d1b582f7f5',
 'n8-controller-20261214-0eK2KjCO.zip':'45ccc22612f350c30cef5b3fe4d9e962e5eb88d652212f5376101033a5795f21'}
CODE=['harness/raid_wire.py','harness/raid_audit.py','tests/test_n8_raid.py','tests/test_n8_loading.py','patrol/n8_ready.py','tests/test_n8_ready.py','patrol/n8_guard103.py','patrol/n8_103.py','patrol/n8_native_edge.py','patrol/n8_controller.py','tests/test_n8_controller.py',
      'tests/check_n8_107.py','tests/test_n8_103.py','tests/check_n8_channels.py','patrol/n8_listeners.py',
      'harness/n8_intake.py','harness/runtime_link.py','harness/decision_link.py','harness/room_proxy.py',
      'patrol/n8_channels.py','patrol/n8_copy.py','patrol/runtime_precheck.py','patrol/n8_session.py',
      'harness/native.py','perception/obstacle_transfer.py','patrol/runtime_build.py','../post_contact/arena.py',
      'tests/__init__.py','tests/test_decision_link.py','tests/check_n8_controller.py','patrol/link_review.py',
      'patrol/link_study.py','patrol/route_review.py','patrol/route_study.py','patrol/route_capture.py',
      'harness/experience.py','harness/action_replay.py','harness/action_rollout.py','harness/route_events.py']

def plans():
    for n,h in PIN.items():
        need(sha(copy.STORE/n)==h,'archive')
        with ZipFile(copy.STORE/n) as z:
            lines=z.read('SHA256SUMS').decode().splitlines()
            need(len(lines)==len(z.namelist())-1 and all(copy.digest(z.read(f))==s
                 for s,f in (l.split('  ') for l in lines)),'manifest')
            if n.startswith('n8-loading'):
                rec=json.loads(z.read('receipt.json'))
                need(len(lines)==109 and copy.digest(z.read('receipt.json'))=='0deac142ffb2228d21bcfd5c58e7346bc179c18da8999693de8a4ae08f3f3e07'
                     and rec['seal']==copy.digest(z.read('design.json')) and rec['status']=='STOP'
                     and rec['load'][0]['recovered'] and rec['cleanup'] and not rec['episodes'],'106 boundary')
                for f,h in json.loads(z.read('host-source.json')).items():
                    need(sha(copy.BASE/f)==h,'106 host')
                continue
            if n.startswith('n8-readiness'):
                rec=json.loads(z.read('receipt.json'))
                need(len(lines)==102 and copy.digest(z.read('receipt.json'))=='c87c24717c2e702481d22b778cab6ce564584b90ab3bebcb6367ef29a8efc330'
                     and rec['seal']==copy.digest(z.read('design.json')) and rec['status']=='STOP'
                     and rec['cleanup'] and rec['initialLobby'] and not rec['episodes'],'104 boundary')
                for f,h in json.loads(z.read('host-source.json')).items():
                    need(sha(copy.BASE/f)==h,'host implementation')
                continue
            if n.startswith('n8-native-edge'):
                need(len(lines)==76 and copy.digest(z.read('design.json'))=='402e32f741704c5349ff0058765dfe283f801d4b7086b1d86f200f2122b0e09e'
                     and copy.digest(z.read('receipt.json'))=='f0bd5de622281cf5cc89d18aec7b7a242f80fab31f320476f90da80e2fcdd6ed'
                     and json.loads(z.read('receipt.json'))['status']=='STOP','103 boundary')
                previous=json.loads(z.read('runtime.json'))
                continue
            if n.startswith('n8-controller'):
                need(copy.digest(z.read('receipt.json'))=='f3d2f303281b7a17e9849d3bf907354c0e6336f0829b7a4113e6996810835440'
                     and json.loads(z.read('receipt.json'))['result']=='OFFLINE_ONLY','102')
                continue
            base=json.loads(z.read('plan.json'))
            old=json.loads(z.read('window/plan.json'))
            origin=json.loads(z.read('origin.json'))
            meta=json.loads(z.read('source.json'))
            profile=z.read('server.sb').decode().replace(base['root'],str(WORK))
            need(json.loads(z.read('receipt.json'))['status']=='BLOCKED' and
                 sha(Path('patrol/n8_listeners.py'))==copy.digest(z.read('n8_listeners.py')),'101')
    need(copy.baseline()==origin and all(sha(copy.BASE/f)==v for f,v in meta['runtime'].items()),'fingerprints')
    need(previous==meta['runtime'],'103 runtime')
    need(profile.endswith(ch.POLICY) and profile.count(str(WORK))==1 and profile.count(ch.TAG)==2,'policy scope')
    need(sha(HOST)==base['host'] and tuple(map(sha,(copy.PREV.with_suffix('.zip'),
        copy.PREV/'sealed.sha256',copy.PREV/'receipt.json')))==copy.IDENTITY,'framework and R93')
    jobs=copy.sources(ROOT)
    for i,(j,p) in enumerate(zip(jobs,old['jobs']),1):
        need(dict(j,episode=p['episode'],build=p['build'])==p,'prior configuration')
        f=j['fixture']
        j.update(episode=f'n107-{ROOT.suffix[1:].lower()}-{i}-{j["seed"]}',opening='dda-duty-'+str(j['seed']),
                 rooms=[f['home']]*2+[f['target']])
        j['start']=dict(mode='sandbox',level_seed=j['opening'],sub_path=copy.DDA+'/sub/'+f['layout']+'.sub')
    plan=dict(task='N8-native',round=107,judge=dict(complete='N8-native-raidstate/1',diagnostic='N8-removed-unanimity/1',wire='DDARAID-slice/1'),source='native-development',host=str(HOST.resolve()),
              server=str(EXE),jobs=jobs,packages=old['packages'],build=jobs[0]['build'],
              limits=dict(probe=1,host=1,launch=1,episodes=2,frames=5400,dispatch=480,work=720,
                          watchdog=780,wall=900,ready=120,queries=60,loading=180,dispatchReserve=345),trainable=False)
    env={k:v.replace(base['root'],str(WORK)) for k,v in base['env'].items()}
    need(env['N8_RESEARCH_OUTPUT']==str(CAP) and env['BAROTRAUMA_MCP_SERVER_URL']=='http://127.0.0.1:39906'
         and env['MONOMOD_HelperDropPath']==str(WORK/'tmp'),'environment')
    return plan,base,origin,meta,profile,env

def stage():
    need(ROOT.resolve()==ROOT and ROOT.stat().st_uid==os.getuid() and not ROOT.stat().st_mode&0o077,'root')
    plan,base,origin,meta,profile,env=plans()
    OUT.mkdir()
    for d in [BLANK,WORK,READY,ROOT/'compiler']:
        d.mkdir()
    for root in (WORK,READY):
        for n in ['game','home','tmp','capture','saves']:(root/n).mkdir()
    for n,v in [('plan',plan),('origin',origin),('runtime',meta['runtime']),('sources',dict(zip=PIN,prior=copy.IDENTITY,
            observation=copy.build.verify_build(ROOT/'build')))]:save(OUT/(n+'.json'),v)
    for n in ('assembly.json','stage.json'):shutil.copyfile(ROOT/'build'/n,OUT/n)
    src=copy.BASE/'LocalMods/BarotraumaMCP/Source'
    parts=[src/'HostProject/HostSource'/n for n in ('GameHost.cs','LocalGame.cs')]
    parts.extend(src/'SharedProject/SharedSource/Plugin'/n for n in
                 ('HttpBridge.cs','Plugin.cs','Multiplayer.cs','LocalHttp.cs','ModTools.cs'))
    parts.extend([src/'SharedProject/SharedSource/WireJson.cs',src/'SharedProject/SharedSource/Plugin/Sandbox.cs',
                  src/'ServerProject/ServerSource/ServerRound.cs'])
    need('startRequested = true, mode, level_seed = lobby.LevelSeed, inRound = Plugin.InRound' in parts[-1].read_text()
         and 'return ServerRound.Start(sub, mode, seed)' in parts[-2].read_text(),'start contract')
    parts.append(src/'SharedProject/SharedSource/Plugin/ConsoleLog.cs')
    need('return log.Slice(cursor)' in parts[-3].read_text() and 'truncated = since < dropped' in parts[-1].read_text(),'console')
    asm=read(OUT/'assembly.json')['tables']['sources']
    guards={k:v for k,v in asm.items() if Path(k).name in ('GuardSystem.cs','GuardController.cs')}
    need(len(guards)==2 and all(sha(copy.PREV/'attached'/Path(k).name)==v for k,v in guards.items()),'emitter')
    save(OUT/'raid-sources.json',guards)
    save(OUT/'host-source.json',{str(f.relative_to(copy.BASE)):sha(f) for f in parts})
    tag='n100-'+secrets.token_hex(16) # Name class of the pinned framework program. Never the service mutex.
    PROFILE.write_text(profile)
    (OUT/'probe.sb').write_text(profile.replace(ch.TAG,tag))
    cfg=read(copy.BASE/CONFIG)
    cfg['runtimeOptions']['configProperties']['System.Net.DisableIPv6']=True
    save(OUT/'host.runtimeconfig.json',cfg)
    for n,h in base['tree'].items():
        if n in ('Peer.dll',str(CONFIG.parent/'Parent.dll')):continue
        src={'host/fxr/8.0.0/libhostfxr.dylib':copy.BASE/'libhostfxr.dylib','dotnet':SDK/'x64/dotnet',
             'Peer.runtimeconfig.json':copy.BASE/'DedicatedServer.runtimeconfig.json',
             str(CONFIG):OUT/'host.runtimeconfig.json'}.get(n,copy.BASE/n)
        need(sha(src)==h,'probe runtime '+n)
        (GAME/n).parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(src,GAME/n)
    cs=OUT/'Channels.cs'
    cs.write_text(Path('tests/N8Channels.cs.in').read_text().replace('/private/tmp/dda-n100.', '/private/tmp/dda-n107.'))
    for dll,ref in [(GAME/'Peer.dll',Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0'),
                    ((GAME/CONFIG).parent/'Parent.dll',SDK/'packs/Microsoft.NETCore.App.Ref/11.0.1/ref/net11.0')]:
        compile_cs(ROOT/'compiler',cs,ref,dll)
    save(OUT/'probe.json',dict(tree=inventory(GAME),host=sha(HOST),runtime=base['runtime'],env=env,tag=tag))
    g=READY/'game'
    copy.clone([f for f in copy.BASE.iterdir() if f.name in ('Content','Data','DLC','Submarines','DedicatedServer') or
           f.is_file() and not f.name.startswith('.') and f.suffix in ('.dll','.pdb','.dylib','.so','.config','.json','.xml','.ico')
           and f.name not in ('serversettings.xml','config_player.xml')],g)
    (g/'LocalMods').mkdir()
    tree=ET.parse(copy.BASE/'config_player.xml')
    tree.getroot().set('savepath',str(WORK/'saves'))
    tree.getroot().set('savedebugconsolelogs','false')
    roster={}
    for (src,folder,name),node in zip(copy.packages(),tree.getroot().iter('package')):
        dst=g/'LocalMods'/folder
        dst.mkdir()
        copy.clone([f for f in src.iterdir() if (not f.name.startswith('.') or f.name=='.Test') and
               f.name not in ('research','Source','docs','Docs','CsProjectSource')],dst)
        node.set('path','LocalMods/'+folder+'/filelist.xml')
        need(not (src/'filelist.xml').samefile(dst/'filelist.xml'),'shared manifest')
        roster[name]=folder
    need(roster==plan['packages'] and len(roster)==6,'package identities')
    tree.write(g/'config_player.xml',encoding='utf-8',xml_declaration=True)
    server=ET.parse(copy.BASE/'serversettings.xml')
    server.getroot().attrib.update(ServerName='N8 private research',ServerMessageText='',IsPublic='False',
        RequireAuthentication='False',enableupnp='false',AutoRestart='False',SaveServerLogs='False',
        AllowModDownloads='False',AllowFileTransfers='False',password='',port='39904',queryport='39905')
    server.write(READY/'server-template.xml',encoding='utf-8',xml_declaration=True)
    need(not any(f.is_symlink() for f in READY.rglob('*')) and not (g/'Barotrauma').exists()
         and not (g/'serversettings.xml').exists(),'links or client')
    for n in ['DedicatedServer','Data/approvedassemblies.xml',copy.DDA+'/'+copy.DLL,copy.HOST,str(CONFIG)]:
        need(not (copy.BASE/n).samefile(g/n) and sha(copy.BASE/n)==sha(g/n),'private files')
    shutil.copyfile(OUT/'host.runtimeconfig.json',g/CONFIG)
    shutil.copyfile(ROOT/'build/intermediate.pe',g/copy.DDA/copy.DLL)
    need([e.get('assemblypath') for e in ET.parse(g/copy.DDA/'PluginInfo.xml').getroot()
         if e.get('platforms')=='Mac' and e.get('targets')=='Server']==['%ModDir%/'+copy.DLL],'loader')
    for f,h in meta['runtime'].items():
        if '/Source/' not in f and f!='config_player.xml':need(sha(g/f)==h,'copy '+f)
    for f,h in base['tree'].items():
        if f in ('Peer.dll','dotnet') or f.endswith('/Parent.dll'):continue
        real={'Peer.runtimeconfig.json':'DedicatedServer.runtimeconfig.json',
              'host/fxr/8.0.0/libhostfxr.dylib':'libhostfxr.dylib'}.get(f,f)
        need(sha(g/real)==h,'same framework '+real)
    print('staged',plan['build'],roster)

def seal():
    wd=copy.isolate_driver(READY)
    need(all(sha(wd/f)==sha(Path(f)) for f in CODE),'driver')
    for f in CODE:
        target=(OUT/'research/guard-learning/duties'/f).resolve()
        need(target.is_relative_to(OUT/'research'),'archive path')
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(wd/f,target)
    save(OUT/'driver.json',inventory(wd.parent))
    plan=read(OUT/'plan.json')
    files=[copy.DDA+'/'+copy.DLL,copy.DDA+'/PluginInfo.xml',copy.HOST,str(CONFIG),'Data/approvedassemblies.xml',
           'config_player.xml',*[j['start']['sub_path'] for j in plan['jobs']],
           *[n for n in read(OUT/'runtime.json') if '/Source/' not in n]]
    save(OUT/'pinned.json',{n:sha(READY/'game'/n) for n in files})
    need(sha(READY/'game'/copy.DDA/copy.DLL)==plan['build'] and
         all(sha(READY/'game'/j['start']['sub_path'])==j['sub'] for j in plan['jobs']),'stage identity')
    save(OUT/'design.json',dict(materials=inventory(OUT),code={f:sha(Path(f)) for f in CODE},
                              settings=sha(READY/'server-template.xml')))
    print(sha(OUT/'design.json'))

if __name__=='__main__':
    os.umask(0o077)
    need(__debug__,'checks')
    {'stage':stage,'seal':seal}[sys.argv[1]]()
