"""Small in-memory contracts. No real trajectories, scheduler or model needed."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from intent_data import extract as x

GAME = "demo"
VALUES = [[1, 0., .5, .25, 1, .4], [.5, 1, 0, .5, .9, .2]]


def fixture(size=2, selected=None):
    records = []

    def add(channel, tick, **d):
        records.append(dict(episode=GAME, ordinal=len(records)+1, channel=channel, frame=tick, data=d))

    ids = [101, 102]
    add("starts", 0, episode=GAME, ids=ids)
    seq = {"h0": 0, "h1": 0}
    requests = []
    for i, seat in enumerate(("h1", "h0")):
        legal = [7, 3][:size]
        index = size-1 if selected is None else selected
        goal = legal[index] if legal else None
        add("enter", 1, seat=seat, call=1, origin=9)
        add("before", 1, seat=seat, previous=None)
        ctx = dict(game=GAME, seat=seat, frame=1, call=1, seq=1, opening=x.OPENING,
                   geometry=x.GEOMETRY, origin=9, legal=legal)
        packet = dict(version="route-descriptor/1", rows=[
            dict(id=a, values=v) for a, v in zip(legal, VALUES)])
        raw = json.dumps(dict(context=ctx, packet=packet))
        add("route_inputs", 1, wire=raw, binding=x.sha(raw.encode()))
        add("ranks", 1, episode=GAME, frame=1, seat=seat, id=ids[1-i], room=9, seq=1, legal=legal,
            pick=dict(actual=goal or 0, status="external"))
        requests.append(dict(seat=seat, call=1, index=index, rows=VALUES[:size]))
        if legal:
            add("execution", 1, seat=seat, seq=1, legal=legal, origin=9, goal=goal)
            seq[seat] += 1
        add("return", 1, seat=seat, call=1, target=goal)
    add("enter", 2, seat="h0", call=2, origin=4)
    add("return", 2, seat="h0", call=2, target=goal)
    if goal is not None:
        add("seek_enter", 3, seat="h0", goal=goal)
        add("execution", 3, seat="h0", seq=2, legal=None, goal=goal)
        add("seek_return", 3, seat="h0", goal=goal)
        seq["h0"] += 1
    add("closure", 4, episode=GAME, end=4, counts=seq, lost=False, fallbacks=0)
    add("senses", 4, episode=GAME)
    add("positions", 4, episode=GAME)
    return records, requests


def run(pair):
    records, requests = pair
    return x.calls(iter(records), GAME, requests)


def first(records, channel):
    return next(r for r in records if r["channel"] == channel)


class Tests(unittest.TestCase):
    def test_cache_is_not_a_new_request(self):
        rows, _, restored = run(fixture())
        self.assertEqual([r["seat"] for r in rows], ["h1", "h0", "h0"])
        self.assertEqual((len(rows), restored), (3, 1))
        self.assertEqual(tuple(rows[0]), x.PRE+x.POST)
        self.assertEqual(rows[0]["selected"], VALUES[1])
        self.assertTrue(all(type(a) is float for a in rows[0]["selected"]))
        self.assertEqual(rows[-1], dict(game=GAME, seat="h0", frame=2, call=2, origin=4,
                                       ranked=False, goal=3, options=0, selected=None))

    def test_empty_single(self):
        rows, _, resumed = run(fixture(0))
        self.assertEqual((rows[0]["ranked"], rows[0]["options"], rows[0]["selected"],
                          rows[0]["goal"], resumed), (True, 0, None, None, 0))
        self.assertFalse(rows[2]["ranked"])
        self.assertEqual(run(fixture(1))[0][0]["selected"], VALUES[0])

    def test_pre_fields_independent(self):
        a = run(fixture())[0][0]
        altered = fixture(selected=0)
        first(altered[0], "before")["data"]["private"] = 1
        first(altered[0], "positions")["data"]["late"] = [1, 2]
        b = run(altered)[0][0]
        self.assertNotEqual(a["goal"], b["goal"])
        self.assertEqual([a[k] for k in x.PRE], [b[k] for k in x.PRE])

    def test_no_calls_and_split(self):
        rows = [dict(episode=GAME, ordinal=i+1, frame=0 if not i else 4,
                     channel=k, data=dict(episode=GAME, ids=[1, 2], end=4, counts=dict(h0=0, h1=0),
                                          lost=False, fallbacks=0))
                for i, k in enumerate(("starts", "closure", "senses", "positions"))]
        result, _, _ = run((rows, []))
        first_game = x.game_entry(1, "a", 0, GAME, result, 1, {})
        self.assertEqual((first_game["seats"], first_game["frameRange"]), ({"h0": 0, "h1": 0}, None))
        for wave, index, split, batch in ((1, 0, "train", 299), (20, 1, "train", 338),
                                         (21, 0, "validation", 339), (25, 1, "validation", 348)):
            g = x.game_entry(wave, "b", index, GAME, result, 1, {})
            self.assertEqual((g["split"], g["batch"]), (split, batch))

    def test_reject_mutations(self):
        for ch, k, value, why in [
                ("return", "target", 7, "return target"), ("return", "call", 3, "return call"),
                ("return", "seat", "h0", "return seat"), ("enter", "origin", None, "enter"),
                ("before", "seat", "h0", "before seat"), ("route_inputs", "binding", "x", "wire binding"),
                ("ranks", "legal", [3, 7], "wire context"), ("ranks", "id", 101, "rank id"),
                ("execution", "goal", 7, "execution goal"), ("closure", "lost", True, "closure lost")]:
            with self.subTest(ch=ch, k=k):
                f = fixture()
                first(f[0], ch)["data"][k] = value
                with self.assertRaisesRegex(ValueError, why):
                    run(f)

    def test_wrong_episode(self):
        f = fixture()
        first(f[0], "return")["episode"] = "other"
        with self.assertRaisesRegex(ValueError, "row episode"):
            run(f)

    def test_missing_and_rebound(self):
        f = fixture()
        del first(f[0], "return")["data"]["target"]
        with self.assertRaisesRegex(ValueError, "target"):
            run(f)
        f = fixture()
        d = first(f[0], "route_inputs")["data"]
        wire = json.loads(d["wire"])
        wire["context"]["game"] = "other"
        d["wire"] = json.dumps(wire)
        d["binding"] = x.sha(d["wire"].encode())
        with self.assertRaisesRegex(ValueError, "wire context"):
            run(f)
        records, requests = fixture()
        with self.assertRaisesRegex(ValueError, "truncated"):
            run((records[:-1], requests))
        with self.assertRaisesRegex(ValueError, "unsigned ranking"):
            run((records, requests[:-1]))


if __name__ == "__main__":
    unittest.main()
