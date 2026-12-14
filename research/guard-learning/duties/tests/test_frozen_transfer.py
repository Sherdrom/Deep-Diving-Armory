"""No matches. Exercise the subprocess path with literal paths and the complete frozen directory."""
import ast
from inspect import signature
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json
import subprocess
import sys

from harness import frozen_transfer as f, transfer_audit as audit
from harness.paired_update import read,require,sha,encode


def unique_functions(path):
    tree = ast.parse(Path(path).read_bytes())
    names = [node.name for node in tree.body if isinstance(node,ast.FunctionDef)]
    require(len(names)==len(set(names)),'Duplicate function')


def check_entrypoints():
    for module in (f,audit):
        unique_functions(module.__file__)
    try:
        unique_functions(audit.stats.__file__)
    except ValueError as e:
        require(str(e)=='Duplicate function','Unexpected legacy failure')
    else:
        raise AssertionError('Missed the original conflicting signatures')
    signature(audit.audit_game).bind(*range(7))
    signature(f.verify_bundle).bind(*range(2))
    require(audit.audit_game is not f.verify_bundle,'Conflicting entry points')


def bad_first():
    with ZipFile(audit.ZIP) as z:
        prefix = 'experiment/main/'
        logs = list(map(json.loads,z.read(prefix+'training.jsonl').splitlines()))
        logs[0]['games'][0][0] *= -1
        try:
            audit.reconstruct(json.loads(z.read('plan.json')),logs,json.loads(z.read(prefix+'fits.json')),
                              json.loads(z.read(prefix+'models.json')))
        except ValueError as e:
            require(str(e)=='Referee mismatch','Incorrect corruption diagnosis')
            return
    raise AssertionError('Bad stored score accepted')


def process_fixture():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        f.child('literal',root)
        key = f.child('run',root,'fixture')
        proof = f.child('verify',root,'fixture')
        require(proof==dict(matched=True,receipt=key,fixture=True),'Bad fixture receipt')
        folder = root/'experiment/main'
        require((folder/'opened.jsonl').read_bytes()==b'' and len(read(folder/'bindings.json'))==4,'Fixture boundary')
        require(read(root/'source.json')['checked']['games']==2304,'Partial training audit')
        # Corrupt a reference only inside a temporary literal fixture. The audit must reject it.
        ids = folder/'index.jsonl'
        lines = ids.read_bytes().splitlines(keepends=True)
        row = json.loads(lines[0])
        row['ids']['G'] = row['ids']['Z']
        ids.write_bytes(encode(row)+b''.join(lines[1:]))
        proc = subprocess.run([sys.executable,'-B','-m','harness.frozen_transfer','audit',tmp,'fixture','main'],
                              text=True,capture_output=True)
        require(proc.returncode and 'ValueError: Reused mismatched execution' in proc.stderr,'Wrong id not blocked')
        return dict(receipt=key,checked=read(root/'source.json')['checked'],bindings=sha(read(folder/'bindings.json')),
                    calls='import -> literal -> run -> bound x4 -> score -> independent audit -> verify',
                    games_opened=0,training=0,corrupt_training='blocked',corrupt_reference='blocked',
                    original_collision='detected',real_rosters=4)


if __name__=='__main__':
    audit.guard()
    check_entrypoints()
    bad_first()
    print(json.dumps(process_fixture(),sort_keys=True))
