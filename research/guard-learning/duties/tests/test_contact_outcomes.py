from unittest import TestCase

from station import contact_outcomes as analysis


class ContactOutcomeTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(analysis.pairs())

    def test_archive_coverage_and_common_cutoff(self):
        self.assertEqual(len(self.rows),96)
        for row in self.rows:
            self.assertGreaterEqual(row["end"],360)
            if row["window"]=="six":
                self.assertEqual(row["end"],360)
            self.assertEqual(row["orders"]["first"],"tie")
            self.assertEqual(row["hand"]["first"],30)
            self.assertEqual(row["other"]["first"],30)
            for k in ("hand","other"):
                self.assertLessEqual(max(row[k].values()),row["end"])
        with self.assertRaisesRegex(ValueError,"Incomplete"):
            analysis.summarize(self.rows[:-1])
        with self.assertRaisesRegex(ValueError,"Unexpected"):
            analysis.summarize(self.rows+self.rows[:1])

    def test_outcome_not_assumed_from_first_contact(self):
        tables = analysis.summarize(self.rows)
        self.assertEqual(tables[21000,"progress","common","both"]["other"],[1,0,2,1])
        for arm in ("distance","uniform"):
            self.assertEqual(tables[21600,arm,"common","first"]["tie"],[2,2,9,3])
            self.assertEqual({x["seed"] for x in self.rows if x["window"]=="common"
                              and x["arm"]==arm and x["result"]=="otherOnly"
                              and x["orders"]["both"]=="hand"},{21600,21613})

    def test_withdrawal_and_missing_clocks(self):
        self.assertEqual(analysis.outcome("draw","withdraw"),"otherOnly")
        self.assertEqual(analysis.outcome("withdraw","wipe"),"bothWon")
        self.assertEqual(analysis.rank({"first":30},{"first":30},"both"),"unknown")
        self.assertEqual(analysis.rank({"first":30},{"first":30,"both":60},"both"),"other")
        with self.assertRaises(ValueError):
            analysis.outcome("missing","draw")
        with self.assertRaises(ValueError):
            analysis.clocks({"trace":[(300,)]},360)
