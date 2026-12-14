"""Handwritten paths through the actual processes. No game simulation or opening generation."""
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
import ast
import json
import sys

from harness import preference as m, preference_audit as audit
from harness.named_report import Blocked


def reject(fn,message,kind=ValueError):
    try:
        fn()
    except kind as e:
        assert str(e)==message,repr(e)
    else:
        raise AssertionError('Accepted '+message)


def fixture(source):
    for module in (m,audit):
        names = [f.name for f in ast.parse(Path(module.__file__).read_text()).body if isinstance(f,ast.FunctionDef)]
        assert len(names)==len(set(names))
    m.old.guard(literal=True)
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/'prior.json').write_bytes(source.read_bytes())
        m.invoke(root,'fixture','prepare')
        ident = m.invoke(root,'fixture','run')
        assert ident==m.invoke(root,'fixture','verify')
        plan,data = m.inputs(root,'fixture')
        folder = root/'experiment/main'
        proof = m.read(folder/'fit-proof.json')
        result = m.read(folder/'report.json')
        main = result['effects']['D-V']
        assert main['loss_reduction_ci']==[1/6]*2 and main['win_ci']==[-1/6]*2
        assert result['contrasts']['D-V']['interval']==[0,0] and not result['support']
        assert result['gates']['interval'] and not (folder/'opened.jsonl').read_bytes()
        path = folder/'pairs.json'
        groups = m.read(path)
        for side in m.SIDES:
            assert main['strata'][side]['total']['transitions']['loss>draw']==32
            assert main['strata'][side]['total']['transitions']['win>draw']==32
            assert result['gates'][side+'_loss'] and not result['gates'][side+'_win']
            assert [(r['kind'],len(r['pairs'])) for r in groups[side]]==[('V',12),('V',7),('extra',15)]
            for arm,counts in [('V',[12,7]),('D',[12,7,15])]:
                fit = m.read(folder/(side+'-'+arm+'.json'))
                assert [n for k,n in fit['conditions']]==counts
                assert sum(Fraction(1,len(counts)*n) for n in counts for _ in range(n))==1
                assert len(fit['path'])==81 and proof['errors'][side+'-'+arm]<2e-10
        assert groups[m.RUN][0]['pairs'][0][:5]==[0,2,2,8,10]
        assert groups[m.SEEK][0]['pairs'][0][:5]==[0,2,1,3,11]
        b = m.pre.fixture()['board']
        board = m.a.sg.board(b['n'],b['edges'])
        bad = [[4,8],[5,3]]
        reject(lambda:m.first(m.RUN,board,1,[[4,8],[3,9]],bad),'Different prefix or simultaneous rival')
        for index in (0,-1):
            broken = deepcopy(groups)
            pair = broken[m.RUN][0]['pairs'][0]
            pair[index] = pair[1] if index==0 else [-x for x in pair[-1]]
            assert pair!=groups[m.RUN][0]['pairs'][0]
            path.write_bytes(m.encode(broken))
            reject(lambda:audit.check_fit(plan,data,folder),'Pair binding, first action or feature sign')
        path.write_bytes(m.encode(groups))
        bad = deepcopy(proof['directory'])
        bad[0][2] = 'wrong'
        reject(lambda:m.evaluate(folder,plan,data,bad),'binding.sources',Blocked)
        example = deepcopy(m.read(folder/'runners-D.json'))
        example['path'][50][2] += .2
        reject(lambda:audit.verify_fit(groups[m.RUN],example),'Incorrect gradient or objective')
        path = folder/'test.jsonl'
        rows = path.read_bytes().splitlines(keepends=True)
        rows[1] = rows[0]
        path.write_bytes(b''.join(rows))
        reject(lambda:audit.check_test(plan,data,folder,proof),'Missing or duplicate test row')
        # A zero contrast contributes log(2) but still consumes half the weight.
        mixed = [dict(condition=0,pairs=[[[0]*7],[[1]+[0]*6]])]
        fit = m.fit(mixed)
        assert abs(fit['rate']-1/.135)<1e-12 and abs(fit['path'][1][0]-fit['rate']/4)<1e-12
        assert audit.verify_fit(mixed,fit)<2e-10
        return dict(games=0,receipt=ident,errors=proof['errors'],loss_reduction=main['reduction'],
                    wins=main['win_delta'],support=False,weight='12/7/15 pairs, zero row retained',
                    rejected=['identity','pair indices','sign','simultaneous opponent','gradient','duplicate test'])


if __name__=='__main__':
    print(json.dumps(fixture(Path(sys.argv[1])),sort_keys=True))
