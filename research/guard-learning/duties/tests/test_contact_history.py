from copy import deepcopy
import json
from unittest import TestCase

from patrol import contact_history as history, contact_pair as pair


class ContactHistoryTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params = history.parameters()
        cls.table,cls.fraction,cls.transfer = history.verified()

    def test_calibration_and_unmodified_room_controls(self):
        for actual,want in zip(self.params,(15/23,4/5,1/7)):
            self.assertAlmostEqual(actual,want)
        self.assertEqual(self.fraction,.1)
        for split,n in (("train",139),("validation",81)):
            self.assertEqual(len(self.table[split]),2)
            for row in self.table[split]:
                self.assertEqual(row["n"],n)
                self.assertGreater(row["estimated"][2],row["estimated"][1])
        train = deepcopy(self.table["train"])
        train[1]["estimated"][2:4] = [train[1]["estimated"][1]]*2
        self.assertIsNone(history.choose(train))

    def test_no_promotion_when_both_profiles_fail_radio(self):
        for profile,diff in (("regular",23),("slow",4)):
            group = self.transfer[profile]
            for key,totals in group["totals"].items():
                if key.startswith("six"):
                    self.assertGreaterEqual(totals["full"]-max(totals["hand"],totals["released"]),.03*totals["n"])
                else:
                    self.assertGreaterEqual(totals["full"]-totals["released"],-.03*totals["n"])
            self.assertEqual(group["radio"]["n"],4908)
            full,nxt = group["radio"]["hits"][2:4]
            self.assertEqual(nxt-full,diff)
            self.assertFalse(group["passed"])

    def test_no_double_credit(self):
        rows = list(map(json.loads,history.HISTORY.read_bytes().splitlines()))
        rows[0]["starts"][0]["combined"][2] = 0
        with self.assertRaisesRegex(ValueError,"wrong mixture"):
            history.summary(rows,self.params)

    def test_pair_requires_both_metrics_and_both_controls(self):
        groups = pair.verified()
        self.assertEqual([r["passed"] for r in groups],[False,False,True,False])
        self.assertEqual([r["n"] for r in groups],[6552,6552,3276,3276])
        self.assertTrue(all(min(r["changed"])>0 for r in groups))
        self.assertGreater(groups[1]["exact"][2],groups[1]["exact"][0])
        self.assertLess(groups[1]["estimated"][2],groups[1]["estimated"][3])

    def test_joint_masks_and_counterfactual_paths_are_checked(self):
        rows = list(map(json.loads,pair.FILE.read_bytes().splitlines()))
        with self.assertRaisesRegex(ValueError,"Incomplete opening"):
            pair.screen(rows[:-1],self.params)
        changed = deepcopy(rows)
        for r in changed:
            r["changed"] = [0,0]
        with self.assertRaisesRegex(ValueError,"without different routes"):
            pair.screen(changed,self.params)
        rows[0]["joint"][0] = -1
        with self.assertRaisesRegex(ValueError,"impossible"):
            pair.screen(rows,self.params)
