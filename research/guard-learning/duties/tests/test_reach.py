from copy import deepcopy
from unittest import TestCase

from patrol import order, reach
from patrol.report_window import Request


class RouteReportTest(TestCase):
    def test_indoor_detour_does_not_cross_walls_or_other_vessels(self):
        frame = dict(ship=10, rooms=[[1], [2], [3]], paths=[
            [1, 1, 10, 0, 0, 0, 2, 5, 6, 7], [2, 1, 10, 0, 0, 3, 1, 3],
            [3, 3, 10, 0, 4, 3, 2, 4], [4, 2, 10, 0, 4, 0, 3, 5, 6, 7],
            [5, 1, 11, 0, 2, 0, 1, 4], [6, 0, 10, 0, 2, 0, 1, 4], [7, 1, 10, 1, 2, 0, 1, 4]])
        graph = reach.indoors(frame)
        self.assertEqual(reach.distance(graph, 1, (-1, 0), 2), 11)
        self.assertEqual(reach.distance(graph, 1, (0, 0), 1), 0)
        self.assertIsNone(reach.distance(graph, 2, (4, 0), 9))
        del frame["paths"][1][6]  # Remove the reciprocal link.
        with self.assertRaisesRegex(ValueError, "one-way"):
            reach.indoors(frame)

    def test_judge_checks_same_person_at_next_poll_and_preserves_censoring(self):
        def actor(room):
            return dict(hull=room, dead=False, removed=False, captured=False, down=False)

        source = {0: {"a": actor(3), "b": actor(2)}, 30: {"a": actor(3), "b": actor(2)},
                  60: {"a": actor(2), "b": actor(3)}}
        request = Request(0, "guard", 1, 3, 2, 90)
        def at(delay):
            return reach.status(source, ("a", "b"), request, delay)

        self.assertEqual(at(.5), "present")
        self.assertEqual(at(.51), "moved")
        self.assertEqual(at(1.01), "ended")
        self.assertEqual(at(None), "unmapped")
        source[60]["a"]["down"] = True
        self.assertEqual(at(1), "inactive")
        source[0]["a"]["hull"] = 1
        self.assertEqual(at(1), "empty")

    def test_archived_first_event_per_opening(self):
        stats, cases = reach.review()
        self.assertEqual(len(cases), 32)
        self.assertEqual(stats["repeat"]["counts"]["travel"],
                         dict(present=2, ended=2, inactive=21, moved=3))
        self.assertEqual(stats["repeat"]["present"], [21011, 21608])
        self.assertEqual(stats["sustained"]["n"], 26)
        self.assertEqual(sum(stats["legs"]["counts"].values()), 352)
        self.assertEqual(stats["legs"]["timing"]["n"], 151)
        self.assertEqual(stats["distance"]["far"]["n"], 8)
        shared = stats["shared"]
        self.assertEqual(shared["sameGoal"]["openings"], [21000, 21607, 21608, 21612])
        self.assertEqual(shared["pairedPaths"]["samples"], 13)
        self.assertEqual(shared["bothNodesOutside"]["openings"], [21608])
        self.assertEqual(shared["bothExited"]["openings"], [21612])
        self.assertEqual(shared["comparable"]["samples"], 0)
        self.assertTrue(all(v["repeat"]["span"] > 0 for v in cases.values() if "repeat" in v))


class ArrivalOrderTest(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trial = order.read("test")
        cls.departure = order.read("departure")
        cls.retry = order.read("retry")

    def test_selection_requires_each_grid_member_and_top_four(self):
        train = order.read("train")
        self.assertEqual(order.selection(train), dict(Strength=1.6, Continue=.75, Grace=0))
        train[-1], train[-2] = train[-2], train[-1]
        with self.assertRaises(ValueError):
            order.selection(train)

    def test_both_speeds_and_same_winners_when_radio_is_off(self):
        base = order.results(self.trial)
        self.assertFalse(base["regular"]["passed"])
        self.assertFalse(base["slow"]["passed"])
        self.assertEqual(base["slow"]["totals"]["six-solo"]["full"], 1445)
        self.assertEqual(base["regular"]["radio"]["hits"][2:4], [2199, 2225])
        disconnected = deepcopy(next(r for r in self.trial if not r["local"]))
        disconnected["expected"][3] += .01
        with self.assertRaisesRegex(ValueError, "unsent"):
            order.check(disconnected, None)

    def test_first_tick_and_existing_first_legs_match_both_comparisons(self):
        self.assertEqual(order.starts(), dict(paired=8, same=8, received=7, adjacent=4,
                                             sameExit=4, differentExit=3, incomplete=1))
        depart = order.results(self.departure, self.trial)
        again = order.results(self.retry, self.departure)
        self.assertEqual(depart["regular"]["first"], [4908, 3256, 2752])
        self.assertEqual(depart["regular"]["first"], depart["slow"]["first"])
        self.assertGreater(depart["regular"]["gain"], .01)
        self.assertLess(depart["slow"]["gain"], .01)
        self.assertEqual(again["slow"]["retries"], [213, 216])
        self.assertEqual(again["slow"]["legs"][1]["N"], 813)
        self.assertEqual(again["slow"]["legs"][3]["Expected"], 0)
        self.assertFalse(any(v["passed"] for v in again.values()))

    def test_archived_control_must_be_the_same_condition(self):
        i = next(i for i, r in enumerate(self.departure) if r["duo"] and r["radio"])
        bad = deepcopy(self.departure[i])
        bad["expected"][5] -= .1
        with self.assertRaisesRegex(ValueError, "Changed original"):
            order.check(bad, self.trial[i])
        bad = deepcopy(self.retry[i])
        bad["departure"][1] -= 1
        with self.assertRaisesRegex(ValueError, "Retry readings"):
            order.check(bad, self.departure[i])

    def test_attribution_cannot_change_the_number_of_paired_wins(self):
        i = next(i for i, r in enumerate(self.departure) if r["duo"] and r["radio"])
        bad = deepcopy(self.departure[i])
        bad["legs"][3]["Gain"] += 1
        with self.assertRaisesRegex(ValueError, "gain/loss"):
            order.check(bad, self.trial[i])
        bad = deepcopy(self.departure[i])
        bad["exits"][1]["Expected"] += .002
        with self.assertRaisesRegex(ValueError, "expected gain"):
            order.check(bad, self.trial[i])
