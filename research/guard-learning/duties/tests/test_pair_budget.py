from math import comb
from unittest import TestCase

from harness.pair_budget import audit, ceiling


class BudgetTests(TestCase):
    def test_small_prefixes_against_every_completion(self):
        for total in range(1, 15):
            def passes(a, b):
                return (10*(a-b) >= total and
                        40*sum(comb(a+b, i) for i in range(b+1)) < 2**(a+b))
            for n in range(total+1):
                left = total - n
                for up in range(n+1):
                    for down in range(n-up+1):
                        feasible = any(passes(up+i, down+j) for i in range(left+1) for j in range(left-i+1))
                        status = ceiling(total, n, up, down)["status"]
                        self.assertEqual(status != "ruled-out", feasible)
                        if feasible:
                            self.assertEqual(status, "review" if n == total else "continue")

    def test_cannot_approve_early_or_exceed_sample_budget(self):
        self.assertEqual(ceiling(60, 59, 6, 0)["status"], "continue")
        self.assertEqual(ceiling(60, 60, 6, 0)["status"], "review")
        self.assertEqual(ceiling(61, 61, 6, 0)["status"], "ruled-out")
        for invalid in ((0, 0, 0, 0), (12, 13, 0, 0), (12, 3, 2, 2), (12, 2, -1, 0), (12, 2, True, 0)):
            with self.assertRaises(ValueError):
                ceiling(*invalid)

    def test_historical_primary_endpoints_and_overshoot(self):
        station, hunt = (audit(name, 4) for name in ("test", "hunt"))
        self.assertEqual((station["actualWins"], station["actualBaseline"], station["actualP"]), (21, 23, .6875))
        self.assertEqual((hunt["actualWins"], hunt["actualBaseline"], hunt["actualP"]), (13, 14, 1))
        self.assertEqual((station["first"]["completed"], hunt["first"]["completed"]), (28, 12))
        self.assertEqual(station["unstartedRounds"] + hunt["unstartedRounds"], 24)
        self.assertEqual(hunt["first"]["pAtMax"], .21875)
        self.assertEqual(audit("hunt", 16)["unstartedRounds"], 0)
