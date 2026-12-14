"""Exercise the sealed worker path on literal paths only, before making any new graph."""
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
import ast
import json
import sys

from harness import guided as g, guided_audit as audit
from harness.named_report import Blocked


def sign_check():
    b = g.pre.fixture()['board']
    board = g.a.sg.board(b['n'],b['edges'])
    for side in g.SIDES:
        here,other = (8,4) if side==g.RUN else (4,8)
        v = g.a.duel.observe(board,(here,),other,1)
        x = g.im.features(side,board,v)
        col = next(j for j,q in enumerate(zip(*x)) if len(set(q))>1)
        vec = [int(j==col) for j in range(7)]
        actor = g.im.policy(dict(api=g.im.API,side=side,theta=g.explore(vec,vec,'C')))
        choice = actor.choose(board,v,.3)
        assert x[v.legal.index(choice)][col]==max(t[col] for t in x)
        if side==g.RUN:
            assert choice==g.a.rg.policy([-q for q in vec]).choose(board,v,.3)
            assert choice!=g.a.rg.policy(vec).choose(board,v,.3)
        assert g.unit([0]*7)==[0.]*7 and g.explore([0]*7,vec,'T')==g.unit(vec)
        assert g.explore(vec,vec,'T')==[2*t for t in vec] and g.explore(vec,vec,'C')==g.unit(vec)


def fixture(origin):
    for module in (g,audit):
        funcs = [f.name for f in ast.parse(Path(module.__file__).read_text()).body if isinstance(f,ast.FunctionDef)]
        assert len(funcs)==len(set(funcs))
    g.old.guard(literal=True)
    sign_check()
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/'origin.json').write_bytes(origin.read_bytes())
        g.invoke(root,'fixture','literal')
        ident = g.invoke(root,'fixture','run')
        assert ident==g.invoke(root,'fixture','verify')
        plan,data = g.inputs(root,'fixture')
        folder = root/'experiment/main'
        proof = g.read(folder/'training-audit.json')
        result = g.read(folder/'report.json')
        tc = result['wins']['T-C']
        assert tc['delta']==1/6 and tc['interval']==[1/6]*2
        assert result['contrasts']['T-C']['interval']==[-1/3]*2 and not tc['support']
        assert result['wins']['T-P']['delta']==-1/6 and not result['wins']['T-P']['support']
        assert not (folder/'opened-dev.jsonl').read_bytes() and not (folder/'opened-test.jsonl').read_bytes()
        for s in g.SIDES:
            assert tc['gates'][s+'_success'] and not tc['gates'][s+'_net']
            for arm in g.ARMS:
                trace = g.read(folder/(s+'-'+arm+'.json'))
                for group,expected in zip(trace['chosen'],[data['checks'][s]['conditions'],2 if arm=='C' else 3]):
                    mass = {}
                    for ix,i,n,den in group:
                        mass[ix] = mass.get(ix,Fraction(0))+Fraction(n,den)
                    assert len(mass)==expected and set(mass.values())=={Fraction(1,2*expected)}
                assert proof['details'][s+'-'+arm]['max_error']<2e-10
        bad = deepcopy(proof['directory'])
        bad[0][2] = 'incorrect'
        try:
            g.evaluate(folder,plan,data,bad)
        except Blocked as e:
            assert str(e)=='binding.sources'
        else:
            raise AssertionError('Bad directory accepted')
        path = folder/'test.jsonl'
        lines = path.read_bytes().splitlines(keepends=True)
        lines[1] = lines[0]
        path.write_bytes(b''.join(lines))
        try:
            audit.check_test(plan,data,folder,proof)
        except ValueError as e:
            assert str(e)=='Duplicate test row'
        else:
            raise AssertionError('Wrong pair accepted')
        path = folder/'runners-C.json'
        trace = g.read(path)
        trace['path'][40][1] += .01
        path.write_bytes(g.encode(trace))
        try:
            audit.check_fit(plan,data,folder)
        except ValueError as e:
            assert str(e)=='Gradient disagreement'
        else:
            raise AssertionError('Bad gradient accepted')
        (root/'origin.json').write_text('{}')
        try:
            g.origin(root)
        except ValueError as e:
            assert str(e)=='Wrong training source'
        else:
            raise AssertionError('Bad origin accepted')
        return dict(receipt=ident,bad_id='blocked before callback',bad_pair=True,bad_gradient=True,bad_source=True,
                    games=0,sign='max logit',zero='retained',mass=['1/2','1/2'],success_diff=tc['delta'],
                    net_diff=result['contrasts']['T-C']['delta'],evidence=proof['details'])


if __name__=='__main__':
    print(json.dumps(fixture(Path(sys.argv[1])),sort_keys=True))
