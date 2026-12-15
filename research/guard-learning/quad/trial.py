"""Six shared wall-clock intervals for two independent pairs. A failed phase cannot be retried."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent/'prefix_delta')]
from coordinator import DATA, PY, plan, run
from limits import CAP, check, encode, pin, private, read, sha, write
from phase_time import PHASES, mark, totals

WAVE = HERE.parent/'endurance/wave.py'


def command(*args, timeout=600):
    return subprocess.check_output([*PY, WAVE, *args], timeout=timeout).decode().strip()


def lane_path(root, name):
    item = read(root/(name+'.location.json'))
    w = Path(item['work'])
    check(w.parent == Path('/private/tmp') and re.fullmatch(r'dda-resident\.[a-zA-Z0-9]{8}', w.name)
          and re.fullmatch('en[0-9a-f]{12}', item['tag']), 'trial location')
    private(w, True)
    return w/item['tag']


def observe(root, name, stage):
    t = lane_path(root, name)
    spec = root/(name+'.study.json')
    record = root/(name+'.'+stage+'.json')
    if stage == 'draft':
        check(command('draft', t.name, spec, str(CAP)) == pin(spec), 'draft seal')
        write(record, dict(study=pin(spec), tag=t.name))
    elif stage == 'prepare':
        message = command('prepare', t.parent, spec, read(root/(name+'.draft.json'))['study'])
        write(record, dict(request=pin(t/'pending/request.json'), console=sha(message.encode())))
    elif stage == 'inspect':
        req = read(root/(name+'.prepare.json'))['request']
        message = command('inspect', t, req)
        value = json.loads(message)
        check(encode(value).decode().strip() == message and value['request'] == req, 'inspection')
        write(record, value)
    else:
        complete = read(root/'complete.json')
        joint = read(root/'quad.json', complete['quad'])
        i = DATA.index(name)
        lane = joint['controllers'][i]
        check(lane['root'] == str(t), 'unrelated work')
        claim = read(root/'quad.claim.json')
        check(claim['quad'] == complete['quad'], 'claim')
        release = claim['approvals'][i]
        dest = root/('resident-quad-'+name+'-'+t.name+'.zip')
        if stage == 'pack':
            msg = command('pack', t, lane['request'], release, dest, timeout=1400).split()
            check(len(msg) == 4 and msg[0] == 'archive' and msg[2] == 'receipt'
                  and msg[1] == pin(dest), 'packing')
            write(record, dict(file=dest.name, sha256=msg[1], receipt=msg[3]))
        else:
            packed = read(root/(name+'.pack.json'))
            check(stage == 'unpack' and packed['file'] == dest.name and pin(dest) == packed['sha256'],
                  'unexpected readback')
            with tempfile.TemporaryDirectory(dir=root) as tmp:
                with ZipFile(dest) as z:
                    check(len(z.namelist()) == len(set(z.namelist())) and
                          all(n.startswith('evidence/') and '..' not in Path(n).parts
                              for n in z.namelist()), 'zip paths')
                    z.extractall(tmp)
                path = Path(tmp)/'evidence'
                check(pin(path/'receipt.json') == packed['receipt'] and
                      pin(path/'run/pending/request.json') == lane['request'] and
                      pin(path/'verify.py') == read(t/'pending/request.json', lane['request'])['files']['source/verify.py'],
                      'pinned evidence')
                replay = subprocess.check_output([*PY,'verify.py','run',lane['request'],release],
                                                 cwd=path,timeout=1200)
                check(replay == (path/'receipt.json').read_bytes(), 'cold reconstruction')
                r = json.loads(replay)
                check(r['status'] == 'PASS_PRIVATE_ENDURANCE' and r['officialUpdates'] == 0 and
                      r['slotsSwitched'] == 2*(CAP-1) and r['privateUpdates'] == CAP and
                      r['approvedForTraining'] is False, 'admission')
                write(record, dict(packed, switches=r['slotsSwitched'], updates=r['privateUpdates']))


def timestamp(path, phase, edge):
    with path.open('ab') as stream:
        stream.write(encode(mark(phase, edge)))
        stream.flush()
        os.fsync(stream.fileno())


def phase(root, stage, args):
    private(root, True)
    stamps = root/'marks.jsonl'
    history = [json.loads(s) for s in stamps.read_bytes().splitlines()] if stamps.exists() else []
    check([(r['phase'], r['edge']) for r in history] ==
          [(p, k) for p in PHASES[:PHASES.index(stage)] for k in ('begin','end')], 'phase order')
    check(len(args) == (3 if stage == 'execute' else 0), 'arguments')
    write(root/(stage+'.lock'),dict(phase=stage))
    timestamp(stamps,stage,'begin')
    if stage == 'execute':
        run(root, args[0], args[1:])
    else:
        with ThreadPoolExecutor(max_workers=len(DATA)) as pool:
            list(pool.map(lambda n: observe(root,n,stage),DATA))
        if stage == 'inspect':
            write(root/'quad.json',plan(root))
    timestamp(stamps,stage,'end')
    if stage == 'unpack':
        write(root/'clock.json',totals(stamps))
    if stage == 'inspect':
        print('quad',pin(root/'quad.json'))
    if stage == 'execute':
        print(read(root/'complete.json'))
    else:
        for n in DATA:
            val = read(root/(n+'.'+stage+'.json'))
            print(n, {k:v for k,v in val.items() if k not in ('table','hostProof')})
    print(stage, 'done', flush=True)


if __name__ == '__main__':
    os.umask(0o077)
    phase(Path(sys.argv[2]), sys.argv[1], sys.argv[3:])
