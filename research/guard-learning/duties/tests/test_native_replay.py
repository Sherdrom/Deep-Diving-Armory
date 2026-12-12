from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from patrol import native_replay as replay


def decision(tick, goal, received=1, head=4, here=1):
    return [tick, tick//120, here, 2 if received else -1, 2 if received else 0,
            head, received, int(bool(head)), goal, goal, goal, 0, 2]


def frame(room, goal=2, patrol=True):
    return SimpleNamespace(room=room, goal=goal, patrol=patrol)


class NativeReplayTests(TestCase):
    def test_complete_offline_reproduction_and_counterfactuals(self):
        with patch("subprocess.Popen", side_effect=AssertionError):
            n, records, paired = replay.verified()
        self.assertEqual(n, 1354)
        full = replay.summary(records)
        self.assertEqual([full[k] for k in ("windows", "eligible", "checked", "changed", "both")],
                         [479, 667, 610, 142, 24])
        revised = [r for r in records if r["revised"]]
        summary = replay.summary(revised)
        self.assertEqual([summary[k] for k in ("windows", "eligible", "checked", "changed", "seeds")],
                         [51, 85, 80, 9, 5])
        self.assertEqual(summary["maps"], {"B": 9})
        self.assertEqual([summary[k] for k in ("originalOverlap", "maskedOverlap", "bothCrossed", "split",
                                               "both", "bothWithRenewals", "bothAnyTime")],
                         [0, 7, 1, 0, 0, 0, 5])
        self.assertEqual(replay.summary(revised, "keep")["changed"], 8)
        exits = replay.exit_summary(list(replay.exits(records)))
        self.assertEqual([exits[k]["n"] for k in ("shared", "split", "unresolved")], [9, 11, 72])
        self.assertEqual([exits[k]["warned"] for k in ("shared", "split", "unresolved")], [2, 0, 2])
        self.assertEqual(exits["shared"]["alternatives"], 2)
        self.assertEqual(exits["shared"]["bothStayed"], 7)
        self.assertEqual([(r["seed"], r["branches"]["tick"], r["keep"])
                          for r in revised if r["branches"] != r["keep"]], [(23706, 271, None)])
        screen = replay.screen(paired)
        self.assertEqual([screen[k] for k in ("traces", "changed", "seeds")], [144, 17, 15])
        self.assertEqual(screen["forecast"]["base"], [23712])
        self.assertEqual(screen["forecast"]["repeat"], [23704, 23705])
        self.assertFalse(screen["enoughChanges"])
        with self.assertRaisesRegex(ValueError, "matched"):
            replay.screen([p for p in paired if p["seed"] != 23712])

    def test_same_frame_delivery_before_and_after_choice(self):
        frames = [frame(1), frame(1), frame(2)] + [frame(2)]*117
        inbox = [(0, 2, 3, 4, None), (0, 2, 3, 0, None)]
        choices = [decision(2, 3)]
        self.assertEqual(list(replay.events(frames, inbox, choices)),
                         [[1, 1], [2, 3, 4], [2], [2, 3, 0], [3, 2], [120, 2]])
        with self.assertRaisesRegex(ValueError, "Future"):
            list(replay.events(frames, [(0, 3, 3, 4, None)], choices))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            list(replay.events(frames, inbox, choices*2))

    def test_before_first_delivery_and_after_first_fork_are_protected(self):
        first = decision(2, 2, 0, 0)
        original = [first, decision(3, 2), decision(4, 3)]
        window = dict(start=2, ticks=(3, 4))
        graph = {1: {2, 3}}
        masked = [first, decision(3, 3, head=0)]
        self.assertEqual(replay.branch(original, window, masked, graph), (1, (original[1], 3)))
        with self.assertRaisesRegex(ValueError, "before delivery"):
            replay.branch(original, window, [decision(2, 3, 0, 0)], graph)
        with self.assertRaisesRegex(ValueError, "Reused"):
            replay.branch(original, window, masked+[decision(4, 2, head=0)], graph)
        with self.assertRaisesRegex(ValueError, "without a change"):
            replay.branch(original, window, [first, decision(3, 2, head=0)], graph)

    def test_mask_cannot_change_clock_history_edges_or_keep_the_head(self):
        original = decision(3, 2)
        for field, value in ((3, 3), (4, 1), (5, 4), (6, 0), (7, 1), (11, 1), (12, 3)):
            bad = decision(3, 2, head=0)
            bad[field] = value
            with self.assertRaisesRegex(ValueError, "hidden plan"):
                replay.branch([original], dict(start=2, ticks=(3,)), [bad], {1: {2, 3}})
        with self.assertRaisesRegex(ValueError, "hidden plan"):
            replay.branch([original], dict(start=2, ticks=(3,)), [decision(3, 4, head=0)], {1: {2, 3}})

    def test_one_mismatch_disqualifies_the_replay(self):
        ref = dict(choices=[decision(3, 2)], actor=0, trace=1)
        bad = decision(3, 2)
        bad[9] = 3
        with self.assertRaisesRegex(ValueError, "reproduce"):
            replay.review([dict(Graph=[[1, 2, 3]], Actors=[{}])], [ref], [dict(original=[bad])])

    def test_arrival_on_replan_frame_and_after_renewal_are_distinct(self):
        choices = [decision(1, 2), decision(3, 2)]
        a = replay.movements([frame(1), frame(1), frame(2, 3)], choices)[1]
        self.assertEqual((a["status"], a["arrival"]), ("direct", 3))
        b = replay.movements([frame(1)]*3+[frame(2)], choices)[1]
        self.assertEqual((b["status"], b["arrival"], b["first"]), ("renewed", 4, 2))
        c = replay.movements([frame(1), frame(1, patrol=False), frame(1), frame(2)], choices)[1]
        self.assertEqual((c["status"], c["arrival"], c["anyEntry"]), ("interrupted", None, 4))
        d = replay.movements([frame(1), frame(1), frame(1, 3)], choices)[1]
        self.assertEqual(d["status"], "changed")
        self.assertEqual(replay.movements([frame(1)], choices[:1])[1]["status"], "censored")

    def test_real_inbox_screen_requires_position_only_after_arrival(self):
        choices = [decision(2, 2, 0, 0), decision(3, 1, head=0, here=2)]
        ref = dict(choices=choices, actor=0, arm="head")
        graph = {1: {2, 3}, 2: {1, 3}}
        alternative = [choices[0], decision(3, 3, head=0, here=2)]
        self.assertEqual(replay.candidate(ref, alternative, graph)["candidate"], 3)
        with self.assertRaisesRegex(ValueError, "Truncated"):
            replay.candidate(ref, choices[:1], graph)
        with self.assertRaisesRegex(ValueError, "Different native"):
            replay.candidate(ref, [choices[0], decision(3, 3, here=2)], graph)
        choices[1] = decision(3, 1, here=2)
        with self.assertRaisesRegex(ValueError, "Ineligible"):
            replay.candidate(ref, [choices[0], decision(3, 3, here=2)], graph)
