"""No official games. Analytic examples and two-process literal exercise."""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys
from harness import horizon as x,horizon_audit as independent


def hand(src):
    base,w = x.incumbent(src)
    b = x.a.sg.board(6,[(1,2),(1,4),(2,3),(4,5),(4,6)])
    q = x.Planner(b,1,base,w,[0.]*4,Counter())
    # At 12, action 1 escapes in 2 of 3 branches. 3 is safe and gives a draw.
    R,M,r,m = q.values(12,4,2)
    assert R==M==[1/3,0.] and r==0 and m==1/3
    # At 11, move 2 meets half the time. The other half reaches the state above.
    R,M,_,_ = q.values(11,1,3)
    assert R==[-.5] and abs(M[0]+1/3)<1e-15
    n = q.cost['computed']
    q.values(11,1,3)
    assert n==q.cost['computed']
    # All incumbent moves tie under zero test weights. Take a mean rather than one draw.
    tie = x.Planner(b,1,base,[0]*7,[0.]*4,Counter())
    assert tie.values(12,4,2)[2]==1/6
    assert x.effect(12,1,2,2,1,1,b)==('swap',-1)
    assert x.effect(12,4,2,1,1,1,b)==('meet',-1)
    assert x.effect(12,4,2,5,1,1,b)==('escape',1)
    assert x.effect(12,4,2,5,3,1,b)==('timeout',0)
    assert x.effect(10,4,2,5,3,1,b)==('hidden',0)
    assert x.select([1,1-1e-13,0],[1,2,3],2,.1)==2
    assert x.select([1,1,0],[1,2,3],3,.9)==2
    actor = q.player('M')
    hidden = x.duel.observe(b,(2,),5,1)
    assert actor.choose(b,hidden,.2)==base.choose(b,hidden,.2) and q.cost['computed']==n
    # Own 2 -> 3, foe 5 -> 4 stays hidden. Own 3 -> 2, foe 4 -> 1 is visible again.
    reentry = x.duel.observe(b,(2,3,2),1,1)
    actor.choose(b,reentry,.2)
    assert (3,1,2) in q.cache and q.cost['computed']>n
    cost = Counter()
    independent.reverse(b,1,[0.]*4,w,[[*k,*q.cache[k]] for k in sorted(q.cache)],cost)
    assert cost['unique']==q.cost['computed']


def example(path):
    x.guard(False)
    src = x.read(path)
    hand(src)
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/'source.json').write_bytes(path.read_bytes())
        x.invoke(root,'fixture','prepare')
        key = x.invoke(root,'fixture','run')
        ack = x.invoke(root,'fixture','verify')
        dest = root/'experiment'
        assert key==ack['receipt'] and ack['passed']=={'M-R':True,'M-I':True}
        assert not any(f.stat().st_size for f in dest.glob('*/*/opened.jsonl'))
        model,directory = x.frozen(dest,'main')
        book = x.identity(src,model)
        wrong = [list(z) for z in directory]
        wrong[0][2],wrong[1][2] = wrong[1][2],wrong[0][2]
        entered = []
        try:
            x.before(book,wrong,entered.append)
        except ValueError as e:
            assert str(e)=='Roster mismatch' and not entered
        else:
            raise AssertionError('Wrong identity')
        table = x.read(dest/'test/main/report.json')
        assert [table[p]['scores']['total']['delta'] for p in ['M-R','M-I','R-I']]==[2.,1.,-1.]
        print(json.dumps(dict(literal=key,games=0,checks=['future I mean','M max','R/M difference','hidden cut',
            'actual reentry','swap/meet priority','tie draw','shared cache','reverse','wrong identity','side signs'])))


if __name__=='__main__':
    example(Path(sys.argv[1]))
