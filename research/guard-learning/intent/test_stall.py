"""Synthetic lifecycle checks for an optional observation-only extension."""
from pathlib import Path
import sys
import unittest

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = 'intent'

from .bank import project
from .check_stall import predict, section
from .crosscheck import compare
from .model import attach, dump, head_bounds, initialize
from .session import Access, LEGACY, RENEW, Session
from .stall import HEAD, THRESHOLD, Watch, windows


def tape(n=9, *, moved=None, ranks=(1,), gap=None, seats=('h0',)):
    for i in range(1, n+1):
        for seat in seats:
            yield dict(game='g', seat=seat, call=i, origin=9 if i == moved else 1,
                       frame=30*(i-1)+int(gap is not None and i >= gap),
                       ranked=i in ranks, goal=2, options=3 if i in ranks else 0,
                       selected=[.25]*6 if i in ranks else None)


def raised():
    model = initialize(11)
    attach(model, HEAD)
    model['heads'][HEAD][0][-1] = 3.
    return model


class Stall(unittest.TestCase):
    def test_only_first_per_rank(self):
        _, rows = windows(project('g', None, tape(20, ranks=(1, 10))))
        self.assertEqual([(r.call, r.label) for r in rows], [(5, 1), (14, 1)])
        _, rows = windows(project('g', None, tape(gap=5)))
        self.assertEqual([(r.call, r.status) for r in rows], [(6, 'tail')])

    def test_censoring_even_after_moving(self):
        for options, expected in [
            ({}, ('observed', 1)), (dict(moved=7), ('observed', 0)),
            (dict(moved=6, gap=8), ('gap', None)), (dict(n=8, moved=6), ('tail', None)),
            (dict(ranks=(1, 5)), ('not_kept', None))
        ]:
            result = predict(project('g', None, tape(**options)), raised())[0]
            self.assertEqual((result['status'], result['label']), expected)
            self.assertEqual(result['call'], 5)
            self.assertTrue(result['alarm'])

    def test_earliest_and_denominators(self):
        game = project('g', None, tape(seats=('h0','h1')))
        rows = predict(game, raised())
        self.assertEqual([r['seat'] for r in rows], ['h0','h1'])
        totals = section(rows, .5)
        self.assertEqual(totals['hits'], 2)
        self.assertEqual(totals['firstByGame']['g']['seat'], 'h0')
        self.assertFalse(totals['separates'])
        self.assertIsNone(totals['quietRate'])
        self.assertIsNone(section([], .5)['brier'])

    def test_mask_and_order(self):
        for access, enabled, expect in [
            (Access(True, True), True, RENEW), (Access(True, True), False, LEGACY),
            (Access(True, True, True), True, LEGACY), (Access(False, True), True, LEGACY),
            (Access(True, False), True, LEGACY)
        ]:
            watch, s = Watch('g', 'h0'), Session('g', raised())
            for obs, outcome in project('g', None, tape()).calls:
                ticket = s.begin(obs)
                action = watch.consider(ticket, access, experiment=enabled)
                self.assertEqual(action, expect if obs.call == 5 else LEGACY)
                s.complete(ticket, outcome)
            with self.assertRaisesRegex(ValueError, 'watch order'):
                watch.consider(ticket, access)
            s.end()

    def test_threshold_bound(self):
        model = raised()
        bounds = head_bounds(model, HEAD, THRESHOLD)
        self.assertTrue(bounds['aboveOrEqualPossible'])
        self.assertFalse(bounds['belowPossible'])
        model['heads'][HEAD][0] = [-.01]*16 + [.1]
        bound = head_bounds(model, HEAD, THRESHOLD)
        self.assertFalse(bound['aboveOrEqualPossible'])
        self.assertAlmostEqual(bound['maxLogit'], .26)
        self.assertAlmostEqual(bound['minLogit'], -.06)
        self.assertTrue(head_bounds(model, HEAD, .5)['belowPossible'])
        self.assertTrue(head_bounds(model, HEAD, .5)['aboveOrEqualPossible'])
        for bad in (None, True, 0, 1., float('nan')):
            with self.assertRaises(ValueError):
                head_bounds(model, HEAD, bad)

    def test_readout_crosscheck_near_real_cut(self):
        import math
        game = project('g', None, tape(n=1))
        model = raised()
        model['heads'][HEAD][0][-1] = math.log(4.) - 1e-13
        s = Session('g', model)
        t = s.begin(game.calls[0][0])
        record = dict(game='g', seat='h0', call=1, frame=0, x=t.x, h=t.hidden, logits=dict(t.scores))
        self.assertEqual(compare([game], model, iter([dump(record)]))['thresholds'], 3)
        record['logits'][HEAD] += 2e-13
        with self.assertRaisesRegex(ValueError, 'threshold disagreement'):
            compare([game], model, iter([dump(record)]))


if __name__ == '__main__':
    unittest.main()
