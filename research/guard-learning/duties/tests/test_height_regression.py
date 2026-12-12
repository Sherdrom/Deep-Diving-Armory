from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from station import height_regression as study


class HeightRegressionTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows,cls.reference,_ = study.read()
        cls.result = study.evaluate(cls.rows,cls.reference)

    def test_count_all_pairs_and_check_repeatability(self):
        a,b = self.result["A"],self.result["B"]
        self.assertEqual(a["counts"],dict(stayed=11,truncated=1))
        self.assertEqual(b["counts"],dict(entered=7,stayed=3,truncated=1,noRequest=1))
        self.assertEqual((a["ever"],b["ever"]),(0,11))
        self.assertEqual((a["wins"],b["wins"],self.result["gains"],self.result["losses"]),(8,12,4,0))
        self.assertEqual(a["disagreed"],[21602,21606])
        self.assertEqual(sorted(a["silentTicks"]),[120,150,150,180,180,180])
        self.assertEqual(sorted(b["silentTicks"]),[180,180,180,180,210,240])
        self.assertEqual(self.result["repaired"],[21014,21602])
        self.assertFalse(self.result["passed"])

    def test_keep_late_missing_and_truncated_cases_separate(self):
        groups = self.result["groups"]
        early = groups[22410][1]
        self.assertEqual((early["firstRoomTick"],early["status"],early["arrived"]),(60,"noRequest",False))
        self.assertEqual(groups[22404][1]["status"],"truncated")
        self.assertEqual(groups[22404][2]["delay"],300)
        for worker in (1,2):
            g = groups[22406][worker]
            self.assertEqual((g["node"],g["end"],g["path"]),(331,157,"unreachable"))
            self.assertGreater(g["firstRoomTick"]-g["request"],300)
            self.assertFalse(g["arrived"])

    def test_reject_missing_duplicate_and_swapped_layout(self):
        for rows in (self.rows[:-1],self.rows[:-1]+[self.rows[-2]]):
            with self.assertRaisesRegex(ValueError,"Repeated or missing"):
                study.evaluate(rows,self.reference)
        changed = dict(self.rows[0],layoutHash=self.rows[6]["layoutHash"])
        with self.assertRaisesRegex(ValueError,"layout"):
            study.evaluate([changed]+self.rows[1:],self.reference)

    def test_verify_identity_and_disabled_candidate(self):
        row = deepcopy(self.rows[0])
        row["receipts"]["hunter"] = row["receipts"]["resident"]
        with self.assertRaisesRegex(ValueError,"controller"):
            study.evaluate([row]+self.rows[1:],self.reference)
        with patch.object(study,"MISSION_HASH","changed"):
            with self.assertRaisesRegex(ValueError,"mission records"):
                study.read()
