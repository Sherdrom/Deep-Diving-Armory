"""Read-only receipts, with fresh isolated extraction. Trust only externally pinned bytes."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

HERE=Path(__file__).resolve().parent
PY=[sys.executable,'-I','-B','-S']
STORE=Path('Library/Application Support/Deep-Diving-Armory/ResearchArchives')


def need(ok, why):
    if not ok:
        raise ValueError(why)


def pin(p):
    need(p.is_file() and not p.is_symlink(),'bad source')
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read(p):
    return json.loads(p.read_bytes())


def member(root,name):
    need(Path(name).name==name, 'member')
    return root/name


def run(cmd,cwd):
    return subprocess.run(cmd,check=True,cwd=cwd,stdout=subprocess.PIPE,timeout=180).stdout


def verify(doc,expected):
    need(pin(doc)==expected,'outer witness')
    c=read(doc)
    top=doc.parent
    start=time.perf_counter()
    with tempfile.TemporaryDirectory() as td:
        tmp=Path(td)
        def extract(name,sha,folder,kind='tree'):
            z=member(top,name)
            need(pin(z)==sha,'wrong ZIP')
            run(PY+[HERE/'sealed_zip.py',z,sha,tmp/folder,kind],tmp)
            return tmp/folder
        a=extract(c['collection'],c['capture'],'raw')/'evidence'
        t=extract(c['proof'],c['proofSHA'],'training')/'evidence'
        need(pin(t/'receipt.json')==c['receipt'] and pin(a/'receipt.json')==c['captureReceipt'],
             'receipt digest')
        raw=run(['sh','verify.sh'],a)
        need(raw==(a/'receipt.json').read_bytes(),'raw receipt')
        receipt=read(t/'receipt.json')
        need((receipt['source'],receipt['sourceReceipt'],receipt['batch'],receipt['checkpoint'],receipt['model'],
              receipt['status'],receipt['cursor'])==(c['capture'],c['captureReceipt'],c['batch'],
              c['checkpoint'],c['model'],c['status'],c['next']),'cross binding')
        home=tmp/'view'
        store=home/STORE
        store.mkdir(parents=True)
        for name,h in c['fixedInputs']:
            src=member(Path.home()/STORE,name)
            need(pin(src)==h,'archive dependency')
            shutil.copyfile(src,store/name)
        shutil.copyfile(top/c['collection'],store/c['collection'])
        if c['update']:
            u=c['update']
            x=extract(u['file'],u['sha256'],'child','four')
            need(read(t/'pair.json')['update']==u and read(t/'pairs.json')[-1]==read(t/'pair.json'),'append')
            for k,name in u['paths'].items():
                need(pin(x/name)==pin(t/name)==read(t/'hop.json')['memberHashes'][k],'four '+k)
        else:
            need(receipt['status']=='SKIP' and receipt['updates']==0,'skip')
        run(['sh','verify_bundle.sh',home],t)
        need(read(t/'consumed.json')['claim']==pin(t/'claim.json') and
             read(t/'sealed-capture.json')['locks']==read(a/'audit/locks.json') and
             len(read(a/'audit/locks.json'))==5,'lock receipts')
        print(json.dumps(dict(verified=c['batch'],receipt=c['receipt'],updatesInReview=0,
                              seconds=time.perf_counter()-start),sort_keys=True))


if __name__=='__main__':
    verify(Path(sys.argv[1]).resolve(),sys.argv[2])
