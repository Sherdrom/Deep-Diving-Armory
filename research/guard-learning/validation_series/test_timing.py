"""Integer cases use a second-by-second oracle that does not sort adjacent boundaries."""
from pathlib import Path
import itertools
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
import timing


class Windows(unittest.TestCase):
    def test_clear_join_is_separate_from_approval(self):
        def lane(t):
            names=['life_endpoint','script_close','script_unloaded','retention','round_end','ack']
            rows=[dict(kind=n,mono=m,data=dict(seconds=.5)) for n,m in zip(names*2,
                  (1,2,t-1,t,91,92,100,101,102,103,103,104))]
            return rows,dict(at=90,workers=dict(a=dict(ready=3),b=dict(ready=90))),dict(begin=91,sent=91.5)
        both=dict(a=lane(3),b=lane(90))
        result=timing.pair_times(both)
        self.assertEqual(result['skew'],87)
        self.assertEqual(result['slots']['a']['wait'],88)
        self.assertEqual(result['slots']['a']['approval'],1)
        for i,key,value in [(1,'at',89),(1,'workers',{}),(2,'sent',93),(2,'begin',90)]:
            invalid=dict(a=lane(3),b=lane(90))
            invalid['a'][i][key]=value
            with self.assertRaises(ValueError):
                timing.pair_times(invalid)
        both['a'][0][1]['mono']=5
        with self.assertRaises(ValueError):
            timing.pair_times(both)

    def test_clear_join_deadline_is_measured_from_first_cleanup(self):
        def lanes(delay):
            at=10+delay
            proof=dict(at=at,workers=dict(a=dict(ready=10),b=dict(ready=at)))
            lanes={}
            for slot,stamp in (('a',10),('b',at)):
                clocks=(1,2,3,stamp,at+1,at+2,200,201,202,203,204,205)
                kinds=('life_endpoint','script_close','script_unloaded','retention','round_end','ack')
                rows=[dict(kind=k,mono=t,data=dict(seconds=1)) for k,t in zip(kinds*2,clocks)]
                lanes[slot]=(rows,proof,dict(begin=at+1,sent=at+1.5))
            return lanes
        self.assertAlmostEqual(timing.pair_times(lanes(119.999))['skew'],119.999)
        for skew in (120,121):
            with self.assertRaisesRegex(ValueError,'cleanup overlap'):
                timing.pair_times(lanes(skew))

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
