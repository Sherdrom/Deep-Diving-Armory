import json
from statistics import mean
from unittest import TestCase

from patrol import receipt_history as history, receipt_order, schedule, single_receipt


def decode(raw):
    return list(map(json.loads,raw.splitlines()))


class ReceiptHistoryTests(TestCase):
    def test_clock_counts_diversions_but_not_stays_or_late_moves(self):
        profiles = json.loads((schedule.MODELS/"patrol-moves.json").read_bytes())
        chances = [sum(m["steps"]==1 and m["outcome"]!="stay" for m in profiles[p])/len(profiles[p])
                   for p in schedule.PROFILES]
        curves = history.clock()
        self.assertAlmostEqual(curves[1][0],mean(chances))
        for leg in range(2,5):
            self.assertEqual(curves[leg][:leg-1],[0.]*(leg-1))
            self.assertAlmostEqual(curves[leg][leg-1],mean(p**leg for p in chances))

    def test_holdout_never_trains_curve_and_unknown_keys_inherit_parent(self):
        rows = decode(history.FILE.read_bytes())
        base = history.clock()
        tables = history.fit(rows,base)
        for r in rows:
            if r["split"]=="validation":
                r["cells"] = []
        self.assertEqual(tables,history.fit(rows,base))
        for key,curve in tables.items():
            self.assertEqual(len(curve),9)
            self.assertTrue(0<=curve[0]<=curve[-1]<=1 and curve==sorted(curve))
            if key>=10000:
                minimum = key//1000%10 or 2
                self.assertEqual(curve[:minimum-1],[0.]*(minimum-1))
        self.assertEqual(history.estimates(22012,base,{2:[1],22:[2],220:[3]})[1:],
                         [[1],[2],[3],[3]])
        self.assertEqual(history.estimates(22012,base,{2:[1]})[1:],[[1]]*4)

    def test_validation_improves_but_last_station_can_be_worse(self):
        _,report = history.verified()
        for result in report.values():
            self.assertTrue(result["passed"])
            self.assertLess(result["average"][-1],result["average"][2])
            self.assertGreater(result["aligned"][-1][-1],result["aligned"][-1][-2])

    def test_missing_reports_and_impossible_first_entries_rejected(self):
        rows = decode(history.FILE.read_bytes())
        with self.assertRaisesRegex(ValueError,"Missing forecast"):
            history.validate(rows[:-1])
        cell = next(c for c in rows[0]["cells"] if c[0]//1000==22 and c[2]>0)
        cell[3] = 1
        with self.assertRaisesRegex(ValueError,"first entry"):
            history.validate(rows)
        cell[3] = 0
        rows[0]["cells"].pop()
        with self.assertRaisesRegex(ValueError,"missing or undelivered"):
            history.validate(rows)

    def test_censored_observations_do_not_turn_into_entries(self):
        rows = decode(history.FILE.read_bytes())
        rows[0]["cells"][0][2] -= 1
        with self.assertRaisesRegex(ValueError,"censoring"):
            history.validate(rows)

    def test_only_train_winners_reach_validation(self):
        screens = receipt_order.verified()
        for key,winner in (("receipt",7),("lag",14)):
            result = screens[key]
            self.assertEqual(result["winner"],winner)
            self.assertEqual([r["id"] for r in result["validation"]],[0,winner])
            self.assertFalse(result["passed"])
            self.assertLess(result["validation"][-1]["margin"],0)

    def test_unsent_suffix_and_incomplete_pairs_rejected(self):
        rows = decode(receipt_order.read("receipt-train"))
        with self.assertRaisesRegex(ValueError,"Incomplete"):
            receipt_order.check(rows[:-1],"train",range(10),set(range(4,10)))
        r = next(r for r in rows if r["id"]==7)
        r["changed"][1] = 1
        with self.assertRaisesRegex(ValueError,"unavailable"):
            receipt_order.check(rows,"train",range(10),set(range(4,10)))


class IndividualReportTests(TestCase):
    def test_upper_bound_is_small_on_both_slow_samples(self):
        groups = single_receipt.verified()
        self.assertEqual(len(groups),16)
        for g in groups:
            self.assertGreaterEqual(g["upper"],max(0,g["delta"]))
            if g["profile"]=="slow":
                self.assertLess(g["upper"],.21)
                self.assertLessEqual(g["Paths"],g["Plans"])
                self.assertLessEqual(g["Choices"],g["Heard"])

    def test_exposure_and_paired_baseline_required(self):
        rows = decode(single_receipt.FILE.read_bytes())
        with self.assertRaisesRegex(ValueError,"Missing"):
            single_receipt.check(rows[:-1])
        victim = rows[1]
        victim["Joint"][0] -= 1
        victim["Joint"][3] += 1
        with self.assertRaisesRegex(ValueError,"reference"):
            single_receipt.check(rows)
        victim["Choices"] = 0
        with self.assertRaisesRegex(ValueError,"opportunities"):
            single_receipt.check(rows)
