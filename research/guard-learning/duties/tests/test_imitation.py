"""A full process fixture using only hand-authored paths. No game or graph generation."""
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
import ast
import json

from harness import imitation as m, imitation_audit as audit
from harness.named_report import Blocked


def fixture():
    for module in (m,audit):
        functions = [f.name for f in ast.parse(Path(module.__file__).read_text()).body if isinstance(f,ast.FunctionDef)]
        assert len(functions)==len(set(functions))
    audit.guard(literal=True)
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        m.invoke(root,'fixture','literal')
        ident = m.invoke(root,'fixture','run')
        assert ident==m.invoke(root,'fixture','verify')
        plan,tables = m.inputs(root,'fixture')
        folder = root/'experiment/main'
        proof = m.read(folder/'training-audit.json')
        result = m.read(folder/'report.json')
        assert result['win_delta']==1/6 and result['win_interval']==[1/6]*2
        assert result['contrasts']['W-U']['delta']==-1/3
        assert result['contrasts']['W-U']['interval']==[-1/3]*2 and not result['support']
        assert not (folder/'opened-dev.jsonl').read_bytes() and not (folder/'opened-test.jsonl').read_bytes()
        assert all(result['gates'][s+'_success'] and not result['gates'][s+'_net'] for s in m.SIDES)
        for s in m.SIDES:
            for method in ('W','U'):
                trace = m.read(folder/(s+'-'+method+'.json'))
                mass = {}
                for ix,game,n,den in trace['chosen']:
                    mass[ix] = mass.get(ix,Fraction(0))+Fraction(n,den)
                    k = (1 if ix%4==0 else 4) if method=='W' else 8
                    assert den==4*k*n
                assert len(mass)==4 and set(mass.values())=={Fraction(1,4)}
                assert len(trace['chosen'])==(10 if method=='W' else 32)
        broken = deepcopy(proof['directory'])
        broken[0][2]='wrong'
        try:
            m.evaluate(folder,plan,broken)
        except Blocked as e:
            assert str(e)=='binding.sources'
        else:
            raise AssertionError('Bad directory accepted')
        path = folder/'test.jsonl'
        lines = path.read_bytes().splitlines(keepends=True)
        lines[1] = lines[0]
        path.write_bytes(b''.join(lines))
        try:
            audit.check_test(plan,tables,folder,proof)
        except ValueError as e:
            assert str(e)=='Duplicate test row'
        else:
            raise AssertionError('Wrong pair accepted')
        return dict(receipt=ident,bad_id='blocked before callback',bad_pair='blocked',games=0,
                    denominator='per condition 1/4, then per game, then per step',
                    success_diff=result['win_delta'],net_diff=result['contrasts']['W-U']['delta'],
                    evidence=proof['details'])


if __name__=='__main__':
    print(json.dumps(fixture(),sort_keys=True))
