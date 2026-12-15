"""Closed-form examples; no game, publication, model creation or bank required."""
import math
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from leverage import change, inner, measure, moment


class HandTests(unittest.TestCase):
    def test_binary(self):
        # One feature + bias + one readout. D0=(0,1,0), D1=(.75,.75,.5).
        p = [.25, .75]
        jac, m = measure([[0,1],[1,1]], [[0],[.5]], [1], p)
        self.assertEqual(jac, [[-.5625,.1875,-.375],[.1875,-.0625,.125]])
        self.assertEqual(m['hidden'], .1875*(.75**2+.25**2))
        self.assertEqual(m['readout'], .1875*.5**2)
        self.assertEqual(m['trace'], 42/256)
        self.assertAlmostEqual(m['trace'], m['raw'] - m['common'])

    def test_common_translation(self):
        _, m = measure([[1,1]]*2, [[.5]]*2, [2], [.25,.75])
        self.assertEqual(m['trace'], 0)
        self.assertEqual(m['common'], m['raw'])
        self.assertGreater(m['raw'], 0)

    def test_saturation_is_not_a_zero_test(self):
        _, m = measure([[0,1],[1,1]], [[-1],[1]], [1], [.5,.5])
        self.assertEqual(m['hidden'], 0)
        self.assertEqual(m['readout'], 1)
        self.assertEqual(m['units'][0]['saturated'], 2)

    def test_zero_readout(self):
        _, m = measure([[0,1],[1,1]], [[0],[.5]], [0], [.5,.5])
        self.assertEqual(m['hidden'], 0)
        self.assertEqual(m['readout'], 1/16)

    def test_pair_identity(self):
        # Fisher trace also equals half the expected pairwise squared contrast.
        p = [.125,.25,.625]
        aug = [[0,1],[.5,1],[1,1]]
        h = [[.2,-.1],[.3,.2],[.5,-.3]]
        jac, m = measure(aug, h, [2,-.5], p)
        value = sum(p[i]*p[j]*math.dist(jac[i], jac[j])**2 for i in range(3) for j in range(i))
        self.assertAlmostEqual(value, m['trace'])
        _, reverse = measure(aug[::-1], h[::-1], [2,-.5], p[::-1])
        self.assertAlmostEqual(reverse['trace'], value)

    def test_local_vs_finite(self):
        # Only the readout contribution moves. Nonlinear softmax normalization remains.
        p = [.5,.5]
        x = [[0]*6+[1], [1]+[0]*5+[1]]
        h = [[0]*8, [.5]+[0]*7]
        jac, _ = measure(x, h, [0]*8, p)
        start = ([0,0], p, 0, 1, h, jac)
        end = ([0, math.log(3)], [.25,.75], 1, 1, None, None)
        d = change(start, end, x, [0]*8, [0]*56+[2*math.log(3)]+[0]*7)
        self.assertAlmostEqual(d['local'], .5*math.log(3))
        self.assertAlmostEqual(d['nonlinear'], 0)
        self.assertAlmostEqual(d['error'], d['kl'])
        self.assertAlmostEqual(d['tv'], .25)
        self.assertEqual(d['sameDraw'], [1,1])

    def test_shape(self):
        for f in (inner, moment):
            with self.assertRaises(ValueError):
                f([1], [1,2])

    def test_signed_shares_allow_cancellation(self):
        p = [.5,.5]
        x = [[0]*6+[1], [1]+[0]*5+[1]]
        h = [[0]*8, [.5,.5]+[0]*6]
        jac, _ = measure(x, h, [0]*8, p)
        start = ([0,0], p, 0, 1, h, jac)
        end = ([0, 1], [1/(1+math.e), math.e/(1+math.e)], 1, 1, None, None)
        d = change(start, end, x, [0]*8, [0]*56+[4,-2]+[0]*6)
        self.assertAlmostEqual(d['local']**2, .25)
        self.assertEqual([u['readout'] for u in d['parts'][:2]], [.5, -.25])


if __name__ == '__main__':
    unittest.main()
