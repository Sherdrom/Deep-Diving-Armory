"""Build the gate in a private copy of the N8 tree and produce a portable bill of materials."""
from pathlib import Path
import argparse
import json
import os
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT/'probe135'), str(ROOT/'intent_port'), str(ROOT/'intent_gate'), str(ROOT/'duties')]
import gate_project
import prepare135 as prior
import project_intent
from patrol import runtime_build as recipe

pin, need = prior.pin, prior.require
DDA = 'LocalMods/Deep-Diving-Armory/bin/Mac/Server/Deep-Diving-ArmoryServer.dll'


def source():
    with prior.archive(1) as z:
        base = json.loads(z.read('evidence/pending/source.json'))
    need(base['dda'] == '0fc717482d4bf7c59f3293f77c39baf15b4a61d8d4e1e259474fab36422d108d',
         'base module')
    texts = gate_project.project(project_intent.original())
    delta = {str(recipe.AI/(k+'.cs')):gate_project.sha(v.encode()) for k,v in texts.items()}
    target = {**base['tree'], **delta}
    need(len(target) == len(base['tree'])+2, 'two additional units')
    return texts, base, target, delta


def build(out):
    need(out.resolve()==out and out.parent.parent==Path('/private/tmp') and
         out.parent.stat().st_uid==os.getuid() and out.parent.stat().st_mode & 0o077==0, 'private output')
    need(pin(ROOT/'duties/patrol/runtime_build.py') ==
         '6b57e3be016acf59f4e8d70c4ae78ecd4dc0c3d03da2aa976df1c875993b5fc3', 'isolated recipe')
    texts, base, target, delta = source()
    with tempfile.TemporaryDirectory(dir='/private/tmp', prefix='intent-native-') as private:
        w = Path(private)
        previous = Path.cwd()
        try:
            os.chdir(ROOT/'duties')
            staged = recipe.stage(w)
        finally:
            os.chdir(previous)
        src = w/'source'
        ai = src/recipe.AI
        for k,v in texts.items():
            path = ai/(k+'.cs')
            if k in ('Intent','IntentGate'):
                need(not path.exists(), 'unexpected extension')
            else:
                need(pin(path) == staged['common'][k], 'unknown precursor')
            path.write_text(v)
        need(recipe.tree(src) == target and (w/'Isolated.targets').read_text() == recipe.TARGETS
             and (w/'NuGet.Config').read_text() ==
             '<configuration><packageSources><clear/></packageSources></configuration>', 'projection or build scope')
        cmd = recipe.arguments(w)+['-p:ConcurrentBuild=false','-p:PathMap='+str(w)+'=/__intent_gate']
        result = subprocess.run(cmd, cwd=src, env=dict(recipe.env(w),DOTNET_PROCESSOR_COUNT='1',
                                DOTNET_gcServer='0'), timeout=150, capture_output=True)
        if result.returncode:
            raise ValueError((result.stdout+result.stderr).decode(errors='replace')[-2400:])
        def paths(group):
            entries = [Path(line).resolve() for line in (w/(group+'.txt')).read_text(
                encoding='utf-8-sig').splitlines()]
            need(entries and all(p.is_relative_to(w) for p in entries), 'isolated '+group)
            return entries
        image, = paths('output')
        used = paths('sources')
        need(not (w/'forbidden').exists() and recipe.tree(src) == target and
             all(ai/(n+'.cs') in used for n in texts), 'private compile or source coverage')
        report = dict(schema='intent-build/1', original=base['dda'], path=DDA, dda=pin(image),
                      delta=delta, tree=recipe.key(target), sourceCount=len(used),
                      references=len(paths('references')), resources=len(paths('resources')))
        out.mkdir(mode=0o700)
        (out/'module.dll').write_bytes(image.read_bytes())
        prior.write(out/'image.json', report)
        print(report['dda'], pin(out/'image.json'))


if __name__=='__main__':
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('out',type=Path)
    build(p.parse_args().out)
