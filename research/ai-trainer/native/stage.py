"""macOS APFS staging. Only a private compiler target and the local .NET 8 host run."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
from xml.etree import ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
MOD = ROOT.parents[1]
GAME = MOD.parents[1]
DLL = Path('bin/Mac/Server/Deep-Diving-ArmoryServer.dll')
PLAYER = Path.home()/'Library/Application Support/Daedalic Entertainment GmbH/Barotrauma'
MODELS = {'ppo': ROOT/'runs/hunt_best_g1.json', 'parent': ROOT/'models/g1_model.json',
          'g2': ROOT/'models/g2_model.json'}
SOURCES = 'ActionExecutor GuardController GuardDutyController GuardSystem HunterPatrol Intent IntentGate PatrolBridge PatrolChoice PatrolRoute RouteCapture StationDuty'.split()
SETTINGS = dict(RequireAuthentication='False', IsPublic='False', EnableUPnP='False', AutoRestart='False',
                AllowFileTransfers='False', AllowModDownloads='False', SaveServerLogs='False',
                Port='0', QueryPort='0', ServerName='PrivateProbe', ServerMessageText='')
TARGETS = '''<Project>
  <Target Name="NoDeploy" BeforeTargets="Build;CopyFiles;CopyOtherFiles;Publish">
    <Error Text="Deployment forbidden" />
  </Target>
  <Target Name="Scratch" DependsOnTargets="PrepareForBuild;ResolveReferences;PrepareResources;Compile">
    <Copy SourceFiles="@(IntermediateAssembly)" DestinationFolder="$(CaptureDir)" />
  </Target>
</Project>'''


def check(ok, why):
    if not ok:
        raise RuntimeError(why)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def clone(files, dest):
    dest.mkdir(parents=True, exist_ok=True)
    subprocess.run(['/bin/cp', '-cR', *files, dest], check=True)


def build(tmp, before=False, safety=False, paths=False):
    work = tmp/('old' if before else 'build')
    work.mkdir()
    source = work/'.AssemblyCSharpSource/DDACsSource'
    shutil.copytree(MOD/'.AssemblyCSharpSource/DDACsSource', source,
                    ignore=shutil.ignore_patterns('obj', 'bin', 'UserBuildData.props'))
    (work/'.Tools').mkdir()
    shutil.copyfile(MOD/'.Tools/Versions.props', work/'.Tools/Versions.props')
    ai = source/'SharedProject/SharedSource/EnemyAI'
    for name in ('GuardNeuralBrain', 'GuardNeuralModel'):
        (ai/f'{name}.cs').unlink(missing_ok=True)
    for name in SOURCES:
        shutil.copyfile(ROOT/f'csharp/bridge/{name}.cs', ai/f'{name}.cs')
    if paths:
        shutil.copyfile(HERE/'PathDiagnostics.cs', ai/'PathDiagnostics.cs')
    if safety:
        shutil.copyfile(HERE/'SafetyFixture.cs', ai/'SafetyFixture.cs')
    if before:
        (ai/'GuardController.cs').write_bytes(subprocess.check_output(
            ['git', 'show', 'b5a034bd:research/ai-trainer/csharp/bridge/GuardController.cs'], cwd=MOD))
    shutil.copyfile(HERE/'NativeBridge.cs', ai/'NativeBridge.cs')
    (work/'Scratch.targets').write_text(TARGETS)
    (work/'NuGet.Config').write_text('<configuration><packageSources><clear/></packageSources></configuration>')
    env = dict(PATH=os.environ['PATH'], HOME=str(work), TMPDIR=str(work)+'/', DOTNET_CLI_HOME=str(work),
               NUGET_PACKAGES=str(Path.home()/'.nuget/packages'), DOTNET_CLI_TELEMETRY_OPTOUT='1',
               DOTNET_GENERATE_ASPNET_CERTIFICATE='0', DOTNET_NOLOGO='1', DOTNET_EnableDiagnostics='0',
               MSBuildEnableWorkloadResolver='false', MSBUILDDISABLENODEREUSE='1')
    subprocess.run(['dotnet','msbuild',source/'ServerProject/MacServer.csproj','-restore','-t:Scratch',
                    '-nologo','-nr:false','-m:1','-v:q','-clp:ErrorsOnly','-p:Configuration=Release','-p:NuGetAudit=false',
                    '-p:UseAppHost=false','-p:UseSharedCompilation=false','-p:RestoreConfigFile='+str(work/'NuGet.Config'),
                    '-p:CustomAfterMicrosoftCommonTargets='+str(work/'Scratch.targets'),
                    '-p:VceDir='+str(MOD.parent/'Vanilla-Components-Expanded'),
                    '-p:ModDeployDir='+str(work/'forbidden'),'-p:CaptureDir='+str(work)],
                   cwd=work, env=env, check=True)
    check(not (work/'forbidden').exists() and (work/DLL.name).is_file(), 'isolated build')
    return work/DLL.name


def compile_probe(tmp, source=HERE / 'Probe.cs'):
    sdk = subprocess.check_output(['dotnet', '--list-sdks'], text=True).splitlines()[-1]
    csc = Path(sdk.split('[')[1].rstrip(']')) / sdk.split()[0] / 'Roslyn/bincore/csc.dll'
    deps = json.loads((GAME / 'DedicatedServer.deps.json').read_bytes())
    target = deps['targets'][deps['runtimeTarget']['name']]
    version = next(k.split('/')[1] for k in target if k.startswith('DedicatedServer/'))
    asm_ver = '.'.join((version.split('-')[0].split('.') + ['0', '0', '0'])[:4])
    ver_cs = tmp / 'ProbeVersion.cs'
    ver_cs.write_text(f'[assembly: System.Reflection.AssemblyVersion("{asm_ver}")]\n')
    refs = list((Path.home() / '.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0').glob('*.dll'))
    refs += [GAME / (x + '.dll') for x in ('DedicatedServer', 'BarotraumaCore', 'Farseer.NetStandard', 'XNATypes', 'Lidgren.NetStandard')]
    if source.name == 'ArenaProbe.cs':
        refs.append(GAME / '0Harmony.dll')
    subprocess.run(['dotnet', csc, '-nologo', '-noconfig', '-nostdlib+', '-langversion:latest', '-optimize+',
                    '-target:exe', '-out:Probe.dll', *['-r:' + str(p) for p in refs], source, ver_cs],
                   check=True, cwd=tmp)
    subprocess.run(['clang', '-arch', 'x86_64', '-O2', HERE / 'host.c', '-o', 'Probe'], cwd=tmp, check=True)
    target['Probe/1.0.0'] = {'dependencies': {'DedicatedServer': version}, 'runtime': {'Probe.dll': {}}}
    deps['libraries']['Probe/1.0.0'] = {'type': 'project', 'serviceable': False, 'sha512': ''}
    (tmp / 'Probe.deps.json').write_text(json.dumps(deps))
    rc = json.loads((GAME / 'DedicatedServer.runtimeconfig.json').read_bytes())
    rc.get('runtimeOptions', {}).get('configProperties', {}).pop('STARTUP_HOOKS', None)
    (tmp / 'Probe.runtimeconfig.json').write_text(json.dumps(rc))
    return version


def prepare(work, dll, jobs):
    game = work/'game'
    home = work/'home'
    home.mkdir(parents=True)
    (work/'tmp').mkdir()
    clone([p for p in GAME.iterdir() if p.name in ('Content','Data','DLC','Submarines','creature_metrics.xml','hintmanager.xml')
           or p.is_file() and p.suffix in ('.dll','.dylib','.config','.json') and not p.name.startswith('Barotrauma.')],game)
    clone(work.parent.glob('Probe*'),game)
    config = ET.parse(GAME/'config_player.xml')
    config.getroot().attrib.update(savepath='../home/saves',savedebugconsolelogs='false',senduserstatistics='false')
    packages = config.find('.//regularpackages')
    roster = []
    for node in list(packages):
        src = (GAME/node.get('path')).resolve().parent
        if src.name=='BarotraumaMCP':
            packages.remove(node)
            continue
        name = {'2559634234':'LuaCsForBarotrauma','3827696145':'GunsmithFramework',
                '3413495302':'Press-R-to-Reload'}.get(src.name,src.name)
        check(src in (MOD,MOD.parent/'Vanilla-Components-Expanded') or
              src.parent==PLAYER/'WorkshopMods/Installed' and src.name in ('2559634234','3827696145','3413495302'),
              'unexpected package '+name)
        roster.append(name)
        clone([f for f in src.iterdir() if (not f.name.startswith('.') or f.name=='.Test') and
               f.name not in ('research','Source','docs','Docs','CsProjectSource','LocalMods','logs')],game/'LocalMods'/name)
        node.set('path','LocalMods/'+name+'/filelist.xml')
    check(roster==['LuaCsForBarotrauma',MOD.name,'GunsmithFramework','Press-R-to-Reload','Vanilla-Components-Expanded'],
          'unexpected content order '+str(roster))
    config.write(game/'config_player.xml',encoding='utf-8')
    settings = ET.parse(GAME/'serversettings.xml')
    attr = settings.getroot().attrib
    for key in list(attr):
        if key.lower() in {k.lower() for k in SETTINGS} | {'password'}:
            del attr[key]
    attr.update(SETTINGS, password=secrets.token_hex(32))
    settings.write(game/'serversettings.xml',encoding='utf-8')
    check(not any(p.is_symlink() for p in game.rglob('*')), 'non-private clone')
    dest = game/'LocalMods'/MOD.name/DLL
    check(not dest.samefile(MOD/DLL),'shared DLL')
    shutil.copyfile(dll,dest)
    arms = {job['arm'] for job in jobs} - {'handwritten'}
    if any(job['g2'] for job in jobs):
        arms.add('g2')
    for key in arms:
        shutil.copyfile(MODELS[key],game/(key+'.json'))
    (game/'jobs.json').write_text(json.dumps(dict(jobs=jobs,dll=sha(dll),models={k:sha(MODELS[k]) for k in arms})))
    policy = f'''(version 1)
(allow default)
(deny network*)
(deny process-fork)
(deny process-exec)
(allow process-exec (literal "{game}/Probe"))
(deny file-write*)
(allow file-write* (subpath "{work}") (literal "/dev/null") (literal "/dev/tty") (subpath "/dev/fd"))
(deny file-read* (subpath "{GAME}") (subpath "{PLAYER}") (subpath "{Path.home()}/Library/Application Support/Deep-Diving-Armory/ResearchArchives"))
'''
    (work/'policy.sb').write_text(policy)
    env = {k:str(home) for k in ('HOME','CFFIXED_USER_HOME','DOTNET_CLI_HOME','XDG_DATA_HOME','XDG_CONFIG_HOME','XDG_CACHE_HOME')}
    env.update(TMPDIR=str(work/'tmp')+'/', MONOMOD_HelperDropPath=str(work/'tmp'), BAROTRAUMA_GAME_DIR=str(game),
               DOTNET_EnableDiagnostics='0', DOTNET_CLI_TELEMETRY_OPTOUT='1', PATH='/usr/bin:/bin', LANG='en_US.UTF-8')
    readback = ET.parse(game/'serversettings.xml').getroot().attrib
    check(readback==attr and len(readback['password'])==64 and all(readback[k]==v for k,v in SETTINGS.items()),
          'unsafe server settings')
    return dict(args=['/usr/bin/sandbox-exec','-f',work/'policy.sb',game/'Probe'],env=env,cwd=game)
