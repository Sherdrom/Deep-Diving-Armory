import unittest

from patrol.fit_squad import ARMS, duo_seeds, fit, select_arm, wide_start
from patrol.route_native import opening


class SquadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = []
        for seed in duo_seeds(4608, 32):
            fixture = opening(seed)
            wide = wide_start(fixture)
            for arm in ("follow", *ARMS):
                won = arm == ("mixed" if wide else "adaptive")
                cls.rows.append(dict(seed=seed, fixture=fixture, arm=arm, build="test",
                                     contexts=[int(wide)], win=won, at90={"win": won}))

    def test_learns_local_assignment(self):
        model = fit(self.rows)
        self.assertEqual(model["counts"], [14, 18])
        self.assertEqual([select_arm(model, wide) for wide in (False, True)], list(ARMS))
        tied = fit([{**row, "win": True, "at90": {"win": True}} for row in self.rows])
        self.assertEqual(select_arm(tied, True), "adaptive")

    def test_invalid_pairs_and_native_context(self):
        for bad in (self.rows[:-1], [*self.rows, self.rows[0]],
                    [*self.rows[:-1], {**self.rows[-1], "contexts": [1 - self.rows[-1]["contexts"][0]]}]):
            with self.assertRaises(ValueError):
                fit(bad)

    def test_evaluation_seeds(self):
        seeds = duo_seeds(4800, 64)
        self.assertTrue(set(seeds).isdisjoint(duo_seeds(4608, 32)))
        self.assertEqual(len(set(seeds)), 64)
        self.assertTrue(all(s // 2 % 2 == 1 for s in seeds))
