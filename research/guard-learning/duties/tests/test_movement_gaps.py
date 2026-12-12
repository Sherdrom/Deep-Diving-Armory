from copy import deepcopy
from unittest import TestCase

from patrol import entry_points as points, handoff
from station import movement_gaps as gaps, junction_delays as timers


class MovementGapsTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reference = gaps.height.read()[1]
        cls.rows = gaps.read()
        cls.result = gaps.report(cls.rows,cls.reference)
        cls.tasks = {k:gaps.read(k,b,timers.DIGESTS[k]) for k,b in timers.BUILDS.items()}
        cls.reports = {k:timers.report(v,k,cls.reference) for k,v in cls.tasks.items()}

    def test_handovers_preserve_old_endpoint(self):
        r = self.result
        self.assertEqual((r["equal"],r["faster"]),(11,10))
        self.assertEqual((r["short"]["cutoff"],r["full"]["cutoff"]),(8,0))
        self.assertEqual(r["A"]["repeated"],[21606,22404])
        self.assertEqual(r["B"]["repeated"],list(gaps.SEEDS))
        self.assertTrue(r["stable"] and r["screen"])
        self.assertEqual((r["kept"],r["gapCalls"]),(3485,4020))
        self.assertEqual(r["gapExits"],dict(urgent=4013,other=7))
        unmatched = [v for v in r["detail"] if v["cause"] is None]
        self.assertEqual([(v["worker"],v["seed"],v["request"]) for v in unmatched],[(3,22406,330)])

    def test_short_observation_cannot_be_a_full_task(self):
        row = self.rows[0]
        self.assertEqual((row["end"],row["limit"]),("draw",600))
        handoff.verify_encounter(row,row["fixture"],observation_limit=600)
        with self.assertRaisesRegex(ValueError,"Recorded result"):
            handoff.verify_encounter(row,row["fixture"])
        with self.assertRaisesRegex(ValueError,"observation limit"):
            handoff.verify_encounter(row,row["fixture"],observation_limit=900)
        with self.assertRaisesRegex(ValueError,"schedule"):
            gaps.report([dict(row,limit=1800)]+self.rows[1:],self.reference)

    def test_reject_lost_calls_and_false_seek(self):
        row = deepcopy(self.rows[0])
        row["frames"]["movement"].pop(51)
        with self.assertRaisesRegex(ValueError,"sequence"):
            gaps.tape(row)
        row = deepcopy(self.rows[0])
        row["frames"]["movement"][306][9] = 4
        with self.assertRaisesRegex(ValueError,"request count"):
            gaps.tape(row)
        row = deepcopy(self.rows[0])
        next(m for m in row["frames"]["movement"] if m[0]==300)[4] = 1
        with self.assertRaisesRegex(ValueError,"independent poll"):
            gaps.tape(row)

    def test_historical_junctions_do_not_count_unseen_goals(self):
        history = timers.check_history(self.reference)
        self.assertEqual((history["n"],history["pauses"]),(32,19))
        self.assertEqual(sorted(x["expired"] for x in history["expiredChanges"]),[750,960,1470])
        r = self.reports["credit"]
        self.assertEqual((r["wins"],r["gained"],r["lost"]),([6,7],2,1))
        self.assertFalse(r["passed"])
        self.assertTrue(all(not v["deferred"] for v in r["detail"]))
        self.assertTrue(any(v["anyDelay"] for v in r["detail"]))

    def test_route_timing_improves_one_seed_without_promotion(self):
        r = self.reports["route"]
        self.assertEqual(r["wins"],[0,0])
        self.assertEqual(r["summary"][22401]["credit"]["effective"],4)
        self.assertEqual(r["summary"][21605]["credit"]["counts"],dict(missing=3,arrived=1))
        self.assertTrue(all(not x["begin"]["arrivals"] for x in r["summary"].values()))
        self.assertFalse(r["passed"])
        self.assertTrue(all(len(x)==1 and not x[0]["shared"] for x in r["unseen"]))
        missed = [x[0] for x in r["unseen"] if x[0]["seed"]==22401]
        self.assertEqual((sum(v["attempts"] for v in missed),sum(v["noPath"] for v in missed)),(56,55))
        self.assertTrue(all(v["choices"]==[(30,138),(330,320)] for v in missed))

    def test_no_time_credit_from_wrong_branch_or_worker(self):
        row = deepcopy(self.tasks["route"][0])
        t = row["frames"]["movement"]
        next(m for m in t if m[11]==1)[11] = 0
        with self.assertRaisesRegex(ValueError,"per-leg pause"):
            timers.segment(row,"route")
        row = deepcopy(self.tasks["route"][0])
        row["mode"] = "credit"
        with self.assertRaisesRegex(ValueError,"deferred deadline"):
            timers.segment(row,"route")
        with self.assertRaisesRegex(ValueError,"Missing or repeated"):
            timers.report(self.tasks["route"][:-1],"route",self.reference)


class EntryPointTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = points.read()

    def test_separate_directions_and_controls(self):
        r = points.report(self.data)
        self.assertFalse(r["passed"])
        for v in r["points"].values():
            self.assertEqual((v["five"],v["twelve"],v["path"],v["node"],v["maxX"]),(0,0,0,0,0))
        self.assertEqual(r["sides"]["reverse"]["twelve"],0)
        self.assertTrue(all(r["sides"][k]["five"]==4 for k in ("same","east","back")))
        self.assertEqual(len(points.alternate())-1,8)
        self.assertIn(138,timers.neighbors(points.LAYOUT)[398])

    def test_native_samples_and_schedule_cannot_be_swapped(self):
        rows = deepcopy(self.data["sides"])
        rows[0]["tracks"][0]["states"][0] = -1
        with self.assertRaisesRegex(ValueError,"native hull"):
            points.analyze("sides",rows)
        rows = deepcopy(self.data["points"])
        rows[0]["point"] = 1537
        with self.assertRaisesRegex(ValueError,"Wrong route"):
            points.analyze("points",rows)

    def test_crosscheck_legacy_actor_samples_by_opening(self):
        rows = list(points.paired_rows())+points.contact_frames.archive()[0]["new"]
        self.assertEqual(points.previous(rows),dict(seeds=[21005,21009,21609,21615,22401],cases=9,
                                                  requests=dict(unreachable=71,none=1),transitions=0))
