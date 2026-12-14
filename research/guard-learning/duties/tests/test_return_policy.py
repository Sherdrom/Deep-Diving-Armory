"""Literal paths only, covering all conditional evaluation routes in child processes."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import ast
import json
import sys
from harness import return_policy as r,return_audit as audit


def block(fn):
    try:
        fn()
    except (ValueError,r.Blocked):
        return
    raise AssertionError('Not blocked')


def switch():
    b = r.a.sg.board(6,[(1,2),(2,3),(3,4),(4,5),(5,6)])
    fixed = r.a.duel.Policy('fixed',lambda b,v,u:v.legal[0])
    theta = [0]*7
    policy = r.actor(r.SEEK,fixed,theta)
    def move(seq):
        return policy.choose(b,r.a.duel.observe(b,seq,6,5),.99)
    assert r.trigger(b,(1,2,1)) is None and move((1,2,1,2))==1+2
    assert r.trigger(b,(2,3,2))==3 and move((2,3,2))==3
    assert move((2,3,2,3,4))==5 and move((2,))==1 and move((3,2))==1
    assert r.trigger(b,(1,2,1,2))==4
    assert move((1,2,1))==2
    for s in r.SIDES:
        base = r.actor(s,fixed,[0,0,0,0,0,1,0],True)
        view = r.a.duel.observe(b,(2,),5,3)
        assert base.choose(b,view,.1)==r.old.greedy(s,[0,0,0,0,0,1,0]).choose(b,view,.1)


def example(path,scenario):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/'source.json').write_bytes(path.read_bytes())
        r.invoke(root,'fixture','prepare',scenario)
        rec = r.invoke(root,'fixture','run')
        check = r.invoke(root,'fixture','verify')
        src,plan,base = r.inputs(root,'fixture')
        dest = root/'experiment'
        selected = {s for s in r.SIDES if scenario in ('both',s)}
        assert set(check['outcome'])==selected and check['receipt']==rec
        assert all(v['supported'] for v in check['outcome'].values())
        assert (dest/'test-plan.json').exists()==bool(selected)
        assert all(f.stat().st_size==0 for f in dest.glob('*/*/opened.jsonl'))
        bank,proof = r.training_bank(dest,plan)
        assert proof['runs']==1280 and proof['reused']==1024 and all(z['index']==1 for z in bank.values())
        folder = dest/'train/main'
        rows = r.old.log_rows(folder/'games.jsonl')
        assert rows[0]['index']==[0]*9 and rows[1]['trigger']==3
        rows[0]['index'][1]=1
        (folder/'games.jsonl').write_bytes(b''.join(map(r.encode,rows)))
        block(lambda:audit.audit_train(folder,src,plan))
        if selected:
            bad = deepcopy(proof['directory'])
            bad[0][2]=bad[1][2]
            book,_ = r.columns(src,bank)
            called = []
            block(lambda:r.before(book,called.append,bad))
            assert not called
            rows = r.old.log_rows(dest/'test/main/games.jsonl')
            rows[0]['slot'][4]='wrong'
            (dest/'test/main/games.jsonl').write_bytes(b''.join(map(r.encode,rows)))
            block(lambda:audit.audit_test(dest/'test/main',src,plan,r.read(dest/'test-plan.json')['graphs'],bank))
        return dict(active=sorted(selected),receipt=rec)


if __name__=='__main__':
    r.old.guard()
    for mod in (r,audit):
        names = [f.name for f in ast.parse(Path(mod.__file__).read_text()).body if isinstance(f,ast.FunctionDef)]
        assert len(names)==len(set(names))
    switch()
    print(json.dumps(dict(games=0,scenarios={k:example(Path(sys.argv[1]),k) for k in ('none',*r.SIDES,'both')},
        checks=['trigger turn','dead end','persistent','reset','reuse','identity','pairing','own sign','tie earliest'])))
