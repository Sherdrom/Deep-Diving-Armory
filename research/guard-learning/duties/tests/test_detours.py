from copy import deepcopy
import json
from types import SimpleNamespace
from unittest import TestCase
from zipfile import ZipFile

from patrol import detours, scene_roster


class DetourTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.maps = detours.layouts()
        cls.batches = detours.replay()

    def test_entry_is_not_always_the_route_to_the_landing_point(self):
        graph = {1: (1, (0, 0), (2, 3)), 2: (2, (0, 1), (1,)),
                 3: (3, (1, 0), (1, 4)), 4: (2, (2, 0), (3,))}
        self.assertEqual(detours.shortest(graph, 1, (0, 0), 2, 4), ((2,), (3, 2)))
        self.assertEqual(detours.shortest(graph, 5, (0, 0), 2, 4), (None, None))

    def test_forecast_uses_previous_pose_and_never_post_decision_coordinates(self):
        row = next(r for r in detours.load("forecast") if r["seed"] == 23703 and r["mode"] == "project")
        def sample():
            return next(o for o in detours.observe(row, self.maps["B"]) if o.tick == 86 and o.actor == 0)
        o = sample()
        self.assertEqual((o.previous, o.source, o.goal), (97, 71, 124))
        self.assertEqual(o.landing, (124,))
        self.assertEqual(o.border, (97, 71, 124))
        self.assertEqual(o.path, (97, 119, 144, 124))
        row["tracks"][0]["frames"][85][1:3] = [9000, 9000]
        self.assertEqual(sample(), o)

    def test_missed_paths_remain_unscored(self):
        obs = [o for o in self.batches["forecast"] if o.key == "A" and o.switch]
        report = detours.summarize(obs)
        self.assertEqual([report[k] for k in ("direct", "indirect", "unscored")], [7, 1, 1])
        self.assertEqual(report["flagged"]["border"]["false"], 2)

    def test_border_catches_detours_but_also_rejects_direct_routes(self):
        obs = [o for o in self.batches["forecast"] if o.key == "B"]
        report = detours.summarize(obs)
        self.assertEqual((report["decisions"], report["indirect"], report["direct"]), (278, 49, 212))
        for name, hits, mistakes in (("missing_edge", 20, 0), ("landing", 21, 5), ("border", 49, 33)):
            rule = report["flagged"][name]
            self.assertEqual((rule["detected"], rule["false"]), (hits, mistakes))

    def test_long_routes_can_reach_the_goal_and_cover_intermediate_rooms(self):
        b = self.batches
        old = detours.missing_edges(b["reuse"]+b["empty"])
        new = detours.missing_edges(b["roster"]+b["reference"])
        self.assertEqual((old["reached"], old["transitWithoutArrival"]), (0, 5))
        self.assertEqual((new["reached"], new["followed"], new["transit"]), (13, 13, 18))
        cases = [o for o in b["reference"] if o.seed == 24021 and o.tick == 2 and o.missing_edge]
        self.assertEqual(len(cases), 8)
        self.assertTrue(all(o.crossed == (120, 97, 71) and o.arrived for o in cases))

    def test_simultaneous_first_coverage_is_counted_once(self):
        actor = [SimpleNamespace(room=r) for r in [1]*20+[2]*14+[3]*15]
        self.assertEqual(detours.first_coverage([actor, actor], 1), {3: (49, 0)})


class SceneRosterTests(TestCase):
    @classmethod
    def setUpClass(cls):
        with ZipFile(scene_roster.ARCHIVE) as z:
            cls.roster = list(map(json.loads, z.open("roster.jsonl")))
            cls.pairs = list(map(json.loads, z.open("reference.jsonl")))

    def test_roster_reconstruction_and_recycled_identifiers(self):
        _, results, _ = scene_roster.load("roster")
        self.assertEqual(sum(bool(r["recycled"]) for r in results), 3)
        self.assertEqual(sum(r["ready"] for r in results), 4)
        self.assertTrue(all(not r["lostEver"] and r["persistent"] for r in results))
        changed = deepcopy(self.roster[0])
        changed["observations"][-1]["added"] = []
        with self.assertRaisesRegex(ValueError, "digest"):
            scene_roster.inventory(changed, False)

    def test_sample_time_and_recovery_window(self):
        groups = deepcopy(self.roster)
        groups[0]["observations"][-1]["time"] += .1
        with self.assertRaisesRegex(ValueError, "tick"):
            scene_roster.diagnose(groups)

    def test_matching_ids_alone_do_not_establish_identity(self):
        row = deepcopy(next(r for r in self.pairs if r["seed"] == 24024 and r["mode"] == "reuse"))
        part = row["rounds"][0]
        self.assertTrue(part["reset"]["old"])
        self.assertFalse(part["reset"]["ready"])
        part["reset"]["ready"] = True
        with self.assertRaisesRegex(ValueError, "object and scene"):
            scene_roster.clean(part, row["tracks"][0], True)

    def test_extra_id_does_not_authorize_removal_or_skipping_reload(self):
        row = deepcopy(self.pairs[0])
        part = row["rounds"][0]
        part["reset"]["queued"] = part["observations"][-1]["added"]
        with self.assertRaisesRegex(ValueError, "unique new"):
            scene_roster.clean(part, row["tracks"][0], True)
        row["rounds"].pop()
        with self.assertRaisesRegex(ValueError, "reload cost"):
            scene_roster.check_pair(row, 0, None)

    def test_cost_and_repeatability_gate(self):
        _, results, cases = scene_roster.load("reference")
        self.assertEqual(len(cases), 8)
        self.assertFalse(results["passed"])
        a, b = (results["maps"][key] for key in "AB")
        self.assertEqual((a["reuse"]["loads"], b["reuse"]["loads"]), (8, 4))
        self.assertLess(a["saved"], 0)
        self.assertAlmostEqual(b["fraction"], .4077332, places=6)
        self.assertFalse(b["stable"])
        self.assertEqual(results["overall"]["reuse"]["queued"], 0)
