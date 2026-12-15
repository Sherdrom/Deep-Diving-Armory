"""Offline unit tests for summary metrics. Never starts the game or updates a model."""
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
from proof import barriers
from impact import cdf_distance


class Diagnostics(unittest.TestCase):
    def test_singletons_and_disjoint(self):
        self.assertEqual(cdf_distance([1.], [1.]), 0)
        self.assertEqual(cdf_distance([0.,1.], [1.,0.]), 1)
        self.assertEqual(cdf_distance([0.,1.,0.], [0.,1.,0.]), 0)
        with self.assertRaises(ValueError):
            cdf_distance([1.], [.5,.5])
        with self.assertRaises(ValueError):
            cdf_distance([.2,.1], [.2,.8])
        with self.assertRaises(ValueError):
            cdf_distance([], [])

    def test_ordered_partition(self):
        # An unchanged middle mass can still have both boundaries move.
        a = [.15,.6,.25]
        b = [.25,.6,.15]
        self.assertAlmostEqual(cdf_distance(a,b), .2)
        self.assertAlmostEqual(cdf_distance(a,b),cdf_distance(b,a))
        self.assertAlmostEqual(math.fsum(abs(x-y) for x,y in zip(a,b))/2, .1)

    def test_rendezvous_from_four_clocks(self):
        lanes = {s:dict(games=[
            dict(mono=dict(binding=10*j+i/10,retention=10*j+i+3,ack=10*j+7+i/10))
            for j in range(5)]) for i,s in enumerate('abcd')}
        rows = barriers(lanes)
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[0]['earliestToLastReady'], 3)
        self.assertEqual(rows[0]['meanWait'], 1.5)
        self.assertEqual(rows[0]['lastReadyToFirstNextBinding'], 4)
        self.assertIsNone(rows[-1]['lastReadyToFirstNextBinding'])
        lanes['c']['games'][1]['mono']['binding']=5.9
        with self.assertRaisesRegex(ValueError,'before last cleanup'):
            barriers(lanes)


if __name__ == '__main__':
    unittest.main()
