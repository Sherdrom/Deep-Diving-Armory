"""Synthetic checks, no training or evaluation games."""
import unittest
from unittest.mock import patch

from harness import recenter as r


class Recenter(unittest.TestCase):
    def test_nine_way_tie(self):
        for scores in ([0,3,3,1,0,3,3,2,1],[1,1,0,0,0,2,3,3,2],[0]*9):
            w = r.winner(scores[:5])
            t = r.winner([scores[w],*scores[5:]])
            self.assertEqual(r.winner(scores),w if t==0 else t+4)

    def test_flat_proposals_share_prefix_and_never_shift(self):
        def item(i):
            m = r.f.descriptor([i]*7)
            return dict(seed=1,key=r.sha(m),model=m,games=[[0,[]]])
        def fake_game(b,start,foe,w,stream):
            return (0,[])
        def vectors(i):
            return [[x]*7 for x in [i,-i,i+1,-i-1]]
        plan = dict(source=dict(dev={}),paired=[dict(seed=1,deltas=[vectors(1),vectors(5)])])
        run = dict(rows=[item(i) for i in [0,1,-1,2,-2,7,-3,8,-4]],lines=list(range(9)),T=3,W=3,source='a')
        with patch.object(r,'slots',return_value=[(None,None,None,'s')]), \
             patch.object(r.f.a.gen,'game',side_effect=fake_game) as played:
            data,versions,_,_=r.training(plan,{}, {1:run})
        self.assertEqual(played.call_count,4)
        self.assertEqual([r.json.loads(line)['model']['weights'] for line in data.splitlines()],vectors(5))
        rec=versions['seeds']['1']
        self.assertEqual(rec['T'][:5],rec['F'][:5])
        self.assertEqual(rec['picks']['F'],0)

    def test_aliases_and_stop(self):
        def entry(i):
            m = r.f.descriptor([i]*7)
            return dict(key=r.sha(m),model=m)
        seeds = {str(s):dict(models=dict(T=entry(1),F=entry(1),W=entry(0))) for s in r.f.SEEDS}
        grid,actors = r.roster(dict(seeds=seeds))
        self.assertFalse(grid['test'])
        self.assertEqual((len(actors),len(grid['refs'])),(2,12))
        seeds['55003']['models']['F']=entry(2)
        self.assertTrue(r.roster(dict(seeds=seeds))[0]['test'])
        seeds['55001']['models']['W']['key']='bad'
        with self.assertRaises(ValueError):
            r.roster(dict(seeds=seeds))

    def test_no_compensating_for_failed_gates(self):
        self.assertTrue(r.decide([1]*32,[8]*4,0)['support'])
        self.assertFalse(r.decide([1]*32,[16,16,0,0],1)['support'])
        self.assertFalse(r.decide([1]*32,[8]*4,-1)['support'])
        self.assertFalse(r.decide([0]*32,[1,1,1,-3],1)['support'])
