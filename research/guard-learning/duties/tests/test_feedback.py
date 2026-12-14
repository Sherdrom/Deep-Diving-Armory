"""Control and weighting checks on synthetic records only."""
import unittest
from unittest.mock import patch
from harness import feedback as f


class Feedback(unittest.TestCase):
    def test_permuted_ties_never_see_raw(self):
        assigned,pick = f.assign([-20,2,9,9,0],[2,3,0,4,1])
        self.assertEqual(assigned,[9,9,-20,0,2])
        self.assertEqual(pick,0)
        self.assertEqual(f.assign([10,0,1,2,3],[3,4,0,1,2])[1],2)
        with self.assertRaises(ValueError):
            f.assign([0]*5,[0]*5)

    def test_no_raw_reselection_or_rerunning_centers(self):
        def batch(permutation):
            return dict(deltas=[[i]*7 for i in (1,-1,2,-2)],permutation=permutation)
        # T selects positive weights. P assigns that reward to -1, then to -2.
        designs = [dict(seed=i,batches=[batch([0,2,1,3,4]),batch([0,1,3,2,4])]) for i in range(4)]
        def result(b,start,foe,w,stream):
            return (-1 if w>0 else 1,[])
        with patch.object(f,'cases',return_value=[(None,None,None)]*32), \
             patch.object(f,'policy',side_effect=lambda m:m['weights'][0]), \
             patch.object(f.a.gen,'game',side_effect=result) as play:
            logs,search,final,_ = f.train({},designs,{})
        self.assertEqual(play.call_count,4*7*32)
        self.assertEqual(len(logs.splitlines()),4*7)
        for i in range(4):
            t,p = [search[k+str(i)] for k in f.ARMS]
            self.assertEqual(t[0]['refs'],p[0]['refs'])
            self.assertEqual(p[1]['refs'][0],p[0]['refs'][p[0]['pick']])
            self.assertEqual(final['versions']['P'+str(i)]['receipt']['model']['weights'],[-2]*7)

    def test_zero_uses_original_draw(self):
        board = f.a.sg.board(4,[(1,2),(1,3),(1,4)])
        actor = f.policy(f.descriptor(f.ZERO))
        for other in (2,3,4):
            v = f.duel.observe(board,(1,),other,4)
            for draw in (0,0.2,1/3,0.5,2/3,0.99999):
                self.assertEqual(actor.choose(board,v,draw),v.legal[int(draw*3)])

    def test_training_excludes_history(self):
        with self.assertRaises(ValueError):
            list(f.cases({},dict(active=None,fixed=None,history=None)))

    def assess(self,count):
        # All P models alias Z, multiple T models also share content.
        refs = dict(Z=0,I=1)
        for i,seed in enumerate(f.SEEDS):
            refs['P'+str(seed)] = 0
            refs['T'+str(seed)] = int(i<count)
        rows = [dict(games=[(0,[]),(-1,[])],family=fam,role=role)
                for fam in f.a.sg.FAMILIES for _ in range(32) for role in f.a.ROLES]
        return f.assess(dict(refs=refs),rows)

    def test_graph_weight_and_seed_gate(self):
        self.assertEqual(self.assess(3)['interval'],[0.75,0.75])
        self.assertTrue(self.assess(3)['transfer'])
        self.assertFalse(self.assess(2)['transfer'])
        self.assertFalse(self.assess(0)['gates']['lower'])
