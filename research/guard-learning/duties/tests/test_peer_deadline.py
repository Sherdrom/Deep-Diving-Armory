from copy import deepcopy
import json
from unittest import TestCase

from patrol import peer_deadline as d


class DeadlineTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.groups = d.verified()

    def test_received_before_contact_and_full_horizon_are_separate(self):
        self.assertEqual(len(self.groups), 32)
        r = d.summarize(self.groups["train", "slow", False, True, "head"])
        self.assertEqual((r["forks"], r["active"], r["changed"]), (938, 668, 399))
        self.assertEqual(r["timing"]["once"], dict(early=23, tie=3, later=84, unseen=392,
                                                   endHit=33, endUnknown=133))
        self.assertEqual((r["gain"], r["loss"], r["fullGain"], r["fullLoss"]), (36, 38, 41, 48))

    def test_second_stop_changes_after_an_announcement(self):
        for split, expected in [("train", (1199, 1125, 392, 329, 51, 4, 51, 80, 97)),
                                ("validation", (526, 514, 280, 184, 49, 1, 49, 49, 70))]:
            events = [e for p, s in d.MODES for e in self.groups[split, p, s, True, "head"] if e["direct"]]
            r = d.summarize(events)
            self.assertEqual(tuple(r[k] for k in ("active", "observed", "signal", "signalSecond",
                                                  "newEarly", "lostEarly", "linked", "gain", "loss")), expected)
            self.assertEqual(sum(r["timing"]["once"].values()), r["active"])

    def test_repeated_origin_and_same_tick_arrival(self):
        graph = [[1, 2], [0], [0]]
        report = [60, 1, 2, 1, 1, 0, 1, 0, 2]
        logs = [report, [180, 0, 0, 1, 1], [180, 1, 2, 0, 1], [300, 1, 0, 1, 1],
                [420, 0, 0, 1, 1], [420, 1, 1, 1, 1]]
        self.assertEqual(d.timing(logs, 1, report, graph), "tie")
        self.assertEqual(d.timing(logs, 1, report, graph, 300), "later")
        self.assertEqual(d.timing(logs, 1, report, graph, 540), "early")
        logs[4][2] = 2
        self.assertEqual(d.timing(logs, 1, report, graph), "endHit")
        self.assertEqual(d.timing(logs[:-1], 1, report, graph), "endUnknown")
        logs[2][2] = 1
        self.assertEqual(d.timing(logs, 1, report, graph, 540), "unseen")

    def test_no_credit_for_response_to_a_missed_report(self):
        graph = [[1, 2], [0], [0]]
        report = [60, 1, 2, 1, 1, 0, 1, 0, 2]
        original = [report, [120, 0, 0, 1, 0, 1], [180, 1, 0, 1, 1, 2],
                    [300, 1, 2, 1, 1, 0], [360, 0, 1, 1, 1, 0]]
        changed = deepcopy(original)
        changed[1][5], changed[2][5], changed[3][2] = 2, 1, 1
        with self.assertRaisesRegex(ValueError, "without"):
            d.response(original, changed, 1, report, graph)
        original[1][4] = changed[1][4] = 1
        r = d.response(original, changed, 1, report, graph)
        self.assertTrue(r["linked"] and r["signalSecond"])
        changed[-1][0] += 120
        with self.assertRaisesRegex(ValueError, "duration"):
            d.response(original, changed, 1, report, graph)

    def test_unchanged_outcome_when_marker_already_found(self):
        self.assertTrue(all(not (r["gain"] or r["loss"] or r["fullGain"] or r["fullLoss"])
                            for events in self.groups.values() for r in events if not r["active"]))

    def test_rebuild_is_byte_exact(self):
        with self.assertRaisesRegex(ValueError, "Rebuilt"):
            d.verified(lambda name, variant: b"")
        with self.assertRaisesRegex(ValueError, "Rebuilt"):
            d.windows(lambda name, variant: b"")


class WindowTests(TestCase):
    def test_all_four_conditions_required(self):
        r = d.windows()
        self.assertEqual([round(x, 3) for x in r["minimum"]], [-0.635, -3.442, -0.215])
        self.assertIsNone(r["winner"])
        self.assertEqual([g["margin"][2] > 0 for g in r["report"]], [True, True, True, False])

    def test_detect_pair_and_path_drift(self):
        rows = list(map(json.loads, d.WINDOW.read_bytes().splitlines()))
        with self.assertRaisesRegex(ValueError, "Missing"):
            d.screen(rows[1:])
        changed = deepcopy(rows)
        changed[0]["pairs"].reverse()
        with self.assertRaisesRegex(ValueError, "Unpaired"):
            d.screen(changed)
        rows[0]["paths"][3] = 0
        with self.assertRaisesRegex(ValueError, "Outcomes"):
            d.screen(rows)
