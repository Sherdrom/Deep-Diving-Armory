"""R82 synthetic trajectories only. Exercise production worker, audit and read-only route."""
from pathlib import Path
from tempfile import TemporaryDirectory
from collections import Counter
import sys
import json

from harness import visibility as t,visibility_audit as audit


def hand(src):
    base,_ = t.x.incumbent(src)
    b = t.a.sg.board(6,[(1,2),(1,4),(2,3),(4,5),(4,6)])
    m = dict(K=.5,L=[0.,1.,0.,0.,0.])
    pl = t.Planner(b,1,base,[0.]*4,m,Counter())
    # u=2 -> 3, s=4 -> 1 then still visible, 5 or 6 both hidden. At 12 the forced step
    # 3 -> 2 meets 1 -> 2 in half the branches and otherwise times out.
    qs,vs = pl.values(11,4,2)
    assert all(abs(q[0]-1/3)<1e-15 for q in qs)
    assert all(abs(q[1]-y)<1e-15 for q,y in zip(qs,[-1/6,1/6,-1/9]))
    assert pl.hidden(3,11)==(0.,.5,1/12)
    assert pl.cost['hidden']==2 and len(pl.leaves)==1
    n = pl.cost['computed']
    v = t.duel.observe(b,(2,)*11,4,1)
    for k in 'MKL':
        assert pl.player(k).choose(b,v,.5)==1
    assert pl.cost['computed']==n
    assert t.x.effect(12,1,2,2,1,1,b)==('swap',-1)
    assert t.x.effect(12,4,2,1,1,1,b)==('meet',-1)
    assert t.x.effect(12,4,2,5,1,1,b)==('escape',1)
    assert t.x.effect(12,4,2,5,3,1,b)==('timeout',0)
    assert t.x.select([1,1-1e-13,0],[1,2,3],2,.1)==2
    for s in (5,6):
        v = t.duel.observe(b,(2,),s,1)
        assert v.visible is None and all(pl.player(k).choose(b,v,.2)==base.choose(b,v,.2) for k in 'MKL')
    assert pl.cost['computed']==n
    cost = Counter()
    audit.reverse(b,1,[0.]*4,m,[[*k,*pl.cache[k]] for k in sorted(pl.cache)],cost)
    assert cost['unique']==n
    pl = t.Planner(b,1,base,[0.]*4,dict(K=.5,L=[.5,0.,0.,0.,0.]),Counter())
    q,_ = pl.values(5,4,2)
    assert q[1]==q[2] and all(cols[1]==cols[2] for cols,vals in pl.cache.values())
    assert t.value([2,0,0,0,0],[1]*5)==1 and t.value([-2,0,0,0,0],[1]*5)==-1


def example(path):
    t.guard(False)
    src = t.read(path)
    hand(src)
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/'source.json').write_bytes(path.read_bytes())
        t.invoke(root,'fixture','prepare')
        key = t.invoke(root,'fixture','run')
        ack = t.invoke(root,'fixture','verify')
        dest = root/'experiment'
        assert key==ack['receipt'] and ack['passed']=={'L-M':True,'L-I':True,'L-K':True} and ack['state_increment']
        assert not any(f.stat().st_size for f in dest.glob('*/*/opened.jsonl'))
        model,directory = t.frozen(dest,'main')
        wrong = [list(z) for z in directory]
        wrong[0][1],wrong[1][1] = wrong[1][1],wrong[0][1]
        entered = []
        try:
            t.before(src,model,wrong,entered.append)
        except ValueError as e:
            assert str(e)=='Column identity' and not entered
        else:
            raise AssertionError('Wrong identity')
        table = t.read(dest/'test/main/report.json')
        assert [table[p]['scores']['total']['delta'] for p in ['L-M','L-K','K-M','L-I','M-I']]==[2.,1.,1.,1.,-1.]
        assert t.read(dest/'test/main.json')['coverage']['I']['total']['games']==192
        print(json.dumps(dict(literal=key,games=0,checks=['hidden clock','hidden coordinate independence',
            'K identical to constant L','clips','swap/meet/exit priority','timeout','tie draw','shared cache',
            'real hidden falls back','reverse','wrong source blocked','pair direction','no games on verify'])))


if __name__=='__main__':
    example(Path(sys.argv[1]))
