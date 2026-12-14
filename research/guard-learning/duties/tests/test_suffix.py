"""Use handwritten paths through all workers before locking any real opening."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import ast
import json
import sys

from harness import unified_suffix as u, suffix_audit as audit
from harness.named_report import Blocked


def reject(fn,reason,error=ValueError):
    try:
        fn()
    except error as exc:
        assert str(exc)==reason,repr(exc)
    else:
        raise AssertionError('Accepted '+reason)


def fixture(source):
    for module in (u,audit):
        funcs = [f.name for f in ast.parse(Path(module.__file__).read_text()).body if isinstance(f,ast.FunctionDef)]
        assert len(set(funcs))==len(funcs)
    u.old.guard(literal=True)
    b = u.a.sg.board(4,[[1,3],[2,4],[3,4]])
    start,path = (1,2,3),[(1,2),(3,4),(4,3)]
    assert u.a.duel.referee(b,start,path)=='swap' and u.pre.terminal(b.links,start,path)==u.SEEK
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/'source.json').write_bytes(source.read_bytes())
        u.invoke(root,'fixture','prepare')
        ident = u.invoke(root,'fixture','run')
        assert ident==u.invoke(root,'fixture','verify')
        plan,data = u.inputs(root,'fixture')
        folder = root/'experiment/main'
        proof = u.read(folder/'fit-proof.json')
        result = u.read(folder/'report.json')
        assert not (folder/'opened.jsonl').read_bytes()
        assert result['effects']['C-D']['win_ci']==[1/6]*2 and result['effects']['C-V']['win_delta']==-1/6
        assert result['gates']['interval'] and result['gates']['combined_loss'] and not result['support']
        path = folder/'labels.json'
        labels = u.read(path)
        branches = u.old.log_rows(folder/'branches.jsonl')
        assert len(branches)==14 and branches[9]['game']==[1,[[1,2],[3,5],[9,9]]]
        for s in u.SIDES:
            assert u.m.coverage(data['groups'][s])['opposite_local']==1
            vals = labels[s][0]['items']
            i,j,z = vals[1]
            assert z==.5 and [j,i,.5] in vals and len(vals)==12
            assert not result['gates'][s+'_win'] and result['gates'][s+'_loss']
        # Opposite hard targets move in opposite directions. A soft tie still takes half the mass.
        toy = [dict(condition=0,pairs=[[[1]+[0]*6],[[1]+[0]*6]])]
        for y in (0,1):
            targets = [dict(items=[[0,1,y],[2,3,.5]])]
            fit = u.fit(toy,targets)
            assert abs(fit['path'][1][0]-(y-.5)*fit['rate']/2)<1e-12
            assert audit.gradients(toy,targets,fit)<2e-10
        for field in (0,2):
            broken = deepcopy(labels)
            pair = broken[u.RUN][0]['items'][0]
            pair[field] = 1 if field==0 else 0
            path.write_bytes(u.encode(broken))
            reject(lambda:audit.check_branches(folder,plan,data),'Branch reference or sign')
        path.write_bytes(u.encode(labels))
        branchfile = folder/'branches.jsonl'
        original = branchfile.read_bytes()
        branchfile.write_bytes(b''.join(u.encode(row) for row in [branches[0],*branches[:-1]]))
        reject(lambda:audit.check_branches(folder,plan,data),'Duplicate branch')
        branchfile.write_bytes(original)
        wrong = deepcopy(proof['directory'])
        wrong[0][2] = 'wrong'
        reject(lambda:u.evaluate(folder,plan,data,wrong),'binding.sources',Blocked)
        broken = deepcopy(data)
        broken['groups'][u.SEEK][0]['pairs'][0][2] += 1
        reject(lambda:audit.check_branches(folder,plan,broken),'Original preference mismatch')
        trace = u.read(folder/'runners-C.json')
        trace['path'][1][0] += .1
        reject(lambda:audit.gradients(data['groups'][u.RUN],labels[u.RUN],trace),'Soft-label gradient disagreement')
        test = folder/'test.jsonl'
        rows = test.read_bytes().splitlines(keepends=True)
        rows[1] = rows[0]
        test.write_bytes(b''.join(rows))
        reject(lambda:audit.check_test(plan,data,folder,proof),'Missing or duplicate test row')
        return dict(games=0,receipt=ident,errors=proof['errors'],branches=14,references=48,conflicts=2,
                    ties='opposite equal branches',priority=['meet at exit','swap at exit'],
                    rejected=['wrong cache index','sign','duplicate branch','source ID','turn','gradient','test pairing'])


if __name__=='__main__':
    print(json.dumps(fixture(Path(sys.argv[1])),sort_keys=True))
