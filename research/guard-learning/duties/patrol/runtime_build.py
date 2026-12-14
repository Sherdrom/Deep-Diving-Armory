"""N8 scratch staging. No original build, deploy or game launcher is invoked."""
import ast
import json
import os
from pathlib import Path
import shutil
import subprocess
from zipfile import ZipFile

from harness.experience import check, encode, key
from patrol.link_study import cap, digest, old, put
from patrol.runtime_source import common, driver

ARCHIVES={'hunt-choices':'0bf8331c5abfeb1a2310708f37f8204fe4d4ee4d8412b6da2d6baf35c61ae152',
          'crew-opposition':'896c6b612c45cc5cbe76f436da6ce0b35bfe583a0f621219a5b90afa9dc12c1c',
          'station-survey':'bea72e4a0536c6037add9b5ed37743b51c8273eabbaf8b810e98e5d35820e11b'}
PROJECT=Path('.AssemblyCSharpSource/DDACsSource')
AI=cap.NATIVE.relative_to(cap.ROOT)
VCE=Path('bin/Mac/Server/VanillaComponentsExpandedServer.dll')
PACKAGES=('barotrauma.referenceassemblies.libraries/1.15.36.1 barotrauma.referenceassemblies.vanilla.publicized/1.15.36.1 '
          'harmonyx/2.16.0 mono.cecil/0.11.6 monomod.backports/1.1.2 monomod.core/1.3.3 monomod.ilhelpers/1.1.0 '
          'monomod.runtimedetour/25.3.3 monomod.utils/25.0.11 system.collections.immutable/9.0.0 '
          'system.reflection.emit/4.7.0 system.text.json/5.0.2 microsoft.aspnetcore.app.ref/8.0.34 '
          'microsoft.netcore.app.ref/8.0.34').split()
IGNORE=shutil.ignore_patterns('obj','bin','.git','.DS_Store')
TARGETS='''<Project>
  <Target Name="RefuseDeployment" BeforeTargets="Build;CopyFiles;CopyOtherFiles;Publish">
    <Error Text="Only a scratch intermediate assembly is permitted." />
  </Target>
  <Target Name="CompileIsolated" DependsOnTargets="PrepareForBuild;ResolveReferences;PrepareResources;Compile">
    <WriteLinesToFile File="$(CaptureDir)/sources.txt" Lines="@(Compile->'%(FullPath)')" Overwrite="true" />
    <WriteLinesToFile File="$(CaptureDir)/references.txt" Lines="@(ReferencePath->'%(FullPath)')" Overwrite="true" />
    <WriteLinesToFile File="$(CaptureDir)/resources.txt" Lines="@(EmbeddedResource->'%(FullPath)')" Overwrite="true" />
    <WriteLinesToFile File="$(CaptureDir)/output.txt" Lines="@(IntermediateAssembly->'%(FullPath)')" Overwrite="true" />
  </Target>
</Project>'''


def hashes(files):
    return {k:digest(v.encode()) for k,v in files.items()}


def env(tmp):
    return dict(PATH='/usr/local/share/dotnet:/usr/bin:/bin',DOTNET_ROOT=str(old.SDK),HOME=str(tmp),
        DOTNET_CLI_HOME=str(tmp),TMPDIR=str(tmp)+'/',DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1',
        DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_NOLOGO='1',DOTNET_EnableDiagnostics='0',
        NUGET_PACKAGES=str(tmp/'packages'),NUGET_HTTP_CACHE_PATH=str(tmp/'nuget-http'),
        DOTNET_GENERATE_ASPNET_CERTIFICATE='0',DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE='1',
        MSBuildEnableWorkloadResolver='false',MSBUILDDISABLENODEREUSE='1',N8_RESEARCH_OUTPUT=str(tmp))


