"""Small synthetic bindings only. Never reads the campaign archive."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import extract as e


def fixture(index=1):
    game, s, frame = "demo", "h0", 2
    job = dict(episode=game, opening="demo-1", geometry="hall:2:3")
    legal = [17, 9]
    ctx = dict(game=game, seat=s, seq=1, frame=frame, call=1, origin=2, legal=legal,
               geometry=job["geometry"], opening=job["opening"])
    rows = [dict(id=i, values=[0, .5, 0, 1, .75, j]) for j, i in enumerate(legal)]
    wire = json.dumps(dict(context=ctx, packet=dict(version="route-descriptor/1", rows=rows)))
    binding = e.sha(wire.encode())
    ticket = dict(game=game, seat=s, seq=1, call=1, frame=frame, binding=binding)
    goal = legal[index]
    ctrl = [dict(kind=k, data=data, game=game, tick=frame) for k, data in [
        ("life_request", dict(slot=0, id=3, seq=1)),
        ("proposal", dict(ticket=dict(ticket), mask=[True, True], sample=dict(counter=0, index=index))),
        ("choice", dict(ticket=dict(ticket), index=index, target=goal, n=1, source="frozen-six/1"))]]
    calls = [
        (0, "starts", dict(episode=game, ids=[3, 4])),
        (2, "enter", dict(seat=s, origin=2, call=1)),
        (2, "before", dict(seat=s, previous=None)),
        (2, "route_inputs", dict(wire=wire, binding=binding)),
        (2, "ranks", dict(episode=game, seat=s, id=3, frame=2, seq=1, room=2, legal=legal,
                          pick=dict(status="external", actual=goal))),
        (2, "execution", dict(seat=s, seq=1, origin=2, goal=goal, legal=legal)),
        (2, "return", dict(seat=s, call=1, target=goal)),
        (3, "enter", dict(seat=s, origin=7, call=2)),
        (3, "return", dict(seat=s, call=2, target=goal)),
        (4, "seek_enter", dict(seat=s, goal=goal)),
        (4, "execution", dict(seat=s, seq=2, goal=goal, legal=None)),
        (4, "seek_return", dict(seat=s, goal=goal)),
        (6, "closure", dict(episode=game, end=6, counts=dict(h0=2, h1=0), lost=False, fallbacks=0)),
        (6, "senses", dict(episode=game)),
        (6, "positions", dict(episode=game))]
    stream = [dict(episode=game, ordinal=i, frame=t, channel=k, data=d)
              for i, (t, k, d) in enumerate(calls, 1)]
    return stream, job, [3, 4], ctrl


class ExtractTest(unittest.TestCase):
    def test_return_and_cached(self):
        args = fixture()
        rows, length, resumed = e.calls(*args)
        self.assertEqual((length, resumed), (len(args[0]), 1))
        self.assertEqual(rows, [
            dict(game="demo", seat="h0", frame=2, call=1, origin=2, ranked=True, goal=9,
                 options=2, selected=[0., .5, 0., 1., .75, 1.]),
            dict(game="demo", seat="h0", frame=3, call=2, origin=7, ranked=False, goal=9,
                 options=0, selected=None)])
        self.assertTrue(all(type(x) is float for x in rows[0]["selected"]))

    def test_changed_post_and_next_call(self):
        rows = e.calls(*fixture())[0]
        altered = fixture(0)
        altered[0][7]["data"]["origin"] = 777
        other = e.calls(*altered)[0]
        self.assertNotEqual(rows[0]["selected"], other[0]["selected"])
        self.assertEqual([rows[0][k] for k in e.PRE], [other[0][k] for k in e.PRE])

    def test_no_calls(self):
        stream, job, ids, _ = fixture()
        stream = stream[:1]+stream[-3:]
        for i, row in enumerate(stream, 1):
            row["ordinal"] = i
        stream[1]["data"]["counts"]["h0"] = 0
        rows, _, _ = e.calls(stream, job, ids, [])
        entry = e.game_entry("demo", 1, 0, rows, 8, dict(series="test", repeat=1, childSlot="a"))
        self.assertEqual(entry["rows"], 0)
        self.assertIsNone(entry["frameRange"])
        self.assertEqual(entry["seats"], {"h0": 0, "h1": 0})
        self.assertEqual(entry["split"], "replay-only")
        self.assertEqual(entry["firstLine"], 8)

    def test_empty_rank(self):
        stream, job, ids, ctrl = fixture()
        stream = stream[:5]+stream[6:7]+stream[-3:]
        for i, row in enumerate(stream, 1):
            row["ordinal"] = i
        stream[-3]["data"]["counts"]["h0"] = 0
        d = stream[3]["data"]
        obj = json.loads(d["wire"])
        obj["context"]["legal"] = []
        obj["packet"]["rows"] = []
        d["wire"] = json.dumps(obj)
        d["binding"] = e.sha(d["wire"].encode())
        for event in ctrl[1:]:
            event["data"]["ticket"]["binding"] = d["binding"]
        ctrl[1]["data"].update(mask=[], sample=dict(counter=0, index=-1))
        ctrl[2]["data"].update(index=-1, target=0)
        stream[4]["data"].update(legal=[], pick=dict(status="external", actual=0))
        stream[5]["data"]["target"] = None
        rows, _, _ = e.calls(stream, job, ids, ctrl)
        self.assertEqual([rows[0][k] for k in e.POST], [True, None, 0, None])

    def test_bad_bindings(self):
        for reason, mutate in [
            ("episode", lambda r,j,i,c: r[2].update(episode="other")),
            ("before seat", lambda r,j,i,c: r[2]["data"].update(seat="h1")),
            ("context", lambda r,j,i,c: j.update(opening="other")),
            ("return target", lambda r,j,i,c: r[6]["data"].update(target=17)),
            ("return target", lambda r,j,i,c: r[8]["data"].update(target=17)),
            ("return seat", lambda r,j,i,c: r[8]["data"].update(seat="h1")),
            ("target", lambda r,j,i,c: r[6]["data"].pop("target")),
            ("choice ticket", lambda r,j,i,c: c[2]["data"]["ticket"].update(seat="h1")),
            ("proposal ticket", lambda r,j,i,c: c[1]["data"]["ticket"].update(game="other")),
            ("proposal mask", lambda r,j,i,c: c[1]["data"].update(mask=[True, False])),
            ("sample index", lambda r,j,i,c: c[1]["data"]["sample"].update(index=-1)),
            ("counter", lambda r,j,i,c: c[1]["data"]["sample"].update(counter=1)),
            ("wire digest", lambda r,j,i,c: r[3]["data"].update(binding="bad")),
            ("execution goal", lambda r,j,i,c: r[10]["data"].update(goal=17)),
            ("ticket", lambda r,j,i,c: c.pop()),
            ("truncated", lambda r,j,i,c: r.pop())]:
            with self.subTest(reason=reason):
                args = fixture()
                mutate(*args)
                with self.assertRaisesRegex(ValueError, reason):
                    e.calls(*args)

    def test_wrong_l_or_rotation(self):
        pub = dict(step=219, model=e.POLICY["model"], state=e.POLICY["state"])
        lane = dict(role="L", published=pub)
        e.check_lane("a", 1, lane, pub)
        e.check_lane("b", 2, lane, pub)
        with self.assertRaisesRegex(ValueError, "rotation"):
            e.check_lane("a", 2, lane, pub)
        for other in (dict(role="L", published=dict(pub, step=169)),
                      dict(role="L", published=dict(pub, state="other")),
                      dict(role="N", published=None), dict(role="F", published=None)):
            with self.assertRaisesRegex(ValueError, "physical L219 lane"):
                e.check_lane("b", 2, other, pub)


if __name__ == "__main__":
    unittest.main()
