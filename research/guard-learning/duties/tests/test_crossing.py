from copy import deepcopy
import json
from types import SimpleNamespace
from unittest import TestCase
from zipfile import ZipFile

from patrol.report_window import first_repeat, review
from patrol.crossing import (ARCHIVE, ARMS, BUILDS, check_reuse, compare, events,
                             fixed_deadlines, measure, report, schedule, tasks)


class CrossingTest(TestCase):
    @classmethod
    def setUpClass(cls):
        with ZipFile(ARCHIVE) as archive:
            cls.rows = {k: list(map(json.loads, archive.open(k+".jsonl"))) for k in (*BUILDS, "budget")}

    def test_disjoint_starts_and_paired_order(self):
        seeds = set()
        for batch in BUILDS:
            cases = [schedule(batch, w, j) for w in range(4) for j in range(6)]
            self.assertEqual(len({seed for _, seed, _, _ in cases}), 24)
            self.assertTrue(all(set(order) == set(ARMS[batch]) for _, _, _, order in cases))
            for _, seed, _, _ in cases:
                self.assertNotIn(seed, seeds)
                seeds.add(seed)
        for route in ("far", "near", "control"):
            self.assertEqual(sum(order[0] == "distance" for key, _, _, order in cases if key == route), 4)

    def test_timeout_followed_by_incidental_entry_is_not_success(self):
        result = report(self.rows["long"], "long")
        self.assertTrue(result["passed"])
        far = result["groups"]["far"]
        self.assertEqual((far["stock"]["confirmed"], far["progress"]["confirmed"],
                          far["progress"]["late"], far["open"]["confirmed"]), (0, 0, 2, 8))
        self.assertEqual(far["open"]["descent"], 8)

    def test_timing_bounds_include_rounding_and_exclude_arrival_check(self):
        data = fixed_deadlines(self.rows["long"], [5, 9, 10, 11])
        self.assertEqual([data[str(k)]["far"] for k in (5, 9, 10, 11)], [[0, 0], [0, 0], [3, 5], [8, 8]])
        self.assertEqual(data["5"]["control"], [8, 8])
        for invalid in (0, -1, 12.1, float("nan")):
            with self.assertRaises(ValueError):
                fixed_deadlines(self.rows["long"], [invalid])

    def test_reused_scene_requires_two_checks(self):
        row = deepcopy(self.rows["long"][0])
        check_reuse(row)
        row["resets"][0]["checks"][-2]["chars"] = 1
        with self.assertRaisesRegex(ValueError, "two matching"):
            check_reuse(row)

    def test_distance_limits_and_paired_start(self):
        groups = report(self.rows["distance"], "distance")["groups"]
        self.assertEqual(groups["far"]["distance"]["limits"], [720]*8)
        self.assertEqual(len(groups["far"]["gained"]), 8)
        for key in ("near", "control"):
            self.assertFalse(groups[key]["lost"])
            self.assertTrue(max(groups[key]["distance"]["limits"]) < 720)
        row = deepcopy(self.rows["distance"][0])
        t = next(t for t in row["tracks"] if t["arm"] == "distance")
        t["states"][-1] = -1
        with self.assertRaisesRegex(ValueError, "native hull"):
            measure(t, row["key"], row["dx"], "distance")

    def test_deadline_receipts_are_consecutive_and_match_the_same_leg(self):
        row = dict(arm="distance", survey=[{}, {}], turns=[{"1": ""}, {"1": ""}],
                   budgets=[{"1": "1:2,126,128,301,720,1280,0"}, {"1": "2:2,128,128,603,720,60,4"}])
        data, unresolved = events(row)
        self.assertEqual((len(data), unresolved), (2, 0))
        with self.assertRaisesRegex(ValueError, "Unmatched"):
            events(dict(row, arm="patrol"))
        row["budgets"][1]["1"] = "2:3,128,128,603,720,60,4"
        with self.assertRaisesRegex(ValueError, "Unmatched"):
            events(row)
        row["budgets"][1]["1"] = "4:"
        with self.assertRaisesRegex(ValueError, "duplicated"):
            events(row)

    def test_partial_or_mislabelled_triple_fails(self):
        with self.assertRaises(ValueError):
            tasks(self.rows["budget"][:-1])
        with self.assertRaises(ValueError):
            tasks(self.rows["budget"] + self.rows["budget"][:1])

    def test_activation_is_required_for_attribution(self):
        rows = {n: {"patrol": {"win": 0}, "distance": {"win": 1, "used": int(n == 5)}} for n in range(6)}
        d = compare(rows, "distance", "patrol")
        self.assertEqual((len(d["gained"]), d["gainedActive"], d["p"]), (6, [5], .03125))

    def test_task_counts_match_controller_receipts(self):
        summary = tasks(self.rows["budget"])
        self.assertEqual([summary["total"][k]["wins"] for k in ("patrol", "distance", "uniform")], [11]*3)
        self.assertEqual(summary["total"]["distance"]["arrived"], 4)
        self.assertEqual(summary["tests"]["distance"]["lostActive"], [21603])
        self.assertFalse(any(trial["passed"] for trial in summary["tests"].values()))
        self.assertEqual(len(summary["cases"][21608]["patrol"]["conflicts"]), 16)

    def test_repeat_requires_two_receipt_updates_and_a_new_request(self):
        actor = "41"
        state = {actor: dict(hull=1, down=False, dead=False, captured=False, removed=False)}
        def frame(t, count, seeks):
            reading = SimpleNamespace(accepted=count, last_report=3, age=20, clue=3, cue="Report",
                                      patrol=2, issued=2, action="Patrol", seeks=seeks)
            return t, state, {actor: reading}, {actor: SimpleNamespace(seeks=1)}
        initial = frame(30, 2, 2)
        for alternative in (frame(60, 2, 2), frame(60, 3, 1), frame(180, 3, 2)):
            self.assertIsNone(first_repeat([initial, alternative], [actor]))
        self.assertEqual(first_repeat([initial, frame(150, 3, 2)], [actor]), (150, actor, 3))

    def test_disappearing_positions_are_not_counted_as_movement(self):
        a, b = review()
        self.assertEqual((a["repeated"], b["repeated"]), (12, 16))
        self.assertEqual((a["both"], b["both"]), (0, 2))
        self.assertEqual(b["afterTwo"], dict(present=5, inactive=10, moved=1))
        self.assertEqual(a["counts"][4], dict(present=2, absent=9, ended=1))
