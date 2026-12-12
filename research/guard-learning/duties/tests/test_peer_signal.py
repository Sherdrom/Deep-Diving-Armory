from copy import deepcopy
import gzip
import json
from unittest import TestCase
from unittest.mock import patch

from patrol import peer_signal as signal


class SignalTests(TestCase):
    @classmethod
    def setUpClass(cls):
        with patch("subprocess.Popen", side_effect=AssertionError):
            cls.groups = signal.verified()

    def test_forks_match_stored_cells_and_no_early_physical_information(self):
        self.assertEqual(len(self.groups), 32)
        self.assertEqual(sum(map(len, self.groups.values())), 8703)
        for events in self.groups.values():
            for event in events:
                self.assertIsNone(event["responses"]["quiet"])
                self.assertEqual(event["cells"][2]["reached"], event["cells"][3]["reached"])
                if not event["sent"]:
                    self.assertEqual(event["cells"][:2], event["cells"][2:])
                if not event["active"]:
                    self.assertEqual(len({c["when"] for c in event["cells"]}), 1)

    def test_direct_release_and_all_four_contrasts(self):
        for split, expected in (
            ("train", (1199, 392, 368, -17, -14, -9, -6, 148, 62)),
            ("validation", (526, 280, 256, -21, -8, -15, -2, 203, 31)),
        ):
            r = signal.summarize(signal.group(self.groups, split))
            self.assertEqual((r["active"], r["normal"]["responses"], r["normal"]["beforeHit"],
                              *(r[k]["gain"]-r[k]["loss"] for k in signal.CONTRASTS),
                              r["maskOld"]["repeats"], r["maskTurn"]["repeats"]), expected)
            for k in ("new", "repeats", "reached", "same", "gap"):
                self.assertAlmostEqual(r["normal"][k] + r["maskTurn"][k],
                                       r["quiet"][k] + r["maskOld"][k], places=5)

    def test_local_range_can_change_after_a_response(self):
        key, r, fork = next((k, r, f) for k, r, f in signal.originals()
                            if k == [3, 1273, 1, 1, 1, 9, 660, 1])
        with gzip.open(signal.ARCHIVE) as saved:
            row = next(q for q in map(json.loads, saved) if q["key"] == key)
        args = (signal.native_layouts()[r["name"]], json.loads(signal.renewal.FILE.read_bytes())["settings"]["Pairs"])
        self.assertEqual(row["stay"]["clipped"], [9, 13])
        self.assertFalse(fork["initial"][13][4])
        self.assertTrue(signal.check(key, r, fork, row, *args)["sent"])
        changed = deepcopy(row)
        changed["stay"]["clipped"].pop()
        with self.assertRaisesRegex(ValueError, "position-only"):
            signal.check(key, r, fork, changed, *args)
        row["token"][0] += 1
        with self.assertRaisesRegex(ValueError, "Different case"):
            signal.check(key, r, fork, row, *args)

    def test_turn_at_the_release_frame_cannot_count_as_early(self):
        original = [[30, 0, 0, 1, 1, 1], [60, 1, 2, 1, 1, 3], [180, 1, 4, 1, 1, 3]]
        other = deepcopy(original)
        other[-1][5] = 2
        self.assertIsNone(signal.peer_turn(original, other, 0, 180))
        self.assertEqual(signal.peer_turn(original, other, 0, 181), 180)

    def test_room_entry_separate_from_dwell_and_simultaneous_arrival(self):
        path = [1, 2, 2, 2, 2, 2, 3, 3, 3, 1] + [3, 1]*5
        self.assertEqual(signal.travel(path, 60), dict(new=1, repeats=2, same=1, first=3))
        self.assertEqual(signal.travel(path, 360), dict(new=0, repeats=1, same=0, first=10))

    def test_wrong_rebuild_is_rejected(self):
        with patch.object(signal, "generate", return_value=b"changed"), self.assertRaisesRegex(ValueError, "Rebuilt"):
            signal.verified(True)


class ResponseTests(TestCase):
    def test_feedback_requires_four_wins_against_matched_inference(self):
        result = signal.responses()
        self.assertIsNone(result["winner"])
        self.assertEqual([round(x, 3) for x in result["minimum"]], [-.307, -.208, -.404])
        slow = result["report"][-1]
        self.assertAlmostEqual(slow["margin"][2], slow["expected"][5]-slow["expected"][8])
        self.assertLess(slow["margin"][2], slow["expected"][5]-max(slow["expected"][:3]))

    def test_arm_order_and_reproduction_are_checked(self):
        rows = list(map(json.loads, signal.RESPONSE.read_bytes().splitlines()))
        rows[0]["ids"][7:] = [-5, -4]
        with self.assertRaisesRegex(ValueError, "Unpaired"):
            signal.deadline.screen(rows, feedback=True)
        with self.assertRaisesRegex(ValueError, "Rebuilt"):
            signal.responses(lambda name, variant: b"")
