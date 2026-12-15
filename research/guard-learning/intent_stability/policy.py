"""Build one private assembly. Both arms can renew, only the guarded arm vetoes a chain."""
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
G = HERE.parent
PARENT = 'd5a664a64fa0e639813009ecd2e98befa589fb461e637135247e0e93d6671d97'
CONTROL = '7d0c0a1bf880b19230fe3dc1da91d71b52c1f7b69684a555dc5c7123fad041ce'
SLOT = 'dda.patrol.intent.stability/1'
SCHEMA = 'patrol-intent-stability/1'


def sha(data):
    return sha256(data).hexdigest()


def need(value, why):
    if not value:
        raise ValueError(why)


def inputs():
    pins=json.loads((HERE/'dependencies.json').read_text())
    for name, expected in pins.items():
        path=G/name
        need(path.resolve()==path and sha(path.read_bytes())==expected, 'different source '+name)
    return pins


def adapter():
    inputs()
    return runpy.run_path(str(G/'intent_commitment/project.py'))


def project(sources):
    api=adapter()
    result=api['project'](sources)
    text=result['IntentGate']
    for old,new in [
            ('dda.patrol.intent.commitment-fixture/1',SLOT),
            ('patrol-intent-commitment-fixture/1',SCHEMA),
            ('("active" or "shadow")','("open" or "guarded")'),
            ('mode == "active" && r.Prior','mode == "guarded" && r.Prior'),
            ('r.Suggested && mode == "active" && !r.Veto','r.Suggested && !r.Veto')]:
        text=api['once'](text,old,new)
    return dict(result, IntentGate=text)


def fixture():
    inputs()
    check=runpy.run_path(str(G/'intent_commitment/check.py'))
    text=check['fixture']()
    # The fixture's deliberately bad digest/head probes must still reach their intended checks.
    need(text.count('"active"')==2,'fixture authentication cases')
    return text.replace('"active"','"open"')


def build(work,parent):
    inputs()
    need(work.is_dir() and work.stat().st_mode&0o077==0 and work.resolve()==work and
         work.parent==Path('/private/tmp') and work.stat().st_uid==os.getuid(), 'private work tree')
    need(sha(parent.read_bytes())==PARENT, 'parent archive')
    fit=work/'fit'
    fit.mkdir(mode=0o700)
    with ZipFile(parent) as z:
        need(sha(z.read('evidence/control-receipt.json'))==CONTROL, 'parent receipt')
        for name in ('fit.json','model.json'):
            (fit/name).write_bytes(z.read('evidence/fit/'+name))
    mod=runpy.run_path(str(G/'intent_control/image.py'))
    mod['source'].__globals__['gate_project']=SimpleNamespace(project=project,sha=sha)
    for folder in ('first-image','live-image'):
        mod['build'](work/folder)
    for name in ('module.dll','image.json'):
        need((work/'live-image'/name).read_bytes()==(work/'first-image'/name).read_bytes(),
             'nonrepeatable compilation '+name)


if __name__=='__main__':
    os.umask(0o077)
    build(*map(Path,sys.argv[1:]))