def tiny(tmp,name,files,resource=False):
    for k,v in files.items():
        (tmp/(k+'.cs')).write_text(v)
    args=[old.DOTNET,old.CSC,'-nologo','-noconfig','-nostdlib+','-nullable:enable','-optimize+',
          '-deterministic+','-warnaserror+','-target:exe','-out:'+name+'.dll','-pathmap:'+str(tmp)+'=/scratch']
    if resource:
        args+=['-resource:'+str(cap.DUTIES/'route-v6.json')+',DDA.HunterPatrolWeights']
    args+=['-reference:'+str(p) for p in sorted(old.REF.glob('*.dll'))]
    result=subprocess.run(args+[k+'.cs' for k in files],cwd=tmp,env=env(tmp),capture_output=True)
    check(not result.returncode,(result.stdout+result.stderr).decode()[:2500])
    put(tmp/(name+'.runtimeconfig.json'),dict(runtimeOptions=dict(tfm='net11.0',
        framework=dict(name='Microsoft.NETCore.App',version='11.0.1'))))
    return dict(sources=hashes(files),binary=digest((tmp/(name+'.dll')).read_bytes()))


def patches(path):
    # Only literal edits and the single local seek string in the frozen instrumentation functions.
    for module in ('action_smoke','patrol_choice','failure_timeline'):
        tree=ast.parse(Path('patrol/'+module+'.py').read_text())
        seek=next((ast.literal_eval(n.value) for n in ast.walk(tree) if isinstance(n,ast.Assign)
                   and isinstance(n.targets[0],ast.Name) and n.targets[0].id=='seek'),None)
        def text(n):
            if isinstance(n,ast.Name) and n.id=='seek':
                return seek
            if isinstance(n,ast.BinOp) and isinstance(n.op,ast.Add):
                return text(n.left)+text(n.right)
            return ast.literal_eval(n)
        for n in sorted((x for x in ast.walk(tree) if isinstance(x,ast.Call) and
                         isinstance(x.func,ast.Name) and x.func.id=='patch'),key=lambda x:x.lineno):
            if isinstance(n.args[0],ast.Constant) and n.args[0].value in ('GuardController','GuardSystem'):
                name,a,b=map(text,n.args)
                p=path/(name+'.cs')
                p.write_text(cap.once(p.read_text(),a,b))


def tree(folder):
    return {str(p.relative_to(folder)):digest(p.read_bytes()) for p in sorted(folder.rglob('*'))
            if p.is_file() and not set(p.relative_to(folder).parts)&{'bin','obj','.git','.DS_Store'}}


def stage(tmp):
    src=cap.scratch(tmp/'source')
    original={}
    for folder in ('.Tools','.AssemblyCSharpSource','research/guard-learning/duties/models'):
        folder=Path(folder)
        shutil.copytree(cap.ROOT/folder,src/folder,ignore=IGNORE)
        original[str(folder)]=key(tree(src/folder))
    for name in ('route-v6.json','squad-v8.json'):
        shutil.copy2(cap.DUTIES/name,src/cap.DUTIES.relative_to(cap.ROOT)/name)
    check(not any(p.is_symlink() for p in src.rglob('*')),'nonlocal source')
    scripts={}
    for archive,h in ARCHIVES.items():
        zpath=Path('archives/'+archive+'-native.zip')
        check(digest(zpath.read_bytes())==h,'stage source')
        with ZipFile(zpath) as z:
            if archive=='hunt-choices':
                for name in ('stage.py','build.sh'):
                    scripts[name]=digest(z.read(name))
                continue
            for k in (('controls','mirror','wing') if archive=='crew-opposition' else ('survey',)):
                data=z.read(k+'.patch')
                scripts[k]=digest(data)
                for line in data.decode().splitlines():
                    if line.startswith(('--- ','+++ ')):
                        check(Path(line.split()[1][2:]).parent==AI,'patch outside AI')
                subprocess.run(['/usr/bin/patch','-s','-p1'],input=data,cwd=src,check=True)
    base=src/AI
    patches(base)
    files=common()
    for name,code in files.items():
        (base/(name+'.cs')).write_text(code)
    for name,needle in [('GuardController','PatrolBridge.Seek(guard,patrolGoal,NativeSeek)'),
                        ('GuardDutyController','Route.Choose('),('GuardSystem','PatrolBridge.Arm(')]:
        check(needle in (base/(name+'.cs')).read_text(),name)
    vce=tmp/'vce'/VCE
    vce.parent.mkdir(parents=True)
    shutil.copyfile(cap.ROOT.parent/'Vanilla-Components-Expanded'/VCE,vce)
    packages={}
    for rel in PACKAGES:
        folder=tmp/'packages'/rel
        shutil.copytree(Path.home()/'.nuget/packages'/rel,folder)
        packages[rel]=digest(next(folder.glob('*.nupkg')).read_bytes())
    (tmp/'NuGet.Config').write_text('<configuration><packageSources><clear/></packageSources></configuration>')
    (tmp/'Isolated.targets').write_text(TARGETS)
    return dict(original=original,archives=ARCHIVES,scripts=scripts,source=tree(src),common=hashes(files),
                vce=digest(vce.read_bytes()),packages=packages,targets=digest(TARGETS.encode()))


