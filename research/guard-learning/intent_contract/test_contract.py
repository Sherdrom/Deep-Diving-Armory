"""Hand cases only. No training, launcher, or evidence files."""
import copy
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from intent import model
from intent.head import Head
from intent.perception import History, Observation, Outcome
from intent.session import Access, LEGACY, Session
from intent_contract import check as contract
from policy110 import head as route

OBS = Observation("demo", "h0", 2, 1, 10)
ROW = [.1, .2, .3, .5, .6, .8]
PICK = Outcome(True, 20, 64, ROW)
KEEP = Outcome(False, 20, 0, None)


class ContractTests(unittest.TestCase):
    def test_frozen_inputs(self):
        table = contract.read_table()
        contract.validate(table)
        self.assertEqual(contract.replay(table), 5)

    def test_reject_structural_drift(self):
        for path, value, why in [
            (("model", "enter"), ["game", "seat", "frame", "call", "origin", "goal"], "timing"),
            (("prefix", "columns", 8, "name"), "current_selection", "ordered prefix"),
            (("route", "columns", 0, "name"), "degree", "route order"),
            (("route", "step"), 220, "route identity"),
            (("heads", "move", "role"), "execution", "control boundary"),
            (("profiles", "trial", "proposer"), "renew", "trial profile"),
            (("extensions", "enabled"), True, "extensions closed"),
            (("extensions", "fields", -1, "mask"), "", "reserved fields"),
            (("data", "holdoutAllowed"), True, "split boundary"),
        ]:
            with self.subTest(path=path):
                t = contract.read_table()
                parent = t
                for k in path[:-1]:
                    parent = parent[k]
                parent[path[-1]] = value
                with self.assertRaisesRegex(ValueError, why):
                    contract.validate(t)

    def test_same_frame_and_cache_caps(self):
        hist = History().complete(OBS, PICK)
        for i in range(2, 37):
            obs = OBS._replace(call=i)
            self.assertEqual(hist.enter(obs)[4:7], (0., 0., 0.))
            hist = hist.complete(obs, KEEP)
        x = hist.enter(OBS._replace(frame=902, call=37))
        self.assertEqual(x[4:10], (1.,)*6)
        self.assertEqual(x[10:], tuple(ROW))

    def test_empty_rank_zero_sentinel_and_null_differ(self):
        # Preserve the literal v1 comparator. This bit never grants a movement action.
        next_obs = OBS._replace(origin=0, call=2, frame=3)
        for goal, bits in ((0, (1., 1.)), (None, (0., 0.))):
            x = History().complete(OBS, Outcome(True, goal, 0, None)).enter(next_obs)
            self.assertEqual(x[2:4], bits)
            self.assertEqual(x[8:], (0.,)*8)

    def test_commit_is_personal_and_late(self):
        parent = model.initialize(9)
        sess = Session("demo", parent)
        a = sess.begin(OBS)
        b = sess.begin(OBS._replace(seat="h1"))
        self.assertEqual(a.x, b.x)
        with self.assertRaises(ValueError):
            sess.begin(OBS._replace(call=2))
        sess.complete(b, Outcome(True, 30, 1, [.5]*6))
        self.assertEqual(a.x, model.ZERO)
        sess.complete(a, PICK)
        with self.assertRaises(ValueError):
            sess.complete(a, PICK)
        c = sess.begin(OBS._replace(call=2))
        self.assertEqual(c.x[10:], tuple(ROW))
        self.assertEqual(sess.action(c, Access(True, True)), LEGACY)
        sess.complete(c, KEEP)
        sess.retire("h0")
        with self.assertRaises(ValueError):
            sess.begin(OBS._replace(call=3))
        sess.end()
        new = Session("new", parent)
        with self.assertRaises(ValueError):
            new.begin(OBS)
        self.assertEqual(new.begin(OBS._replace(game="new")).x, model.ZERO)

    def test_route_width_mask_and_draw(self):
        route.validate_input([], [])
        route.validate_input([ROW]*64, [True]*64)
        self.assertEqual(route.pick([], -1, .4), (-1, 0.))
        self.assertEqual(route.pick([0., 1.], 1, .0), (1, 1.))
        for rows, mask in [([ROW], [False]), ([ROW], [1]), ([ROW]*65, [True]*65),
                           ([ROW+[0]], [True]), ([ROW[:3]+[.7]+ROW[4:]], [True])]:
            with self.assertRaises(ValueError):
                route.validate_input(rows, mask)

    def test_registering_reconsider_does_not_wire_the_legacy_session(self):
        dummy = model.initialize(7)
        model.attach(dummy, "reconsider")
        session = Session("demo", dummy, enabled=("move", "reconsider"), control=True)
        session.complete(session.begin(OBS), PICK)
        ticket = session.begin(OBS._replace(frame=62, call=2))
        self.assertEqual(dict(ticket.scores)["reconsider"], 0.)
        self.assertEqual(session.action(ticket, Access(True, True)), LEGACY)
        session.complete(ticket, KEEP)
        session.end()

    def test_inactive_readout_and_detachable_module(self):
        parent = model.initialize(4)
        x = History().complete(OBS, PICK).enter(OBS._replace(call=2))
        old = model.forward(parent, x)
        item = Head(parent, "example")
        expanded = model.parse(item.export())
        self.assertEqual(model.forward(expanded, x, enabled=model.DEFAULT_HEADS), old)
        record = item.save()
        self.assertEqual(Head.restore(parent, record, model.sha(record)).detach(), parent)
        wrong = copy.deepcopy(parent)
        wrong["heads"]["move"][0][-1] += 1
        with self.assertRaises(ValueError):
            Head.restore(wrong, record, model.sha(record))

    def test_zero_projection_math_only(self):
        # Shape expansion is not implemented by the v1 model. Test the migration invariant alone.
        x = (.25, .5, 1.)
        row = (.3, -.2, .5, .7)
        prev = math.tanh(model.dot(row, (*x, 1.)))
        for value, valid in ((0., 0.), (0., 1.), (6., 1.)):
            projected = (*row[:-1], 0., 0., row[-1])
            self.assertEqual(math.tanh(model.dot(projected, (*x, value, valid, 1.))), prev)
        with self.assertRaises(ValueError):
            model.forward(model.initialize(3), model.ZERO+(0., 0.))


if __name__ == "__main__":
    unittest.main()
