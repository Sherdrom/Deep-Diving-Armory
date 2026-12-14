from collections import Counter
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from harness import leaf_value as v


class LeafTests(TestCase):
    def setUp(self):
        self.b = v.a.sg.board(8,[(i,i+1) for i in range(1,8)])
        self.theta = [0.]*4
        self.base = v.a.duel.Policy('test',lambda b,view,u:view.legal[int(u*len(view.legal))])

    def view(self,s,r,goal=7,t=1):
        return v.a.duel.observe(self.b,(s,)*t,r,goal)

    def test_hidden_projection_and_gate(self):
        x,y = [self.view(2,r,t=2) for r in (5,8)]
        self.assertEqual(x,y)
        self.assertEqual(v.features(self.b,x),(11,5,2,0,0,0,0,0,0))
        self.assertEqual(v.features(self.b,self.view(2,4)),(12,5,2,0,1,3,2,2,-2))
        actor = v.planner(self.base,self.theta,'QV',{},Counter())
        self.assertEqual(actor.choose(self.b,x,.6),3)

    def test_zero_and_constant(self):
        model = dict(mean=[0]*9,sd=[1]*9,beta=[0]*9,K=.375,intercept=.375)
        for t in (1,10,11,12):
            for s,r in [(2,4),(4,3),(3,2),(6,5)]:
                view = self.view(s,r,t=t)
                raw = v.q.values(self.b,view,self.theta,2,Counter())
                self.assertEqual(v.values(self.b,view,self.theta,lambda b,w:0.,Counter()),raw)
                for draw in (.2,.85):
                    def choose(tag,k):
                        return v.planner(self.base,self.theta,tag,dict(model,intercept=k),Counter()).choose(
                            self.b,view,draw)
                    self.assertEqual(choose('QV',.375),choose('QK',.375))
                    self.assertEqual(choose('QV',0.),choose('Q2',0.))

    def test_hidden_cut_and_second_ply(self):
        seen = []
        def leaf(b,view):
            seen.append((len(view.trail),view.visible))
            return .4
        counts = Counter()
        v.values(self.b,self.view(2,4),self.theta,leaf,counts)
        self.assertIn((2,None),seen)
        self.assertTrue(all(t==3 or r is None for t,r in seen))
        self.assertEqual(counts['hidden_cut'],seen.count((2,None)))
        self.assertGreater(counts['depth_cut'],0)
        self.assertEqual(len(seen),counts['hidden_cut']+counts['depth_cut'])

    def test_timeout_and_exit_priority(self):
        def last(r,exit):
            return v.values(self.b,self.view(2,r,exit,12),self.theta,
                            lambda *args:self.fail('No timeout leaves'),Counter())
        self.assertEqual(last(3,2),[-.5,.5])  # swap
        self.assertEqual(last(4,3),[-.5,.5])  # meet
        self.assertEqual(last(4,7),[0.,.5])

    def test_weighted_fit_and_no_samples(self):
        rows = [dict(x=(x,)+(0,)*8,y=y,weight=w) for x,y,w in [(0,1,1.),(2,-1,.5),(2,-1,.5)]]
        model = v.fit(rows)
        self.assertEqual(model['mean'],[1]+[0]*8)
        self.assertEqual(model['sd'],[1]+[0]*8)
        self.assertEqual(model['K'],0)
        self.assertAlmostEqual(model['beta'][0],-1/1.01)
        self.assertEqual(v.predict(model,[8]*9),-1)
        with self.assertRaises(ValueError):
            v.fit([])

    def test_bad_source_and_reload(self):
        with self.assertRaises(ValueError):
            v.origin([])
        rows = [dict(x=(0,)*9,y=1,weight=1.)]
        saved = v.freeze(v.fit(rows),[],rows)
        self.assertEqual(v.reload_value(saved,saved['id'],[],rows)['K'],1.)
        for key in ('parent','training','samples','api'):
            bad = deepcopy(saved)
            bad['model'][key] = 'tampered'
            bad['id'] = v.sha(bad['model'])
            with self.assertRaises(ValueError):
                v.reload_value(bad,bad['id'],[],rows)
        saved['model']['value']['beta'][0] = 2.
        with self.assertRaises(ValueError):
            v.reload_value(saved,saved['id'],[],rows)

    def test_one_draw_no_real_branch(self):
        view = self.view(2,4)
        calls = []
        base = v.a.duel.Policy('test',lambda b,w,u:calls.append(u) or w.legal[0])
        with patch.object(v.a.duel,'play',side_effect=AssertionError),patch.object(
                v.a.gen,'game',side_effect=AssertionError):
            actor = v.planner(base,self.theta,'QK',dict(K=.2),Counter())
            self.assertIn(actor.choose(self.b,view,.7),view.legal)
        self.assertEqual(calls,[.7])
