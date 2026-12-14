"""Synthetic evidence only, no game generation."""
import unittest

from harness import reward as t


class RewardTests(unittest.TestCase):
    def setUp(self):
        self.events = [dict(x=[[0]*7,[1]*7],p=[0.5,0.5],i=1)]*2

    def test_only_escape_and_fixed_denominator(self):
        terms = [t.win_term(q,self.events) for q in [-1,1]+[0]*30]
        self.assertEqual(terms[0],[-1]*7)
        self.assertEqual(terms[1:],[[0]*7]*31)
        self.assertEqual(t.r.update(t.r.ZERO,terms),[-1/128]*7)
        self.assertEqual(t.r.update([0.125]*7,[terms[1]]*32),[0.125]*7)

    def test_decomposition_and_corruption(self):
        row = dict(before=t.r.ZERO,after=[0]*7,stats={'G':{}},
                   games=[dict(G=[q,[]],events=self.events) for q in (-1,1,0)])
        result = t.decompose([row])['total']
        self.assertEqual(result['escape'],[-1/128]*7)
        self.assertEqual(result['caught'],[1/128]*7)
        row['after'][6] = 0.1
        with self.assertRaises(ValueError):
            t.decompose([row])

    def test_chosen_exit_is_not_always_escape(self):
        b = t.a.sg.board(4,[(1,2),(1,4),(2,3),(3,4)])
        data = t.adjacency(b,3,[1,[[4,2],[3,3]]])
        self.assertEqual(data,dict(steps=1,episodes=1,chosen=1,blocked=1))
        data = t.adjacency(b,3,[-1,[[4,2],[1,3]]])
        self.assertEqual(data,dict(steps=1,episodes=1,chosen=1,blocked=0))

    def test_s_uses_exact_g_and_no_w_substitution(self):
        m = dict(side=t.r.s.RUN,arm='G',plan=t.r.PLAN,rules=t.a.duel.RULES,seed=59001,
                 weights=[0.0]*7)
        entry = dict(model=m,id=t.sha(m))
        versions = {'G59001':entry}
        a,p = t.player(versions,'G59001')
        b,q = t.player(versions,'S59001')
        self.assertEqual(a,b)
        self.assertNotEqual(p.version,q.version)
        m['weights'][1] = 1.0
        with self.assertRaises(ValueError):
            t.player(versions,'S59001')

    def test_strict_escape_inclusive_net(self):
        self.assertTrue(all(t.gates([.001,.1],[1,1,1,-1],0).values()))
        self.assertFalse(any(t.gates([0,.1],[1,1,0,0],-1).values()))
