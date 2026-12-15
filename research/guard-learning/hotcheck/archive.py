"""Whitelist portable verification evidence. Never include engine images, a live grant or native logs."""
from pathlib import Path
import hashlib
import os
import subprocess
import sys
import zipfile

SRC = Path(__file__).resolve().parent.parent


def make(t, pin, out):
    def verdict(root, folder):
        return subprocess.check_output([sys.executable, '-I', '-B', '-S', root/'hotcheck/review.py',
                                        folder, pin], timeout=240)
    if out.exists() or list(t.glob('unit-*')) or (t/'failed.json').exists():
        raise ValueError('archive destination or unfinished worker')
    receipt = verdict(SRC, t)
    files = {}
    def add(path, name):
        data = path.read_bytes()
        if (path.is_symlink() or path.suffix not in
            {'.cs','.c','.py','.registration','.sb','.json','.jsonl','.ready'} or
            '\x00' in data.decode() or b'/Users/' in data or b'PRIVATE KEY-----' in data):
            raise ValueError('not portable '+str(path))
        files[name] = data
    for name in ['summary.json', 'spent.json', 'window.json']:
        add(t/name, 'run/'+name)
    for d in [t/'pending', t/'hot', t/'output', *sorted(t.glob('wave-*'))]:
        for p in sorted(d.rglob('*')):
            if p.is_file() and p.name != 'dispatcher.lock':
                add(p, 'run/'+str(p.relative_to(t)))
    for s in ['scheduler/controller.py', 'scheduler/pool.py', 'resident/run.py', 'policy110/head.py',
              'hotcheck/review.py', 'hotcheck/broker.py', 'hotcheck/learner.py', 'hotcheck/hot.py']:
        add(SRC/s, 'code/'+s)
    files['receipt.json'] = receipt
    files['verify.sh'] = ('set -eu\npython3 -I -B -S code/hotcheck/review.py run '+pin+'\n').encode()
    files['SHA256SUMS'] = ''.join(hashlib.sha256(v).hexdigest()+'  '+k+'\n'
                                  for k,v in sorted(files.items())).encode()
    with zipfile.ZipFile(out,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as bundle:
        for name, data in files.items():
            bundle.writestr('evidence/'+name,data)
    print(len(files), hashlib.sha256(out.read_bytes()).hexdigest(), hashlib.sha256(receipt).hexdigest())


if __name__=='__main__':
    os.umask(0o077)
    make(Path(sys.argv[1]).resolve(), sys.argv[2], Path(sys.argv[3]))
