from copy import deepcopy
from unittest import TestCase

from patrol import duet, native_renewal as native, renewal as replay, report_times


class RepeatTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data,cls.records = replay.verified()

    def test_only_consecutive_delivered_content_resets_age(self):
        def message(t,path=(2,3),source=1,who=0,deliver=1):
            return [t,who,source,1,deliver,*path]
        first = replay.received(None,message(60))
        same = replay.received(first,message(180))
        self.assertEqual(same["first"],60)
        self.assertIs(replay.received(same,message(300,deliver=0)),same)
        for msg in [message(420),message(300,(2,5)),message(300,source=6),message(300,who=1)]:
            self.assertEqual(replay.received(same,msg)["first"],msg[0])

    def test_prefix_calibration_sees_no_future_or_missing_suffix(self):
        log = [[120,0,1,1,1,2,3],[240,0,1,1,1,2,4],[360,0,1,0,0,2,4],
               [480,0,2,1,1,4,5],[600,0,4,1,1,5,3],[720,0,4,0,1,5,3],
               [840,0,4,0,1,5,3],[960,0,3,1,1,4,5],[1080,0,5,1,1,3,4]]
        obs = list(report_times.observations(log))
        self.assertEqual([o[0] for o in obs[::3]],["Fresh","Repeat","Fresh","Fresh","Repeat"])
        self.assertEqual(obs[2][3:],(True,False))
        self.assertEqual(obs[5][3:],(True,True))
        self.assertEqual(obs[-1][2:],(True,False,False))
        log[1][4] = 0
        log[2][4] = 1
        self.assertEqual(list(report_times.observations(log))[3][0],"Fresh")

    def test_exposure_labels_and_validation_are_separate(self):
        data = self.data["exposure"]
        self.assertEqual(data["train"]["Repeat"]["pending"],66243)
        losses = report_times.brier(**data)
        self.assertEqual(losses[0][0],[.216522,.21485389])
        self.assertEqual(losses[1][0],[0.,0.])
        invalid = deepcopy(data["validation"])
        invalid["Repeat"]["hits"][1][0] = invalid["Repeat"]["n"]
        with self.assertRaises(ValueError):
            report_times.estimate(invalid)

    def test_saved_first_difference_and_three_room_openings(self):
        for i,(phase,counts,n) in enumerate([("rules",(1610,672),2016),("timing",(1634,661),2088)]):
            data = self.data[phase]
            self.assertEqual(tuple(len(self.records[bool(i),s]) for s in replay.SPLIT),counts)
            self.assertEqual(sum(r["n"] for r in data["validation"]["tables"] if r["fallback"]),n)
            self.assertIsNone(replay.selection(data["train"]))
            self.assertFalse(replay.qualifies(data["validation"],None))
            for s in replay.SPLIT:
                for r in replay.radio_scores(data[s]):
                    self.assertLess(100*(r["best"]-max(r["expected"][:2]))/r["n"],.185)
        row = replay.summary(self.data["rules"]["train"],self.records[False,"train"],"slow",False)
        self.assertEqual(row["repeat"]["counts"]["first"],4933)
        self.assertEqual(row["fresh"]["counts"]["first"],2782)
        self.assertEqual(row["repeat"]["direct"],97)

    def test_loss_cannot_be_masked_by_a_discordance_in_other_direction(self):
        data = self.data["rules"]["validation"]
        records = self.records[False,"validation"]
        bad = [r for r in records if not r["when"][0]<10==r["when"][1]]
        with self.assertRaisesRegex(ValueError,"Missing first"):
            replay.validate("validation",data,bad)
        with self.assertRaisesRegex(ValueError,"duplicate"):
            replay.validate("validation",data,records+[records[0]])
        with self.assertRaisesRegex(ValueError,"gains"):
            replay.validate("validation",data,[dict(records[0],gap=.82)]+records[1:])
        wrong = deepcopy(data)
        wrong["tables"][0]["hits"][0] += 1
        with self.assertRaisesRegex(ValueError,"Score"):
            replay.validate("validation",wrong,records)

    def test_new_next_only_control_must_also_be_beaten(self):
        data = deepcopy(self.data["timing"]["validation"])
        for r in data["tables"]:
            r.update(expected=[1,1,3,2,3],hits=[1,1,3,2,3])
        self.assertEqual(replay.selection(data),"head")
        self.assertTrue(replay.qualifies(data,"head"))
        for r in data["tables"]:
            r["hits"][3] = 3
        self.assertFalse(replay.qualifies(data,"head"))
        for r in data["tables"]:
            r["expected"][3] = 3
        self.assertIsNone(replay.selection(data))

    def test_native_retarget_at_arrival_and_short_windows(self):
        path = duet.Path(1,0,((101,1),(102,2),(103,3)))
        def f(room,goal=3):
            return duet.Frame(room,goal,True,0,path)
        frames = [[f(1)]*120+[f(2),f(3,4)]+[f(3,4)]*120]
        offers = [(0,t,1,g,path) for t,g in ((1,3),(2,3),(3,0),(4,3),(95,3),(123,3))]
        events = list(native.observe(frames,offers))
        self.assertEqual([label for label,name,_ in events if name=="first"],["fresh","repeat","fresh","fresh"])
        self.assertEqual([hit for _,name,hit in events if name=="goal"],[0,1,1,1])
        self.assertEqual([hit for _,name,hit in events if name=="both"],[1,1])

    def test_native_results_use_held_out_seed_means(self):
        values = native.verified()
        self.assertEqual({k for k,v in values.items() if v["pass"]},{"goal","first"})
        self.assertEqual(values["goal"]["original"]["repeat"]["hits"],39)
        self.assertGreater(values["both"]["base"]["grouped"],values["both"]["base"]["pooled"])
