"""Targeted tests for the isolated adaptive league. No evaluation starts are played."""
import unittest
from copy import deepcopy

import numpy as np
import torch

import league_arena as arena
from league_plan import PROBE, make_plan, old_starts
from league_search import allocate, proposals, decide, select
from league_score import paired, verdict
from combat_main import MAIN_LAYOUTS
from endgame_plan import BASE_SHA


class LeagueTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = make_plan()
        cls.models = arena.policies()

    def test_splits(self):
        cfg = self.cfg
        self.assertEqual(cfg['baseline'], BASE_SHA)
        seen = set(old_starts()['seeds'])
        development = {(r[0],r[2]) for r in cfg['development']}
        self.assertEqual(9, len(development))
        for n in range(1,5):
            slots,_ = allocate(cfg,n, [] if n==1 else self.previous())
            self.assertEqual(len(slots), 6)
            self.assertTrue(set(arena.CORE) <= {r[2] for r in slots})
            for m,s,k,q in slots:
                self.assertNotIn(k, ('reserve',))
                self.assertNotIn(m, MAIN_LAYOUTS)
                if q=='core':
                    self.assertNotIn((m,k), development)
        seeds = sum(cfg['trainSeeds'], []) + [r[1] for r in cfg['development']] + [r[2] for r in cfg['evaluation']]
        self.assertEqual(57,len(set(seeds)))
        self.assertFalse((seen|{PROBE}) & set(seeds))

    def previous(self):
        return [dict(seed=i, side=s, layout=self.cfg['train'][i], opponent=arena.CORE[i%3],
                     games=[dict(outcome=v)]*24) for i,v in enumerate([1,0,-1,1,-1,1]) for s in (0,1)]

    def test_feedback_changes_target_and_proposal(self):
        previous = self.previous()
        first, weak = allocate(self.cfg, 2, previous)
        self.assertEqual([2,4],[x['index'] for x in weak[:2]])
        self.assertEqual(first[3][2],'snap1')
        for r in previous:
            if r['seed'] == 2:
                r['games'] = [dict(outcome=1)]*24
        second, other = allocate(self.cfg, 2, previous)
        self.assertNotEqual(first[-2:],second[-2:])
        model = self.models['base']
        a,_ = proposals(model,model,2,weak)
        b,_ = proposals(model,model,2,other)
        self.assertNotEqual(a,b)
        x = a['plus']
        for n in range(2,5):
            x = proposals(model,x,n,other)[0]['plus']
        gate = x['combat'].pop('movementIntent')
        self.assertLessEqual(np.max(np.abs(np.subtract(gate['weights'],
                    model['combat']['movementIntent']['weights']))),1.50001)
        self.assertEqual(x,self.models['g78'])

    def test_routing_and_isolation(self):
        for k,model in self.models.items():
            left, right = [arena.mount(model,s,2) for s in (0,1)]
            self.assertIsNone(right.command)
            self.assertIsNotNone(left.command)
            self.assertNotEqual(left.memory.data_ptr(),right.memory.data_ptr())
            left.gate.age[0] = 4
            self.assertEqual(right.gate.age[0],0)
            for a,b in [(left.space,right.space),(left.combat,right.combat)]:
                self.assertTrue(all(not x.requires_grad and torch.equal(x,y) and x.data_ptr()!=y.data_ptr()
                                    for x,y in zip(a.parameters(),b.parameters(),strict=True)))
            self.assertEqual(left.gate.mode,dict(base='learned',pressure='learned',g78='original',
                                                 archive42='original',reserve='fixed')[k])
        self.assertEqual(len({v['space'] for k,v in self.cfg['weights'].items() if k in arena.TEST}),3)

    def test_backtest_rejection(self):
        old = {k:dict(wins=30,losses=30) for k in ['all',*arena.CORE]}
        new = deepcopy(old)
        new['all']['wins'] += 2
        scores = dict(plus=dict(value=5),parent=dict(value=4))
        self.assertTrue(decide(scores,'plus',old,old,new)['promote'])
        new['g78']['wins'] -= 4
        self.assertFalse(decide(scores,'plus',old,old,new)['promote'])
        self.assertTrue(select('base',[dict(snapshot='snap1',development=new)])['diagnostic'])
        self.assertEqual('snap2',select('snap2',[])['selected'])

    def test_strict_margins(self):
        keys = ['%s/all/all/both'%b for b in (0,1)] + [f'all/{k}/all/both' for k in arena.TEST]
        keys += [f'all/all/{m}/both' for m in MAIN_LAYOUTS]
        groups = {k:dict(baseline=dict(wins=1),candidate=dict(wins=2)) for k in keys}
        groups['all/all/all/both'] = dict(ci95=dict(wins=[-1.,3.]))
        self.assertTrue(verdict(groups)['passed'])
        for k in keys:
            groups[k]['candidate']['wins'] = 1
            self.assertFalse(verdict(groups)['passed'])
            groups[k]['candidate']['wins'] = 2

    def test_joint_resampling_and_units(self):
        a = np.zeros((2,1,4,7))
        a[:,:,:,1],a[:,:,:,3] = 12,1200
        a[1,0,0] = [3,9,0,1080,0,0,0]
        r = paired(a,np.ones((2,4)))
        self.assertEqual((r['baseline']['seconds'],r['candidate']['seconds']),(100,97.5))
        self.assertEqual(r['ci95']['wins'],[6.25]*2)
        self.assertEqual(r['delta']['seconds'],-2.5)
