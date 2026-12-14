"""Tiny graphs only. Never call the batch driver or an archived training policy."""
from random import Random
from unittest import TestCase

from harness import reachability as r


def graph(n, edges):
    return r.s.a.sg.board(n, sorted(tuple(sorted(edge)) for edge in edges))


def line(n):
    return graph(n, [(i,i+1) for i in range(1,n)])


class Reachability(TestCase):
    def test_recompute_after_earlier_diversion_same_turn_same_draw(self):
        b = graph(7, [(1,2),(1,3),(3,6),(4,5),(5,6),(5,7)])
        calls = []
        def choose(board, view, draw):
            calls.append((view.trail, view.visible, draw))
            return 5 if len(view.trail)==1 else 6 if view.visible==3 else 7
        args = (b, (1,4,7), r.duel.Policy('test', choose), 'tiny')
        proof = r.search(*args)
        rng = Random('tiny/r')
        rng.random()
        draw = rng.random()
        self.assertEqual(calls[1:], [((4,5),None,draw), ((4,5),3,draw)])
        base = [[1,4],[2,5],[1,7]]
        self.assertEqual(r.duel.referee(b,args[1],base), 'escape')
        result = r.check(proof,*args,base)
        self.assertEqual(result['witness'], [[1,4],[3,5],[6,6]])
        self.assertEqual((result['first_change'],result['first_response']), (1,2))

    def test_escape_priority_and_swap(self):
        b = graph(3, [(1,2),(1,3),(2,3)])
        for move,expected in ((1,'swap'),(3,'meet')):
            args = (b,(1,2,3),r.duel.Policy('test',lambda *_:move),'tiny')
            self.assertEqual(r.check(r.search(*args),*args)['terminal'],expected)
        self.assertEqual(r.search(*args)['nodes'][0][3], [[2,'escape'],[3,'meet']])

    def test_no_merging_distinct_trails_at_same_time_and_positions(self):
        b = graph(9, [(1,2),(1,3),(3,8),(8,5),(4,5),(5,6),(5,7),(8,9)])
        def move(board, v, draw):
            return (7 if v.visible==3 else 6) if v.trail[-1]==5 else 5
        args = (b,(1,4,9),r.duel.Policy('test',move),'tiny')
        proof = r.search(*args)
        trails = {t for u,t,_,_ in proof['nodes'] if u==2 and t[-1]==5 and len(t)==4}
        self.assertEqual(trails, {(4,5,6,5),(4,5,7,5)})
        r.check(proof,*args)

    def test_exact_exhaustion_cutoff_and_corruption(self):
        mover = r.duel.Policy('bounce',lambda b,v,d: 15 if v.trail[-1]==16 else 16)
        args = (line(16),(1,16,14),mover,'tiny')
        exact = r.check(r.search(*args),*args)
        self.assertEqual(exact['status'],'unreachable')
        self.assertGreater(exact['merged'],0)
        self.assertGreater(exact['timeouts'],0)
        for limit in (0,2,exact['edges']-1,exact['edges']):
            proof = r.search(*args,limit)
            result = r.check(proof,*args,limit=limit)
            self.assertEqual(result['edges'],limit)
            self.assertEqual(result['status'],'unknown' if limit<exact['edges'] else 'unreachable')
        proof['nodes'][0][3].clear()
        with self.assertRaises(ValueError):
            r.check(proof,*args)

    def test_last_tick_meet_before_timeout(self):
        mover = r.duel.Policy('bounce',lambda b,v,d: 14 if v.trail[-1]==13 else 13)
        args = (line(15),(1,13,15),mover,'tiny')
        result = r.check(r.search(*args),*args)
        self.assertEqual((result['turns'],result['terminal']),(12,'meet'))