def inspector(tmp):
    return tiny(tmp,'Inspect',{'ReadN8':Path('training/ReadN8.cs.in').read_text()})


def metadata(tmp,assembly):
    # Only Inspect.dll executes. The server assembly is a read-only PE input.
    data=subprocess.check_output([old.DOTNET,'Inspect.dll',assembly],cwd=tmp,env=env(tmp))
    return json.loads(data)


def arguments(tmp):
    return [old.DOTNET,'msbuild',str(PROJECT/'ServerProject/MacServer.csproj'),'-restore','-t:CompileIsolated',
        '-nologo','-nr:false','-m:1','-v:minimal','-p:Configuration=Release','-p:NuGetAudit=false',
        '-p:UseAppHost=false','-p:UseSharedCompilation=false','-p:RestoreConfigFile='+str(tmp/'NuGet.Config'),
        '-p:CustomAfterMicrosoftCommonTargets='+str(tmp/'Isolated.targets'),'-p:VceDir='+str(tmp/'vce'),
        '-p:ModDeployDir='+str(tmp/'forbidden'),'-p:CaptureDir='+str(tmp)]


def compile_copy(tmp,pack):
    src=tmp/'source'
    record=json.loads((pack/'stage.json').read_bytes())
    check(tree(src)==record['source'] and record['common']==hashes(common())
          and (tmp/'Isolated.targets').read_text()==TARGETS and digest((tmp/'vce'/VCE).read_bytes())==record['vce']
          and (tmp/'NuGet.Config').read_text()=='<configuration><packageSources><clear/></packageSources></configuration>',
          'changed build input')
    check(all(digest(next((tmp/'packages'/k).glob('*.nupkg')).read_bytes())==v for k,v in record['packages'].items()),
          'package identity')
    inspector(tmp)
    args=arguments(tmp)
    with (pack/'compile.log').open('xb') as f:
        result=subprocess.run(args,env=env(tmp),cwd=src,stdout=f,stderr=subprocess.STDOUT)
    check(not result.returncode,'offline CompileIsolated failed, see compile.log')
    check(not (tmp/'forbidden').exists(),'unintended output')
    def items(k):
        paths=[Path(t).resolve() for t in (tmp/(k+'.txt')).read_text(encoding='utf-8-sig').splitlines()]
        check(paths and all(p.is_relative_to(tmp) for p in paths),'non-isolated inputs '+k)
        return {str(p.relative_to(tmp)):digest(p.read_bytes()) for p in paths}
    tables={k:items(k) for k in ('sources','references','resources','output')}
    output,=tables['output']
    # Preserve a local static inspection input, never a deployable directory or launcher.
    with (pack/'intermediate.pe').open('xb') as f:
        f.write((tmp/output).read_bytes())
    put(pack/'assembly.json',dict(command=args,tables=tables,pe=metadata(tmp,tmp/output),deploy=False))
    verify_build(pack)


