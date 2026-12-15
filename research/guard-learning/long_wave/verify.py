"""Run only the request-pinned read-only verifier, including on a detached copy."""
import ctypes  # Load the interpreter core before disallowing further dynamic loads.
import hashlib
import json
from pathlib import Path
import re
import sys


def sha(f):
    if f.is_symlink() or not f.is_file() or f.stat().st_nlink != 1:
        raise ValueError('unsafe file '+f.name)
    return hashlib.sha256(f.read_bytes()).hexdigest()


def checked(t, pin):
    p = t/'pending'
    r = p/'request.json'
    if t.resolve()!=t or p.is_symlink() or sha(r)!=pin:
        raise ValueError('external request pin')
    v = json.loads(r.read_bytes())
    full = {}
    for f in p.rglob('*'):
        if f.is_symlink():
            raise ValueError('link in release')
        if f.is_file():
            full[f.relative_to(p).as_posix()] = sha(f)
    if v['schema']!='long-wave/1' or full!=dict(v['files'], **{'request.json':pin}):
        raise ValueError('unsealed reader')
    return v


def main(t,pin,approval):
    def guard(event,args):
        if event.startswith(('subprocess.','socket.','ctypes.','os.spawn','os.exec','os.posix_spawn')) or event in (
                'os.system','os.fork','os.kill','os.remove','os.rename','os.mkdir','os.rmdir','os.chmod','os.truncate'
                ) or event=='open' and args[2] & 3:
            raise RuntimeError('offline verification only')
    sys.addaudithook(guard)
    v = checked(t,pin)
    if not re.fullmatch('[0-9a-f]{64}',approval) or sha(Path(__file__))!=v['files']['source/verify.py']:
        raise ValueError('reader identity')
    sys.path.insert(0,str(t/'pending/source'))
    import review_long
    sys.stdout.buffer.write(review_long.encode(review_long.review(t,pin,approval)))


if __name__ == '__main__':
    main(Path(sys.argv[1]).absolute(), *sys.argv[2:])
