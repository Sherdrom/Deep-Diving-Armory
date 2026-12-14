"""Synthetic observations only. No archived test outcomes or policy games."""
from fractions import Fraction
import unittest

from harness import deviation as h


class SingleDeviation(unittest.TestCase):
    def setUp(self):
        self.board = h.d.a.sg.board(5,[(1,2),(1,3),(2,4),(3,4),(4,5)])
        self.v = h.duel.observe(self.board,(1,),5,5)
        self.draws = []
        def default(board,v,draw):
            self.draws.append(draw)
            return v.legal[0]
        self.parent = h.duel.Policy('test',default)
        self.key = h.features(self.board,self.v,2,3)

    def test_private_and_visible(self):
        self.assertIsNone(self.v.visible)
        self.assertEqual(self.key,(0,0,0,0,0))
        # Adjacent visible node 2 creates a swap threat for move 2.
        visible = h.duel.observe(self.board,(3,1),2,5)
        self.assertEqual(h.features(self.board,visible,2,3),(1,0,-1,0,1))

    def test_strict_threshold_one_and_reset(self):
        weak,event = h.once(self.parent,{self.key:Fraction(1,10)})
        self.assertEqual(weak.choose(self.board,self.v,0.1),2)
        self.assertFalse(event)
        table = {self.key:Fraction(1,9)}
        for _ in range(2):
            p,event = h.once(self.parent,table)
            self.assertEqual(p.choose(self.board,self.v,0.2),3)
            next_view = h.duel.observe(self.board,(1,3),5,5)
            self.assertEqual(p.choose(self.board,next_view,0.3),1)
            self.assertEqual(event[:3],[1,2,3])
        self.assertEqual(self.draws,[0.1,0.2,0.3,0.2,0.3])

    def test_forced_turn_draw_and_new_trail(self):
        p,event = h.once(self.parent,force=(2,4))
        views = [h.duel.observe(self.board,trail,5,5) for trail in ((1,),(1,2),(1,2,4))]
        self.assertEqual([p.choose(self.board,v,i/10) for i,v in enumerate(views)],[2,4,2])
        self.assertEqual(self.draws,[0,0.1,0.2])
        self.assertEqual(event[:3],[2,1,4])
        with self.assertRaises(ValueError):
            h.once(self.parent,force=(1,5))[0].choose(self.board,self.v,0)

    def test_prefix_and_simultaneous_seat(self):
        base = (0,[[5,1],[4,2],[3,1]])
        other = (1,[[5,1],[4,2],[3,4]])
        event = [2,1,4,[]]
        h.check_pair(base,other,event)
        for altered in ([[5,1],[4,2],[5,4]],[[5,1],[4,3],[3,4]]):
            with self.assertRaises(ValueError):
                h.check_pair(base,(1,altered),event)
        with self.assertRaises(ValueError):
            h.check_pair(base,other,[])

    def test_shrinkage_and_corruption(self):
        model = dict(params=[[list(self.key),3,1]])
        stored = dict(key=h.digest(h.encode(model)),model=model)
        self.assertEqual(h.decode(stored,model)[self.key],Fraction(1,5))
        stored['key'] = 'bad'
        with self.assertRaises(ValueError):
            h.decode(stored,model)

    def test_primary_comparison_only(self):
        base = [0,[[5,1],[4,2]]]
        win = [-1,[[5,1],[4,3]]]
        rows = [dict(j=j,role=role,event=[1],games=[base,win,win]) for j in range(32)
                for _ in range(2) for role in h.d.a.ROLES]
        result = h.assess(rows)
        self.assertTrue(result['effective'])
        self.assertEqual(result['intervals'],dict(incumbent=[1,1],seventh=[0,0]))
        for r in rows:
            if r['role']=='history':
                r['games'][2] = [1,[[5,1],[4,3]]]
        result = h.assess(rows)
        self.assertTrue(result['gates']['lower'])
        self.assertFalse(result['gates']['history'])
        self.assertFalse(result['effective'])
