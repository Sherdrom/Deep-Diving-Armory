from copy import deepcopy
from itertools import product
import json
from unittest import TestCase

from patrol import first_difference as branch, first_fork, marker_allocation, novel_exit, schedule


class DecisionTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = branch.replay()
        cls.graphs, _ = branch.inputs()
        cls.starts = schedule.settings(branch.resume.verified())["Pairs"]
        cls.slow = branch.group(cls.rows,"slow",False)
        cls.example = next(r for r in cls.slow if r["name"]=="Berilia" and r["index"]==32)

    def test_first_choice_and_outcomes(self):
        before, after = [branch.summary(branch.group(self.rows,"slow",mode)) for mode in (False,True)]
        self.assertEqual((before["active"],before["changed"]["n"]),(2008,2725))
        self.assertEqual(before["changed"]["revised"],dict(
            gain=67,loss=66,delta=1,foundRoom=[5,8],expected=6.443042))
        self.assertEqual(before["changed"]["single"]["gain"],62)
        self.assertEqual(before["changed"]["single"]["loss"],56)
        self.assertEqual(after["changed"]["single"]["delta"],10)
        self.assertEqual(branch.consistent(before,after),["newSeen"])
        self.assertEqual(sum(g["n"] for g in before["remaining"].values()),2725)
        self.assertEqual(before["features"]["newSeen"][1]["n"],107)
        # A signal limited to a smaller group is ineligible.
        before["features"]["newSeen"][1]["n"] = 99
        self.assertFalse(branch.consistent(before,after))

    def test_same_own_observations_ignore_hidden_marker_and_future(self):
        r = deepcopy(self.example)
        starts = self.starts[r["pair"]]
        a = branch.decision(r,self.graphs[r["name"]],starts)
        self.assertEqual((a["tick"],a["history"],a["sent"],a["route"]),(300,[9,9,19],240,[8,5,3,25]))
        self.assertEqual((a["old"][0],a["new"][0]),(15,12))
        del r["token"],r["silent"]
        for k in ("original","single","revised"):
            r[k]["trace"][8:] = [-1]*12
            r[k].pop("score")
            r[k].pop("when")
        self.assertEqual(branch.decision(r,self.graphs[r["name"]],starts),a)

    def test_unreceived_or_backdated_decisions_rejected(self):
        for column in (0,4):
            r = deepcopy(self.example)
            r["prefix"][0][column] ^= 1
            with self.assertRaisesRegex(ValueError,"report credited|Out-of-order"):
                branch.decision(r,self.graphs[r["name"]],self.starts[r["pair"]])
        r = deepcopy(self.example)
        r["single"]["trace"][0] = 0
        with self.assertRaisesRegex(ValueError,"before the decision"):
            branch.decision(r,self.graphs[r["name"]],self.starts[r["pair"]])

    def test_judge_rejects_an_invented_hit_or_unexplained_difference(self):
        r = deepcopy(self.example)
        r["revised"]["when"] -= 1
        with self.assertRaisesRegex(ValueError,"Discovery time"):
            branch.validate_walk(r,self.graphs[r["name"]])
        r["prefix"] = []
        with self.assertRaisesRegex(ValueError,"identical plans"):
            branch.decision(r,self.graphs[r["name"]],self.starts[r["pair"]])


class ExitTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = novel_exit.verified()

    def test_unvisited_and_deadline_candidates(self):
        self.assertEqual(len(self.data),5)
        for mode in self.data:
            results = [novel_exit.compare(self.data,mode,*k) for k in
                       product(first_fork.SETS,schedule.PROFILES,("paired","swapped"))]
            self.assertFalse(novel_exit.passed(results))
        aligned = novel_exit.compare(self.data,"aligned","six","slow","paired")
        self.assertEqual(aligned["hits"],[2154,2083,2239,2220,2195,2267,2263,2211])
        self.assertEqual(aligned["radio"][:2],[24,22])
        self.assertLess(aligned["radio"][2],0)
        self.assertGreater(aligned["expected"][5]-aligned["expected"][0],185)
        with self.assertRaisesRegex(ValueError,"Missing"):
            novel_exit.passed(results[1:])

    def test_silent_alignment_must_match_the_correct_history_control(self):
        base = list(map(json.loads,schedule.FILE.read_bytes().splitlines()))
        with self.assertRaisesRegex(ValueError,"silent"):
            novel_exit.validate_silent(self.data["aligned"],base,False)
        rows = deepcopy(self.data["fresh"][:1])
        j = rows[0]["joint"][0]
        m = next(i for i,n in enumerate(j) if n)
        j[m] -= 1
        j[m^128] += 1
        with self.assertRaisesRegex(ValueError,"individual"):
            novel_exit.validate_silent(rows,base,False)


class AllocationTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = marker_allocation.verified()

    def test_allocation_vs_mixture_and_matched_redraws(self):
        original = marker_allocation.summarize(self.rows,"six","slow",False)
        self.assertEqual(original["hand"]["observed"],113)
        self.assertAlmostEqual(original["hand"]["assigned"],194.7585)
        self.assertEqual(original["hand"]["separate"]["lower"],3)
        self.assertEqual(original["hand"]["shared"]["lower"],3)
        self.assertEqual(original["nextRadio"]["separate"]["reached"],87)
        swapped = marker_allocation.summarize(self.rows,"six","slow",True)
        self.assertEqual(swapped["hand"]["observed"],105)
        self.assertLess(swapped["nextRadio"]["assigned"],0)

    def test_invalid_union_and_allocation_drift(self):
        prior = novel_exit.verified()["aligned"]
        for key,error in (("union","union"),("variance","variance"),("allocation","mobility"),
                          ("average","original trial")):
            rows = deepcopy(self.rows[:1])
            rows[0][key][0] = -1
            with self.assertRaisesRegex(ValueError,error):
                marker_allocation.validate(rows,prior)
        rows = deepcopy(self.rows[:1])
        rows[0]["deltas"][0].pop()
        with self.assertRaisesRegex(ValueError,"redraw"):
            marker_allocation.validate(rows,prior)
