"""Per-character decision clock, interruption masks and evaluation invariants."""
import unittest
import numpy as np

from combat_intent import Intent, config, INITIAL, uniform, probability
from intent_experiment import schedule
from intent_report import paired


class CombatIntentTests(unittest.TestCase):
    def setUp(self):
        self.f = np.zeros((1, 18))
        self.f[:, 17] = 1
        self.legal = np.ones((1, 6), bool)
        self.state = Intent(1, config("fixed"))
        self.tick = 0

    def action(self, proposed, target=7, safe=True):
        self.f[0, 17] = target >= 0
        action = self.state.apply(np.array([proposed]), self.f, self.legal,
                                  np.array([target]), np.array([safe]), np.array([42]), self.tick)
        self.tick += 1
        return int(action[0])

    def test_four_beats_and_native_default(self):
        sequence = [2, 1, 0, 1, 0, 2, 0, 1, 1]
        self.assertEqual([self.action(k) for k in sequence], [2]*4 + [0]*4 + [1])
        self.assertEqual(self.state.stats["choices"], 5)
        self.state = Intent(1, None)
        self.assertEqual([self.action(k) for k in sequence], sequence)
        self.assertEqual(self.state.stats["choices"], 0)

    def test_interruptions_are_never_samples(self):
        for mode in (config("fixed"), config("learned", INITIAL), config("fixed", window=8),
                     config("learned", INITIAL, 8)):
            self.state = Intent(1, mode, collect=True)
            for special in [3, 4, 5, -1]:
                self.assertEqual(self.action(1), 1)
                self.assertEqual(self.action(special), special)
                self.assertEqual(self.state.age[0], 0)
            self.action(0)
            self.assertEqual(self.action(2, -1), 2)
            self.assertEqual(self.state.age[0], 0)
            self.action(0)
            self.assertEqual(self.action(1, 8), 1)
            self.legal[0, 1] = False
            self.assertEqual(self.action(0, 8), 0)
            self.legal[0, 1] = True
            self.assertEqual(self.action(2, 8, False), 2)
            self.assertEqual(self.state.age[0], 0)
            self.action(0)
            self.action(0)
            self.assertEqual(self.state.samples, [])
            self.assertEqual(self.state.stats["choices"], 0)
            self.assertEqual(self.state.stats["safetyFault"], 0)
            self.assertEqual(self.state.stats["illegal"], 0)

    def test_extended_expiry_and_age_feature(self):
        self.state = Intent(1, config("fixed", window=8))
        self.assertEqual([self.action(k) for k in [1]+[2]*8], [1]*8 + [2])
        self.state = Intent(1, config("learned", INITIAL, 8), collect=True)
        for _ in range(7):
            self.action(1)
        self.action(0)
        self.assertEqual(self.state.samples[0][2][0, 1], 1.)
        self.assertEqual(Intent(1, config("fixed")).window, 4)
        with self.assertRaises(ValueError):
            Intent(1, dict(config("fixed"), window=6))

    def test_sampled_change_restarts_and_only_changed_movement_learns(self):
        w = INITIAL.copy()
        w[0] = 32
        self.state = Intent(1, config("learned", w), collect=True)
        self.assertEqual([self.action(k) for k in (1, 1, 2)], [1, 1, 2])
        self.assertEqual(self.state.age[0], 1)
        self.assertEqual(self.state.stats["early"], 1)
        self.assertEqual(len(self.state.samples), 1)
        t, rows, x, action, p = self.state.samples[0]
        self.assertEqual((t, rows.tolist(), action.tolist()), (2, [0], [True]))
        np.testing.assert_array_equal(p, probability(x, w))
        self.assertEqual(x[0, 1], 2 / 3)

    def test_actor_isolation_and_cross_language_vectors(self):
        self.assertEqual(uniform([1, 42, 65535], 347).tolist(),
                         [.5138703422853723, .44912864675279707, .22914550045970827])
        w = np.arange(15) * .01 - .06
        state = Intent(2, config("learned", w), collect=True)
        f = np.tile(self.f, (2, 1))
        f[:, [0, 1, 2, 10, 11, 12, 15]] = [.25, .5, 1, 1, .375, 0, 1]
        for tick in [345, 346, 347]:
            result = state.apply(np.array([2, 2]) if tick == 347 else np.ones(2, int), f,
                                 np.ones((2, 6), bool), np.array([4, 9]), np.ones(2, bool),
                                 np.array([1, 42]), tick)
        self.assertEqual(result.tolist(), [1, 2])
        self.assertEqual(state.age.tolist(), [3, 1])
        np.testing.assert_allclose(state.samples[0][-1], .4979166787229101, atol=1e-14, rtol=0)
        for bad in ([1], np.full(15, np.nan), np.full(15, 33)):
            with self.assertRaises(ValueError):
                config("learned", bad)

    def test_seed_groups_and_bootstrap(self):
        jobs = schedule()
        self.assertEqual(len(set(seed for _, _, seed in jobs)), 48)
        self.assertEqual(len(set((b, m) for b, m, _ in jobs)), 6)
        # Opposite roles cancel exactly inside each sampled cluster.
        deltas = np.ones((6, 8, 2, 4))
        deltas[:, :, 1] = -1
        self.assertEqual(paired(deltas.mean(axis=2))["ci95"]["winPP"], [0, 0])
