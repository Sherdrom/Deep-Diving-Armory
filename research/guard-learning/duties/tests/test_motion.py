"""Round 63 invariants, using synthetic observations only."""
import json
from unittest import TestCase
from harness import motion as u


class MotionTests(TestCase):
    def setUp(self):
        self.b = u.a.sg.board(6,[(1,2),(1,3),(2,3),(3,4),(4,5),(5,6)])
        self.v = u.a.duel.observe(self.b,(1,),2,6)

    def test_label_only_after_projection(self):
        a = list(u.samples(self.b,6,[(2,1),(3,2)]))
        b = list(u.samples(self.b,6,[(2,1),(3,3)]))
        c = list(u.samples(self.b,6,[(2,1),(1,3)]))
        self.assertEqual(a,b)
        self.assertEqual(a,[(((0,4,2,1),(1,3,3,0)),1)])
        self.assertEqual(c,[(a[0][0],0)])

    def test_meet_swap_once_and_zero_uniform(self):
        # Runner 1->2 swaps with 2->1, 1->3 meets 2->3.
        for theta in (None,u.ZERO):
            self.assertEqual(u.risks(self.b,self.v,theta),[0.5,0.5])
        swap,meet = u.risks(self.b,self.v,[0,0,0,2])
        self.assertGreater(swap,meet)
        self.assertAlmostEqual(swap+meet,1)
        v = u.a.duel.observe(self.b,(1,),4,6)
        self.assertEqual(u.risks(self.b,v,None),[0,0.5])

    def test_invisible_has_neither_risk_nor_label(self):
        v = u.a.duel.observe(self.b,(1,),5,6)
        self.assertEqual(u.risks(self.b,v,u.ZERO),[0,0])
        self.assertEqual(list(u.samples(self.b,6,[(5,1),(4,2)])),[])

    def test_direction_reload_and_finiteness(self):
        x = u.features(self.b,self.v)
        model = u.fit([(x,0)]*3+[(x,1)])
        self.assertEqual(len(model['objective']),81)
        self.assertLess(model['objective'][-1],model['objective'][0])
        self.assertGreater(u.probabilities(model['theta'],x)[0],0.5)
        self.assertEqual(model,json.loads(u.encode(model)))
        with self.assertRaises(ValueError):
            u.probabilities([0,0,float('nan'),0],x)

    def test_zero_preserves_tie_draw(self):
        for draw in (0,0.49,0.5,0.99):
            w = [0.0]*7
            left = u.r.policy(w).choose(self.b,self.v,draw)
            for theta in (None,[0,0,0,1]):
                self.assertEqual(left,u.policy(w,theta,0).choose(self.b,self.v,draw))

    def test_escape_constraint_then_smaller_scale(self):
        table = {k:dict(escape=e,net=n) for k,e,n in [('W',4,0),('L1',3,3),('L2',4,1),('L4',5,1)]}
        self.assertEqual(u.choose(table,'L'),2)
        table['W']['net'] = 1
        self.assertEqual(u.choose(table,'L'),0)

    def test_exit_capture_is_not_escape(self):
        pair = dict(goal=3,W=[1,[[2,1],[3,3]]],U=[1,[[2,1],[3,3]]],L=[0,[[2,1],[3,2]]])
        score = u.assess([pair])
        self.assertEqual((score['W']['escape'],score['W']['at_exit'],score['W']['other']),(0,1,0))
        self.assertEqual(score['LU'],dict(delta=1,diverted=1,changed=1))
