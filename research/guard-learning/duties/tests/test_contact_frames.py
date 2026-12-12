from collections import Counter
from copy import deepcopy
from unittest import TestCase

from station import contact_estimate as estimate, contact_frames as frames


class ContactFrameTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.batches, cls.report = frames.archive()

    def test_control_frames_and_independent_checks(self):
        self.assertEqual(self.report["counts"],dict(rounds=32,enabled=28,frames=36390,polls=1241,single=600))
        self.assertEqual(self.report["initial"]["orders"],{"roomFirst":29})
        for name in ("pilot","single"):
            off = [r for r in self.batches[name] if r["reader"]=="off"]
            self.assertEqual(len(off),2)
            self.assertEqual(frames.cases(off),[])
            self.assertTrue(all(not any(r["frames"].values()) for r in off))

    def test_missing_frame_and_mismatched_boundary(self):
        row = deepcopy(self.batches["new"][0])
        row["frames"]["rooms"][30][0] += 1
        with self.assertRaisesRegex(ValueError,"room check"):
            frames.validate(row)
        row["frames"]["rooms"].pop()
        with self.assertRaisesRegex(ValueError,"Missing a frame"):
            frames.validate(row)

    def test_interior_mismatch_and_wrong_first_mark(self):
        row = deepcopy(next(r for r in self.batches["single"] if r["reader"]=="begin"))
        row["frames"]["rooms"][1][4] += 1
        with self.assertRaisesRegex(ValueError,"Single-frame"):
            frames.validate(row)
        row["frames"]["rooms"][1][4] -= 1
        row["frames"]["visits"].pop(0)
        with self.assertRaisesRegex(ValueError,"cumulative sight"):
            frames.validate(row)

    def test_duplicate_or_invalid_observer_and_subject(self):
        row = deepcopy(self.batches["new"][0])
        visits = row["frames"]["visits"]
        t,a,b,x,y = visits[0]
        for event in ([t,a,b,x,y],[t,2,b,x,y],[t,a,3,x,y],[0,a,b,x,y]):
            visits.insert(0,event)
            with self.assertRaisesRegex(ValueError,"observation"):
                frames.validate(row)
            visits.pop(0)

    def test_unobserved_terminal_interval_and_same_frame(self):
        data = dict(rooms=[[1,2,3,4,0] for _ in range(46)],visits=[[31,0,2,1,3]])
        row = dict(frames=data,seed=1,arm="patrol")
        data["rooms"][31][2] = 1
        self.assertEqual(frames.details(data,2,30),{})
        self.assertEqual(frames.details(data,2,1,30),{})
        event = frames.classify(row,2)
        self.assertEqual(event["order"],"samePoll")
        self.assertFalse(event["cross"])
        self.assertEqual(event["miss"],[True,True])
        self.assertEqual(frames.details(data,4),{})
        data["rooms"][31][2] = 3
        self.assertTrue(frames.classify(row,2)["cross"])
        data["visits"].append([31,1,2,3,3])
        self.assertFalse(frames.classify(row,2)["cross"])

    def test_first_observer_and_resampled_order(self):
        rows = self.batches["new"]
        separate = [v for v in frames.cases(rows) if not v["initial"]]
        totals = frames.summarize(separate)
        self.assertEqual((totals["n"],totals["cross"],totals["ever"],totals["missed"]),(15,10,5,[0,0]))
        self.assertEqual(totals["orders"],dict(seenFirst=3,seenOnly=7,roomFirst=2,neither=3))
        self.assertEqual(frames.first_observers(rows),
            dict(roles=dict(resident=4,hunter=2,ordinary=4),links=dict(direct=6,other=4),
                 priorPatrolRequests={1:3,2:7}))
        self.assertEqual(self.report["rankings"][21010][1],["reverse","noOrder","noOrder"])
        self.assertEqual(self.report["rankings"][21609][1],["reverse"]*3)

    def test_disjoint_scoring_without_imputing_an_initial_contact(self):
        self.assertEqual(self.report["bySeed"][22408],[])
        for seed,n,m in ((22400,8,54),(22408,7,52)):
            score = self.report["validation"][seed]
            self.assertEqual((score["n"],score["samples"],score["empty"]),(n,m,[0,0]))
            self.assertTrue(score["passed"])
        row = self.batches["new"][0]
        with self.assertRaisesRegex(ValueError,"duplicate seed"):
            estimate.evaluate([row,row],estimate.connections(),estimate.training(estimate.connections()))

    def test_fallback_and_smoothing(self):
        counts = Counter({(120,"all",1):1,(120,"all",0):2})
        self.assertEqual(estimate.predictions(counts,120,2),((0,.4,.4),(1,1)))
        counts[120,"apart",0] = 1
        self.assertEqual(estimate.predictions(counts,120,1),((0,1/3,1/3),(0,1)))
        with self.assertRaisesRegex(ValueError,"Empty training"):
            estimate.predictions(counts,240,1)

    def test_personal_labels_retain_visitor_and_use_only_personal_evidence(self):
        from station.contact_attribution import compare
        roles = compare(self.batches["new"],self.report["bySeed"])
        self.assertEqual(roles["pair"]["trainingAt18"],[[3,3],[3,5],[0,5]])
        self.assertEqual(roles["hunter"]["trainingAt18"],[[0,0],[3,6],[0,7]])
        for start,missing,n in ((22400,6,54),(22408,10,49)):
            self.assertEqual(roles["pair"]["groups"][start]["teamOnly"],missing)
            self.assertTrue(roles["pair"]["groups"][start]["passed"])
            self.assertTrue(roles["resident"]["groups"][start]["passed"])
            self.assertEqual(roles["hunter"]["groups"][start]["samples"],n)
            self.assertFalse(roles["hunter"]["groups"][start]["passed"])
        self.assertEqual(roles["ordinary"]["groups"][22408]["empty"],[3,3])
