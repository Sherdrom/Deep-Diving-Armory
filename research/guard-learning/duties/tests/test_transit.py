from collections import Counter
from itertools import product
import json
from unittest import TestCase
from unittest.mock import patch

from patrol import duet, first_fork, promise_screen, promises, reach, schedule, transit
from patrol.transit import Point


class TransitTests(TestCase):
    graph = {11:(1,(0,0),(12,)),12:(1,(0,4),(11,21)),21:(2,(3,4),(12,31)),31:(3,(3,12),(21,))}

    def test_first_external_waypoint_includes_approach_but_not_the_remaining_path(self):
        self.assertEqual(reach.route(self.graph,1,(0,-1),3), (16,21,8))
        self.assertEqual(reach.distance(self.graph,1,(0,-1),3), 16)
        self.assertIsNone(reach.route(self.graph,2,(3,4),99))
        self.assertEqual(reach.route(self.graph,1,(0,0),1), (0,None,0))
        # Initial requests and future observations are not visible to the planner.
        self.assertEqual(transit.itinerary(self.graph,Point(0,1,(0,-1),99)),[8,8])
        self.assertEqual(transit.itinerary(self.graph,Point(0,3,(3,12),0)),[8,3])

    def test_midcourse_reassignment_cannot_erase_a_crossing_or_a_return(self):
        rows = [Point(1,1,(0,0),3),Point(2,1,(0,2),0),Point(3,1,(0,3),2),
                Point(4,2,(3,4),0),Point(5,1,(0,3),1)]
        a,b = transit.segments(rows,self.graph)
        self.assertEqual((a["kind"],a["duration"],a["redirected"]),("via",3,True))
        self.assertEqual((b["kind"],b["returned"],b["travel"]),("unplanned",True,None))
        a,b = transit.segments(rows[:-1],self.graph)
        self.assertEqual((b["kind"],b["duration"],b["entered"]),("censored",0,None))
        with self.assertRaisesRegex(ValueError,"Unobserved"):
            transit.segments([rows[0], Point(2,0,(0,0),0)],self.graph)

    def test_censor_ties_and_tail_mass(self):
        curve = transit.Curve([(1,True),(1,False),(2,True),(3,False)])
        self.assertEqual(curve.cdf(1,2),0)
        self.assertEqual(curve.cdf(2,2),.25)
        self.assertEqual(curve.cdf(1000,1),.625)
        self.assertEqual(list(curve.jumps(2)),[(2,.25),(4,.375)])
        with self.assertRaises(ValueError):
            transit.Curve([(0,True)])

    def test_no_route_falls_back_to_the_same_leg_and_never_moves_before_start(self):
        first, second = transit.Curve([(60,True)]), transit.Curve([(120,True),(200,False)])
        model = [(first,second),(second,first)]
        self.assertEqual(transit.events(model,[None,None],60),[1,0,1,.5,1,.5])
        self.assertEqual(transit.events(model,[None,None],240),[0,0,0,0,1,0])
        with self.assertRaisesRegex(ValueError,"No matching"):
            transit.forecast(model,[None,None],Counter())

    def test_leave_out_both_teammates_and_all_later_cases(self):
        ref = {21000:None,21600:None,21001:dict(actors={
            "a":dict(seen=True,onset=60), "b":dict(seen=False,onset=270)})}
        self.assertEqual(transit.starts(ref,21000,True),{60:1})
        self.assertEqual(transit.starts(ref,21000,False,"a"),{270:1})

    def test_only_the_path_at_delivery_and_a_full_six_second_followup_count(self):
        empty = duet.Path(0,-1,())
        plan = duet.Path(1,0,((21,2),(31,3)))
        start = duet.Frame(1,3,True,0,plan)
        actor = [start]*479+[duet.Frame(2,3,True,0,plan)]*120+[duet.Frame(3,4,True,0,empty)]*121
        messages = [(0,359,1,3,empty),(0,360,1,3,plan),(0,361,1,3,plan)]
        with patch.object(duet,"frames_of",return_value=[actor]), patch.object(duet,"receipts",return_value=messages):
            self.assertEqual(list(promises.observe({})),[(0,(1,1,1)),(1,(0,1,1))])

    def test_repeated_reports_cannot_give_one_seed_extra_weight_in_validation(self):
        groups = [{1:[(0,0,0)]*20,2:[(1,1,1)]},{1:[(0,0,0)],2:[(1,1,1)]}]
        self.assertEqual(promises.score(groups,[(0,0,0),(0,0,0)])["loss"],.5)
        self.assertEqual(promises.empirical(groups)[1],(1/21,)*3)


