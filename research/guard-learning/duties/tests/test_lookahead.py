"""Synthetic public observations only. No games or fitting."""
from collections import Counter
from unittest import TestCase
from unittest.mock import patch
from harness import lookahead as x

ZERO = [0.0]*4


class LookaheadTests(TestCase):
    def setUp(self):
        self.b = x.a.sg.board(5,[(1,2),(1,3),(2,4),(3,4),(2,5)])
        self.v = x.a.duel.observe(self.b,(2,),3,5)
        self.path = x.a.sg.board(6,[(1,2),(2,3),(3,4),(4,5),(5,6)])

    def test_expected_then_max_and_one_step_horizon(self):
        # After (2,3)->(1,4), each side can go to 2 or 3. Max E is 1/2, E max would be 1.
        counts = Counter()
        self.assertEqual(x.values(self.b,self.v,ZERO,1,Counter())[0],0.5)
        self.assertEqual(x.values(self.b,self.v,ZERO,2,counts)[0],0.75)
        self.assertEqual(counts['root_pairs'],6)
        self.assertEqual(counts['continuations'],4)
        self.assertEqual(counts['future_pairs'],12)

    def test_last_turn_and_invisible_successor(self):
        v = x.a.duel.observe(self.b,(2,)*12,3,5)
        counts = Counter()
        self.assertEqual(x.values(self.b,v,ZERO,2,counts),x.values(self.b,v,ZERO,1,Counter()))
        self.assertEqual(counts['future_pairs'],0)
        # For 3->2, only runner 5->4 remains visible. 5->6 gets zero continuation.
        v = x.a.duel.observe(self.path,(3,),5,1)
        self.assertEqual(x.values(self.path,v,ZERO,2,Counter())[0],0.25)

    def test_swap_and_meet_take_priority_over_exit(self):
        swap = x.a.duel.observe(self.path,(2,),1,2)
        meet = x.a.duel.observe(self.path,(3,),1,2)
        for v in (swap,meet):
            counts = Counter()
            self.assertEqual(x.values(self.path,v,ZERO,2,counts),[1,-1])
            self.assertEqual(counts['continuations'],0)

    def test_only_visible_labels_and_public_features(self):
        trace = [(2,3),(1,4)]
        sample = list(x.samples(self.b,5,trace))
        self.assertEqual(sample,[(((1,2,2,0),(1,2,2,0)),1)])
        self.assertEqual(sample,list(x.samples(self.b,5,[(2,3),(5,4)])))
        self.assertEqual(list(x.samples(self.path,6,[(1,5),(2,4)])),[])
        self.assertEqual(x.features(self.path,x.a.duel.observe(self.path,(2,),1,2)),((1,0,2,1),))

    def test_same_draw_no_environment_or_hidden_call(self):
        calls = []
        def baseline(b,v,draw):
            calls.append(draw)
            return v.legal[-1]
        policy = x.planner(x.a.duel.Policy('stub',baseline),ZERO,2,Counter())
        hidden = x.a.duel.observe(self.path,(1,),5,6)
        with patch.object(x.a.duel,'play',side_effect=AssertionError), \
             patch.object(x.a.gen,'game',side_effect=AssertionError), \
             patch('random.Random.random',side_effect=AssertionError):
            self.assertEqual(policy.choose(self.path,hidden,0.2),2)
            self.assertEqual(policy.choose(self.b,self.v,0.7),4)
        self.assertEqual(calls,[0.2,0.7])

    def test_tolerance_and_legal_order(self):
        legal = (9,2,5)
        self.assertEqual(x.tie(legal,[1,1,1-5e-13],5,0.15),5)
        self.assertEqual(x.tie(legal,[1,1,1-2e-12],5,0.15),9)
        self.assertEqual(x.tie(legal,[1,1,0],5,0.5),2)

    def test_wrong_archive_or_receipt_rejected(self):
        with self.assertRaises(ValueError):
            x.origin([])
        src = dict(examples='samples',records='rows',A='baseline')
        model = dict(examples='samples',theta=ZERO,objective=[1]*81)
        good = x.freeze(model,src)
        self.assertEqual(x.reload_model(good,src,good['id']),ZERO)
        with self.assertRaises(ValueError):
            x.reload_model(good,dict(src,records='bad'),good['id'])
        with self.assertRaises(ValueError):
            x.reload_model(good,src,'wrong')
        with self.assertRaises(ValueError):
            x.planner(None,[0.0,0.0,0.0,float('nan')],2,Counter())
