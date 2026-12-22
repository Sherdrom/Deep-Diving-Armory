"""Fast tests do not open any experimental game or mutate a seal."""
from types import SimpleNamespace
import unittest

import numpy as np

from combat_main import validation_plan
from domain_arena import apply_domain, verify_samples, gate, TRAIN
from domain_plan import native_schedule, training, evaluation, STEPS, REPS
from domain_score import check_starts, verdict, summarize
from domain_native import identity, safe
from domain_review import verdict_for_side


class DomainTest(unittest.TestCase):
    def test_instance_local(self):
        source = np.ones((2,3,5))
        e = SimpleNamespace(speed=source, hit_chance=.4, t=0, **{
            k:np.zeros(1) for k in 'core entry actor_id roles has_thermal locked fire breach water'.split()})
        apply_domain(e,'fastLight')
        np.testing.assert_equal(e.speed, source*1.1)
        np.testing.assert_equal(source, np.ones((2,3,5)))
        self.assertAlmostEqual(e.hit_chance,.4*.88)
        e.t = 1
        with self.assertRaises(ValueError):
            apply_domain(e,'fastLight')

    def test_balanced_draws(self):
        jobs = training(validation_plan()['trainingLayouts'])
        self.assertEqual(len(jobs), STEPS)
        for step in jobs:
            for s in (0,1):
                self.assertCountEqual([j['domain'] for j in step if j['arm']=='randomized' and j['side']==s],TRAIN)
            for a,b in zip(step[::2],step[1::2]):
                self.assertEqual(dict(a,domain=b['domain'],arm=b['arm']),b)
        self.assertEqual(len({j['seed'] for j in evaluation()}),6*REPS)
        with self.assertRaises(ValueError):
            check_starts({1:'x',2:'x'},[])
        with self.assertRaises(ValueError):
            check_starts({1:'old'},['old'])

    def test_sample_law(self):
        x = np.zeros((2,15))
        x[:,[0,1,9,13]] = 1
        p = gate.probability(x, gate.INITIAL)
        actor,t = np.array([193,229]),np.array([5,10],np.uint64)
        y = gate.uniform(actor,t)<p
        d = dict(x=x,y=y,p=p,actor=actor,tick=t,value=np.ones(2))
        stats = dict(choices=2,early=int(y.sum()))
        np.testing.assert_allclose(verify_samples(d,gate.INITIAL,stats),x.T@(y-p))
        with self.assertRaises(ValueError):
            verify_samples(dict(d,p=p+.0001),gate.INITIAL,stats)

    def test_shared_groups(self):
        cfg = dict(evaluation=evaluation(), repeats=REPS, bootstrapSeed=341, replicates=200)
        rows = []
        for spec in cfg['evaluation']:
            s,d = spec['side'],spec['domain']
            from domain_arena import DOMAINS
            speed,hit = DOMAINS[d]
            h = str(spec['seed'])
            a = dict(speed=[speed]*2,baseSpeed=[1.]*2,hit=.4*hit,baseHit=.4,after=h if speed==1 else 'scaled')
            # Opposite effects in the two roles cancel for every seed.
            win = (spec['arm']=='randomized') != bool(s)
            games = [dict(game=i,firstRemnant=None,alive0=int(win != bool(s)),alive1=int(win == bool(s)),
                          outcome=1 if win else -1,seconds=10.,sight=1.) for i in range(24)]
            rows.append(dict(spec, opening=h, applied=a, weights=[],games=games,stats=dict(choices=0)))
        result = summarize(cfg,rows,dict(anchor=[],plain=[],randomized=[]),[])
        g = result['groups']['randomized-plain']['held/all/all/both']
        self.assertEqual(g['ci95']['wins'],[0.,0.])
        self.assertEqual(g['candidate']['seconds'],10.)
        self.assertEqual(g['candidate']['games'],6*REPS*2*2*24)
        self.assertFalse(verdict(result['groups'])['passed'])

    def test_both_eliminated(self):
        for alive0, alive1, outcome in ((0,0,1), (0,1,-1), (3,0,1), (2,1,0)):
            self.assertEqual(verdict_for_side(alive0,alive1,0),outcome)
            self.assertEqual(verdict_for_side(alive0,alive1,1),-outcome)

    def test_native_pairs(self):
        jobs = native_schedule()
        for a,b in zip(jobs[::2],jobs[1::2]):
            s,arm = identity(a)
            self.assertNotEqual(arm,identity(b)[1])
            self.assertEqual(dict(a,**{f'team{s}Combat':identity(b)[1]}),b)
            self.assertEqual(a[f'team{1-s}Combat'],f't{1-s}_cmb')
        with self.assertRaises(ValueError):
            safe({'neural0':dict(intentIllegal=1,sameFrameSafetyYield=0)})