class ReplayTests(TestCase):
    def test_archive_reports_and_gates(self):
        records = transit.cohorts(choices=True)
        stats, people = transit.verified(records)
        self.assertEqual([len(p) for p in people.values()],[32,32])
        self.assertEqual(stats["check"]["mission"]["actual"],[1,0,12,0,16,8])
        self.assertEqual(stats["fit"]["1"]["unknown"],4)
        self.assertEqual(stats["check"]["2"]["returns"],8)
        self.assertFalse(stats["pass"] or stats["rolePassed"])
        scores = promises.verified(records)
        self.assertTrue(scores["pass"])
        self.assertEqual(scores["training"]["counts"],[320,145])
        for cohort in ("original","base"):
            entry = scores[cohort]
            self.assertLess(entry["new"]["byLeg"][0],entry["old"]["byLeg"][0])
            self.assertGreater(entry["new"]["byLeg"][1],entry["old"]["byLeg"][1])

    def test_frozen_controls_and_distinct_replacement_arms(self):
        data = promise_screen.validated()
        entries = [promise_screen.summarize(data,"six",p,m) for p,m in product(schedule.PROFILES,schedule.MODES)]
        for name in ("both","first"):
            self.assertFalse(promise_screen.passed(entries,name))
        self.assertEqual(entries[2]["hits"][5:],[2569,2573,2576])
        self.assertEqual(entries[6]["both"]["radio"][:2],[53,40])
        self.assertLess(entries[6]["both"]["radio"][2],0)
        data[0]["expected"][2][4] += .001
        controls,previous = [list(map(json.loads,p.read_bytes().splitlines())) for p in (first_fork.ORIGIN,schedule.FILE)]
        with self.assertRaisesRegex(ValueError,"schedule controls"):
            schedule.validate(data,controls,previous=previous)

    def test_ceiling_counts_one_hit_per_opening_and_excludes_silent_only_wins(self):
        left, right = [0]*256, [0]*256
        left[1], left[16], left[4+32] = 2,3,4
        right[2+64], right[1+16+32] = 5,1
        bound = promise_screen.ceiling([left,right])
        self.assertEqual(bound,dict(n=15,required=6,bestFixed=5,byGroup=9,
                                  anyPolicy=13,withReports=10,handOnly=2,recovered=12))
        rows = promise_screen.validated()
        slow = promise_screen.summarize(rows,"six","slow","paired")["ceiling"]
        self.assertEqual((slow["required"],slow["anyPolicy"],slow["withReports"]),(2339,2400,2288))

    def test_conflict_screen_retains_losses_and_silent_recoveries(self):
        rows = promise_screen.validated(conflict=True)
        entries = [promise_screen.summarize(rows,*k,conflict=True)
                   for k in product(first_fork.SETS,schedule.PROFILES,schedule.MODES)]
        for r in entries:
            self.assertEqual(sum(r["gained"])-sum(r["lost"]),r["hits"][5]-r["hits"][2])
        self.assertFalse(promise_screen.passed(entries,"conflict"))
        slow = next(r for r in entries if (r["group"],r["profile"],r["mode"])==("six","slow","paired"))
        self.assertEqual((slow["gained"],slow["lost"]),([7,60],[61,5]))
        self.assertEqual(slow["hits"][5:],[2240,2243,2249])
