from fractions import Fraction
from unittest import TestCase

from harness.joint_budget import decision, historical, needed, optimistic
from harness.pair_budget import ceiling


class JointBudgetTests(TestCase):
    def test_minimum_losses_match_exact_final_gate(self):
        for n in range(1,131):
            k = needed(n)
            self.assertEqual(ceiling(n,n,min(n,k-1),0)["status"],"ruled-out")
            if k<=n:
                self.assertEqual(ceiling(n,n,k,0)["status"],"review")
        self.assertEqual(optimistic(5,Fraction(0)),0)
        self.assertEqual(optimistic(6,Fraction(1,2)),Fraction(1,64))
        self.assertEqual(optimistic(16,Fraction(1)),0)
        self.assertAlmostEqual(float(optimistic(16,Fraction(7,8))),.00997723323665)
        with self.assertRaises(ValueError):
            optimistic(16,1.2)

    def test_only_complete_batches_can_be_used(self):
        empty = (32,0,0,0)
        for a,b,k in [((16,2,0,0),empty,4),((16,4,0,0),(32,4,0,0),4),
                      ((16,0,0,0),empty,0),((16,16,6,0),(32,8,4,5),4)]:
            with self.assertRaises(ValueError):
                decision(a,b,k)
        first = decision((16,8,1,1),empty,4)
        self.assertEqual((first["action"],first["endpoint"],first["nextOpenings"]),("run",0,4))
        last = decision((16,16,6,0),(9,8,6,0),4)
        self.assertEqual((last["action"],last["endpoint"],last["nextOpenings"]),("run",1,1))
        self.assertEqual(decision((16,16,6,0),(9,9,6,0),4)["action"],"review")
        self.assertEqual(decision((16,16,6,0),(9,9,5,0),4)["action"],"stop")

    def test_historical_batches_and_unstarted_rounds(self):
        hunt = historical(("hunt","test"),4)
        station = historical(("test","hunt"),4)
        self.assertEqual((hunt["completedRounds"],hunt["unstartedRounds"]),(36,108))
        self.assertEqual(hunt["bounds"][0]["pAtMax"],.21875)
        self.assertEqual((station["completedRounds"],station["unstartedRounds"]),(84,60))
        self.assertEqual(historical(("hunt","test"),16)["unstartedRounds"],96)
