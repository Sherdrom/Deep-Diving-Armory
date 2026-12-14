"""R96. Staging only. No older launcher or archived assembly is executed."""
from pathlib import Path
import os, re, shutil, subprocess, sys
from xml.etree import ElementTree as ET
from zipfile import ZipFile
from harness.experience import check, key
from harness.n8_intake import load
from patrol.n8_copy import (sha, BASE, DDA, DLL, HOST, STORE, PREV, IDENTITY, sources,
    clone, cap, packages, baseline, isolate_driver, put, build)
from patrol import runtime_precheck as dep

# A single disposable workspace. An unpacked evidence directory is never a launch input.
ROOT=Path('/private/tmp/dda-n96.p3T9Rvzg')
PACK=ROOT/'pack'
GAME=ROOT/'game'
MOD=GAME/DDA
WD=MOD/'research/guard-learning/duties'
CAP=ROOT/'capture'
EXE=GAME/'DedicatedServer'
SDK='/usr/local/share/dotnet'
PORT=39864
TAG='lidgrenSocketBind'
GATE=Path('evidence/research/guard-learning/duties')
PINS={
    'runtime-precheck-20261214-eb1xrk1a.zip':'33448a2e787b1d8e4ee7176e9e5ae84f5dd00f00c36f19febff404a24798695e',
    'runtime-gate-20261214-ukhvkco.zip':'14492ef6b8e65b32e2d51c78dcd2c5338c397238eab6f25eab7ac81104262f55'}
DEPS=['b9254cb007806048b6b6763ba1f3be6ca92210538cba5642416ad67631d8e79b',
      '530fc27886c2f4d9edc762e1917761c0dcbced3f66c854448c3433d6d123a5ce']
PROFILE=ROOT/'restrict.sb'
HOSTDLL=GAME/HOST
MCP='LocalMods/BarotraumaMCP/bin/Mac/Server/BarotraumaMCPServer.dll'
ENVKEY='MONOMOD_HelperDropPath'


def environment():
    home=str(ROOT/'home')
    return dict(PATH=SDK+':/usr/bin:/bin:/usr/sbin:/sbin',DOTNET_ROOT=SDK,
        DOTNET_EnableDiagnostics='0',DOTNET_CLI_TELEMETRY_OPTOUT='1',PYTHONDONTWRITEBYTECODE='1',
        DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1',HOME=home,CFFIXED_USER_HOME=home,DOTNET_CLI_HOME=home,
        XDG_DATA_HOME=home,XDG_CONFIG_HOME=home,XDG_CACHE_HOME=home,TMPDIR=str(ROOT/'tmp')+'/',
        MONOMOD_HelperDropPath=str(ROOT/'tmp'),BAROTRAUMA_GAME_DIR=str(GAME),
        BAROTRAUMA_MCP_SERVER_PORT=str(PORT+2),BAROTRAUMA_MCP_SERVER_URL=f'http://127.0.0.1:{PORT+2}',
        N8_RESEARCH_OUTPUT=str(CAP),NO_PROXY='*',LANG='en_US.UTF-8')


def template():
    old,profile=dep.prior()
    for (name,h),part,status in zip(PINS.items(),['previous','gate'],['BLOCKED','DEPENDENCIES_ONLY']):
        p=ROOT/part/GATE
        check(sha(STORE/name)==h,'archive')
        with ZipFile(STORE/name) as z:
            for path in [*load(p/'design.json'),'design.json','receipt.json','prior.json','platform.json']+(
                    ['candidate.json'] if part=='gate' else []):
                check(z.read(str(GATE/path))==(p/path).read_bytes(),'extracted provenance')
        check(load(p/'receipt.json')['status']==status and not load(p/'receipt.json')['start_authorized'],'status')
        subprocess.run([sys.executable,'-I','-B','patrol/runtime_precheck.py','verify',p],
                       stdout=subprocess.DEVNULL,check=True)
    plan=dep.verify_design(p)
    check([sha(p/n) for n in ['design.json','receipt.json']]==DEPS and
          all(sha(BASE/n)==h for n,h in plan['source'].items()),'runtime pins')
    candidate=(p/'candidate.sb').read_text().replace(plan['scope'],str(ROOT)).replace(plan['tags']['candidate'],TAG)
    exact=' '.join(f'(literal "{f}")' for parent in dep.SHARED for f in (parent,parent/TAG))
    check(candidate==profile.replace(old['prior_root'],str(ROOT))+'(allow file-write* '+exact+')\n','restriction')
    il=(ROOT/'meta/config.il').read_text()
    check(all(x in il for x in ['ldstr Global\\'+TAG+'\n','ldstr MONOMOD_','ldstr HelperDropPath',
         'call Switches.BestEffortParseEnvVar','call Switches.TryGetSwitchValue','call Path.GetFullPath',
         'callvirt PosixNativeLibraryDrop.Mkstemp','0114 ldarg.0\n0115 ret']),'runtime switches')
    host=BASE/'LocalMods/BarotraumaMCP/Source/HostProject/HostSource/LocalGame.cs'
    fragment=host.read_text().split('internal async Task Launch(')[1].split('internal async Task Stop(')[0]
    check('Process.Start(info)' in fragment and 'info.Environment' not in fragment and
          'info.FileName = "/bin/sh"' in fragment and 'exec ' in fragment,'inheritance')
    with ZipFile(dep.R94) as z:
        prior=__import__('json').loads(z.read('prebound.json'))['deps']
        for rel in [HOST,MCP,'DedicatedServer','DedicatedServer.dll']:
            check(prior['game/'+rel]==sha(BASE/rel),'host version')
        for rel in ['patrol/n8_copy.py','patrol/n8_session.py','harness/n8_intake.py','tests/test_n8_session.py']:
            check(Path(rel).read_bytes()==z.read(rel),'research seam')
    put(PACK/'source.json',dict(original=old,gate=DEPS,archives=PINS,host=sha(host),
        pins=plan['source'],probe='DEPENDENCIES_ONLY',profile=key(candidate),old='BLOCKED',
        directory=environment()[ENVKEY],literal_objects=[str(f/TAG) for f in dep.SHARED]))
    for f in ['config.il','Inspect.cs']:
        shutil.copyfile(ROOT/'meta'/f,PACK/f)
    return candidate


