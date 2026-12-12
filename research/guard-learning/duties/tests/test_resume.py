from copy import deepcopy
from itertools import product
import json
from unittest import TestCase

from patrol import deviations, first_fork, onset, schedule
from station import resume


class ResumeTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = resume.verified()
        cls.by_seed = {r["seed"]: r["actors"] for r in cls.rows}

    def test_separate_patrol_selection_from_a_new_movement_request(self):
        result = resume.summary(self.rows)
        self.assertEqual(result["pauses"]["outcomes"], {"redirected":8,"resumed":25,"arrived":5,"ended":1})
        reports = result["reports"]
        self.assertEqual(reports["outcomes"], {"arrived":5, "resumed":15})
        self.assertEqual(reports["decisions"], {30:20})
        self.assertEqual(reports["delay"], {30:17,60:2,120:1})
        self.assertEqual((reports["continuousEnd"], reports["unchangedNode"]), (15,1))
        self.assertEqual(reports["seeks60"], {44:17,0:3})
        self.assertEqual(result["listenerFirst"], {"goal":12,"other":5,"ended":3})
        self.assertEqual((result["earlyTwo"],result["returned"]), (14,2))

    def test_no_motion_cannot_be_counted_as_path_progress(self):
        officer = self.by_seed[21601]["resident"]
        pause = officer["pause"]
        self.assertEqual(pause["decision"], {"tick":330, "goal":235})
        self.assertEqual((pause["tick"],pause["seeks60"],pause["until"]), (300,0,420))
        self.assertEqual(pause["nextGoal"], officer["goal"])
        end = self.by_seed[21011]["hunter"]["pause"]
        self.assertEqual(end["status"], "ended")
        self.assertNotIn("nextGoal", end)

    def test_arrival_at_next_poll_is_not_a_redirect(self):
        officer = self.by_seed[21603]["resident"]
        pause = officer["pause"]
        self.assertNotEqual(pause["nextGoal"], officer["goal"])
        self.assertEqual(pause["firstChange"], [pause["until"],officer["goal"]])
        self.assertEqual(pause["status"], "arrived")

    def test_reject_missing_observation(self):
        row = next(r for r in resume.contact.paired_rows() if r["arm"]=="patrol")
        row["survey"][1].pop(str(row["ids"][1]))
        with self.assertRaisesRegex(ValueError, "Missing elite"):
            resume.describe(row)


class ClockTests(TestCase):
    def test_departure_resolution_keeps_old_ceilings(self):
        def frame(t,room,goal):
            return t,[dict(room=room,dest=goal,action="Patrol")]*2
        trace = [frame(1,1,2),frame(30,2,1),frame(180,1,2)]
        links = {(1,2),(2,1)}
        self.assertEqual(list(deviations.departure_ticks(trace,links)),[("arrive",29),("arrive",150)]*2)
        self.assertEqual(list(deviations.departures(trace,links)), [("arrive",1),("arrive",2)]*2)

    def test_retries_distributed_across_dead_end_or_fork(self):
        clock = ((120,"divert",.5),(120,"arrive",.5))
        self.assertEqual(onset.first_exit(clock,1,240), ((120,0,.5),(240,0,.25)))
        self.assertEqual(onset.first_exit(clock,3,240), ((120,0,.5),(120,1,.25),(120,2,.25)))
        self.assertEqual(onset.events(clock,(1,2),0,None,0), (1,0,1,.75,1,.875))

    def test_pause_does_not_delay_an_already_completed_first_leg(self):
        clock = ((120,"arrive",1.),)
        self.assertEqual(onset.events(clock,(1,),0,120,120), (1,0,1,1,1,1))
        self.assertEqual(onset.events(clock,(1,),0,90,120), (0,0,1,0,1,1))
        self.assertEqual(onset.events(clock,(1,),420,None,0), (0,0,0,0,0,0))

    def test_neither_teammate_nor_regression_outcomes_can_leak(self):
        rows = resume.verified()
        graph = {a["origin"]:[0] for r in rows for a in r["actors"].values()}
        graph[0] = [1]
        graphs = {r["layout"]: graph for r in rows}
        clocks = {"mock": ((120,"arrive",1.),)}
        def run(records):
            return [r["actors"]["resident"]["predictions"] for r in onset.paired(records,graphs,clocks)]
        expected = run(rows)
        changed = deepcopy(rows)
        changed[0]["actors"]["hunter"]["onset"] = 60
        self.assertEqual(run(changed)[0],expected[0])
        self.assertNotEqual(run(changed)[1],expected[1])
        for row in changed[16:]:
            for actor in row["actors"].values():
                actor.update(changes=[], onset=1080, pause=None)
        self.assertEqual(run(changed),run(changed[:16]+rows[16:]))
        self.assertEqual(schedule.settings(changed),schedule.settings(changed[:16]+rows[16:]))

    def test_native_rebuild_and_quantization_sensitivity(self):
        results = onset.verified()
        scores = onset.summarize(results)
        self.assertTrue(scores["personalPassed"])
        self.assertFalse(scores["pausedPassed"])
        fine = onset.summarize(results,("regularFine","slowFine"))
        self.assertGreater(fine["fit"]["regularFine"]["personal"], scores["fit"]["regular"]["personal"])
        self.assertLess(fine["check"]["regularFine"]["personal"], scores["check"]["regular"]["personal"])
        self.assertEqual(scores["check"]["observed"], (1/32,0,12/32,0,.5,.25))
        self.assertAlmostEqual(scores["check"]["personalCounts"]["regular"][-1], 1.69, places=2)


class ScheduleTests(TestCase):
    def setUp(self):
        self.data = list(map(json.loads, schedule.FILE.read_text().splitlines()))
        self.controls = list(map(json.loads, first_fork.ORIGIN.read_text().splitlines()))

    def test_same_arms_and_paired_launch_comparisons(self):
        schedule.validate(self.data,self.controls)
        groups = [schedule.summarize(self.data,"six",p,m) for p,m in product(schedule.PROFILES,schedule.MODES)]
        self.assertEqual(groups[2]["hits"], [2386,2317,2575,2575,2490,2573,2569,2518])
        self.assertEqual(groups[6]["historyRadio"][:2], [40,31])
        self.assertLess(groups[6]["historyRadio"][2],0)
        self.assertEqual(schedule.decisions(groups),dict(fullStable=False,historyPass=False))

    def test_one_arm_cannot_change_a_pair_without_its_other_count(self):
        v = self.data[0]["across"][0]
        i = next(i for i,n in enumerate(v) if n)
        v[i] -= 1
        v[i^1] += 1
        with self.assertRaisesRegex(ValueError, "Cross-schedule"):
            schedule.validate(self.data,self.controls)

    def test_control_or_launch_allocation_drift(self):
        changed = deepcopy(self.data)
        changed[0]["expected"][0][0] += .01
        with self.assertRaisesRegex(ValueError, "communication controls"):
            schedule.validate(changed,self.controls)
        self.data[0]["frequencies"][0] += 1
        with self.assertRaisesRegex(ValueError, "allocation"):
            schedule.validate(self.data,self.controls)
