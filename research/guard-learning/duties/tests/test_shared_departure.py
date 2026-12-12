import json
from unittest import TestCase

from patrol import departure_value, keep, shared_departure


def decode(raw):
    return list(map(json.loads,raw.splitlines()))


class SharedDepartureTests(TestCase):
    def test_two_speeds_must_pass_separately(self):
        result = shared_departure.verified()
        self.assertEqual(result["winner"],3)
        self.assertGreater(result["validation"][-1]["margin"],0)
        self.assertTrue(result["transfer"]["regular"]["passed"])
        slow = result["transfer"]["slow"]
        self.assertEqual(slow["radio"]["hits"][2:4],[1766,1768])
        self.assertEqual([slow["totals"]["six-pair"][k] for k in ("fullOnly","nextOnly")],[95,97])
        self.assertFalse(slow["passed"])
        self.assertFalse(result["passed"])
        self.assertFalse(result["departure"])
        self.assertAlmostEqual(result["gain"]["regular"],.81089,places=5)
        self.assertAlmostEqual(result["gain"]["slow"],-.41493,places=5)

    def test_no_fictitious_changes_or_hidden_suffix(self):
        rows = decode(shared_departure.read("train"))
        r = next(r for r in rows if r["id"]==3)
        r["departures"][0] -= 1
        with self.assertRaisesRegex(ValueError,"new exits"):
            shared_departure.check(rows,"train",None)
        r["departures"][0] += 1
        r["expected"][1] += .01
        with self.assertRaisesRegex(ValueError,"unreported"):
            shared_departure.check(rows,"train",None)

    def test_two_partitions_reproduce_full_arms(self):
        analysis,train,selected,validation,passed = departure_value.verified()
        self.assertEqual(selected,7)
        self.assertGreater(train[-1]["margin"],0)
        self.assertLess(validation[-1]["margin"],0)
        self.assertFalse(passed)
        for profile,report in analysis.items():
            self.assertEqual(report["total"]["n"],4908)
            for axis in ("space","move"):
                groups = report[axis].values()
                self.assertEqual(sum(g["n"] for g in groups),4908)
                for k in ("delta","extra"):
                    self.assertAlmostEqual(sum(g[k] for g in groups),report["total"][k])
            self.assertLess(report["move"][1]["delta"],0)
            self.assertGreater(report["move"][3]["delta"],0)
        self.assertLess(analysis["slow"]["space"][-1]["delta"],0)
        self.assertGreater(analysis["regular"]["space"][-1]["delta"],0)

    def test_subgroups_cannot_duplicate_or_change_expected_counts(self):
        rows = decode(departure_value.read("shared-value"))
        controls = decode(keep.FILES["test"].read_bytes()),decode(shared_departure.read("test"))
        with self.assertRaisesRegex(ValueError,"subgroup"):
            departure_value.explain(rows+[rows[0]],*controls)
        rows[0]["expected"][0] += .02
        with self.assertRaisesRegex(ValueError,"disagree"):
            departure_value.explain(rows,*controls)

    def test_rejected_alternatives_must_preserve_original_route(self):
        rows = decode(departure_value.read("space-train"))
        r = next(r for r in rows if r["id"]==5)
        r["departures"][0] = r["changed"][0]-1
        with self.assertRaisesRegex(ValueError,"accepted offer"):
            departure_value.check(rows,"train",None)
        r["departures"][0] = r["n"]
        r = next(r for r in rows if r["id"]==7)
        r["departures"][1] = r["n"]
        with self.assertRaisesRegex(ValueError,"Non-nested"):
            departure_value.check(rows,"train",None)
