from copy import deepcopy
import gzip
from unittest import TestCase

from patrol import step_height as trial


class WaypointTrialTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stages = trial.read()
        cls.result = trial.replay(cls.stages)
        cls.digests = trial.verified_layouts()

    def test_exact_one_attribute_change_with_no_install(self):
        source = trial.MAP.read_bytes()
        xml = gzip.decompress(source)
        self.assertEqual(gzip.decompress(trial.variant("B",source)),
                         xml.replace(b'<WayPoint ID="328" x="-117" y="478"',
                                     b'<WayPoint ID="328" x="-117" y="406"'))
        self.assertEqual(source,trial.MAP.read_bytes())
        with self.assertRaisesRegex(ValueError,"production layout"):
            trial.variant("B",source+b"x")

    def test_each_fresh_transfer_matches_navigation_gate(self):
        self.assertTrue(self.result["passed"])
        for mode in ("reload","reuse"):
            self.assertEqual(self.result["score"]["A"][mode],dict(low=0,reverse=8,upper=0))
            self.assertEqual(self.result["score"]["B"][mode],dict(low=8,reverse=8,upper=8))
        self.assertEqual(self.result["disagree"],[])
        self.assertGreater(self.result["medianFrameGap"],0)
        self.assertEqual(self.result["faster"],16)
        self.assertEqual(self.result["cost"]["reuse"]["failed"],1)
        self.assertEqual(self.result["cost"]["reuse"]["loads"],17)

    def test_naturally_failed_reset_must_reload(self):
        row = deepcopy(next(r for r in self.stages["transfer"] if r["reuse"] and len(r["loads"])>1))
        j = next(i for i,c in enumerate(row["resets"]) if not c["ready"])
        row["tracks"][j+1]["scene"] = row["tracks"][j]["scene"]
        with self.assertRaisesRegex(ValueError,"failed reset"):
            trial.inspect(row,"transfer",self.digests)

    def test_fresh_left_and_near_origins_require_full_recheck(self):
        self.assertEqual(self.result["origins"]["A"],dict(near=[None]*4,left=[None]*4))
        self.assertEqual(self.result["origins"]["B"],dict(near=[118,97,96,67],left=[190,158,146,172]))
        with self.assertRaisesRegex(ValueError,"origin recheck"):
            trial.origins(self.stages["origin"],self.stages["recheck"][:-1],self.digests)
        altered = deepcopy(self.stages["origin"])
        altered[0]["dx"] = -24
        with self.assertRaisesRegex(ValueError,"Wrong origin"):
            trial.origins(altered,self.stages["recheck"],self.digests)

    def test_anomalous_clock_excluded_and_entire_bracket_required(self):
        bad = next(r for r in self.stages["transfer"] if r["worker"]==1 and r["slot"]==7)
        self.assertNotIn("upper",trial.inspect(bad,"transfer",self.digests))
        with self.assertRaisesRegex(ValueError,"schedule"):
            trial.replay(dict(self.stages,repeat=self.stages["repeat"][:-1]))
        altered = deepcopy(bad)
        altered["tracks"][1]["frames"][142][20] = 142
        with self.assertRaisesRegex(ValueError,"exception"):
            trial.inspect(altered,"transfer",self.digests)

    def test_original_decision_and_sampling_checks_still_apply(self):
        row = deepcopy(self.stages["repeat"][0])
        row["tracks"][0]["states"][0] = -1
        with self.assertRaisesRegex(ValueError,"hull samples"):
            trial.inspect(row,"repeat",self.digests)
        row = deepcopy(self.stages["transfer"][0])
        row["tracks"][0]["frames"][2][3] = -1
        with self.assertRaisesRegex(ValueError,"decision history"):
            trial.inspect(row,"transfer",self.digests)
