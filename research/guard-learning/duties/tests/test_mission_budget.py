from fractions import Fraction
from unittest import TestCase

from harness import mission_budget as budget, pair_budget, paired_design


class StrictPairs(TestCase):
    def test_inventory_does_not_count_excluded_openings_as_a_stratum(self):
        inventory = budget.capacity()
        self.assertEqual(len(inventory["strata"]),2)
        self.assertEqual(inventory["total"],8*inventory["balancedBlocks"])
        self.assertNotIn("excluded",inventory["strata"])

    def test_both_adjustments_and_legacy_default(self):
        self.assertEqual(pair_budget.ceiling(32,32,6,0)["status"],"review")
        self.assertEqual(budget.progress("station",32,32,6,0)["status"],"ruled-out")
        self.assertEqual(budget.progress("station",32,32,7,0)["status"],"review")
        self.assertEqual(budget.progress("hunt",32,32,7,0)["status"],"ruled-out")
        self.assertEqual(budget.progress("hunt",32,32,8,0)["status"],"review")
        self.assertEqual(budget.progress("hunt",32,28,18,0)["status"],"continue")
        self.assertEqual(budget.progress("hunt",96,96,9,0)["status"],"ruled-out")

    def test_every_pair_of_counts_against_exact_test(self):
        for task,alpha in budget.ALPHA.items():
            for n in range(1,30):
                for lost in range(n+1):
                    want = next((g for g in range(n-lost+1)
                                 if 10*(g-lost)>=n and pair_budget.paired_p(g,lost)<alpha),None)
                    self.assertEqual(budget.required(task,n,lost),want)

    def test_history_and_round_bound(self):
        for task,last,skipped in (("station",17047,24),("hunt",17163,12)):
            r = budget.historical(task)
            self.assertEqual((r["lastSeed"],r["unstarted"]),(last,skipped))
            self.assertEqual(r["status"],"ruled-out")
            self.assertLess(r["gained"]+r["left"],r["requiredGains"])
            plan = budget.grid(task,[6],Fraction(1),Fraction(0),4)[0]
            self.assertEqual(plan["expectedRounds"],0)

    def test_bad_levels_and_equal_bound(self):
        self.assertEqual(pair_budget.ceiling(6,6,6,0,alpha=Fraction(1,32))["status"],"ruled-out")
        for level in (0,1,.5,Fraction(-1,10),Fraction(2)):
            with self.assertRaises(ValueError):
                paired_design.cutoffs(40,level)
            with self.assertRaises(ValueError):
                pair_budget.ceiling(16,4,1,0,alpha=level)
        with self.assertRaises(ValueError):
            budget.progress("unknown",16,4,1,0)
