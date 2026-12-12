import json
from pathlib import Path
import unittest

from patrol.recross import report, score, warnings


def ascent(ladder=167, *, ground=False, rising=True):
    lower, upper = [0] * 18, [0] * 18
    lower[0], lower[2], lower[7], lower[8] = 158, 280, 1, ladder
    upper[0], upper[2], upper[13] = 115, 282 if rising else 279, int(ground)
    fall = [0] * 18
    fall[0] = 158
    return [lower, upper, fall]


class RecrossTests(unittest.TestCase):
    def test_first_signal_uses_no_future_frames(self):
        history = ascent() * 2
        self.assertEqual(list(warnings(history)), [(6, 158, 115, 167)])
        self.assertFalse(list(warnings(history, wait_for_climb=True)))
        self.assertEqual(list(warnings(history + ascent()[:2], wait_for_climb=True)),
                         [(8, 158, 115, 167)])
        first, onsets = score(ascent() * 5, wait_for_climb=True)
        self.assertEqual(first, {(115, 158): 8})
        self.assertEqual(onsets, {(115, 158): 15})

    def test_intervening_success_and_mismatched_events(self):
        for case in (ascent(5), ascent(ground=True), ascent(rising=False)):
            self.assertFalse(list(warnings(ascent() + case)))
        self.assertFalse(list(warnings(ascent() + ascent(ground=True) + ascent())))
        self.assertFalse(list(warnings(ascent() * 2 + ascent(5), wait_for_climb=True)))

    def test_expiration_and_climbing_back_down(self):
        lower, upper, fall = ascent()
        self.assertTrue(list(warnings(ascent() + [fall] * 596 + ascent())))
        self.assertFalse(list(warnings(ascent() + [fall] * 597 + ascent())))
        self.assertTrue(list(warnings(ascent() + [lower] + [upper] * 90 + [fall])))
        self.assertFalse(list(warnings(ascent() + [lower] + [upper] * 91 + [fall])))
        upper[7] = 1
        self.assertFalse(list(warnings(ascent() + [lower, upper, fall])))

    def test_archived_warning_counts(self):
        path = Path(__file__).resolve().parents[1] / "results/patrol/recross.json"
        self.assertEqual(dict(report()), json.loads(path.read_text()))
