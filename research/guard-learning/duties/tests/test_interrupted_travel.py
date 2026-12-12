from dataclasses import replace
from unittest import TestCase

from patrol import departure_clock as launch, interruption_clock as clock, onset
from patrol import quiet_clock, waypoint_clock as waypoint, waypoint_order
from station import interrupted_travel as travel


def sample(room=1,goal=2,state="Patrol",fresh=True):
    return travel.Sample(room,state,goal,fresh)


OFF = sample(goal=0,state="Listen",fresh=False)
IDLE = sample(fresh=False)
GRAPH = {1:[2,3],2:[1],3:[1]}


def observations(series):
    return list(travel.at_risk(1,"lab",0,series,GRAPH,include_start=True))


class TravelTests(TestCase):
    def test_switch_recovery_does_not_require_a_new_goal(self):
        series = [sample(),OFF,IDLE,sample(),sample(2,1),sample(2,1)]
        s = travel.first_switch(series)
        self.assertEqual((s["at"],s["entry"],s["patrol"],s["request"],s["same"],s["change"]),
                         (30,"unseen",30,60,True,90))
        self.assertEqual(s["remaining"],120)

    def test_entry_at_switch_needs_a_separate_frame_reference(self):
        series = [sample(),replace(OFF,room=2),sample(2,1)]
        s = travel.first_switch(series,[1]*28+[2]*33)
        self.assertEqual((s["entry"],s["nativeEntry"],s["same"]),("samePoll","before",False))
        with self.assertRaisesRegex(ValueError,"clock"):
            travel.first_switch(series,[1]*61)

    def test_prefix_is_causal_and_only_actual_request_restarts_clock(self):
        series = [sample(),OFF,IDLE,sample(),sample(goal=3),IDLE,sample(3,1)]
        obs = observations(series)
        self.assertEqual([s.age for s in obs],[0,30,60,90,0,30,0])
        self.assertEqual([s.state for s in obs[:4]],["request","switched","idle","request"])
        self.assertEqual(observations(series[:4]),obs[:4])
        self.assertEqual([x.age for x in observations([sample()]*20)],list(range(0,241,30)))

    def test_no_implicit_resume_after_inactivity(self):
        s = travel.first_switch([sample(),OFF,sample(0),sample()])
        self.assertTrue(s["lost"])
        self.assertIsNone(s["request"])
        self.assertIsNone(travel.first_switch([IDLE,OFF]))
        self.assertEqual([x.tick for x in observations([sample(),sample(0),IDLE,sample()])],[0,90])

    def test_early_end_or_lost_window_cannot_become_a_miss(self):
        self.assertEqual(travel.outcome([1,2,2,2],0,30),"short")
        self.assertEqual(travel.outcome([1,2,0,2,2],0,30),"lost")
        self.assertEqual(travel.outcome([1,1,1,1,1],0,30),0)
        self.assertEqual(travel.outcome([1,1,1,1,2],0,30),2)
        self.assertEqual(travel.first_entry([1,3,1,2,2],0,30,120),(30,3))

    def test_switch_matching_excludes_own_start_and_wrong_age(self):
        a,b = observations([sample(),OFF])
        info = travel.first_switch([sample(),OFF]+[IDLE]*4)
        x = replace(b,state="request")
        rows = [dict(seed=1,actors=1,changes=[dict(info,slot=0)],cases=[(b,2,None),(x,2,None)]),
                dict(seed=2,actors=1,changes=[],cases=[(replace(x,seed=2,age=60),0,None)])]
        self.assertEqual(travel.matched(rows)["matched"],0)
        rows[1]["cases"].append((replace(x,seed=2),0,None))
        matched = travel.matched(rows)
        self.assertEqual((matched["matched"],matched["changed"],matched["expected"]),(1,1,0))


