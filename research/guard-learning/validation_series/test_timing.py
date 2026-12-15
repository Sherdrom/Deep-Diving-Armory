"""Integer cases use a second-by-second oracle that does not sort adjacent boundaries."""
from pathlib import Path
import itertools
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
import timing


class Windows(unittest.TestCase):
    def test_duration(self):
        # Check partial overlaps, identical phases, containment, adjacent and disjoint intervals.
        intervals=list(itertools.combinations(range(3,10),2))
        for a,b in itertools.product(intervals, repeat=2):
            lanes=[[(1,*a),(10,12,15)],[(2,*b),(11,12,17)]]
            obs=timing.timeline(0,19,lanes)
            rev=timing.timeline(0,19,lanes[::-1])
            active=[sum(i<=s<j for i,j in [a,b,(12,15),(12,17)]) for s in range(19)]
            self.assertEqual(obs,rev)
            self.assertEqual(sum(obs.values()),19)
            for name,count in [('Both',2),('Solo',1)]:
                self.assertEqual(obs['first'+name]+obs['second'+name],active.count(count))

    def test_boundaries(self):
        a=[(1,3,8),(10,12,15)]
        b=[(2,4,7),(9,11,17)]
        obs=timing.timeline(0,18,[a,b])
        self.assertEqual((obs['firstBind'],obs['firstSetup'],obs['secondBind'],
                          obs['secondSetup'],obs['afterFinal']),(1,2,1,2,1))
        bad=[(0,18,[a]),(0,18,[a,b[:1]]),(0,16,[a,b]),(0,18,[a,[b[0],(7.5,11,17)]]),
             (0,18,[a,[(2,7,7),b[1]]]),(0,18,[a,[(2,4,float('nan')),b[1]]]),
             (True,18,[a,b]),(0,18,[a,[(True,4,7),b[1]]])]
        for case in bad:
            with self.subTest(case=case), self.assertRaises(ValueError):
                timing.timeline(*case)


if __name__=='__main__':
    unittest.main()
