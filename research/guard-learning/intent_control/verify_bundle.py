"""Read frozen archives only. Re-evaluate inference and run the original read-only verifiers."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

CODE = Path(__file__).resolve().parent
sys.path.insert(0,str(CODE.parent))
from intent_control.evaluate import evaluate, parent, dump
from intent_control.report import report, require

ACCEPTED = (
    ('ict7ef5ca8448f8','e62a20c930bb211be01179cc6ce30ea7db38b449084ac09122192bde34a6b7eb'),
    ('ict2a9cffec7492','1baf7cce9dbe1e63da4b653e695b8b0fda5a17c7b32957d452f0605a09e3f29c'),
)
REFUSED = (
    ('ictd46819237ac3','7f248b2661044b3afb1966fe390e9726983547e8dde2623d48718c548bf1a6a9'),
    ('ictfcb950fe158c','ede13de19acdea535634ff60316016b1369138d3df4e5a9ade0ec43a927ff770'),
)
PARENT = 'patrol-intent-20261215-8b16d16080d3.zip'


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def check_directory(folder):
    require(folder.resolve()==folder and not any(p.is_symlink() for p in folder.rglob('*')), 'linked source')
    files = {str(p.relative_to(folder)):digest(p) for p in folder.rglob('*')
             if p.is_file() and p!=folder/'SHA256SUMS'}
    expected = {}
    for line in (folder/'SHA256SUMS').read_text().splitlines():
        h, name = line.split('  ',1)
        require(name not in expected,'duplicate member')
        expected[name] = h
    require(files==expected, 'unexpected, missing or changed file')


def verify(data, old_model):
    with parent(old_model) as (root, _):
        results, predictions = evaluate(root,data/'opportunities',data/'fit')
    require(dump(results)==(data/'scores.json').read_bytes() and
            predictions==(data/'predictions.jsonl').read_bytes(), 'held-out prediction mismatch')
    args, inner = [], {}
    for run, sha in REFUSED+ACCEPTED:
        refused = (run,sha) in REFUSED
        file = data/('patrol-intent-'+('stop-' if refused else '')+run+'.zip')
        require(digest(file)==sha,'window digest '+run)
        with tempfile.TemporaryDirectory(prefix='intent-read-',dir='/private/tmp') as temp:
            with ZipFile(file) as z:
                z.extractall(temp)
            evidence = Path(temp).resolve()/'evidence'
            check_directory(evidence)
            if refused:
                result = evidence/'refusal.json'
                cmd = ['python3','-I','-B','-S','stop.py',str(evidence/'run')]
            else:
                result = evidence/'receipt.json'
                cmd = ['sh','verify.sh']
                args.extend([file,sha])
            answer = subprocess.check_output(cmd, cwd=evidence, timeout=120)
            require(answer==result.read_bytes(), 'changed window result '+run)
            inner[run]=dict(status=json.loads(answer)['status'],receipt=digest(result))
    answer = report(*args)
    require(dump(answer)==(data/'report.json').read_bytes(), 'independent event report')
    return dict(schema='patrol-intent-control-evidence/1', outcomes=inner,
                model=results['model'], fit=digest(data/'fit/fit.json'), report=digest(data/'report.json'),
                scores=digest(data/'scores.json'), active=answer['active'],shadow=answer['shadow'],
                status=answer['status'], games=8, updatesFromNative=0, promoted=False, deployed=False)


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('data',type=Path)
    p.add_argument('--parent',type=Path,default=Path.home()/'Library/Application Support'/
                   'Deep-Diving-Armory/ResearchArchives'/PARENT)
    a = p.parse_args()
    print(dump(verify(a.data.resolve(),a.parent)).decode(),end='')