def verify_build(pack):
    pre=json.loads((pack/'stage.json').read_bytes())
    build=json.loads((pack/'assembly.json').read_bytes())
    t=build['tables']
    pe=build['pe']
    check(list(t['output'].values())==[digest((pack/'intermediate.pe').read_bytes())],'intermediate digest')
    for file in (pack/'attached').glob('*.cs'):
        check(t['sources']['source/'+str(AI/file.name)]==digest(file.read_bytes()),'actual embedded caller')
    check(not build['deploy'] and '-t:CompileIsolated' in build['command'] and pre['common']==hashes(common())
          and pre['archives']==ARCHIVES and pre['targets']==digest(TARGETS.encode()),'build configuration')
    check(not any(s in pe['types'] for s in ('EngineFixture','LinkProbe','Character','Hull','SyntheticPath','GameScreen')),
          'test surface included')
    for f,h in t['sources'].items():
        check(f.startswith('source/') and ('/obj/' in f or pre['source'][f[7:]]==h),'foreign source '+f)
    for name in list(pre['common'])+['GuardController','GuardSystem','GuardDutyController']:
        file=str(AI/(name+'.cs'))
        check(t['sources']['source/'+file]==pre['source'][file]==pre['common'].get(name,pre['source'][file]),'caller or tap')
    check(t['references']['vce/'+str(VCE)]==pre['vce'] and all(any(f.endswith('/'+n+'.dll')
        for f in t['references']) for n in ('DedicatedServer','0Harmony')),'missing reference')
    for logical,rel in [('MissionDuty','models/arrival-v5.b64'),('HunterPatrol','route-v6.json'),
                        ('HunterTraversal','models/traversal-v7.json')]:
        check(pe['resources']['DDA.'+logical+'Weights']==t['resources']['source/research/guard-learning/duties/'+rel]
              ==digest(Path(rel).read_bytes()),'embedded weights')
    need={'GuardController.Tick':['GuardDutyController.Decide','PatrolBridge.Seek','PatrolBridge.Observe','PatrolBridge.Sense','PatrolBridge.Context',
                              'PatrolBridge.Yield','PatrolBridge.Successor'],
          'GuardSystem':['PatrolBridge.Start','PatrolBridge.Arm','PatrolBridge.Stop'],
          'GuardDutyController':['HunterPatrol.Choose'],'HunterPatrol.Choose':['PatrolBridge.EnterChoose',
                     'HunterPatrol.ChooseCore','PatrolBridge.ExitChoose'],
          'HunterPatrol.ChooseCore':['PatrolRoute.Choose','PatrolBridge.BeforeDecision','PatrolBridge.RouteInput',
                                    'PatrolBridge.Rank','PatrolBridge.Decide'],
          'PatrolBridge.Seek':['PatrolBridge.DispatchRecorded','ActionExecutor.Decide'],
          'PatrolBridge.DispatchRecorded':['ActionExecutor.Dispatch'],'ActionExecutor.Dispatch':['Action.Invoke'],
          'PatrolBridge.Drain':['PatrolBridge.Write'],'PatrolBridge.Write':['PatrolBridge.Mirror'],
          'PatrolBridge.BeforeDecision':['PatrolBridge.Seen'],'PatrolBridge.Decide':['ActionExecutor.Decide'],
          'PatrolBridge.Stop':['ActionExecutor.Close','PatrolBridge.Drain'],
          'PatrolBridge.RouteInput':['RouteCapture.Seal'],'PatrolRoute.Choose':['RouteCapture.Add']}
    for caller,callees in need.items():
        for target in callees:
            check(any(e.startswith(caller) and e.endswith(' '+target) and ' call' in e for e in pe['edges']),
                  'missing IL '+caller+' -> '+target)
    check(any('<DispatchRecorded>' in s and s.endswith(' Action.Invoke') for s in pe['edges']) and
          any('<Tick>g__NativeSeek' in s and s.endswith('.SteeringSeek') for s in pe['edges']),'native callback IL')
    return dict(compile=len(t['sources']),references=len(t['references']),required_edges=sum(map(len,need.values())),
                resources=pe['resources'],dll=next(iter(t['output'].values())),runtime=False)
