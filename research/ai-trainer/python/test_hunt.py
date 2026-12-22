"""Standalone invariants. No holdout or dedicated server."""
import unittest
from unittest.mock import patch
import numpy as np
import torch
from selfplay_env import g2_local_features
import selfplay_train as st
from hunt_arena import HuntArena, branch_pairs, initial, legal_choices, model, network
from hunt_plan import schedule, transfer
from hunt_score import utility, paired


class HunterTests(unittest.TestCase):
    def test_counterfactual_g1(self):
        raw = initial()
        rng = np.random.default_rng(80)
        for weights in [raw['layers']['score'][0][:-1], rng.normal(size=32).tolist()]:
            net = network(model(raw,weights))
            x = rng.random((6,7,18),dtype=np.float32)
            x[:,:,8:11] = 0
            x[:,0,8],x[:,1,9],x[:,2,10] = 1,1,1
            scene = rng.random((6,16),dtype=np.float32)
            extra = rng.random((6,13),dtype=np.float32)
            mask = np.ones((6,7),bool)
            mask[:,:2] = False
            adj = torch.ones(7,7)/7
            state = torch.from_numpy(rng.normal(size=(6,64)).astype('f'))
            def observe(value):
                x[:,:,17] = scene[:,14] = value
                obs = (x,scene,extra,mask)
                layers = {}
                def hook(name):
                    def save(mod,args,result):
                        layers[name] = result.detach().clone()
                    return save
                handles = [m.register_forward_hook(hook(n)) for n,m in net.named_children()]
                a,b,c,d = st.tensors(obs,'cpu')
                out = net(a,adj,b,c,state)
                for h in handles:
                    h.remove()
                from types import SimpleNamespace
                env = SimpleNamespace(own1=np.zeros((6,7)),peer1=np.zeros((6,7)),n1=3,t=5,dt=.25,tier=7,
                                      actor_id=np.arange(12).reshape(2,2,3))
                picks = st.patrol_decide(env,1,out.scores,a,b,d)
                g2 = g2_local_features(obs,np.array([2]*6))
                return [*layers.values(),*out,picks],g2
            a,p = observe(0.)
            b,q = observe(1.)
            self.assertTrue(all(torch.equal(u,v) for u,v in zip(a,b,strict=True)))
            self.assertTrue((p[2][:,7]!=q[2][:,7]).all())
            self.assertTrue((p[4][:,5]!=q[4][:,5]).all())

    def test_capture_before_sight_reset(self):
        e = object.__new__(HuntArena)
        e.route = np.ones((1,3),bool)
        e.goal = np.array([[[0,0,0]],[[3,4,3]]])
        e.at = e.goal.copy()
        e.dest = np.array([[3,3,3]])
        e.escape_until = np.zeros_like(e.goal)
        e.escape_until[1,0,2] = 4
        e.old_at = np.zeros_like(e.dest)
        e.in_contact = np.zeros_like(e.goal,bool)
        with patch.object(st.PolicyArena,'_advance_units'):
            e._advance_units(1,1.)
        e.in_contact[1] = True
        e.goal[1] = -1
        np.testing.assert_equal(e.crossed,[[True,False,False]])

    def test_wait_forced_keep(self):
        x = np.array([[0,0],[1,0],[0,0],[1,0]],bool)
        keep = np.array([[0,0],[0,0],[0,1],[0,1]],bool)
        np.testing.assert_equal(legal_choices(x,keep)[1],[False,False,False,True])

    def test_nonfollowing(self):
        room = np.array([[1,2,3,4,5]])
        origin = np.array([[0,1,0,2,3]])
        active = np.ones_like(room,bool)
        met = branch_pairs(room,origin,np.array([[5,6,7,-100,-100]]),active,8)
        self.assertFalse(met[0,0])
        self.assertTrue(met[0,1])
        self.assertFalse(met[0,2])

    def test_schedule(self):
        self.assertEqual(len({j['seed'] for step in schedule() for j in step}),32)
        for step in schedule():
            self.assertEqual(sum(j['domain']=='standard' for j in step),12)
            for i in range(0,len(step),4):
                for k in (0,1):
                    self.assertEqual(dict(step[i+k],arm='hunt'),step[i+k+2])
        for a,b in zip(transfer()[::2],transfer()[1::2],strict=True):
            self.assertEqual(dict(a,team1G1=b['team1G1']),b)

    def test_no_distance_or_sacrifice_reward(self):
        g = dict(outcome=-1,lowAttack=0,freeFavored=None,search=1,routeReacquire=1,jointSight=1)
        self.assertLess(utility(g,'hunt'),-1)
        self.assertEqual(utility(g,'hunt'),utility(dict(g,jointSight=None,split=50),'hunt'))
        self.assertLess(utility(dict(g,outcome=0,lowAttack=5),'hunt'),
                        utility(dict(g,outcome=1,search=None,routeReacquire=None,jointSight=None),'hunt'))

    def test_pairing(self):
        from hunt_score import COUNTS
        panel = np.ones((2,4,len(COUNTS)))
        v = paired(panel,np.ones((10,4)))
        self.assertEqual(v['ci95']['wins'],[0,0])
        self.assertEqual(v['delta']['freeConversion'],0.)
