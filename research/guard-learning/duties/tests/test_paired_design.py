from fractions import Fraction
from math import comb
from unittest import TestCase

from harness import paired_design as design
from harness.joint_budget import optimistic
from harness.pair_budget import ceiling


class PairedDesignTests(TestCase):
    def test_matches_every_state_of_small_completed_batches(self):
        up,down = Fraction(1,4),Fraction(1,8)
        model = design.PairedDesign(up,down,20)
        for n in (6,9,12,19):
            cost = Fraction(0)
            for done in [*range(0,n,4),n]:
                # Direct multinomial sum, including every still-eligible partial result.
                expected = Fraction(0)
                for a in range(done+1):
                    for b in range(done-a+1):
                        if ceiling(n,done,a,b)["status"]=="ruled-out":
                            continue
                        mass = up**a*down**b*(1-up-down)**(done-a-b)
                        expected += comb(done,a)*comb(done-a,b)*mass
                self.assertAlmostEqual(model.possible(n,done),float(expected),places=13)
                cost += 3*min(4,n-done)*expected
            self.assertAlmostEqual(model.budget(n)["expectedRounds"],float(cost),places=12)

    def test_perfect_candidate_equals_existing_optimistic_bound(self):
        model = design.PairedDesign(Fraction(1,8),0)
        for n in [4,12,16,32,64,128,240,256]:
            self.assertAlmostEqual(model.possible(n,n),float(optimistic(n,Fraction(7,8))),places=13)
        self.assertEqual(model.first()["pairs"],240)
        self.assertLess(model.possible(256,256),model.possible(240,240))

    def test_ties_and_one_sided_results(self):
        for up,down in [(0,0),(0,1),(1,0)]:
            model = design.PairedDesign(up,down,16)
            self.assertEqual(model.budget(4)["expectedRounds"],0)
            self.assertEqual(model.budget(12)["passProbability"],up)
            self.assertEqual(model.budget(12)["expectedRounds"],36 if up else 12 if down else 24)
        self.assertIsNone(design.PairedDesign(0,1,16).first())

    def test_plan_by_complete_batch_without_interim_acceptance(self):
        model = design.PairedDesign(Fraction(1,5),Fraction(1,20))
        a = model.first()
        self.assertEqual(a["pairs"],140)
        self.assertEqual(a["passProbability"],model.budget(140,10)["passProbability"])
        self.assertLessEqual(a["expectedRounds"],model.budget(140,140)["expectedRounds"])
        b = design.PairedDesign(Fraction(1,8),0).first()
        self.assertEqual(design.joint(a,model.budget(4))["firstThenSecond"],0.)
        result = design.joint(a,b)
        self.assertEqual(result["plannedRounds"],1140)
        self.assertLess(result["firstThenSecond"],result["secondThenFirst"])
        self.assertLessEqual(result["jointLowerBound"],result["jointIndependent"])
        self.assertGreater(result["jointLowerBound"],.8)

    def test_reject_incompatible_and_unplanned_inputs(self):
        for up,down in ((.9,.2),(-.05,.5),(.2,float("nan"))):
            with self.assertRaises(ValueError):
                design.PairedDesign(up,down,12)
        model = design.PairedDesign(.2,.1,12)
        for n,k in [(13,0),(0,0),(5,7),(10,-1)]:
            with self.assertRaises(ValueError):
                model.possible(n,k)
        with self.assertRaises(ValueError):
            model.first(0)
        with self.assertRaises(ValueError):
            model.budget(8,0)