class ClockTests(TestCase):
    def test_survival_mixture_and_single_exit(self):
        # Half of the first profile already moved. All of the other half are still at risk.
        a = ((120,"arrive",.5),(240,"stay",.5))
        b = ((240,"divert",1.),)
        move,goal = clock.baseline((a,b),2,120)
        self.assertAlmostEqual(move,2/3)
        self.assertEqual(goal,0)
        self.assertEqual(clock.baseline((a,b),1,120),(0,0))

    def test_opening_weights_and_no_lookahead(self):
        x = observations([sample(),OFF])[1]
        train = [dict(seed=1,cases=[(x,2,0)]*15),
                 dict(seed=2,cases=[(replace(x,seed=2),0,2)])]
        prior = (((120,"arrive",1.),),)
        model = clock.Calibration(train,prior)
        with self.assertRaisesRegex(ValueError,"Overlapping"):
            model.predict(x)
        test = replace(x,seed=3)
        raw,elapsed,action = model.predict(test)
        self.assertEqual(raw,(1.,1.))
        self.assertAlmostEqual(elapsed[1],2/3)
        self.assertAlmostEqual(action[0],(1+4*2/3)/6)
        self.assertEqual(model.predict(replace(test,state="idle"))[2],elapsed)
        with self.assertRaisesRegex(ValueError,"Duplicated"):
            clock.Calibration(train+train,prior)

    def test_prior_and_original_entry_probabilities(self):
        a = ((120,"arrive",.5),(120,"stay",.5))
        self.assertEqual(launch.prior(dict(regular=a,slow=a)),(.5,.75,.875))
        self.assertEqual(launch.fit({},(.5,.75,.875)),(.5,.75,.875))
        with self.assertRaisesRegex(ValueError,"Overlapping"):
            launch.assess([dict(seed=1,starts=[])],[dict(seed=1,starts=[])],(.5,.75,.875))

    def test_entry_point_needs_a_link_and_ties_use_position(self):
        graph = {1:(1,(1,0),(3,)),2:(1,(-1,0),(3,)),3:(2,(0,1),(1,2))}
        self.assertEqual(waypoint.origin(graph,(0,0),0,1),(0,0))
        self.assertEqual(waypoint.origin(graph,(0,0),2,1),(-1,0))
        self.assertEqual(waypoint.band(graph,1,(0,0),2),0)
        self.assertIsNone(waypoint.band(graph,1,(0,0),5))

    def test_spatial_smoothing_is_per_opening_and_falls_back_on_empty(self):
        base = (.2,.4,.6)
        cases = {1:[(2,0,(1,1,1))]*20,2:[(1,0,(0,0,0))]}
        curves = waypoint.fit(cases,1,base)
        self.assertEqual(curves[2],base)
        self.assertAlmostEqual(curves[0][0],(1+4*.2)/6)


class ArchiveTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(travel.station_rows())

    def test_real_controls_and_frame_revisions(self):
        a,b = (travel.summary(rows) for rows in (self.rows[:32],self.rows[32:]))
        self.assertEqual((a["all"]["n"],a["all"]["full"],a["all"]["sameWithin"]),(58,56,33))
        self.assertEqual((b["all"]["n"],b["all"]["full"],b["all"]["sameWithin"]),(29,29,14))
        self.assertEqual((b["revisedWindows"],b["uniqueEntries"],b["revisedOpenings"]),(24,9,7))
        self.assertEqual([travel.matched(self.rows[i:i+16])["matched"] for i in (0,16,32)],[4,10,7])
        h = travel.summary(list(travel.hunts()))
        self.assertEqual((h["arrived"],h["missed"]),(52,3))

    def test_clock_decisions_use_all_three_checks(self):
        reports,eligible = clock.screen()
        self.assertFalse(eligible)
        self.assertEqual([r["passed"] for r in reports.values()],[True,False,True])
        self.assertEqual([r["n"] for r in reports.values()],[596,665,665])
        self.assertEqual(reports["last"]["openings"],15)
        prior = launch.prior(onset.clocks())
        self.assertFalse(launch.assess(self.rows[:16],self.rows[16:32],prior)["passed"])
        self.assertTrue(launch.assess(self.rows[:32],self.rows[32:],prior,True)["passed"])

    def test_geometric_forecast_and_exploration_are_separate_gates(self):
        reports,passed = waypoint.screen()
        self.assertTrue(passed)
        self.assertEqual([r["n"] for r in reports.values()],[129,136,136])
        self.assertEqual([r["agree"] for r in reports.values()],[101,97,97])
        self.assertEqual(reports["last"]["origin"]["noPrevious"],dict(n=31,over=16,under=3))
        self.assertEqual(reports["last"]["origin"]["previous"],dict(n=105,over=7,under=13))
        self.assertEqual(reports["last"]["probabilities"],reports["native"]["probabilities"])
        training,winner = waypoint_order.verified()
        self.assertIsNone(winner)
        self.assertEqual([round(r["margin"],2) for r in training],[0,-12.28,-11.44,-5.23,-4.65])

    def test_quiet_repeats_share_seeds_and_cross_map_uses_one_source(self):
        result = list(quiet_clock.report())[-1]
        self.assertEqual((result["openings"],result["n"],result["improved"]),(8,98,5))
        transfer = list(quiet_clock.cross_map())
        self.assertTrue(all(r["fit"]==16 for r in transfer))
        self.assertEqual(sum(r["score"]["proxy"]<r["score"]["clock"] for r in transfer),1)
        self.assertEqual(sum(r["score"]["measured"]<r["score"]["clock"] for r in transfer),4)

    def test_fixed_curve_changes_only_origin_and_preserves_reference_scores(self):
        controls = {(r["layout"],r["native"]):r for r in quiet_clock.cross_map()}
        comparisons = list(quiet_clock.fixed())
        self.assertEqual(len(comparisons),8)
        for r in comparisons:
            previous = controls[r["layout"],r["native"]]
            i = 2 if r["fit"]=="measured" else 0
            self.assertAlmostEqual(previous["score"][r["fit"]],r["scores"][i])
            self.assertEqual(sum(r["counts"].values()),previous["n"])
            self.assertEqual(r["contribution"]["entry"][0],r["contribution"]["entry"][1])
            self.assertLess(r["scores"][2],r["scores"][0])
            self.assertGreaterEqual(r["scores"][1],r["scores"][0])
