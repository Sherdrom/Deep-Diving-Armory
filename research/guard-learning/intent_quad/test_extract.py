"""Synthetic exercises only. No archive or model needed."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from intent_data.test_extract import GAME, fixture, first
from intent_quad import extract as q


def demo(size=2, selected=None):
    events, requests = fixture(size, selected)
    for i, req in enumerate(requests):
        req["counter"] = 501+2*i
    episode = dict(game=GAME, slot=1, model="original", start=500, requests=requests)
    return events, episode


def read(events, episode):
    q.check_requests(episode, GAME, 1, dict(model="original", cursor=500), 2)
    return q.calls(iter(events), GAME, episode["requests"])


class QuadTest(unittest.TestCase):
    def test_replay_order_and_recovery(self):
        rows, _, restored = read(*demo())
        self.assertEqual(restored, 1)
        self.assertEqual([(r["seat"], r["call"], r["ranked"]) for r in rows],
                         [("h1", 1, True), ("h0", 1, True), ("h0", 2, False)])
        self.assertTrue(all(tuple(r) == q.PRE+q.POST for r in rows))
        self.assertEqual([rows[-1][k] for k in q.POST], [False, 3, 0, None])
        self.assertEqual(rows[0]["selected"], [.5, 1., 0., .5, .9, .2])
        entry = q.game_entry("B", "b", 24, GAME, rows, 7, {})
        self.assertEqual(entry, dict(game=GAME, split="replay-only", group="B", slot="b",
                        index=24, seats=dict(h0=2, h1=1), rows=3, firstLine=7,
                        frameRange=[1, 2], source={}))

    def test_same_pre_different_choice(self):
        a = read(*demo(selected=0))[0][0]
        b = read(*demo(selected=1))[0][0]
        self.assertEqual([a[k] for k in q.PRE], [b[k] for k in q.PRE])
        self.assertNotEqual(a["selected"], b["selected"])

    def test_empty_rank_and_empty_game(self):
        rows, _, _ = read(*demo(0))
        self.assertEqual([rows[0][k] for k in q.POST], [True, None, 0, None])
        g = q.game_entry("A", "a", 0, GAME, [], 1, {})
        self.assertEqual((g["rows"], g["seats"], g["frameRange"]), (0, {"h0": 0, "h1": 0}, None))

    def test_bad_private_stream(self):
        for key, value in [("slot", 0), ("model", "foreign"), ("start", 502), ("game", "other")]:
            with self.subTest(field=key):
                events, ep = demo()
                with self.assertRaisesRegex(ValueError, "personal stream "+key):
                    read(events, dict(ep, **{key: value}))
        events, ep = demo()
        ep["requests"][1]["counter"] = 502
        with self.assertRaisesRegex(ValueError, "draw counter"):
            read(events, ep)
        ep["requests"].pop()
        with self.assertRaisesRegex(ValueError, "request count"):
            read(events, ep)

    def test_wrong_seat_or_goal_and_truncated(self):
        for channel, k, value, error in [("return", "seat", "h0", "return seat"),
                                         ("return", "target", 7, "return target"),
                                         ("ranks", "legal", [3, 7], "wire context")]:
            with self.subTest(channel=channel, field=k):
                events, ep = demo()
                first(events, channel)["data"][k] = value
                with self.assertRaisesRegex(ValueError, error):
                    read(events, ep)
        events, ep = demo()
        with self.assertRaisesRegex(ValueError, "truncated"):
            read(events[:-1], ep)


if __name__ == "__main__":
    unittest.main()
