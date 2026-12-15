"""Handwritten call sequences. No archives, native binaries or model involved."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from intent_opportunities.timeline import scan
from validation_series.summary import sha


class Demo:
    def __init__(self):
        self.raw, self.events = [], []
        self.calls = self.seq = self.ranks = 0
        self.add(0, "starts", episode="demo", ids=[11, 12])

    def add(self, t, channel, **data):
        self.raw.append(dict(episode="demo", ordinal=len(self.raw)+1, frame=t, channel=channel, data=data))

    def enter(self, t, origin=5):
        self.calls += 1
        self.add(t, "enter", seat="h0", call=self.calls, origin=origin)

    def ret(self, t, selected=None, origin=5, target=9):
        self.add(t, "return", seat="h0", call=self.calls, target=target)
        self.events.append(dict(game="demo", seat="h0", frame=t, origin=origin, call=self.calls,
                                goal=target, ranked=selected is not None, options=2 if selected else 0,
                                selected=selected))

    def cache(self, t, origin=5, target=9):
        self.enter(t, origin)
        self.ret(t, origin=origin, target=target)

    def fresh(self, t=2, expiry=False):
        self.enter(t)
        if expiry:
            self.close(t, "failed", "native_deadline")
        self.ranks += 1
        self.seq += 1
        self.add(t, "before", seat="h0", previous=None if not expiry else self.raw[-1]["data"])
        ctx = dict(game="demo", seat="h0", frame=t, call=self.ranks, seq=self.seq, origin=5,
                   legal=[7, 9], opening="opening", geometry="geometry")
        values = [1., .1, 0., .25, .5, .2]
        wire = json.dumps(dict(context=ctx, packet=dict(version="route-descriptor/1",
                    rows=[dict(id=7, values=[0]*6), dict(id=9, values=values)])))
        self.add(t, "route_inputs", wire=wire, binding=sha(wire.encode()))
        self.add(t, "ranks", episode="demo", id=11, room=5, legal=[7, 9], seat="h0", seq=self.seq,
                 frame=t, pick=dict(actual=9, status="external"))
        self.add(t, "execution", seat="h0", origin=5, goal=9, seq=self.seq, legal=[7, 9])
        self.ret(t, values)
        self.issued, self.requests, self.start, self.legal = None, 0, t, [7, 9]
        return self

    def send(self, t=2, resume=False):
        self.add(t, "seek_enter", seat="h0", origin=5, goal=9, active=0 if resume else self.seq)
        if resume:
            self.seq += 1
            self.issued, self.requests, self.start, self.legal = None, 0, t, None
            self.add(t, "execution", seat="h0", goal=9, origin=5, seq=self.seq, legal=None)
        for k in ("callback", "callback_return", "seek_return"):
            self.add(t, k, seat="h0", seq=self.seq, goal=9)
        if self.issued is None:
            self.issued = t
        self.requests += 1
        return self

    def close(self, t=100, outcome="completed", reason="entered"):
        self.add(t, "actions", episode="demo", actor="h0", seq=self.seq, origin=5, target=9,
                 legal=self.legal, start=self.start, issued=self.issued, requests=self.requests,
                 end=t, outcome=outcome, reason=reason)

    def read(self, altered_side=False):
        self.add(200, "closure", episode="demo", end=200, counts=dict(h0=self.seq, h1=0),
                 lost=False, fallbacks=0)
        for k in ("senses", "positions"):
            self.add(200, k, episode="demo")
        acts = [dict(x["data"]) for x in self.raw if x["channel"] == "actions"]
        if altered_side:
            acts[0]["seq"] += 1
        return scan(dict(game="demo", split="train", firstLine=31), "main", self.events,
                    enumerate(self.raw, 201), enumerate(acts, 10), "opening", "geometry")


class Tests(unittest.TestCase):
    def test_first_and_repeated(self):
        d = Demo().fresh().send()
        for t in (61, 62, 62, 90):
            d.cache(t)
        d.close()
        r, = d.read()
        self.assertEqual((r["call"], r["frame"], r["start"], r["issued"], r["end"], r["label"]),
                         (3, 62, 2, 2, 100, 0))
        self.assertEqual((r["eventLine"], r["rankEventLine"], r["actionsLine"]), (33, 31, 10))
        self.assertLess(r["issuedLine"], r["enterLine"])
        self.assertLess(r["returnLine"], r["actionLine"])

    def test_expiry_between_enter_and_before_forces_rerank_even_same_goal(self):
        d = Demo().fresh().send()
        d.fresh(62, expiry=True).send(62)
        d.cache(121)
        d.cache(122)
        d.close(165)
        r, = d.read()
        self.assertEqual((r["frame"], r["seq"], r["rankCall"]), (122, 2, 2))

    def test_expiry_same_frame_order(self):
        before = Demo().fresh().send()
        before.close(62, "failed", "native_deadline")
        before.cache(62)
        self.assertEqual(before.read(), [])
        after = Demo().fresh().send()
        after.cache(62)
        after.close(62, "failed", "native_deadline")
        r, = after.read()
        self.assertEqual(r["label"], 1)
        self.assertLess(r["returnLine"], r["actionLine"])

    def test_never_issue_or_issue_after_enter(self):
        d = Demo().fresh()
        d.cache(65)
        d.close(66, "interrupted", "expired_unissued")
        self.assertEqual(d.read(), [])
        d = Demo().fresh()
        d.cache(74)
        d.send(74)
        d.cache(74)
        d.close(90)
        r, = d.read()
        self.assertEqual((r["call"], r["issued"]), (3, 74))

    def test_interruption_and_unranked_recovery(self):
        d = Demo().fresh().send()
        d.close(30, "interrupted", "policy_change")
        d.send(45, resume=True)
        d.cache(110)
        d.close(130)
        self.assertEqual(d.read(), [])

    def test_origin_target_and_null_return(self):
        d = Demo().fresh().send()
        d.cache(62, 0)
        d.cache(63, 9)
        d.cache(64, target=None)
        d.cache(65, 6)
        d.close()
        r, = d.read()
        self.assertEqual((r["origin"], r["frame"]), (6, 65))

    def test_null_is_not_negative(self):
        for terminal in [("interrupted", "contact"), ("censored", "episode_end"),
                         ("failed", "unknown"), (None, None), None]:
            d = Demo().fresh().send()
            d.cache(62)
            if terminal is not None:
                d.close(100, *terminal)
            r, = d.read()
            self.assertIsNone(r["label"])
            self.assertEqual(r["end"], None if terminal is None else 100)

    def test_feedback_and_suffix_do_not_enter_snapshot(self):
        samples = []
        for outcome, reason in [("failed", "native_deadline"), ("completed", "entered")]:
            d = Demo().fresh().send()
            d.cache(62)
            d.close(98, outcome, reason)
            d.fresh(103)
            d.raw[-5]["data"]["previous"] = {"unseen": reason}
            d.close(130, "interrupted", "expired_unissued")
            r, = d.read()
            self.assertNotIn("previous", r)
            samples.append({k: v for k, v in r.items() if k not in ("outcome", "reason", "label")})
        self.assertEqual(*samples)

    def test_mismatch_refused(self):
        for event, field, value, reason in [
                ("callback_return", "seat", "h1", "ownership"),
                ("seek_return", "seq", 2, "binding"),
                ("actions", "actor", "h1", "orphan action"),
                ("actions", "episode", "elsewhere", "foreign data"),
                ("actions", "issued", 3, "closure binding"),
                ("actions", "target", 8, "closure binding"),
                ("return", "target", 10, "rank target")]:
            with self.subTest(event=event, field=field):
                d = Demo().fresh().send()
                d.cache(62)
                d.close()
                next(x for x in d.raw if x["channel"] == event)["data"][field] = value
                with self.assertRaisesRegex(ValueError, reason):
                    d.read()

    def test_bank_and_side_table_disagreement(self):
        for side in (True, False):
            d = Demo().fresh().send()
            d.cache(62)
            d.close()
            if not side:
                d.events[1]["ranked"] = True
            with self.assertRaisesRegex(ValueError, "actions side table" if side else "reviewed event"):
                d.read(side)

    def test_no_enter(self):
        self.assertEqual(Demo().read(), [])


if __name__ == "__main__":
    unittest.main()
