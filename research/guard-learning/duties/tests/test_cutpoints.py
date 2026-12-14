"""Handcrafted graphs and branch records only."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys
from harness import cutpoints as c,cutpoint_audit as audit


def blocked(fn):
    try:
        fn()
    except (ValueError,RuntimeError):
        return
    raise AssertionError('Corrupt certificate accepted')


def fixture():
    c.old.guard()
    edges = [(1,2),(1,3),(2,6),(3,6),(3,7),(3,8),(4,5),(4,6),(5,6),(6,7),(7,8)]
    board = c.a.sg.board(9,edges+[(7,9)])
    def scheduled(seq):
        def choose(b,v,draw):
            assert draw==c.tape(side,'literal')[len(v.trail)-1]
            c.require(v.trail==tuple(seq[:len(v.trail)]),'Wrong history')
            return seq[len(v.trail)]
        return c.duel.Policy('fixture',choose)
    side = c.SEEK
    meta = dict(line=1,k=3,side=side,prefix=[[1,4],[2,5],[1,6]],start=[1,4,8],
                stream='literal',tried=[2])
    def case(meta,opp,tag,limits=c.LIMITS):
        proof = c.solve(meta,board,opp,limits)
        rec = audit.verify_case(meta,board,opp,proof,limits)
        assert rec['category']==tag,(rec,tag)
        return proof
    early = scheduled([4,5,6,7,9])
    first = dict(meta,start=[1,4,9])
    proof = case(first,early,'earlier')
    assert proof['cuts'][1]['t']==2 and proof['cuts'][1]['cross']>=1
    bad = deepcopy(proof)
    bad['nodes'][0][3].pop()
    blocked(lambda:audit.verify_case(first,board,early,bad))
    # A direct edge from 3 to the other exit 8 permits a last-move interception.
    case(meta,scheduled([4,5,6,7,8]),'untried_only')
    disagree = scheduled([4,5,6,3,8])
    ok = case(meta,disagree,'untried_only')
    assert ok['cuts'][0]['witness'][-1]==[3,3]
    case(dict(meta,tried=[2,3]),disagree,'tried')
    case(meta,disagree,'unknown',(1,10))
    case(meta,disagree,'unknown',(3,10))
    case(first,early,'earlier_unknown',(100,1))
    last = [[1,4],[2,5]]*5+[[1,4],[3,6]]
    cross = dict(meta,k=12,start=[1,4,3],prefix=last,tried=[6])
    opp = scheduled([p[1] for p in last]+[3])
    swap = case(cross,opp,'tried')
    assert swap['nodes'][0][3]==[[6,'swap']]
    broken = deepcopy(swap)
    broken['nodes'][0][3][0][-1]='escape'
    blocked(lambda:audit.verify_case(cross,board,opp,broken))
    assert c.terminal(3,6,3,3,3,12)=='meet'
    assert c.terminal(3,6,1,3,3,12)=='escape'
    assert c.terminal(3,6,1,7,3,12)=='timeout'
    a,z = (4,5,6,3,6),(4,5,6,7,6)
    assert c.key_for(c.SEEK,1,a)!=c.key_for(c.SEEK,1,z)
    assert c.key_for(c.RUN,1,a)==c.key_for(c.RUN,1,z)!=c.key_for(c.RUN,1,a[:3])
    corrupt = deepcopy(proof)
    corrupt['nodes'][0][1][1]=6
    blocked(lambda:audit.verify_case(first,board,early,corrupt))
    side = c.RUN
    moving = dict(meta,side=side,start=[4,1,8],prefix=[[4,1],[5,2],[6,1]],tried=[3])
    follower = scheduled([4,5,6,7,6,7,6,7,6,7,6,7,6])
    good = case(moving,follower,'tried')
    assert good['cuts'][0]['witness'][-1][1]==8
    # With the opponent guarding node 3, all paths to 8 can be sealed on this path graph.
    tiny = c.a.sg.board(5,[(1,2),(2,3),(3,4),(4,5)])
    walk = dict(moving,start=[4,2,5],prefix=[[4,2],[3,1],[4,2]],tried=[1,3])
    guard = scheduled([4,3]*6+[4])
    proof = c.solve(walk,tiny,guard)
    result = audit.verify_case(walk,tiny,guard,proof)
    assert result['category']=='from_start_no'
    # A raised profiler exception removes the Python profiler. Each negative is a separate guard.
    with TemporaryDirectory() as tmp:
        for call in (lambda:c.solve(meta,board,opp),lambda:c.search(Path(tmp),[]),
                     lambda:c.duel.openings(None,None,0),lambda:c.duel.play(None,None,None,None,None),
                     lambda:c.r.training(None,None,None)):
            c.guard()
            blocked(call)
            assert not list(Path(tmp).iterdir())
    print(json.dumps(dict(games=0,formal_cases=0,checks=['both sides','one earlier','untried only',
          'tried','closed to start','opponent history','clock','cross-cut reuse','swap first','missing edge',
          'partial child','partial root','earlier limit','read-only guard'])))


if __name__=='__main__':
    fixture()
