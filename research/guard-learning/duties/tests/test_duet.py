import json
from unittest import TestCase
from unittest.mock import Mock
from zipfile import ZipFile

from patrol import duet
from patrol.quiet_reset import settle_fixtures


class DuetTests(TestCase):
    def test_remove_only_the_verified_pair_and_require_both_checks(self):
        server = Mock()
        base = dict(chars=0, items="empty", doors="", wet="")
        for ids in ([1, 1], [1, 0], [1, 2, 3], [], [True]):
            with self.assertRaises(ValueError):
                settle_fixtures(server, base, ids, lambda _: dict(base, chars=len(ids)))
        with self.assertRaises(ValueError):
            settle_fixtures(server, base, [11, 22], lambda _: dict(base, chars=3))
        server.call.assert_not_called()
        server.call.return_value = dict(queuedIds=[22, 11])
        observe = Mock(side_effect=[dict(base, chars=2), base, dict(base, items="new"), base, base])
        reset = settle_fixtures(server, base, [11, 22], observe)
        server.call.assert_called_once_with("cleanup_entities", ids=[11, 22])
        self.assertTrue(reset["ready"])
        self.assertEqual(reset["frames"], 40)
        server.call.return_value = dict(queuedIds=[11])
        with self.assertRaises(RuntimeError):
            settle_fixtures(server, base, [11, 22], lambda _: dict(base, chars=2))

    def test_paths_must_be_current_and_do_not_bridge_unknown_hulls(self):
        path, end = duet.path_at([1, 4, 6, 10, 1, 11, 3, 12, 3, 13, 2, 14, 0, 15, 9], 0)
        self.assertEqual(end, 15)
        self.assertEqual(path.changes(1, 9), (3, 2))
        self.assertEqual(path.changes(1, 2), ())
        for raw in ([1, 0, 0], [1, -1, 1, 3, 1], [2, 1, 1, 1, 2], [1, 0, 1, 1]):
            with self.assertRaises(ValueError):
                duet.path_at(raw, 0)

    def test_later_path_cannot_be_attributed_to_an_earlier_report(self):
        absent = duet.Path(0, -1, ())
        plan = duet.Path(1, 0, ((30, 3), (40, 4)))
        start = duet.Frame(1, 4, True, 0, absent)
        active = duet.Frame(1, 4, True, 0, plan)
        changed = duet.Frame(3, 2, True, 0, absent)
        later = duet.Frame(4, 2, True, 0, absent)
        p = duet.prediction([start, active, changed, later], 1, 1, 4, absent)
        self.assertEqual((p["sent"], p["available"], p["lag"]), ([], [3, 4], 1))
        self.assertEqual((p["exits"], p["unrestricted"]), ([3], [3, 4]))
        self.assertFalse(duet.prediction([start, changed, active], 1, 1, 4)["available"])

    def test_dwell_must_be_continuous_and_prefix_must_not_look_ahead(self):
        rooms = [1]*18 + [2]*12 + [0]*16 + [2]*10 + [3]*15 + [1]*2
        intervals = list(duet.visits([duet.Frame(r, 0, False, 0, None) for r in rooms], 1))
        self.assertEqual(intervals, [(2, 18, 30), (2, 46, 56), (3, 56, 71)])
        self.assertEqual(duet.covered(intervals), {3})
        self.assertEqual(duet.covered(intervals, 70), set())
        self.assertEqual(duet.covered(intervals, 71, 12), {2, 3})
        for args in ((0, 1), (13, 1), (1, 0)):
            with self.assertRaises(ValueError):
                duet.prefix_totals({}, *args)

    def test_no_forged_delivery_or_counter(self):
        with ZipFile(duet.ARCHIVE) as z:
            t = json.loads(next(z.open("duet.jsonl")))["tracks"][0]
        frames = duet.frames_of(t)
        offers = duet.receipts(t, frames)
        self.assertEqual(len(offers), sum(m[7]-m[6] for m in t["messages"]))
        t["messages"][0][6] += 1
        with self.assertRaisesRegex(ValueError, "receiver counter"):
            duet.receipts(t, frames)
        t["frames"][29][0] += 1
        with self.assertRaisesRegex(ValueError, "hull sample"):
            duet.frames_of(t)

    def test_reroute_is_grounded_in_an_accepted_report_and_a_matching_exit(self):
        with ZipFile(duet.ARCHIVE) as z:
            t = next(t for row in map(json.loads, z.open("choice.jsonl")) for t in row["tracks"]
                     if t["arm"] == "exit" and t["changes"][0] != "none")
        home = t["rooms"][0]
        frames = duet.audit(t, home, home, choice=True)
        self.assertTrue(duet.verify_change(t, frames, home)["via"])
        fields = t["changes"][0].split(",")
        for idx, value, match in ((5, "999", "exit"), (7, "0", "pre-decision"), (0, "130", "window")):
            bad = fields.copy()
            bad[idx] = value
            t["changes"][0] = ",".join(bad)
            with self.assertRaisesRegex(ValueError, match):
                duet.verify_change(t, frames, home)

    def test_missing_fresh_replacement_and_unbalanced_decisions_fail(self):
        with ZipFile(duet.ARCHIVE) as z:
            original = list(map(json.loads, z.open("duet.jsonl")))
            with self.assertRaisesRegex(ValueError, "fresh scenes"):
                duet.passive(original, [])
            with self.assertRaisesRegex(ValueError, "decision test"):
                duet.choices([], [])

    def test_native_reports_and_repeat_controls(self):
        obs, trial = duet.replay()
        self.assertEqual((obs["reused"], obs["reloads"], len(obs["failed"])), (35, 13, 6))
        self.assertEqual((obs["total"]["sent"], obs["total"]["accepted"]), (1138, 1105))
        self.assertEqual((obs["same"]["shared"], obs["same"]["bothFollowed"]), (18, 11))
        self.assertEqual(obs["separate"]["shared"], 0)
        self.assertEqual(duet.prefix_totals(trial["cases"], 12, 15),
                         dict(original=44, goal=51, exit=51, repeat=52))
        self.assertEqual(duet.prefix_totals(trial["cases"], 6, 15),
                         dict(original=25, goal=26, exit=25, repeat=24))
        self.assertEqual(trial["tests"]["repeat"]["sameFirst"], 7)
        for seed, tick in ((21900, 13), (21903, 9), (21909, 11), (21912, 16)):
            self.assertEqual(trial["drift"][seed]["position"], tick)
            self.assertEqual(trial["drift"][seed]["targetMovement"], tick)
        self.assertEqual(trial["drift"][21909]["heads"], 30)
        self.assertEqual(trial["drift"][21909]["clearance"], 4)
        for arm, count, first, visited in (("goal", 14, 12, 8), ("exit", 6, 4, 2)):
            self.assertEqual(trial["tests"][arm]["active"], count)
            self.assertEqual(trial["tests"][arm]["chosenFirst"], first)
            self.assertEqual(trial["tests"][arm]["chosenVisited"], visited)
            self.assertFalse(trial["tests"][arm]["promote"])
            self.assertEqual(trial["againstRepeat"][arm]["net"], -1)
