"""Text-only distribution and independent offline acceptance of the extracted copy."""
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
import time, hashlib, json, subprocess, sys


def pack(p,dest,fixture=False,stop=False):
    assert not dest.exists() and not (fixture and stop)
    data={}
    for f in sorted(p.rglob('*')):
        if f.is_symlink():raise ValueError('link')
        if not f.is_file():continue
        k=f.relative_to(p).as_posix()
        if f.suffix not in ('.json','.jsonl','.py','.md','.c','.cs','.sb','.txt') and k!='STOP':
            raise ValueError(k)
        b=f.read_bytes()
        b.decode('utf-8')
        if f.suffix=='.sb':b=b.replace(str(Path.home()).encode(),b'$HOME')
        if b'\0' in b or (b'/Users'+b'/') in b or Path.home().name.encode() in b:raise ValueError(k+' private')
        data[k]=b
    verify='#!/bin/sh\nset -eu\ncd "$(dirname "$0")"\nshasum -a 256 -c SHA256SUMS >/dev/null\n'
    if not stop:verify+='exec python3 -I -B source/audit.py'+(' fixture' if fixture else '')+'\n'
    else:verify+='cat STOP\n'
    data['verify.sh']=verify.encode()
    data['SHA256SUMS']=''.join(hashlib.sha256(v).hexdigest()+'  '+k+'\n' for k,v in sorted(data.items())).encode()
    with ZipFile(dest,'x',compression=ZIP_DEFLATED,compresslevel=9) as z:
        for name,b in data.items():z.writestr(dest.stem+'/'+name,b)


def check(dest,target,fixture=False,stop=False):
    start=time.monotonic()
    target.mkdir()
    with ZipFile(dest) as z:
        assert z.testzip() is None and len(set(z.namelist()))==len(z.namelist())
        z.extractall(target)
    p=target/dest.stem
    output=subprocess.run(['/bin/sh','verify.sh'],cwd=p,env=dict(PATH='/usr/bin:/bin',HOME=str(Path.home())),
                          capture_output=True,timeout=25)
    elapsed=time.monotonic()-start
    if output.returncode:raise ValueError(output.stderr.decode())
    ref=p/('STOP' if stop else 'receipt.json')
    if output.stdout!=ref.read_bytes():raise ValueError('packaged receipt mismatch')
    if not stop and (json.loads(output.stdout)['status']=='FIXTURE_ONLY')!=fixture:raise ValueError('wrong scope')
    return elapsed
