"""Build the same-source DDA library in a disposable tree. Never load its assembly."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from project_intent import ROOT, original, project, require, sha


def isolated():
    duties = ROOT/'duties'
    require(sha((duties/'patrol/runtime_build.py').read_bytes()) ==
            '6b57e3be016acf59f4e8d70c4ae78ecd4dc0c3d03da2aa976df1c875993b5fc3','offline recipe')
    sys.path.insert(0,str(duties))
    from patrol import runtime_build as recipe
    texts = project(original())
    with tempfile.TemporaryDirectory(dir='/private/tmp',prefix='intent-compile-') as td:
        w = Path(td)
        cwd = Path.cwd()
        try:
            os.chdir(duties)
            staged = recipe.stage(w)
        finally:
            os.chdir(cwd)
        source = w/'source'
        ai = source/recipe.AI
        for name,text in texts.items():
            p = ai/(name+'.cs')
            if name in ('Intent','IntentHooks'):
                require(not p.exists(), 'source collision')
            else:
                require(sha(p.read_bytes()) == staged['common'][name], 'stage '+name)
            p.write_text(text)
        require((w/'NuGet.Config').read_text() == '<configuration><packageSources><clear/></packageSources></configuration>'
                and (w/'Isolated.targets').read_text()==recipe.TARGETS, 'offline only')
        cmd = recipe.arguments(w)+['-p:ConcurrentBuild=false','-p:PathMap='+str(source)+'=/__intent']
        env = dict(recipe.env(w),DOTNET_PROCESSOR_COUNT='1',DOTNET_gcServer='0')
        p = subprocess.run(cmd,cwd=source,env=env,capture_output=True,timeout=150)
        if p.returncode:
            raise RuntimeError((p.stdout+p.stderr).decode(errors='replace')[-3000:])
        require(not (w/'forbidden').exists(), 'unexpected deployment')
        def items(name):
            paths = [Path(line).resolve() for line in (w/(name+'.txt')).read_text(encoding='utf-8-sig').splitlines()]
            require(paths and all(p.is_relative_to(w) for p in paths), 'nonlocal '+name)
            return paths
        used = items('sources')
        require(all(ai/(n+'.cs') in used for n in texts), 'absent projection')
        out, = items('output')
        print('PASS_COMPILE_ONLY', len(used), len(items('references')), len(items('resources')),
              sha(out.read_bytes()))


if __name__ == '__main__':
    os.umask(0o077)
    isolated()
