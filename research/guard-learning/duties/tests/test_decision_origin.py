from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase

from patrol import decision_origin as old, first_meeting, native_origin as native
from station.interrupted_travel import Observation


class DecisionOriginTests(TestCase):
    x = Observation(1,"test",0,60,2,3,2,0,"request")
    choice = native.Choice(1,0,0,2,3,50,100,1,1,2)

    def test_only_unique_matching_receipt(self):
        event = (1,2,3)
        self.assertEqual(old.match([event],self.x),"matched")
        self.assertEqual(old.match([event,event],self.x),"multiple")
        self.assertEqual(old.match([],self.x),"absent")
        self.assertEqual(old.match([(1,2,4)],self.x),"different")
        self.assertEqual(old.match([(1,4,3)],self.x),"different")

    def test_old_position_must_belong_to_this_room_and_observer(self):
        state = dict(hull=2,dead=False,down=False,captured=False,removed=False)
        readings = {"a":SimpleNamespace(x=4,y=11),"b":SimpleNamespace(x=1,y=2)}
        frame = (30,{"a":state},readings,{})
        self.assertEqual(old.before(frame,"a",self.x),("same",(4,11)))
        state["hull"] = 4
        self.assertEqual(old.before(frame,"a",self.x),("other",None))
        state["hull"] = 2
        del readings["a"]
        self.assertEqual(old.before(frame,"a",self.x),("gap",None))
        with self.assertRaisesRegex(ValueError,"clock"):
            old.before(frame,"a",replace(self.x,tick=90))

    def test_openings_have_equal_weight(self):
        cases = [(1,(0,None,1),(0,0,0))]*4+[(2,(0,None,1),(1,1,1))]
        result = old.evaluate(cases,{0:(0,)*3,1:(1,)*3},(.5,)*3)
        self.assertEqual(result["scores"],(.5,.25,.5))
        self.assertEqual((result["better"],result["worse"]),(1,1))

    def test_decision_frame_and_poll_edges(self):
        self.assertEqual([replace(self.choice,tick=i).poll for i in (1,30,31,60)],[30,30,60,60])
        frames = [[2]]*362
        frames[1] = [4]
        self.assertEqual(native.label(frames,self.choice,1),(1,1,1))
        frames[1],frames[2] = [2],[4]
        self.assertEqual(native.label(frames,self.choice,1),(1,1,1))
        self.assertEqual(native.label(frames,self.choice,30),(0,0,0))
        self.assertEqual(native.label(frames[:-1],self.choice,1),"short")
        self.assertEqual(native.possible(frames[:-1],self.choice,1),[(1,1,1)])

    def test_censored_labels_are_nested_and_stop_at_a_gap(self):
        frames = [[2]]*122+[[0],[3]]+[[2]]*240
        self.assertEqual(native.label(frames,self.choice,1),"lost")
        self.assertEqual(native.possible(frames,self.choice,1),[(0,1,1),(0,0,1),(0,0,0)])
        cases = [(1,(0,None,1),native.possible(frames,self.choice,1))]
        result = native.bounds(cases,{0:(0,)*3,1:(1,)*3},(.5,)*3)
        self.assertAlmostEqual(result["difference"][0],-1/3)
        self.assertEqual(result["difference"][1],1)

    def test_historical_matches_and_cross_map_failure(self):
        rows = list(old.audit())
        self.assertEqual(len(rows),8)
        self.assertEqual(sum(r["passed"] for r in rows),2)
        for a,b in zip(rows[:4],rows[4:]):
            self.assertEqual(a["all"]["n"]+b["all"]["n"],85)
            self.assertEqual(a["same"]["n"]+b["same"]["n"],36)
            self.assertEqual(a["coverage"]["intervening"]+b["coverage"]["intervening"],3)

    def test_new_frames_reconcile_with_original_unvisited_receipts(self):
        rows = native.archive()
        self.assertEqual([native.summary(rows)[k] for k in ("count","unvisited","sameFrame","notIssued")],
                         [170,125,165,2])
        self.assertAlmostEqual(native.timing(rows)["wallMedian"],15.012251854)
        report = list(native.audit(rows))
        self.assertEqual(len(report),8)
        self.assertEqual(sum(r["passed"] for r in report),3)
        for a,b in zip(report[:4],report[4:]):
            self.assertEqual(a["decision"]["n"]+b["decision"]["n"],112)
            self.assertEqual(a["matched"]["n"]+b["matched"]["n"],65)
            known = a["bounds"]["known"]+b["bounds"]["known"]
            self.assertEqual(known,142 if a["native"] else 138)
        rows[0]["frames"]["choices"][0][2]+=1
        with self.assertRaisesRegex(ValueError,"disagree"):
            native.check(rows[0])

    def test_training_winner_fails_on_slow_validation(self):
        train,test = first_meeting.verify()
        self.assertEqual(train["winner"],3)
        self.assertIsNone(test["winner"])
        self.assertAlmostEqual(test["report"][1]["margin"],-3.075834793874492)
        with self.assertRaisesRegex(ValueError,"winner"):
            first_meeting.review([],"validation",None)

    def test_moving_credit_never_changes_one_stop_paths(self):
        train,test = first_meeting.verify(moving=True)
        self.assertEqual(train["winner"],4)
        self.assertIsNone(test["winner"])
        for r in train["maps"]+test["maps"]:
            self.assertEqual(r["changed"][1],0)
            self.assertAlmostEqual(sum(r["contribution"]),r["newGap"])
            self.assertAlmostEqual(sum(r["prior"]),r["oldGap"])

    def test_clock_and_location_reproduce_moving_contribution(self):
        for experiment in (False,True):
            for split in first_meeting.verify(moving=experiment):
                for x in split["control"]:
                    self.assertEqual(x["byTick"][0],0)
                    self.assertEqual((len(x["byTick"]),len(x["byKind"])),(10,5))
                    part = [m for m in split["maps"] if m["profile"]==x["profile"]]
                    self.assertAlmostEqual(sum(x["byKind"]),sum(x["byTick"]))
                    self.assertAlmostEqual(sum(x["byKind"]),sum(sum(m["prior"][1::2]) for m in part))
