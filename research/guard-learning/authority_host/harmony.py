"""Exercise HarmonyX on two fixture-only types under x64 .NET 8. No game assemblies."""
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile

HERE=Path(__file__).resolve().parent
BASE=HERE.parent.parents[3]
API=runpy.run_path(str(HERE.parent/'intent_port/build.py'))
PIN='f6447e8d528fdd946ccdf00d7ba758797160444d85ad66bb45fcbd2941a7c3b9'


def test():
    with tempfile.TemporaryDirectory(dir='/private/tmp',prefix='dda-authority-bcl-') as tmp:
        d=Path(tmp)
        app=d/'Offline.dll'
        # Only the .NET runtime pack in the reference installation. No apphost or game target.
        data=json.loads((BASE/'DedicatedServer.deps.json').read_bytes())
        pack=data['targets'][data['runtimeTarget']['name']]['runtimepack.Microsoft.NETCore.App.Runtime.osx-x64/8.0.0']
        fx=d/'host/fxr/8.0.0'
        lib=d/'shared/Microsoft.NETCore.App/8.0.0'
        for target in (fx,lib):
            target.mkdir(parents=True)
        for name in pack['runtime']:
            if not name.startswith(('System.','Microsoft.','mscorlib.','netstandard.','WindowsBase.')) or Path(name).name!=name:
                raise ValueError(name)
            shutil.copyfile(BASE/name,lib/name)
        for name in pack['native']:
            if name.startswith(('libSystem.','libclrjit.','libcoreclr.','libhostpolicy.','libclrgc.')) and Path(name).name==name:
                shutil.copyfile(BASE/name,lib/name)
        shutil.copyfile(BASE/'libhostfxr.dylib',fx/'libhostfxr.dylib')
        target=data['runtimeTarget']
        key='Microsoft.NETCore.App/8.0.0'
        native={k:v for k,v in pack['native'].items() if (lib/k).exists()}
        (lib/'Microsoft.NETCore.App.deps.json').write_text(json.dumps(dict(
            runtimeTarget=target, targets={target['name']:{key:dict(runtime=pack['runtime'],native=native)}},
            libraries={key:dict(type='package',serviceable=False,sha512='')})))
        dot=d/'dotnet'
        shutil.copy('/usr/local/share/dotnet/x64/dotnet',dot)
        for name in ('0Harmony.dll','MonoMod.*.dll','Mono.Cecil*.dll'):
            for path in BASE.glob(name):
                shutil.copyfile(path,d/path.name)
        if hashlib.sha256((d/'0Harmony.dll').read_bytes()).hexdigest()!=PIN:
            raise ValueError('HarmonyX identity')
        API['compile_bcl'](app,[HERE/'HarmonyCheck.cs'],['-r:'+str(d/'0Harmony.dll')])
        print(subprocess.check_output([dot,app],cwd=d,env=API['env'](d),timeout=30).decode(),end='')


if __name__=='__main__':
    test()
