"""End-to-end literal tests. Both the parent and each child forbid real game creation."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import ast
import json
import subprocess
import sys

from harness import dual_challenge as h, challenge_audit as audit
from harness.named_report import Blocked


def block(fn,reason,exc=ValueError):
    try:
        fn()
    except exc as e:
        assert str(e)==reason,repr(e)
    else:
        raise AssertionError('Accepted '+reason)


def boundaries(size):
    opp = list('xyz')[:size]
    rows = {k:dict(delta=0.) for k in ('total',*h.a.sg.FAMILIES,*opp)}
    rows['total']['success_delta'] = 0.
    rows['x']['delta'] = -.1
    assert all(h.gates(rows,[.001,.3],opp).values())
    assert not h.gates(rows,[0,.3],opp)['interval']
    for k,col,field,bad in [('x','delta','opponents',-.10001),('total','success_delta','success',-.001),
                             ('many_cycles','delta','families',-.001)]:
        copy = deepcopy(rows)
        copy[k][col] = bad
        checks = h.gates(copy,[.01,.2],opp)
        assert {n for n,v in checks.items() if not v}=={field}


def example(source,scenario):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/'source.json').write_bytes(source.read_bytes())
        h.invoke(root,'fixture','prepare',scenario)
        key = h.invoke(root,'fixture','run')
        ack = h.invoke(root,'fixture','verify')
        assert key==ack['receipt'] and ack['games']==ack['training']==ack['commits']==0
        dest = root/'experiment'
        src,plan = h.inputs(root,'fixture')
        assert not list(dest.rglob('STOP.json'))
        before = h.a.hashes(dest)
        assert h.invoke(root,'fixture','run')==ack and before==h.a.hashes(dest)
        assert all(not f.read_bytes() for f in dest.rglob('opened.jsonl'))
        for s in h.SIDES:
            passed = scenario==('runner' if s==h.RUN else 'seeker')
            item = ack['outcome'][s]
            assert item['eligible']==item['recommend']==passed
            assert item['offline_choice']==src['columns'][s]['C' if passed else 'I']
            row = h.read(dest/'A/main/report.json')[s]
            assert row['C-I']['scores']['total']['delta']==(1 if passed else -1)
            assert row['P-I']['scores']['total']['delta']==1
        if scenario=='reject':
            assert not (dest/'B').exists() and not (dest/'B-plan.json').exists()
            block(lambda:h.phase_input(dest,src,plan,'B'),'B not authorized')
        else:
            assert all(h.read(dest/'B/decision.json')['passed'].values())
            assert sum(r['recommend'] for r in ack['outcome'].values())==1
        directory = audit.directory(src)
        wrong = deepcopy(directory)
        wrong[0][2],wrong[1][2] = wrong[1][2],wrong[0][2]
        block(lambda:h.evaluate(dest/'A/main',src,plan,plan['A'],wrong),'binding.sources',Blocked)
        invalid = deepcopy(src)
        invalid['columns'][h.RUN]['I'] = invalid['columns'][h.RUN]['P']
        block(lambda:audit.directory(invalid),'Column binding')
        composite = deepcopy(src)
        b = composite['roles']['B'][h.SEEK][1]
        composite['state']['models'][h.RUN][b]['scale'] = 0
        block(lambda:audit.directory(composite),'Wrong provenance')
        path = dest/'settled/receipt.json'
        receipt = h.read(path)
        receipt['outcome'][h.RUN]['recommend'] ^= True
        path.write_bytes(h.encode(receipt))
        proc = subprocess.run([sys.executable,'-B','-m','harness.dual_challenge',str(root),'fixture','reenter'],
                              capture_output=True)
        assert proc.returncode!=0 and b'Bad settlement' in proc.stderr
        return dict(receipt=key,B=(dest/'B').exists(),outcome=ack['outcome'],bad_receipt='blocked')


if __name__=='__main__':
    for module in (h,audit):
        names = [x.name for x in ast.parse(Path(module.__file__).read_text()).body if isinstance(x,ast.FunctionDef)]
        assert len(names)==len(set(names))
    h.old.guard()
    for n in (3,2):
        boundaries(n)
    assert not h.outcome({'A':dict(passed={h.RUN:True,h.SEEK:False}),
                          'B':dict(passed={h.RUN:False,h.SEEK:True})})[h.RUN]['recommend']
    cases = {k:example(Path(sys.argv[1]),k) for k in ('reject','runner','seeker')}
    print(json.dumps(dict(games=0,scenarios=cases,boundaries='3 and 2 seats',
              blocked=['false I','composite drift','source swap','unauthorized B','B rescue','receipt tampering'])))
