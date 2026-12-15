"""Portable read-only BCL evidence verifier. Run only from the separately pinned unpack."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import json
import sys

root=Path(__file__).resolve().parent.parent


def need(x):
    if not x:
        raise ValueError('authority offline evidence mismatch')


def sha(path):
    need(path.resolve()==path and path.is_file())
    return sha256(path.read_bytes()).hexdigest()


def guard(event,args):
    if event in ('subprocess.Popen','os.system','os.fork','os.exec','os.posix_spawn','ctypes.dlopen') or event.startswith('socket.'):
        raise PermissionError(event)
    if event=='open' and args[2] & 3:
        raise PermissionError('read only')


def run():
    sys.addaudithook(guard)
    files=sorted(root.rglob('*'))
    need(not any(p.is_symlink() for p in files))
    ledger=root/'manifest.json'
    entries={str(p.relative_to(root)):sha(p) for p in files
             if p.is_file() and p not in (root/'receipt.json',ledger)}
    need(entries==json.loads(ledger.read_bytes()))
    meta=json.loads((root/'build/offline.json').read_bytes())
    need(meta['nativeStarts']==0 and meta['approval'] is None and
         meta['schema']=='authority-host-offline/1' and meta['draft']==entries['build/draft.json'] and
         meta['observer']==entries['validation_authority/authority_reader.py'])
    for source,pin in meta['manifest']['api']['trial']['sources']['control'].items():
        if source in entries:
            need(entries[source]==pin)
    for name,pin in meta['helpers'].items():
        need(entries['build/kit/'+name]==pin)
    e=json.loads((root/'build/draft.json').read_bytes())
    need(e['schema']=='patrol-authority-draft/1' and e['run']=='iatf9af594abd1e' and
         e['study']['observer']==meta['observer']=='97c53ce0270bd4e3d57e91a4a52997e7d86fc65280f1919bb8d676d7aa6d7989' and
         e['study']['authorityPlan']==entries['validation_authority/PLAN.md']==
         'f7c1a8ff118e4148097e3985bcbd9db9bdac5825d8109ba0837c8d7f602210f4' and
         e['collector']==meta['collector'] and meta['authorityEnvelopes']==2 and
         meta['sealRejections']==16 and meta['positionRejections']==1)
    old=root/'g2-bcl.zip'
    need(sha(old)==meta['fixture']=='05b89d884e41bb497e8ffb2ab6f91ff0817d9f482383392576d5b9a65034c968')
    with ZipFile(old) as z:
        expected={n[9:] for n in z.namelist() if n.startswith(('evidence/active/','evidence/shadow/')) and n.endswith('.jsonl')}
        samples=root/'samples'
        actual={str(p.relative_to(samples)) for mode in ('active','shadow')
                for p in (samples/mode).rglob('*.jsonl') if p.stem!='authority'}
        need(actual==expected and len({Path(k).parent for k in actual})==80)
        for k in actual:
            need((samples/k).read_bytes()==z.read('evidence/'+k))
    sys.path.insert(0,str(root/'validation_authority'))
    import bcl
    report=bcl.run(samples)
    need([report[k] for k in ('cases','tasks','callbacks','attempts','rows')]==[92,104,296,39,1262])
    need(report['digest']=='f1005410bb59a8db4f5219cd7298a041b179626bd8883df8ef11dbd57bdfcf5e')
    return dict(schema='authority-offline-review/1',manifest=sha(ledger),legacyFiles=len(actual),bcl=report,
                approval=None,nativeStarts=0,draft=meta['draft'],collector=meta['collector'])


if __name__=='__main__':
    print(json.dumps(run(),sort_keys=True,separators=(',',':'),allow_nan=False))
