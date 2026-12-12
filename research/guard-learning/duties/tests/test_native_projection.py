import json
from unittest import TestCase
from zipfile import ZipFile

from patrol import native_projection as projection, paired_reset


class NativeProjectionTests(TestCase):
    def first(self):
        with ZipFile(projection.ARCHIVE) as z:
            with z.open("forecast.jsonl") as f:
                return json.loads(next(f))

    def test_same_tick_message_cannot_be_used_before_acceptance(self):
        row = self.first()
        job = next(projection.protocol())
        projection.check(row,job,None)
        entry = row["tracks"][0]["decisions"][0][0]
        self.assertEqual(entry[6],0)
        entry[3] = entry[0]
        with self.assertRaisesRegex(ValueError,"last acceptance"):
            projection.check(row,job,None)

    def test_wrong_timer_or_omitted_poll(self):
        row = self.first()
        job = next(projection.protocol())
        with self.assertRaisesRegex(ValueError,"initial delays"):
            projection.check(row,job,(0,0,0,0))
        row["tracks"][0]["states"].pop()
        with self.assertRaisesRegex(ValueError,"poll count"):
            projection.check(row,job,None)

    def test_overlapping_phase_costs(self):
        row = self.first()
        track = row["tracks"][0]
        track["phase"]["reads"]+=1
        with self.assertRaisesRegex(ValueError,"phase"):
            projection.phases(row,track)

    def test_coverage_and_interruptions_are_reported_separately(self):
        summary,cases = projection.replay()
        self.assertFalse(summary["passed"])
        self.assertEqual([summary["arms"][k]["coverage"] for k in projection.ARMS],[46,37,52,36])
        self.assertEqual(summary["arms"]["project"]["mapGain"],{"A":7,"B":-1})
        self.assertFalse(summary["speed"]["usable"])
        self.assertEqual(summary["arms"]["project"]["fresh"],14)
        event = cases[23708]["project"]["events"][0]
        self.assertEqual((event["interrupted"],event["arrived"]),(167,168))
        self.assertEqual(cases[23714]["project"]["events"][0]["result"],"replanned")
        paths = projection.paths(cases)
        self.assertEqual(paths["B"]["counts"]["indirect"],5)
        self.assertEqual(paths["B"]["counts"]["indirectArrived"],0)
        self.assertEqual(sum(e["fixedEdge"] for e in paths["B"]["indirect"]),2)


class PairedResetTests(TestCase):
    def test_reject_partial_pair_or_unchecked_second_start(self):
        with ZipFile(projection.ARCHIVE) as z:
            rows = list(map(json.loads,z.open("reuse.jsonl")))
        with self.assertRaisesRegex(ValueError,"Missing"):
            paired_reset.analyze(rows[:-1])
        row = next(r for r in rows if len(r["rounds"])==1)
        row["rounds"][0]["reset"]["checks"][-1]["chars"] = 1
        with self.assertRaisesRegex(ValueError,"scene reset"):
            paired_reset.analyze(rows)

    def test_all_trials_include_their_reset_and_reload_costs(self):
        summary,cases = paired_reset.replay()
        self.assertEqual(len(cases),8)
        self.assertEqual(summary["fresh"]["loads"],16)
        self.assertEqual(summary["reuse"]["loads"]+summary["reuse"]["ready"],16)
        self.assertAlmostEqual(summary["fresh"]["wall"]-summary["reuse"]["wall"],summary["saved"])
        self.assertFalse(summary["passed"])
        for group in cases.values():
            self.assertEqual(group["reuse"]["ready"],group["reuse"]["key"]=="B")

    def test_distinguish_empty_interval_from_post_patrol_cleanup(self):
        checks,_ = paired_reset.replay(empty=True)
        self.assertEqual(len(checks),8)
        for row in checks:
            self.assertEqual(row["changes"],[])
            self.assertEqual(row["remaining"],["items"] if row["key"]=="A" else [])
            self.assertEqual(row["ready"],row["key"]=="B")
