"""Offline tests; only the optional --bank fixture needs the local training archives."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import effect as app

BANK = '--bank' in sys.argv
if BANK:
    sys.argv.remove('--bank')


class FixedObservations(unittest.TestCase):
    def setUp(self):
        self.model = {'base': [0]*6, 'theta': [0.]*64}
        self.choices = [[1.,0.,0.,0.,0.,0.], [0.,1.,0.,0.,0.,0.]]
        self.rows = [('one', 0, self.choices, .5), ('one', 1, self.choices, .1)]

    def test_ties_and_cumulative_boundary(self):
        self.assertEqual(app.score(self.model, self.choices, .5), (0, 1, [.5, .5]))
        self.model['base'][1] = math.log(3)
        k, i, v = app.score(self.model, self.choices, .1)
        self.assertEqual((k, i), (1, 0))
        self.assertAlmostEqual(v[1], .75)

    def test_distribution_is_not_draw_changes(self):
        a = [app.score(self.model, x, u) for _, _, x, u in self.rows]
        self.model['base'][1] = math.log(3)
        b = [app.score(self.model, x, u) for _, _, x, u in self.rows]
        summary = app.compare(self.rows, a, b)
        self.assertEqual((summary['topChanged'], summary['sameDrawChanged']), (2, 0))
        self.assertEqual(summary['topGames'], 1)
        self.assertAlmostEqual(summary['meanTV'], .25)
        with self.assertRaisesRegex(ValueError, 'comparison domain'):
            app.compare(self.rows, a, b[:1])

    def test_order_and_counter(self):
        a = [app.score(self.model, x, u) for _, _, x, u in self.rows]
        self.model['base'][0] = math.log(3)
        b = [app.score(self.model, x, u) for _, _, x, u in self.rows]
        self.assertEqual(app.compare(self.rows, a, b)['drawCounters'], [0])
        with self.assertRaisesRegex(ValueError, 'candidate alignment'):
            app.compare(self.rows, a, [(0,0,[1.])]*2)

    def test_activation_count_and_discrimination(self):
        self.model['theta'][0] = 4.
        self.model['theta'][13] = -4.
        diag = app.sensitivity(self.model, self.rows)
        self.assertEqual(diag['absAbove99'], [2, 4, 0, 0, 0, 0, 0, 0])
        self.assertEqual(diag['meanWithinCallSpan'][1], 0.)
        self.assertAlmostEqual(diag['meanWithinCallSpan'][0], math.tanh(4))
        self.model['theta'][56] = 1.
        self.assertGreater(app.score(self.model, self.choices, .5)[2][0], .5)

    def test_reject_unpublished(self):
        with self.assertRaisesRegex(ValueError, 'publication'):
            app.published('../resident-finished-0000.json', '0'*64)

    @unittest.skipUnless(BANK, 'use --bank for local archives')
    def test_locked_bank(self):
        r = app.report([])
        self.assertEqual(r['inputs'], '38cbab5906fdd04a8b4dac3d3ba1f5c4e7494f87d2dea6a0804746261c3bd117')
        self.assertEqual((r['games'], r['requests'], r['candidates']), (24, 624, 21233))
        for k, top, draw in [('23/79', 18, 40), ('67/79', 0, 3)]:
            obs = r['comparisons'][k]
            self.assertEqual((obs['topChanged'], obs['sameDrawChanged']), (top, draw))
        with self.assertRaisesRegex(ValueError, 'digest'):
            app.published('resident-finished-0204-9f08b52693a45b46.json', '0'*64)


if __name__ == '__main__':
    unittest.main()
