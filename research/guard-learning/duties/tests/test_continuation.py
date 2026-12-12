from copy import deepcopy
import json
from unittest import TestCase

from patrol import contact_history, contact_pair, continuation, keep, keep_length


def read(path):
    return list(map(json.loads,path.read_bytes().splitlines()))


class ContinuationTests(TestCase):
    def test_requires_both_speeds_and_no_validation_reselection(self):
        train,selected,validation,passed = continuation.verified()
        self.assertEqual(len(train),12)
        self.assertEqual(selected,6)
        self.assertEqual([r["id"] for r in validation],[0,6])
        self.assertLess(validation[-1]["groups"][0]["gain"],0)
        self.assertFalse(passed)
        self.assertIsNone(continuation.choose([dict(id=0,margin=0)]))
        self.assertEqual(continuation.choose([dict(id=7,margin=2),dict(id=2,margin=2)]),2)

    def test_constrained_arrivals_and_silent_controls(self):
        train,_,_,_ = continuation.verified()
        for r in train:
            for group in r["groups"]:
                for opportunities,kept,revised in group["kept"]:
                    self.assertGreater(opportunities,0)
                    if r["id"]%4==3:
                        self.assertEqual(kept,opportunities)
                    if r["id"]%4==0:
                        self.assertEqual(revised,0)
        rows = read(continuation.FILES["validation"])
        rows[0]["kept"][0][-1]=1
        with self.assertRaisesRegex(ValueError,"Inconsistent arrivals"):
            continuation.verify_table(rows,"validation",[0,6],read(contact_pair.FILE))

    def test_new_starts_and_joint_comparisons(self):
        screens,_ = keep.verified()
        for split in ("train","validation"):
            self.assertGreater(screens[split][-1]["margin"],0)
            for g in screens[split][-1]["groups"]:
                self.assertGreater(g["hits"][2],g["hits"][3])
        rows = read(keep.FILES["train"])
        entry = next(r for r in rows if r["id"]==12)
        entry["paired"] = [entry["n"]]+[0]*15
        with self.assertRaisesRegex(ValueError,"head-to-head"):
            continuation.verify_table(rows,"train",[0,6,12],read(contact_pair.FILE),fresh=True)

    def test_original_solo_weight_and_unconnected_results_required(self):
        rows = read(keep.FILES["test"])
        old = read(contact_history.SCREEN)
        for find in (lambda r:not r["duo"],lambda r:r["duo"] and not r["radio"] and not r["local"]):
            changed = deepcopy(rows)
            next(r for r in changed if find(r))["expected"][2] += .001
            with self.assertRaisesRegex(ValueError,"Silent or solo"):
                keep.migration(changed,old)
        rows[0]["expected"][4] += .001
        with self.assertRaisesRegex(ValueError,"Silent or solo"):
            keep.migration(rows,old)

    def test_literal_radio_failure_preserved_even_if_expected_gain_positive(self):
        _,result = keep.verified()
        self.assertTrue(result["regular"]["passed"])
        self.assertFalse(result["slow"]["passed"])
        for profile,gain,solo,pair in (("regular",15,1828,2760),("slow",-17,1454,2178)):
            out = result[profile]
            self.assertEqual(out["totals"]["six-solo"]["full"],solo)
            self.assertEqual(out["totals"]["six-pair"]["full"],pair)
            radio = out["radio"]
            self.assertEqual(radio["hits"][2]-radio["hits"][3],gain)
            self.assertGreater(radio["expected"][2],radio["expected"][3])

    def test_prefix_allocation_and_sampling(self):
        res = keep_length.verified()
        self.assertEqual(res["regular"]["hits"],[2234,2258,2257,2249])
        self.assertEqual(res["slow"]["hits"],[1774,1768,1761,1757])
        self.assertEqual([v["positive"] for v in res["slow"]["samples"]],[139,143])
        slow = res["slow"]["conditional"]
        self.assertGreater(slow[1],max(slow[0],slow[2],slow[3]))
        self.assertLess(slow[3]-slow[0],4)

    def test_incomplete_draws_and_reordered_controls_rejected(self):
        rows = keep_length.table()
        reference = read(keep.FILES["test"])
        with self.assertRaisesRegex(ValueError,"Missing prefix"):
            keep_length.check(rows[:-1],reference)
        changed = deepcopy(rows)
        changed[0]["draws"][0].pop()
        with self.assertRaisesRegex(ValueError,"resampling"):
            keep_length.check(changed,reference)
        rows[0]["expected"][3] += .01
        with self.assertRaisesRegex(ValueError,"control changed"):
            keep_length.check(rows,reference)


class FirstPrefixChangeTests(TestCase):
    def test_sender_entry_requires_a_room_change_and_separates_the_two_runs(self):
        from patrol import keep_difference
        groups = keep_difference.verified()
        for leg,total,neither,both,exits in ((2,2893,1568,1113,890),(3,1931,1527,284,282),(4,1018,944,44,88)):
            row = groups["slow"][leg]
            self.assertEqual(sum(g["Live"] for g in row.values()),total)
            self.assertEqual(sum(g["Exits"] for g in row.values()),exits)
            self.assertEqual((row["neither"]["Live"],row["both"]["Live"]),(neither,both))
        self.assertLess(groups["slow"][3]["neither"]["Delta"],-6.5)
        self.assertGreater(groups["regular"][2]["both"]["Delta"],38)

    def test_cannot_move_a_gain_after_discovery_or_change_the_total(self):
        from patrol import keep_difference
        base = keep_length.table()
        rows = read(keep_difference.FILE)
        altered = deepcopy(rows)
        altered[0]["groups"][0][0]["Live"]=0
        with self.assertRaisesRegex(ValueError,"first-change"):
            keep_difference.check(altered,base)
        rows[0]["groups"][0][0]["Delta"] += .01
        with self.assertRaisesRegex(ValueError,"attribution"):
            keep_difference.check(rows,base)


class PlanTailTests(TestCase):
    def test_prediction_gain_does_not_imply_the_plan_is_more_stable(self):
        from patrol import plan_tail
        result = plan_tail.verified()
        for r in result.values():
            self.assertGreater(r["suffixOnly"],0)
            self.assertGreater(r["gain"],0)
        self.assertFalse(result["regular"]["passed"])
        self.assertTrue(result["slow"]["passed"])
        self.assertGreater(result["regular"]["revision"][1],result["regular"]["revision"][0])

    def test_short_receipts_must_not_be_affected(self):
        from patrol import plan_tail
        rows = read(plan_tail.FILE)
        trial = next(r for r in rows if r["id"]==13)
        trial["expected"][1] -= .01
        with self.assertRaisesRegex(ValueError,"One-stop plans"):
            plan_tail.compare(rows)