def jobs():
    original=sources(PACK)
    return [dict(j,episode=f"n96-{ROOT.suffix[1:].lower()}-{i}-{j['seed']}") for i,j in enumerate(original,1)]


def stage():
    d=ROOT
    check(d.resolve()==d and d.stat().st_uid==os.getuid() and not d.stat().st_mode&0o077,'private root')
    policy=template()
    roster_jobs=jobs()
    put(PACK/'origin.json',baseline())
    p=PACK
    game=cap.scratch(d/'game')
    for f in ('home','saves','tmp','capture'):
        cap.scratch(d/f)
    clone([f for f in BASE.iterdir() if f.name in ('Content','Data','DLC','Submarines','DedicatedServer') or
           f.is_file() and not f.name.startswith('.') and f.suffix in ('.dll','.pdb','.dylib','.so','.config','.json','.xml','.ico')
           and f.name not in ('serversettings.xml','config_player.xml')],game)
    lm=game/'LocalMods'
    lm.mkdir()
    tree=ET.parse(BASE/'config_player.xml')
    tree.getroot().set('savepath',str(d/'saves'))
    tree.getroot().set('savedebugconsolelogs','false')
    roster={}
    for (src,folder,name),node in zip(packages(),tree.getroot().iter('package')):
        dest=lm/folder
        dest.mkdir()
        clone([f for f in src.iterdir() if (not f.name.startswith('.') or f.name=='.Test') and
               f.name not in ('research','Source','docs','Docs','CsProjectSource')],dest)
        node.set('path','LocalMods/'+folder+'/filelist.xml')
        roster[name]=folder
        check(not (src/'filelist.xml').samefile(dest/'filelist.xml'),'shared mod')
    check(len(roster)==6,'package count')
    tree.write(game/'config_player.xml',encoding='utf-8',xml_declaration=True)
    server=ET.parse(BASE/'serversettings.xml')
    server.getroot().attrib.update(ServerName='N8 isolated offline',ServerMessageText='',IsPublic='False',
        RequireAuthentication='False',enableupnp='false',AutoRestart='False',SaveServerLogs='False',
        AllowModDownloads='False',AllowFileTransfers='False',password='',port='0',queryport='0')
    server.write(d/'server-template.xml',encoding='utf-8',xml_declaration=True)
    check(not any(x.is_symlink() for x in game.rglob('*')),'non-local link')
    for f in ('DedicatedServer','Data/approvedassemblies.xml',DDA+'/'+DLL,HOST):
        check(not (BASE/f).samefile(game/f) and sha(BASE/f)==sha(game/f),'non-private copy')
    mod=game/DDA
    shutil.copyfile(p/'build/intermediate.pe',mod/DLL)
    check(sha(mod/DLL)==roster_jobs[0]['build'] and sha(mod/DLL)!=sha(cap.ROOT/DLL),'scratch image')
    for job in roster_jobs:
        check(sha(mod/'sub'/(job['fixture']['layout']+'.sub'))==job['sub'],'geometry')
    # Frozen N8 driver only. Never extract training, acceptance, models or historical play records.
    with ZipFile('archives/crew-opposition-native.zip') as z:
        for name in ('hunt.py','wing.py','matches.py','trial.py'):
            z.extract(name,d/'test/crew')
    subprocess.run([sys.executable,'-B','archives/legacy_imports.py',d/'test/imports'],check=True)
    PROFILE.write_text(policy)
    check(not (GAME/'Barotrauma').exists() and not (GAME/'serversettings.xml').exists() and
          ET.parse(GAME/'config_player.xml').getroot().get('savepath')==str(ROOT/'saves'),'server only')
    check([e.get('assemblypath') for e in ET.parse(MOD/'PluginInfo.xml').getroot()
          if e.get('platforms')=='Mac' and e.get('targets')=='Server']==['%ModDir%/'+DLL],'loader')
    plan=dict(version='N8-native-window/96',jobs=roster_jobs,prior=IDENTITY,build=roster_jobs[0]['build'],
              packages=roster,work=str(ROOT),ports=[PORT,PORT+1,PORT+2],target='server',
              limit=dict(starts=1,rounds=2,frames=5400,wall=900,cutoff=720,watchdog=780),
              timing='first terminal sample or 5400, every 30 frames',mode='N',trainable=False)
    put(PACK/'plan.json',plan)
    check(all(sha(GAME/n)==h for n,h in load(PACK/'source.json')['pins'].items()),'copy runtime')
    print('Isolated copy ready',plan['build'],[j['episode'] for j in roster_jobs])


if __name__=='__main__':
    check(sys.argv[1:]==['stage'],'staging only')
    stage()
