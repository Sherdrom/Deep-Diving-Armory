from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from patrol import native_signal as native


def choice(tick, here, goal, *, count=0, delivery=-1, degree=2):
    return [tick, 0, here, delivery, 2 if count else 0, 4 if count else 0,
            count, int(count > 0 and degree > 1), goal, goal, goal, 0, degree]


class NativeSignalTests(TestCase):
    def test_replay_checks_accepted_updates_without_a_server(self):
        with patch("subprocess.Popen", side_effect=AssertionError):
            n, rows = native.replay()
        self.assertEqual(n, 144)
        self.assertEqual(native.summarize(rows), dict(legs=1066, accepted=1058, window=483, available=479,
            incomplete=90, sameTick=3, decisions=667, traces=141, seeds=48))
        revised = [r for r in rows if r["revised"]]
        self.assertEqual(len(revised), 89)
        self.assertEqual(sum(r["available"] for r in revised), 51)
        self.assertEqual(sum(r["incomplete"] for r in revised), 4)

    def trial(self, reply):
        frames = [SimpleNamespace(room=2, goal=k, patrol=True) for k in (3, 3, 4, 4)]
        frames.append(SimpleNamespace(room=4, goal=4, patrol=True))
        return next(native.legs([choice(1, 2, 3), choice(3, 2, 4)], [reply], frames, [(0, 3, 2, 4, None)]))

    def test_decision_must_already_know_the_new_message(self):
        self.assertFalse(self.trial(choice(3, 1, 2))["available"])
        self.assertTrue(self.trial(choice(3, 1, 2, count=1, delivery=3))["sameTick"])
        with self.assertRaisesRegex(ValueError, "order"):
            self.trial(choice(4, 1, 2, count=1, delivery=4))

    def test_no_decision_credit_on_departure_or_in_a_dead_end(self):
        self.assertFalse(self.trial(choice(5, 1, 2, count=1, delivery=3))["available"])
        self.assertFalse(self.trial(choice(4, 1, 2, count=1, delivery=3, degree=1))["window"])
