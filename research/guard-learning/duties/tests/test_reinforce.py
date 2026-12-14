"""Synthetic Views, analytic gradients and toy terminal scores only."""
import json
from math import inf, log, nan
from unittest import TestCase
from unittest.mock import patch

from harness import reinforce as r


class ReinforceTests(TestCase):
    def setUp(self):
        self.b = r.a.sg.board(5,[(1,2),(1,3),(1,4),(2,3),(4,5)])
        self.views = [r.a.duel.View((3,1,2,1),self.b.links[1],4,i) for i in (None,2,3,4,5)]

    def test_every_integer_feature_including_swap(self):
        for v in self.views:
            x = r.features(self.b,v)
            for k in range(7):
                unit = [int(i==k) for i in range(7)]
                with patch.object(r.a.duel,'_best',lambda options,draw,cost:list(map(cost,options))):
                    self.assertEqual(r.a.rg.policy(unit).choose(self.b,v,0.3),[row[k] for row in x])
            for w in r.design(59001)['proposals']:
                for u in (0.0,0.5,0.999999):
                    self.assertEqual(r.policy([float(t) for t in w]).choose(self.b,v,u),
                                     r.a.rg.policy(w).choose(self.b,v,u))

    def test_zero_uniform_and_stream_boundaries(self):
        for v in self.views:
            for draw in (0,1/3,0.43,2/3,0.999999999999):
                events = []
                want = r.a.rg.policy([0]*7).choose(self.b,v,draw)
                self.assertEqual(r.policy([0.0]*7,events).choose(self.b,v,draw),want)
                self.assertEqual(v.legal[events[0]['i']],want)
                self.assertEqual(events[0]['p'],[1/3]*3)

    def test_log_gradient_by_central_difference(self):
        w = [0.2,-0.1,0.6,-0.7,0.5,0.9,-0.3]
        for v in self.views:
            x = r.features(self.b,v)
            for i in range(len(x)):
                grad = r.gradient(x,r.probabilities(w,x),i)
                for k in range(7):
                    def logp(e):
                        u = w.copy()
                        u[k] += e
                        return log(r.probabilities(u,x)[i])
                    self.assertAlmostEqual(grad[k],(logp(1e-6)-logp(-1e-6))/2e-6,places=7)

    def test_terminal_sign_full_episode_and_batch_scale(self):
        x = [[0]*7,[1]*7]
        events = [dict(x=x,p=[0.5,0.5],i=1)]*2
        for raw in (-1,0,1):
            term = r.contribution(raw,events)
            self.assertEqual(term,[raw]*7)
            w = r.update(r.ZERO,[term]+[r.ZERO]*31)
            self.assertEqual(w,[raw*0.25/32]*7)
            self.assertEqual(r.probabilities(w,x)[1]>0.5,raw==-1)
        with self.assertRaises(ValueError):
            r.update(r.ZERO,[r.ZERO]*31)

    def test_nonfinite_and_stability(self):
        for bad in (nan,inf,-inf):
            with self.assertRaises(ValueError):
                r.policy([bad]*7)
            with self.assertRaises(ValueError):
                r.update(r.ZERO,[[bad]*7]*32)
        self.assertEqual(r.probabilities([1000.0]*7,[[1]*7,[-1]*7]),[0.0,1.0])

    def test_frozen_float_and_corruption(self):
        m = dict(plan=r.PLAN,side=r.s.RUN,rules=r.a.duel.RULES,arm='G',weights=[0.0]*6+[1.23456789012345e-9])
        entry = json.loads(r.encode(dict(model=m,id=r.sha(m))))
        self.assertEqual(entry['model'],m)
        v = self.views[1]
        self.assertEqual(r.reload_player(entry).choose(self.b,v,0.42),r.policy(m['weights']).choose(self.b,v,0.42))
        entry['model']['weights'][6] = 0.0
        with self.assertRaises(ValueError):
            r.reload_player(entry)
        with self.assertRaises(ValueError):
            r.a.rg.policy(m['weights'])

    def test_gates_and_first_tie(self):
        self.assertEqual(r.h.r.winner([3,1,3,0]),0)
        g,f,z = dict(net=5,wins=8),dict(net=2,wins=8),dict(net=1,wins=2)
        self.assertTrue(all(r.gates([.001,.4],[1,1,1,0],g,f,z).values()))
        self.assertFalse(any(r.gates([0,.4],[1,1,0,0],dict(net=4,wins=7),f,z).values()))
