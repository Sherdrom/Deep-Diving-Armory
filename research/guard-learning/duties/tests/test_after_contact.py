from collections import Counter
from copy import deepcopy
from unittest import TestCase

from station import after_contact as follow, height_regression as height


class FollowTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(follow.paired_rows())
        cls.pairs = list(follow.comparisons(cls.rows))
        cls.more,_ = follow.contact_frames.archive()

    def test_activation_and_early_divergence(self):
        self.assertEqual(len(self.pairs),48)
        flips = {(r["seed"],r["arm"]):r for r in self.pairs if r["result"].endswith("Only")}
        self.assertEqual(len(flips),9)
        self.assertEqual(len({s for s,a in flips}),7)
        first = flips[21008,"progress"]
        self.assertEqual(first["active"],(180,"turn"))
        self.assertFalse(any(t is not None for t in first["diff"].values()))
        untouched = {(s,a) for (s,a),r in flips.items() if not r["active"]}
        self.assertEqual(untouched,{(21602,"uniform"),(21606,"distance"),(21612,"uniform")})
        for (seed,arm),r in flips.items():
            if seed!=21008:
                self.assertIsNotNone(r["diff"]["room"])
                self.assertLessEqual(r["diff"]["request"],r["before"])

    def test_disjoint_time_and_role_counts(self):
        for row in self.rows+self.more["new"]:
            trial = follow.timeline(row)
            data = follow.window(trial,trial["first"]+360)
            a = follow.compact(data)
            self.assertLessEqual(a["used"],a["heard"])
            self.assertLessEqual(a["accepted"],a["received"])
            self.assertEqual(sum(a[k] for k in ("same","crossed","local","unavailable","noPatrol")),36)
            self.assertEqual(set(data),set(follow.ROLES))
        self.assertEqual(follow.report(self.more["new"])["long"],10)

    def test_consecutive_destination_and_interruption(self):
        trial = follow.timeline(self.rows[0])
        for poll in trial["polls"]:
            poll[0].update(room=10,request=11)
        data = follow.window(trial,150)
        self.assertEqual(data["resident"]["longest"],4)
        trial["polls"][3][0]["request"]=0
        trial["polls"][4][0]["request"]=12
        data = follow.window(trial,150)["resident"]
        self.assertEqual(data["longest"],1)
        self.assertEqual(data["counts"]["switches"],2)
        trial["polls"][4][0]["room"]=0
        self.assertEqual(follow.window(trial,150)["resident"]["counts"]["unavailable"],2)

    def test_repeats_and_missing_windows(self):
        controls = list(follow.controls(self.more))
        self.assertEqual(len(controls),4)
        self.assertEqual(sum(r["result"].endswith("Only") for _,_,r in controls),1)
        self.assertTrue(all(r["diff"]["request"] for _,_,r in controls))
        row = deepcopy(self.rows[0])
        row["survey"][1].pop(str(row["ids"][0]))
        with self.assertRaisesRegex(ValueError,"Missing"):
            follow.timeline(row)
        trial = follow.timeline(self.rows[0])
        with self.assertRaisesRegex(ValueError,"window"):
            follow.window(trial,len(trial["polls"])*30)

    def test_unreachable_is_not_counted_as_independent_rounds(self):
        old = height.historical(self.rows)
        new = height.historical(self.more["new"])
        self.assertEqual([old["low"],old["lowFailed"],old["lowEntered"]],[8,215,0])
        self.assertEqual([new["low"],new["lowFailed"],new["lowEntered"]],[3,71,0])
        self.assertEqual(set(old["seeds"]+new["seeds"]),set(height.SEEDS))
        subset = [height.control(r) for r in self.rows+self.more["new"]
                  if r["arm"]=="patrol" and r["seed"] in height.SEEDS]
        self.assertEqual(Counter(g["status"] for g in subset),{"stayed":6})
