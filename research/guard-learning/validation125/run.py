"""Create one synthetic gold package. The read-only entry is independent.py."""
import sys
from pathlib import Path
import subprocess
import shutil
import traceback

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from contract import (NS, PARENT, B, ZIP_HASH, RECEIPT, FILES, EPS, LIB, digest, encode,
                      sha, unpack, parent, code_hashes, check)
from fixtures import inputs, registry, tests
from oracle import Ledger, predict, draw

EXPECTED = [
    ('asymmetric', [9,4], 229,247,[238,240,242,244,246],'SIGNAL'),
    ('one-empty', [0,3], 247,253,[247,249,251],'SIGNAL'),
    ('both-empty',[0,0], 253,253,[], 'SKIP'),
    ('no-choice', [2,1], 253,257,[256],'SKIP'),
]


def put(path,obj):
    with path.open('xb') as f:
        f.write(encode(obj))


def prepare(folder):
    check(not folder.exists(),'destination exists')
    folder.mkdir()
    (folder/'code').mkdir()
    for name in FILES:
        raw = (HERE/name).read_bytes()
        check(raw.endswith(b'\n') and not raw.endswith(b'\n\n'),name+' ending')
        shutil.copyfile(HERE/name,folder/'code'/name)
    plan = inputs()
    put(folder/'inputs.json',plan)
    checks = tests(plan)
    put(folder/'tests.json',checks)
    parent()
    design = dict(schema=NS, baseline='9bda8db9985dc1e99c4f2fb67c50c2fd6f4bae1e',parent=PARENT,
                  zip=ZIP_HASH,receipt=RECEIPT,seed=110,start=B,files=code_hashes(folder/'code'),
                  inputs=digest(plan),fixtures=digest(checks),eps=EPS,registry=registry(plan),
                  counter='start+2*k+slot; [0,2^63); next=start+2*max(n); [start,next) retired',
                  returnRule='one +/-1 per job times sum of consumed multi log gradients; divide by 2',
                  acceptance='exact discrete fields and draws, identical interleavings and readbacks; Decimal60',
                  scope='4x2 synthetic jobs, 24 rejections, 2 schedules each, no optimization',
                  expected=[dict(batch='synth-'+k,counts=n,start=b,next=end,skipped=holes,status=status)
                            for k,n,b,end,holes,status in EXPECTED])
    put(folder/'design.json',design)
    with (folder/'design.sha256').open('x') as f:
        f.write(digest(design)+'\n')
    print('sealed',digest(design),'cases',len(checks['rejections']))


def calculate(folder):
    seal = (folder/'design.sha256').read_text().strip()
    put(folder/'once.json',dict(design=seal,scope=NS))
    stage = 'seal'
    try:
        design = unpack((folder/'design.json').read_bytes())
        plan = unpack((folder/'inputs.json').read_bytes())
        check(digest(design)==seal and design['files']==code_hashes(HERE)
              and design['inputs']==digest(plan) and design['fixtures']==sha((folder/'tests.json').read_bytes())
              and digest(registry(plan))==digest(design['registry']),'bad seal')
        stage = 'frozen parent'
        model = parent()
        calls = []
        def evaluate(rows,mask,u):
            calls.append(1)
            return predict(model,rows,mask,u)
        # These are two alternative folds of a single presealed stream per group.
        books = [Ledger(design['registry'],evaluate) for _ in range(2)]
        gold = dict(collision=dict(counters=[B,B],draws=[draw(B),draw(B)]),batches=[],runs=[])
        for j,(trial,schedules) in enumerate(zip(plan['trials'],plan['orders'])):
            runs = []
            for k,order in enumerate(schedules):
                stage = f'batch {j}, schedule {k}'
                before = len(calls)
                book = books[k]
                outcome = book.play(trial,order)
                after = len(calls)
                check(after-before==sum(outcome['counts'])<=24, 'calls')
                check(all(outcome[key]==v for key,v in design['expected'][j].items()), 'locked facts')
                if k==0:
                    gold['batches'].append(outcome)
                else:
                    check(encode(outcome)==encode(gold['batches'][j]), 'order dependence')
                state = book.next,len(book.saved),len(book.claimed)
                replay = book.play(trial,schedules[1-k])
                check(encode(replay)==encode(outcome) and len(calls)==after and
                      state==(book.next,len(book.saved),len(book.claimed)), 'replay changed')
                # Insertion order is the actual processing order of new tickets.
                executed = book.trace
                runs.append(dict(finish=executed['finish'],arrival=executed['arrival'],result=digest(outcome),
                                 forwardCalls=after-before,reentryCalls=len(calls)-after))
            check([r['finish'] for r in runs]==[[0,1],[1,0]], 'end order')
            gold['runs'].append(runs)
        check(all(len(b.saved)==4 and b.next==257 for b in books),'final state')
        put(folder/'vectors.json',gold)
        stage = 'independent'
        proc = subprocess.run([sys.executable,'-I','-B',str(HERE/'independent.py')],cwd=folder,
                              capture_output=True,check=False)
        if proc.returncode:
            raise ValueError(proc.stderr.decode()[-1800:])
        result = unpack(proc.stdout)
        check(result['status']=='MATCH' and result['design']==seal,'independent receipt')
        put(folder/'receipt.json',result)
        print(proc.stdout.decode(),end='')
    except Exception as error:
        if 'gold' in locals():
            put(folder/'partial.json',dict(material=gold,current=locals().get('outcome')))
        detail = traceback.format_exc().replace(str(folder),'$OUT').replace(str(Path.home()),'$HOME')
        put(folder/'STOP.json',dict(stage=stage,error=type(error).__name__,trace=detail))
        raise


if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='seal':
        prepare(Path(sys.argv[2]).resolve())
    elif sys.argv[1:]==['once']:
        calculate(HERE.parent)
    else:
        raise SystemExit('run.py seal NEW_EXTERNAL_DIRECTORY | frozen/code/run.py once')
