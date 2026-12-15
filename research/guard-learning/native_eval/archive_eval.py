"""Archive only a fully released pair. Recheck the ZIP without the staging tree."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent


def make(t,request,approval,out):
    def check(script,folder):
        return subprocess.check_output([sys.executable,'-I','-B','-S',script,folder,request,approval],timeout=240)
    receipt = check(HERE/'review_eval.py',t)
    if out.exists() or out.parent.resolve()==t or t in out.resolve().parents:
        raise ValueError('separate new destination')
    files = {}
    def add(p):
        data = p.read_bytes()
        if (p.is_symlink() or p.suffix not in {'.py','.cs','.c','.json','.jsonl','.registration','.ready','.sb'}
                or '\x00' in data.decode() or b'/Users/' in data or b'PRIVATE KEY-----' in data):
            raise ValueError('not portable '+p.name)
        files['run/'+p.relative_to(t).as_posix()] = data
    for name in ('summary.json','spent.json','window.json','eval-claim.json'):
        add(t/name)
    for name in ('pending','output','wave-a-b'):
        for p in sorted((t/name).rglob('*')):
            if p.is_file():
                add(p)
    files['review_eval.py'] = (HERE/'review_eval.py').read_bytes()
    files['receipt.json'] = receipt
    files['verify.sh'] = ('set -eu\npython3 -I -B -S review_eval.py run '+request+' '+approval+'\n').encode()
    files['SHA256SUMS'] = ''.join(hashlib.sha256(data).hexdigest()+'  '+name+'\n'
                                 for name,data in sorted(files.items())).encode()
    with tempfile.TemporaryDirectory(dir=out.parent,prefix='.eval-readback-') as tmp:
        package = Path(tmp)/'package.zip'
        with zipfile.ZipFile(package,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            for name,data in files.items():
                z.writestr('evidence/'+name,data)
        with zipfile.ZipFile(package) as z:
            z.extractall(tmp)
        root = Path(tmp)/'evidence'
        if check(root/'review_eval.py',root/'run')!=receipt:
            raise ValueError('readback mismatch')
        os.link(package,out)
    print('archive',hashlib.sha256(out.read_bytes()).hexdigest(),'receipt',hashlib.sha256(receipt).hexdigest())


if __name__=='__main__':
    os.umask(0o077)
    make(Path(sys.argv[1]).resolve(),sys.argv[2],sys.argv[3],Path(sys.argv[4]))
