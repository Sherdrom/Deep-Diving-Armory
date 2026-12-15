"""One full cold replay of the released tree, then streaming ZIP and byte readback."""
import codecs
import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import zipfile

BLOCK=1<<20
SUFFIXES={'.py','.cs','.c','.json','.jsonl','.registration','.ready','.sb'}


def need(ok,why):
    if not ok:raise ValueError(why)


def fingerprint(f):
    st=f.lstat()
    need(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and f.resolve()==f,'file identity '+f.name)
    return st.st_dev,st.st_ino,st.st_mtime_ns,st.st_ctime_ns,st.st_size


def files(t):
    out={}
    def add(f):
        name=f.relative_to(t).as_posix()
        need(f.suffix in SUFFIXES and re.fullmatch('[A-Za-z0-9_./+-]+',name) and f.name!='offline.json',
             'private or unexpected member '+name)
        out['run/'+name]=f,fingerprint(f)
    for n in ('summary.json','spent.json','window.json','ig3-claim.json'):
        add(t/n)
    for n in ('pending','output','wave-a-b-c-d'):
        root=t/n
        need(root.is_dir() and root.resolve()==root,'evidence tree')
        for f in root.rglob('*'):
            need(not f.is_symlink(),'link')
            if not f.is_dir():add(f)
    return out


def digest(stream,output=None):
    h=hashlib.sha256()
    decoder=codecs.getincrementaldecoder('utf-8')()
    suffix=b''
    for block in iter(lambda:stream.read(BLOCK),b''):
        if output is not None:
            decoder.decode(block)
            text=suffix+block
            need(not any(v in text for v in (b'\0',b'/Users/',b'PRIVATE KEY-----')),'private member')
            suffix=text[-32:]
            need(output.write(block)==len(block),'short write')
        h.update(block)
    if output is not None:decoder.decode(b'',final=True)
    return h.hexdigest()


def publish(t,items,metadata,out):
    need(out.parent.resolve()==out.parent and not os.path.lexists(out) and t not in out.parents,'new destination')
    with tempfile.TemporaryDirectory(dir=out.parent,prefix='.g3-pack-') as tmp:
        staging=Path(tmp)/'evidence.zip'
        sums={}
        with zipfile.ZipFile(staging,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as z:
            for name,(path,identity) in sorted(items.items()):
                need(fingerprint(path)==identity,'changed since replay '+name)
                with path.open('rb') as src,z.open('evidence/'+name,'w',force_zip64=True) as dst:
                    sums[name]=digest(src,dst)
            for name,body in metadata.items():
                sums[name]=hashlib.sha256(body).hexdigest()
                z.writestr('evidence/'+name,body)
            manifest=''.join(sha+'  '+name+'\n' for name,sha in sorted(sums.items())).encode()
            z.writestr('evidence/SHA256SUMS',manifest)
            sums['SHA256SUMS']=hashlib.sha256(manifest).hexdigest()
        with zipfile.ZipFile(staging) as z:
            need(sorted(z.namelist())==sorted('evidence/'+k for k in sums),'ZIP tree')
            for name,sha in sums.items():
                with z.open('evidence/'+name) as f:
                    need(digest(f)==sha,'ZIP readback '+name)
        need(files(t)==items,'changed evidence')
        with staging.open('rb') as f:
            package=digest(f)
        os.link(staging,out)
    return package


def make(root,t,request,approval,dest):
    need(root==t/'pending/source' and t.name=='ig390c14dab3f56' and
         all(re.fullmatch('[0-9a-f]{64}',k) for k in (request,approval)),'release pins')
    items=files(t)
    script=root/'verify.py'
    receipt=subprocess.check_output([sys.executable,'-I','-B','-S',script,'native',t,request,approval],
                                    timeout=5400)
    need(files(t)==items,'changed during review')
    metadata={'verify.py':script.read_bytes(),'receipt.json':receipt,
              'verify.sh':('set -eu\npython3 -I -B -S verify.py native run '+request+' '+approval+'\n').encode()}
    package=publish(t,items,metadata,dest)
    print('archive',package,'receipt',hashlib.sha256(receipt).hexdigest())
