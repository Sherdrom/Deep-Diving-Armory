"""Hand-written inputs only. No publication reads."""
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import capacity as c


class CapacityTest(unittest.TestCase):
    def test_shift_invariance(self):
        b = [2., 3., 3., 0.]
        self.assertEqual(c.predict(b, .75), c.predict([s-7 for s in b], .75))
        self.assertEqual(c.centered(b), c.centered([s-7 for s in b]))
        self.assertEqual(c.predict(b, .75)[0], 1)

    def test_first_exact_max_and_cdf_boundary(self):
        self.assertEqual(c.predict([1., 1.], .5), (0, 1, [.5, .5]))
        self.assertAlmostEqual(c.entropy([.5, .5]), math.log(2))
        self.assertEqual(c.predict([1.], .1), (0, 0, [1.]))

    def test_margin_certificates(self):
        for scores, residual, reason in [
            ([1., 0.], [3., 3.], 'keptExactConstant'),
            ([1., 0.], [4., 3.], 'keptBaseAlsoResidualMax'),
            ([1., 0.], [0., .1], 'keptSpanBelowPositiveGap'),
            ([1., .99, 0.], [0., .005, .5], 'keptRivalGainInsufficientOrTie'),
            ([1., 0.], [0., 1.], 'keptRivalGainInsufficientOrTie'),
            ([1., 1.], [0., .01], 'changedBaseTie'),
            ([1., .99], [0., .1], 'changedLowerBase'),
        ]:
            with self.subTest(reason=reason):
                j = c.predict([b+r for b, r in zip(scores, residual)], .1)[0]
                self.assertEqual(c.contest(scores, residual, 0, j), reason)

    def test_feature_blindness_and_flat_base(self):
        # Column 1 has zero base weight. A hidden unit can see it but cannot split duplicates.
        a, b = [1, 0, 0, 1, 1, .2], [1, 1, 0, 1, 1, .2]
        x = [a, b, b]
        base = [c.ref.dot(c.BASE, row) for row in x]
        w = [0.]*64
        w[1] = w[56] = 1.
        pred, report = c.analyze(dict(base=c.BASE, theta=w), [('toy', 9, x, .3)],
                                 [base], [c.predict(base, .3)])
        self.assertEqual(c.top_kind(base[:2], [a, a]), 'identicalSixOnly')
        self.assertEqual(report['flipsByBaseTop'], {'distinctSixTie': 1})
        self.assertEqual(pred[0][0], 1)
        self.assertEqual(pred[0][2][1], pred[0][2][2])
        self.assertEqual(report['relativeSpan'], {'n': 0})
        self.assertEqual(report['zeroBaseSpan'], 1)
        self.assertAlmostEqual(report['hidden'][0]['meanReadoutSpan'], math.tanh(1.))
        self.assertEqual(c.residual(w, x[::-1])[1], c.residual(w, x)[1][::-1])

    def test_saturation_does_not_imply_variation(self):
        w = [0.]*64
        w[6] = 4.
        w[56] = 1.
        x = [[0]*6, [1]*6]
        b = [c.ref.dot(c.BASE, row) for row in x]
        _, report = c.analyze(dict(base=c.BASE, theta=w), [('toy', 11, x, .8)],
                              [b], [c.predict(b, .8)])
        self.assertEqual(report['hidden'][0]['saturatedFraction'], 1.)
        self.assertEqual(report['hidden'][0]['withinSD']['mean'], 0.)
        self.assertEqual(report['partition'], {'keptExactConstant': 1})
        self.assertEqual(report['residualBaseCorrelation']['n'], 0)

    def test_quantiles(self):
        self.assertEqual(c.stats([1, 2, 9, 4])['p50'], 3.)
        self.assertEqual(c.stats([0., 1.])['p95'], .95)

    def test_untrusted_input(self):
        for name, pin in [('../resident-finished-0123-aaaaaaaaaaaaaaaa.json', '0'*64),
                          ('resident-finished-0123-aaaaaaaaaaaaaaaa.json', 'bad'),
                          ('pending.json', '0'*64)]:
            with self.assertRaisesRegex(ValueError, 'name or pin'):
                c.load_head(name, pin)


if __name__ == '__main__':
    unittest.main()
