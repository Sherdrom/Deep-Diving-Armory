"""Synthetic contracts only. Run with python3 -I -B -S test_update.py."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check
from check import A, B, new, pair, twin
from update import branch, head
import update as u


def commit(state, plan):
    pin = head.digest(plan)
    return u.commit(state, plan, pin, u.observe(state, plan, pin))


class Contracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = u.initial()
        cls.one = check.first(cls.root)
        cls.pin = head.digest(cls.one)
        cls.lanes = u.observe(cls.root, cls.one, cls.pin)
        cls.middle, cls.rec = u.commit(cls.root, cls.one, cls.pin, cls.lanes)

    def test_numbering_empty_mask_and_cutoff(self):
        self.assertEqual(self.rec['counters'], [8127, 8128, 8129, 8130, 8131, 8133])
        self.assertEqual(self.rec['retired'], [8132, 8134])
        self.assertEqual(self.rec['eligible'], [8127, 8130])
        self.assertEqual(self.lanes[0]['received'], [0])
        self.assertEqual(self.lanes[0]['tickets'][1]['index'], -1)
        self.assertEqual(self.lanes[0]['tickets'][2]['distribution'], [0., 1.])
        self.assertEqual(self.lanes[1]['tickets'][-1]['execution'], 'cutoff')
        self.assertEqual(self.middle['cursor'], 8135)
        self.assertEqual(self.middle['branch']['base']['cursor'], 8127)

    def test_controlled_tie_changes_via_readout(self):
        b, c = self.root['branch'], self.middle['branch']
        self.assertEqual(head.encode(b['base']), head.encode(c['base']))
        self.assertEqual(b['theta'][:64], c['theta'][:64])
        self.assertEqual(check.fixture_output(b)[1:], ([.5, .5], 0))
        self.assertEqual(check.fixture_output(c)[2], 1)
        self.assertEqual(branch.evaluate(c, [A, A], [True, True], None)[1], [.5, .5])

    def test_single_term_and_zero_game_still_divide_by_two(self):
        plan = pair(self.root, 'half', [twin(1, 'h1', 'unsent')], [])
        _, r = commit(self.root, plan)
        g = branch.log_gradient(self.root['branch'], [A, A], [True, True], [.25, .75], 0)
        self.assertEqual(r['gradient'], [-x/2 for x in g])
        self.assertEqual(r['eligible'], [8127])
        self.assertEqual(r['retired'], [8128])

    def test_absence_is_skip_even_with_momentum(self):
        b = self.middle['branch']
        self.assertTrue(any(b['velocity']))
        for i, event in enumerate([new(1, 'h0', [A, B], None),
                                    new(1, 'h0', [], [], 'empty'), new(1, 'h0', [A], [.3])]):
            plan = pair(self.middle, f'skip-{i}', [event], [event])
            state, rec = commit(self.middle, plan)
            self.assertEqual(head.encode(state['branch']), head.encode(b))
            self.assertEqual((rec['status'], rec['gradient'], rec['end']), ('SKIP', None, 8137))
        state, rec = commit(self.middle, pair(self.middle, 'none', [], []))
        self.assertEqual(rec['end'], self.middle['cursor'])
        self.assertNotEqual(head.digest(state), head.digest(self.middle))
        self.assertEqual(u.reload(head.encode(state), head.digest(state)), state)

    def test_explicit_zero_is_distinct_from_absence(self):
        flat = new(1, 'h0', [A, A], [.4, .4])
        child, r = commit(self.middle, pair(self.middle, 'flat', [flat], []))
        self.assertEqual(r['gradient'], [0.]*72)
        self.assertEqual(r['status'], 'ZERO_GRADIENT')
        self.assertEqual(child['branch']['velocity'], [.5*x for x in self.middle['branch']['velocity']])
        # The first two draws both select the same alternative. Opposite returns cancel.
        initial, r = commit(self.root, pair(self.root, 'cancel', [twin(1, 'h0')], [twin(1, 'h1')]))
        self.assertEqual(r['gradient'], [0.]*72)
        self.assertEqual(initial['branch']['theta'], self.root['branch']['theta'])

    def test_no_recompute_on_reentry_or_reordered_results(self):
        other, rec = u.commit(self.root, self.one, self.pin, self.lanes[::-1])
        self.assertEqual((other, rec), (self.middle, self.rec))
        with patch.object(u, 'observe', side_effect=AssertionError('re-issued')):
            unchanged, r = u.commit(self.middle, self.one, self.pin, self.lanes[::-1])
        self.assertIs(unchanged, self.middle)
        self.assertEqual(r, dict(status='REPLAY', consumed=0, updates=0))

    def test_corrupt_column_is_never_legacy(self):
        for ctx in (None, {}, dict(schema=u.LEGACY, values=None),
                    dict(schema=branch.FEATURE, ids=[12, 11], values=[.2, .3]),
                    *[dict(schema=branch.FEATURE, ids=[11, 12], values=v)
                      for v in (None, [], [.2], [True, .3], [0, 0], [.2, 2], [.2, None])]):
            with self.subTest(context=ctx), self.assertRaisesRegex(ValueError, 'column'):
                commit(self.root, pair(self.root, 'bad', [dict(twin(1, 'h0'), context=ctx)], []))
        p = deepcopy(self.one)
        p['games'][0]['events'][0]['context'] = dict(schema=u.LEGACY)
        with self.assertRaisesRegex(ValueError, 'script pin'):
            u.observe(self.root, p, self.pin)
        del p['games'][0]['events'][0]['context']
        with self.assertRaisesRegex(ValueError, 'event fields'):
            commit(self.root, p)

    def test_receipt_cross_seat_mask_and_terminal(self):
        for field, value, why in [('seat', 'h1', 'old ticket'), ('source', 3, 'old ticket'),
                                  ('frame', 0, 'local order')]:
            p = deepcopy(self.one)
            p['games'][0]['events'][3][field] = value
            with self.assertRaisesRegex(ValueError, why):
                commit(self.root, p)
        p = deepcopy(self.one)
        p['games'][0]['terminal']['reward'] = True
        with self.assertRaisesRegex(ValueError, 'terminal'):
            commit(self.root, p)
        ev = dict(twin(1, 'h0'), mask=[False, False])
        with self.assertRaisesRegex(ValueError, 'candidate mask'):
            commit(self.root, pair(self.root, 'mask', [ev], []))

    def test_forged_and_missing_tickets(self):
        for key, value in [('counter', 8128), ('seat', 'h1'), ('index', 1), ('draw', .7)]:
            lanes = deepcopy(self.lanes)
            lanes[0]['tickets'][0][key] = value
            with self.assertRaisesRegex(ValueError, 'behavior mismatch'):
                u.commit(self.root, self.one, self.pin, lanes)
        lanes = deepcopy(self.lanes)
        lanes[1]['tickets'].pop()
        with self.assertRaisesRegex(ValueError, 'behavior mismatch'):
            u.commit(self.root, self.one, self.pin, lanes)
        with self.assertRaisesRegex(ValueError, 'conflicting replay'):
            u.commit(self.middle, self.one, self.pin, lanes)
        with self.assertRaisesRegex(ValueError, 'incomplete results'):
            u.commit(self.root, self.one, self.pin, self.lanes[:1])

    def test_parent_and_reuse(self):
        p = check.second(self.middle)
        with self.assertRaisesRegex(ValueError, 'behavior parent'):
            commit(self.root, p)
        p['games'][0]['id'] = self.one['games'][1]['id']
        with self.assertRaisesRegex(ValueError, 'game reuse'):
            commit(self.middle, p)
        with self.assertRaisesRegex(ValueError, 'counter overflow'):
            u.boundary(2**63-2, [1, 0])

    def test_restore_integrity(self):
        with self.assertRaisesRegex(ValueError, 'state digest'):
            u.reload(head.encode(self.middle), '0'*64)
        for field in ['cursor', 'base', 'theta']:
            state = deepcopy(self.middle)
            if field == 'cursor':
                state['cursor'] += 2
            elif field == 'base':
                state['branch']['base']['velocity'][0] += .1
            else:
                state['branch']['theta'][0] += .1
            with self.assertRaises(ValueError):
                u.reload(head.encode(state), head.digest(state))


if __name__ == '__main__':
    unittest.main()
