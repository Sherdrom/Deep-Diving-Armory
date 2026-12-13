from dataclasses import fields
from unittest import TestCase
from unittest.mock import patch

from harness.action_replay import HORIZONS, NoCounterfactual, Replay, Verdict, playback
from harness.action_rollout import assemble
from harness.patrol_env import Clock, PatrolEnv, SOURCE, topology


class PatrolTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.paths = topology('deep_close_combat_4')

    def make(self, clock, cutoff=10):
        return PatrolEnv(self.paths, dict(h0=158,h1=158), lambda *_: clock, seed=3, cutoff=cutoff)

    def test_atomic_mask_and_personal_feedback(self):
        env = self.make(Clock(0,1,1,0),3)
        initial = env.views()
        self.assertEqual([f.name for f in fields(initial['h0'])], ['origin','legal','previous'])
        for action in [dict(h0=115), dict(h0=115,h1=153), dict(h0=158,h1=115),
                       dict(h0=115,h1=179,h2=381), dict(h0=115,h1=179.)]:
            with self.assertRaises(ValueError):
                env.step(action)
            self.assertEqual((env.events, env.views()), ([], initial))
        next_views, verdict = env.step(dict(h1=179,h0=115))
        self.assertIsNone(verdict)
        self.assertEqual([e.kind for e in env.events[:4]], ['decide','decide','issue','issue'])
        for who, goal in [('h0',115), ('h1',179)]:
            self.assertIsNone(initial[who].previous)
            self.assertEqual(next_views[who].previous.target, goal)
            self.assertEqual(next_views[who].origin, goal)
        env.step(dict(h0=158,h1=158))
        self.assertEqual([r['previousSeq'] for r in env.rows], [None,None,1,1])
        self.assertEqual(env.step(dict(h0=115,h1=179)), ({},Verdict(None,True)))
        with self.assertRaises(StopIteration):
            env.step({})
        self.assertEqual(len(assemble([env.ledger],env.rows)[0].steps),6)

    def test_segment_changes_before_new_turn(self):
        env = self.make(Clock(1,4,1,0),7)
        views,_ = env.step(dict(h0=114,h1=115))
        self.assertEqual((env.frame,list(views)),(5,['h1']))
        self.assertEqual([e.room for e in env.events if e.kind=='cross' and e.actor=='h0'],[486])
        with self.assertRaises(ValueError):
            env.step(dict(h1=158,h0=115))
        self.assertEqual(list(env.step(dict(h1=158))[0]), ['h0'])
        env.step(dict(h0=158))
        by_actor = {(r['actor'],r['seq']):r for r in env.rows}
        self.assertEqual(by_actor['h0',1]['issued'],4)
        self.assertEqual(by_actor['h0',1]['end'],6)
        self.assertEqual(by_actor['h1',2]['outcome'],'censored')
        self.assertIsNone(by_actor['h1',2]['issued'])
        self.assertTrue(all(r['source']==SOURCE for r in env.rows))
        self.assertFalse(assemble([env.ledger],env.rows)[0].complete)

    def test_clock_ties_and_censor(self):
        for clock,cut,issued,reason in [
            (Clock(1,1,1,1),1,None,'priority'),
            (Clock(0,1,1,1),1,0,'priority'),
            (Clock(1,360,1,0),360,None,'expired_unissued'),
            (Clock(0,1,0,0),360,0,'native_deadline'),
            (Clock(0,1,0,0),359,0,'episode_end'),
            (Clock(1,359,1,0),360,359,'native_deadline')]:
            env=self.make(clock,cut)
            self.assertEqual(env.step(dict(h0=115,h1=179)), ({},Verdict(None,True)))
            self.assertEqual([(r['issued'],r['reason']) for r in env.rows],[(issued,reason)]*2)
            self.assertEqual(len(playback(assemble([env.ledger],env.rows)[0])),2)
        # The first crossing resets the no-progress deadline, allowing the second at tick 360.
        env=self.make(Clock(1,358,1,0),360)
        env.step(dict(h0=114,h1=114))
        self.assertEqual([r['outcome'] for r in env.rows],['completed']*2)

    def test_branch_independent_of_suffix_and_seat_order(self):
        env = self.make(Clock(.25,2,.35,.1),40)
        def run(start, reverse=False):
            views = env.reset()
            while views:
                actions = {w: start if w=='h0' and env.frame==0 else v.legal[0]
                           for w,v in views.items()}
                views,_=env.step(dict(reversed(list(actions.items()))) if reverse else actions)
            return env.events, env.rows, env.ledger
        original=run(115)
        self.assertEqual(original,run(115,True))
        reference=Replay(assemble([original[2]],original[1])[0])
        with self.assertRaises(NoCounterfactual):
            reference.step(choose={'h0':lambda _:179})
        branch=run(179)
        self.assertEqual([e for e in original[0] if e.actor=='h1'],
                         [e for e in branch[0] if e.actor=='h1'])
        original[1][0]['end']=-1
        original[0].clear()
        original[2].clear()
        with patch('builtins.open',side_effect=AssertionError('read after reset')):
            self.assertEqual(run(179,True),branch)

    def test_exact_marginals(self):
        for clock in [Clock(0,1,0,0),Clock(1,60,1,0),Clock(1,400,0,0),Clock(1,1,1,1)]:
            env=self.make(clock,360)
            while env.views():
                env.step({w: v.legal[0] for w,v in env.views().items()})
            first=playback(assemble([env.ledger],env.rows)[0])[0]
            for t in HORIZONS:
                self.assertEqual(clock.probabilities(1)[t][first.state(t)],1.)
        for t,q in Clock(.25,90,.1,.02).probabilities(2).items():
            self.assertAlmostEqual(sum(q.values()),1.)
            self.assertAlmostEqual(q['waiting'], .25*(.98**t) if t<90 else 0.)
            self.assertTrue(all(p>=0 for p in q.values()))
