from types import SimpleNamespace
from unittest import TestCase

from patrol import detours, exit_overlap, opening_reply as reply


class ExitOverlapTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.events = [r for _, group in exit_overlap.replay() for r in group]

    def test_accepted_after_first_decision_once_per_trace(self):
        first = [r for r in self.events if r["kind"] == "release"]
        self.assertEqual(len(first), 144)
        self.assertEqual(len({(r["seed"], r["mode"], r["index"]) for r in first}), 144)
        self.assertTrue(all(r["at"] == r["tick"] == 2 for r in first))
        self.assertEqual(exit_overlap.summarize(first)["outcomes"], {"shared": 55, "stopped": 89})
        self.assertEqual(len({r["seed"] for r in first if r["outcome"] == "shared"}), 16)

    def test_both_crossings_are_needed_and_censoring_is_distinct(self):
        def frame(room, goal):
            return SimpleNamespace(room=room, goal=goal, patrol=bool(goal))
        a = [frame(3, 4), frame(3, 4), frame(4, 5)]
        self.assertEqual(exit_overlap.first_cross(a, 1, 3, 4, 2), (0, 2))
        self.assertEqual(exit_overlap.first_cross(a, 1, 3, 4, 3), (4, 3))
        self.assertIsNone(exit_overlap.first_cross(a[:2], 1, 3, 4, 3))
        a[1] = frame(3, 0)
        self.assertEqual(exit_overlap.first_cross(a, 1, 3, 4, 4), (0, 2))

    def test_receiver_prediction_needs_no_sender_coordinates(self):
        layout = detours.layouts()["B"]
        message = exit_overlap.Report(126, 71, 2)
        estimates = exit_overlap.heads(layout, {126: (0, -320)}, 126, (339, -474), 71, message)
        self.assertEqual(estimates, (120, 120))
        self.assertEqual(exit_overlap.heads(layout, {}, 126, (339, -474), 71, message), (120, None))

    def test_long_detour_crosses_after_first_window(self):
        example = next(r for r in self.events if r["seed"] == 24021 and r["kind"] == "release")
        self.assertEqual(example["exits"], [(120, 237), (0, 242)])
        row = next(r for r in detours.load("reference") if r["seed"] == 24021)
        centres = exit_overlap.waypoint_clock.graphs()[exit_overlap.reach.LAYOUTS[1]][1]
        long = next(exit_overlap.events(row, detours.layouts()["B"], centres, 8))
        self.assertEqual(long["exits"], [(120, 237), (120, 250)])
        self.assertEqual(long["estimates"], example["estimates"])

    def test_later_choice_requires_actual_report(self):
        group = [r for r in self.events if r["kind"] == "choice"]
        self.assertEqual(len(group), 467)
        self.assertTrue(all(0 < r["at"] <= r["tick"] and r["report"] for r in group))
        stats = exit_overlap.summarize(group)
        self.assertEqual((stats["goal"]["warnings"], stats["route"]["warnings"]), (157, 175))
        self.assertEqual((stats["goal"]["outcomes"]["shared"], stats["route"]["outcomes"]["shared"]),
                         (72, 75))


class OpeningReplyTests(TestCase):
    def test_selection_does_not_use_transfer_results(self):
        result = reply.verified()
        self.assertEqual([result[k]["winner"] for k in ("opening-train", "opening-validation", "later-train")],
                         [3, 3, None])
        self.assertTrue(result["fresh"]["regular"]["passed"])
        self.assertFalse(result["fresh"]["slow"]["passed"])
        self.assertEqual(result["fresh"]["slow"]["radio"]["hits"][2:4], [1869, 1869])
        self.assertLess(result["repeat"]["slow"]["totals"]["six-solo"]["full"]-
                        result["repeat"]["slow"]["totals"]["six-solo"]["hand"], 185)

    def test_no_influence_before_receipt_or_from_unavailable_suffix(self):
        rows = reply.read("later-train")
        rows[1]["departures"][0] += 1
        with self.assertRaisesRegex(ValueError, "future"):
            reply.select(rows, "train", later=True)
        original = reply.read("opening-train")
        original[0]["departures"][0] = 1
        with self.assertRaisesRegex(ValueError, "Control revised"):
            reply.select(original, "train")

    def test_paired_margin_cannot_replace_observed_counts(self):
        rows = reply.read("opening-fresh")
        rows[-1]["plan"]["gain"] += 1
        with self.assertRaisesRegex(ValueError, "marker distribution"):
            reply.transfer(rows, "fresh")
        rows = reply.read("opening-fresh")
        rows[-1]["headReply"]["mean"] += .1
        with self.assertRaisesRegex(ValueError, "marker populations"):
            reply.transfer(rows, "fresh")

    def test_projected_control_and_no_contact_cannot_change(self):
        rows = reply.read("opening-repeat")
        row = next(r for r in rows if r.get("duo") and r["radio"])
        row["expected"][5] -= .25
        with self.assertRaisesRegex(ValueError, "control"):
            reply.transfer(rows, "repeat")
        rows = reply.read("opening-fresh")
        row = next(r for r in rows if not r["duo"])
        row["replies"] = [1, 1, 1]
        with self.assertRaisesRegex(ValueError, "Opening reply"):
            reply.transfer(rows, "fresh")

    def test_own_plan_requires_same_first_reply_and_entire_trajectory(self):
        rows = reply.read("opening-fresh")
        report = reply.transfer(rows, "fresh")
        self.assertEqual([p["identicalUsingOwnPlan"] for p in report.values()], [8192, 8192])
        row = next(r for r in rows if r.get("duo") and r["radio"])
        row["ownPlan"]["sameTrace"] -= 1
        with self.assertRaisesRegex(ValueError, "Own-plan"):
            reply.transfer(rows, "fresh")
