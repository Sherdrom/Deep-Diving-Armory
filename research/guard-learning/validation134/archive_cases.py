"""Exercise the exact packaging and isolated unpack interfaces with artificial inputs."""
from io import BytesIO
from pathlib import Path
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED


def exercise(s):
    passed=[]
    with tempfile.TemporaryDirectory(dir=s.TEMP) as tmp:
        base=Path(tmp)
        fake=b'/'+b'Users'+b'/example-only/Library/fixture.txt'
        def nest(data, name='pair/value.json'):
            dst=BytesIO()
            with ZipFile(dst,'w',compression=ZIP_DEFLATED) as z:
                z.writestr(name,data)
            return dst.getvalue()
        # Negative unpack samples deliberately bypass the writer, never the reader.
        for case in ['complete','source','material','nested','nested-source','binary','asset','escaped','extract-source','extract-data','extract-nested']:
            work=base/case
            work.mkdir()
            root=work/'trial'
            s.stage_tx(root)
            s.copy_sources(root)
            s.put(root/'fixture.json',dict(synthetic=True,updates=0))
            inner=work/'members'
            inner.mkdir()
            for name in ('receipt','model','state','optimizer-proof'):
                s.put(inner/(name+'.json'),{'synthetic':name})
            files={'unit/'+p.name:p for p in inner.iterdir()}
            s.bundle(root/'fixture.zip',files)
            pack=work/'trial.zip'
            if case.startswith('extract-'):
                bad={'extract-source':('s.py',fake),'extract-data':('f.json',fake),
                     'extract-nested':('e.zip',nest(fake))}[case]
                s.put(pack,nest(bad[1],'evidence/'+bad[0]))
                p=s.subprocess.run(s.PY+[s.HERE/'sealed_zip.py',pack,s.pin(pack),work/'extract','tree'],
                                   stdout=s.subprocess.PIPE,stderr=s.subprocess.PIPE)
                s.need(p.returncode!=0 and p.stderr.rstrip().endswith(b'ValueError: private content')
                       and not (work/'extract').exists(),'unpack rejection '+case)
            elif case=='complete':
                pin=s.tree(pack,root)
                meta=s.unpack_compare(pack,pin,work/'extract','tree',root)
                s.need(meta['members']==len(s.files(root)) and
                       (work/'extract/evidence/series.py').read_bytes()==(s.HERE/'series.py').read_bytes(),
                       'source roundtrip')
                s.unpack_compare(root/'fixture.zip',s.pin(root/'fixture.zip'),work/'four','four',files)
            else:
                bad={'source':('tail.py',b'# '+fake),'material':('tail.json',s.enc({'value':fake.decode()})),
                     'nested':('nested.zip',nest(s.enc({'value':fake.decode()}))),
                     'nested-source':('nested.zip',nest(nest(fake,'script.py'),'double.zip')),
                     'escaped':('tail.json',fake.replace(b'/',bytes([92,47]))),
                     'binary':('b.json',b'bad'+bytes([0])),'asset':('a.sub',b'asset')}[case]
                s.put(root/bad[0],bad[1])
                try:
                    s.tree(pack,root)
                except ValueError as exc:
                    s.need(str(exc)=={'binary':'binary data','asset':'asset extension'}.get(case,'private content')
                           and not pack.exists(),'unexpected rejection '+case)
                else:
                    raise AssertionError('admitted '+case)
            passed.append(case)
        outer_trial(s,base)
    return dict(passed=passed,outerTrial=True,synthetic=True,updates=0,native=0)


def outer_trial(s,base):
    """Use named dummy receipts to exercise extraction and cross-archive binding only."""
    import json
    raw=base/'fake-raw'
    proof=base/'fake-proof'
    (raw/'audit').mkdir(parents=True)
    proof.mkdir()
    s.copy_sources(proof)
    marker={'synthetic':True}
    locks={str(j):'synthetic' for j in range(5)}
    for root in [raw,proof]:
        s.put(root/'verify.sh',b'set -eu\nshasum -a 256 -c SHA256SUMS >/dev/null\ncat receipt.json\n')
    s.put(raw/'receipt.json',marker)
    s.put(raw/'audit/locks.json',locks)
    ca=base/'fixture-source.zip'
    ch=s.tree(ca,raw)
    s.put(proof/'claim.json',marker)
    s.put(proof/'consumed.json',dict(claim=s.key(marker)))
    s.put(proof/'sealed-capture.json',dict(locks=locks))
    receipt=dict(batch='artificial',source=ch,sourceReceipt=s.key(marker),checkpoint='dummy',
                 model='dummy',cursor=7,status='FIXTURE_ONLY',synthetic=True)
    s.put(proof/'receipt.json',receipt)
    paths={k:'fixture/'+k+'.json' for k in ['receipt','model','state','proof']}
    (proof/'fixture').mkdir()
    for name in paths.values():
        s.put(proof/name,marker)
    child=base/'fixture-child.zip'
    h=s.bundle(child,{path:proof/path for path in paths.values()})
    s.put(proof/child.name,child.read_bytes())
    s.put(proof/'hop.json',dict(memberHashes={k:s.key(marker) for k in paths}))
    u=dict(file=child.name,paths=paths,sha256=h)
    s.put(proof/'pair.json',dict(update=u))
    s.put(proof/'pairs.json',[dict(update=u)])
    transport=base/'fixture-transport.zip'
    ph=s.tree(transport,proof)
    doc=base/'fixture-view.json'
    s.put(doc,dict(collection=ca.name,capture=ch,proof=transport.name,proofSHA=ph,update=u,
                   batch='artificial',captureReceipt=s.key(marker),receipt=s.key(receipt),
                   checkpoint='dummy',model='dummy',status='FIXTURE_ONLY',next=7,fixedInputs=[]))
    output,_=s.call(s.PY+[s.HERE/'review.py',doc,s.pin(doc)],base)
    s.need(json.loads(output)['verified']=='artificial','independent synthetic transport')
