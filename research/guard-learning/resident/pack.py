"""Whitelist only reviewable research evidence and plain source. No native images or launch grant."""
from pathlib import Path
import os
import re
import sys
import zipfile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from verify import check,encode,manifest,verify,readonly,digest

RUNS='verifya verifyb verifyc verifyd verifye leasea leaseb verifyf leasec bench verifyh bench2'.split()
HEAD={'spent.json','summary.json','failed.json','window.json'}
EXT={'.json','.jsonl','.registration','.sb','.py','.cs','.ready','.c','.md'}
AUX=['template.json','review-rejection.json','tests-leaseb.json','tests-verifyf.json','tests-bench.json',
     'tests-verifyh.json','tests-bench2.json','routine-tests.jsonl','scheduler-tests.jsonl']


def copy(p,target):
    check(p.is_file() and not p.is_symlink() and p.suffix in EXT and
          p.name not in ('private.log','approvedassemblies.xml'),'file scope '+str(p))
    data=p.read_bytes()
    text=data.decode('utf-8')
    check('\x00' not in text and ('/'+'Users/') not in text and str(Path.home()) not in text
          and not re.search('-----BEGIN (RSA |OPENSSH |EC )?PRIVATE KEY',text),'not sanitized '+str(p))
    target.parent.mkdir(parents=True,exist_ok=True)
    with target.open('xb') as f:f.write(data)


def collect(w,e):
    e.mkdir(mode=0o700)
    for k in AUX:copy(w/k,e/k)
    for f in HERE.iterdir():
        if f.name=='verify.py':copy(f,e/f.name)
        elif f.is_file() and f.suffix in EXT:copy(f,e/'implementation'/f.name)
    for f in (HERE/'tests').iterdir():
        if f.is_file() and f.suffix in ('.py','.cs'):copy(f,e/'implementation/tests'/f.name)
    for name in RUNS:
        t=w/name
        check((t/'spent.json').is_file() and not list(t.glob('unit-*')) and
              sum((t/f).is_file() for f in ('summary.json','failed.json'))==1,'incomplete or active '+name)
        for k in HEAD:
            if (t/k).exists():copy(t/k,e/name/k)
        for folder in [t/'pending',t/'output',*sorted(t.glob('wave-*'))]:
            for p in sorted(folder.rglob('*')):
                if p.is_file():copy(p,e/name/p.relative_to(t))
    (e/'index.json').write_bytes(encode(dict(runs=RUNS,files=manifest(e))))


def main():
    os.umask(0o077)
    w=Path(sys.argv[1])
    check(w==w.resolve() and w.parent==Path('/private/tmp') and
          re.fullmatch(r'dda-resident\.[a-zA-Z0-9]{8}',w.name) and
          w.stat().st_uid==os.getuid() and not w.stat().st_mode&0o077,'private workspace')
    action=sys.argv[2]
    e=w/'evidence-out'
    out=w.parent/(w.name.replace('.','-')+'.zip')
    if action=='stage':
        collect(w,e)
    elif action=='check':
        sys.addaudithook(readonly)
        sys.stdout.buffer.write(encode(verify(e)))
    elif action=='pack':
        check((e/'receipt.json').is_file() and (e/'receipt.json').stat().st_size>0,'receipt')
        with zipfile.ZipFile(out,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as f:
            for p in sorted(e.rglob('*')):
                if p.is_file():f.write(p,'evidence/'+p.relative_to(e).as_posix())
        print(out,digest(out),digest(e/'receipt.json'))
    else:raise ValueError('stage, check or pack')


if __name__=='__main__':
    main()
