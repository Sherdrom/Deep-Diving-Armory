from dataclasses import replace
from math import log
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from harness.action_rollout import Feedback, assemble
from harness.patrol_ctde import (Actor, Board, FEATURES, Result, Search, Trainer,
                                 distribution, features, log_gradient, rollout)
from harness.patrol_env import Clock


class SearchTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.board = Board.load('deep_close_combat_1')
        cls.home = next(h for h in cls.board.starts() if any(len(p) == 2 for p in cls.board.paths[h].values()))
        cls.goal, cls.path = next((g, p) for g, p in cls.board.paths[cls.home].items() if len(p) == 2)
        cls.other = next(g for g in cls.board.nearby(cls.home)
                         if cls.board.paths[cls.home][g][0] != cls.path[0])

    def make(self, marker=None, clock=Clock(0, 1, 1, 0), budget=8, **kw):
        return Search(self.board, self.home, marker or self.goal, clock, seed=23, budget=budget, **kw)

    def test_pass_through_and_same_frame_terminal(self):
        env = self.make(self.path[0])
        self.assertEqual(env.step(dict(h0=self.goal, h1=self.goal))[0], {})
        self.assertEqual(env.result, Result(True, 1, False))
        self.assertEqual([e.kind for e in env.events].count('cross'), 2)
        self.assertTrue(all(a['outcome']=='censored' for a in env.rows))
        self.assertFalse(assemble([env.ledger], env.rows)[0].complete)
        with self.assertRaises(StopIteration):
            env.step({})
        env.reset()
        self.assertEqual((env.cutoff, env.result), (8, None))
        env.step(dict(h1=self.path[0], h0=self.path[0]))
        self.assertEqual([r['outcome'] for r in env.rows], ['completed']*2)
        self.assertIsNone(env.ledger['won'])

    def test_budget_technical_stop_and_native_interruption(self):
        for stop, expected in [(None, Result(False, 8, False)), (4, Result(None, 4, True))]:
            env = self.make(clock=Clock(1, 9, 1, 0), stop=stop)
            sample = rollout(env, Actor(), 7, train=True)
            self.assertEqual(sample[0], expected)
            self.assertTrue(all(r['issued'] is None for r in env.rows))
            if stop:
                with self.assertRaises(ValueError):
                    Trainer(False).update([sample], .1)
        env = self.make(clock=Clock(1, 2, 1, 1))
        obs, _ = env.step(dict(h0=self.goal, h1=self.other))
        self.assertEqual(obs['h0'].previous, Feedback(self.goal, False, 'interrupted', 'priority', 1))
        self.assertIsNone(env.result)
        env = self.make(budget=2)
        env.step(dict(h0=self.goal, h1=self.goal))
        self.assertEqual(env.result, Result(True, 2, False))

    def test_mask_and_visibility(self):
        env = self.make()
        view = env.personal('h0', env.views()['h0'], True)
        other = self.make(self.other)
        self.assertEqual(view, other.personal('h0', other.views()['h0'], True))
        other.visited['h1'].add(self.goal)
        self.assertNotEqual(env.joint(), other.joint())
        self.assertEqual(view, other.personal('h0', other.views()['h0'], True))
        masked = replace(view, legal=(self.goal,))
        self.assertEqual(Actor().decide(self.board, masked, Random(3))[:2], (self.goal, 1.))
        with self.assertRaises(ValueError):
            env.step(dict(h0=self.home, h1=self.other))
        env = self.make(clock=Clock(1, 2, 1, 1))
        obs, _ = env.step(dict(h0=self.goal, h1=self.other))
        shown = env.personal('h0', obs['h0'], True)
        blind = env.personal('h0', obs['h0'], False)
        self.assertEqual(blind, replace(shown, receipt=None))
        self.assertEqual(blind.last_goal, self.goal)
        self.assertEqual(features(self.board, blind, self.goal)[-4:], (0,0,0,0))
        self.assertNotEqual(features(self.board, blind, self.goal), features(self.board, shown, self.goal))
        with self.assertRaises(ValueError):
            Actor().decide(self.board, shown, Random(1))

    def test_gradient_and_shared_team_return(self):
        xs = [(1., 2., 0.), (0., -1., .5), (.2, 1., .1)]
        w = [.3, .5, -.25]
        g = log_gradient(xs, distribution(w, xs), 2)
        for i, value in enumerate(g):
            def lp(delta):
                a = w.copy()
                a[i] += delta
                return log(distribution(a, xs)[2])
            self.assertAlmostEqual(value, (lp(1e-6)-lp(-1e-6))/2e-6, places=7)
        trainer = Trainer(False)
        env = self.make(budget=1)
        result, turns = rollout(env, trainer.actor, 13, train=True)
        self.assertEqual([t.seat for t in turns], ['h0','h1'])
        self.assertEqual(turns[0].state, turns[1].state)
        self.assertEqual(result, Result(False, 1, False))
        grad = trainer.update([(result, turns)], .05)
        self.assertEqual(grad, tuple(-.5*(a+b) for a,b in zip(*(d.gradient for d in turns))))
        self.assertTrue(any(trainer.actor.weights) and any(trainer.critic))
        self.assertEqual(trainer.actor.weights[-4:], (0,0,0,0))

    def test_round_trip_and_asynchronous_log(self):
        actor = Actor(tuple(i*.1 for i in range(len(FEATURES))), True)
        with TemporaryDirectory() as path:
            f = Path(path)/'actor.json'
            actor.save(f)
            fresh = Actor.load(f)
        env = self.make(clock=Clock(.4, 3, .25, .2), budget=60)
        result, trace = rollout(env, actor, 13, train=True)
        episode, = assemble([env.ledger], env.rows)
        self.assertEqual([(s.start,s.actor,s.result.target) for s in episode.steps],
                         [(d.frame,d.seat,d.goal) for d in trace])
        self.assertTrue(any(not s.obs.previous is None for s in episode.steps))
        self.assertTrue(any(s.start > 0 and sum(t.frame==s.start for t in trace)==1 for s in episode.steps))
        self.assertTrue(all(0 < d.probability <= 1 for d in trace))
        env.reset()
        with patch.object(env, 'joint', side_effect=AssertionError('critic in evaluation')):
            outcome, test = rollout(env, fresh, 13)
        self.assertEqual(result, outcome)
        self.assertEqual(test, [replace(d, gradient=(), state=()) for d in trace])
