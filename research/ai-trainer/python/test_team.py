from types import SimpleNamespace
import unittest

import numpy as np
import torch

from team_plan import plan, HEADS
from team_report import verdict
from team_rollout import dispatch_options, distribution, rosters, valid_space, TeamArena
from team_train import credit, targets, weights, constrain, policy, select


def arena():
    shape = (2,1,5)
    e = SimpleNamespace(t=8,dt=.25,b=1,n=3,until=np.zeros(shape),watch=np.full(shape,-1),
                        goal=np.zeros(shape,int),at=np.zeros(shape,int),roles=np.zeros((2,5),int),
                        linked=np.ones((*shape,5),bool),in_contact=np.zeros(shape,bool),
                        order_ready=np.zeros(shape),visual=np.full(shape,-1),last_seen_t=np.full(shape,-1.),
                        live=np.ones(1,bool),awake=np.ones(shape,bool),next_command=np.zeros(1),
                        clue=np.full((2,1),-1),core=np.zeros(1,int),retry=np.zeros((*shape,3)),
                        final_t=np.zeros(shape),map=SimpleNamespace(centers=np.array([[0.,0.],[1.,0.],[2.,0.]])))
    e.patrol_due = lambda s:e.live[:,None] & (e.until[s]<=2.) & ~e.in_contact[s]
    e._pick_dry_choke = lambda b,t,c,h:2
    return e


class TeamTests(unittest.TestCase):
    def test_no_cross_team_replacement(self):
        original = tuple(object() for _ in HEADS)
        updated = tuple(object() for _ in HEADS)
        for side in (0,1):
            cmd,g2,combat = rosters(original,updated,side)
            self.assertIs(cmd,original[0] if side else updated[0])
            for k,pair in enumerate((g2,combat),1):
                self.assertIs(pair[side],updated[k])
                self.assertIs(pair[1-side],original[k])
        with self.assertRaises(ValueError):
            rosters(original,updated,None)

    def test_wait_is_valid_and_direct_sighting_forces_converge(self):
        e = arena()
        options,forced = dispatch_options(e,[1])
        self.assertEqual(forced,0)
        self.assertEqual(options[0][0][0],())
        self.assertTrue(options[0][1][0])
        e.last_seen_t[0,0,0] = 2.
        self.assertEqual(dispatch_options(e,[1]),({},1))

    def test_expired_orders_have_cooldown_before_dispatch(self):
        e = arena()
        e.until[0,0,1:] = [1.,2.,3.,4.]
        self.assertFalse(dispatch_options(e,[1])[0])
        e.until[0,0,1] = 0.
        e.order_ready[0,0,1] = 2.1
        self.assertFalse(dispatch_options(e,[1])[0])
        e.order_ready[0,0,1] = 1.99
        self.assertTrue(dispatch_options(e,[1])[0])

    def test_no_command_sample_if_all_directives_equivalent(self):
        e = arena()
        e.retry[0,:,:,:] = 5.
        self.assertFalse(dispatch_options(e,[1])[0])
        e.retry.fill(0.)
        e.in_contact[0,0,:] = True
        self.assertFalse(dispatch_options(e,[1])[0])

    def test_space_requires_current_post_dispatch_mask(self):
        e = arena()
        task = np.ones(5,int)
        valid = np.ones((5,3),bool)
        self.assertTrue(valid_space(e,0,task,valid).all())
        e.until[0,0,0] = 12.
        e.retry[0,0,1,1] = 3.
        e.goal[0,0,2] = 1
        e.at[0,0,3] = 1
        valid[4,1:] = False
        self.assertFalse(valid_space(e,0,task,valid).any())
        self.assertTrue(valid_space(e,1,task,valid)[:4].all())

    def test_arrival_means_actual_room_and_slot(self):
        e = arena()
        from collections import Counter
        e.used = Counter()
        e.learner = 0
        e.follow = np.ones(5,int)
        e.point = np.ones(5,int)
        e.altered = np.ones(5,bool)
        e.at[0,0] = [0,0,1,1,1]
        e.at_slot = np.zeros((2,1,5),int)
        e.at_slot[0,0,3:] = 1
        TeamArena.arrived(e,np.array([0,0,0,0,1]))
        self.assertEqual(e.used['changedReached'],1)
        self.assertEqual(e.follow.tolist(),[1,1,1,-1,1])

    def test_head_credit_separates_horizons_and_terminal(self):
        y = torch.tensor([[1.0],[.9],[.8],[.7]])
        v = torch.tensor([[.2],[.1],[.4],[100.]])
        end = torch.tensor([3])
        t = b = torch.tensor([0])
        self.assertNotEqual(float(credit(y,v,end,t,b,1)),float(credit(y,v,end,t,b,2)))
        self.assertAlmostEqual(float(credit(y,v,end,t,b,3)),.8,places=6)
        self.assertAlmostEqual(float(credit(y,v,end,t,b,36)),.8,places=6)

    def test_value_not_dependent_on_padding(self):
        state = torch.zeros(4,3,18)
        state[3,:,12] = 1
        end = torch.tensor([2,2,2])
        y = targets(state,end,torch.tensor([1,0,-1]))
        self.assertEqual(float(y[0,1]),0)
        self.assertTrue(y[0,0]>y[0,1]>y[0,2])
        with self.assertRaises(ValueError):
            weights('command',torch.tensor([True,False]))
        w = weights('space',torch.tensor([True,False,True]))
        self.assertEqual(float(w[1]),.5)

    def test_actor_limits_hold_collapse_and_uses_valid_support(self):
        anchor = torch.nn.Linear(32,6)
        h = torch.zeros(10,32)
        mask = torch.ones(10,6,dtype=torch.bool)
        mask[:,5] = False
        from copy import deepcopy
        net = deepcopy(anchor)
        with torch.no_grad():
            net.bias[0] -= .8
        constrain('combat',net,anchor,h,mask)
        a,b = [policy('combat',m,h,mask) for m in (net,anchor)]
        self.assertTrue(a[:,0].mean()>=.8*b[:,0].mean())
        self.assertTrue(.5*(a-b).abs().sum(1).mean()<=.04)
        self.assertFalse(a[:,5].any())
        self.assertAlmostEqual(distribution(np.array([[3.,3.]]),.12)[0,0],.5)

    def test_selection_and_strict_two_batch_rule(self):
        self.assertEqual(select({3:dict(wins=6,timeouts=3),6:dict(wins=6,timeouts=4),
                                 9:dict(wins=6,timeouts=3)}),3)
        g = {f'{b}/all/both':dict(baseline=dict(wins=20),candidate=dict(wins=n))
             for b,n in enumerate((40,20))}
        g['all/all/both'] = dict(ci95=dict(wins=[1.,2.]))
        self.assertEqual(verdict(g),(False,True))
        g['1/all/both']['candidate']['wins'] += 1
        g['all/all/both']['ci95']['wins'][0] = 0.
        self.assertEqual(verdict(g),(True,False))
