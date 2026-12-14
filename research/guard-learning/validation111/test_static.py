"""Small metadata-only contract cases, no seed or match generator."""
import gzip
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import geometry111 as g
import verify as v


class Static(unittest.TestCase):
    def setUp(self):
        self.r={1:(0,180,300,168),2:(300,180,300,168),3:(600,180,300,168),4:(900,180,300,168)}
        self.e={1:{2,3,4},2:{1},3:{1},4:{1}}

    def test_reversal(self):
        self.assertEqual(g.fold(self.r)(2,1),g.fold(self.r)(1,2))

    def test_mirror(self):
        self.assertEqual(g.fold(self.r)(1,2),v.equivalent(self.r,4,3))

    def test_partial_mirror(self):
        self.r[2]=(300,179,300,168)
        self.assertEqual(g.fold(self.r)(3,4),(3,4))

    def test_translate(self):
        a,b=self.r[2],self.r[4]
        self.assertEqual(g.shape(a,b),g.shape(g.transform(b,True,105,2),g.transform(a,True,105,2)))

    def test_exact_boundary(self):
        self.assertEqual(g.opening_rows(self.r,self.e)[:3],(4,[1],[0,0,1]))

    def test_too_small(self):
        self.r[1]=(0,180,300,167)
        self.assertEqual(g.opening_rows(self.r,self.e)[1],[])

    def test_no_advance(self):
        self.r.update({i:(300*i,180,299,168) for i in (2,3,4)})
        self.r[5]=(1600,180,300,168)
        self.e[3].add(5)
        self.e[5]={3}
        self.assertEqual(g.opening_rows(self.r,self.e)[3],[(0,1,1)])

    def test_distance_two(self):
        self.e[3].add(5)
        self.e[5]={3}
        self.r[5]=(1600,180,300,168)
        self.assertEqual(g.opening_rows(self.r,self.e)[3][-1],(2,1,5))

    def test_disconnected_center(self):
        self.e[2].add(3)
        self.e[3].add(2)
        self.assertFalse(g.capacity(self.r,self.e,{i:set() for i in self.r},set())['examples'])

    def test_veto_shape(self):
        self.e[2].add(3)
        self.e[3].add(2)
        ex=g.capacity(self.r,self.e,self.e,{g.shape(self.r[1],self.r[2])})['examples']
        self.assertEqual([x['target'] for x in ex],[3,4])

    def test_separate_layers(self):
        self.assertEqual(g.graph_summary(self.e,{})['kMax'],3)

    def test_anonymous(self):
        a=dict(rect=self.r,cg=self.e)
        b=dict(rect={i:g.transform(r,True,17,23) for i,r in self.r.items()},cg=self.e)
        self.assertEqual(g.similarity(a,b),(4,3))

    def test_duplicate_rect(self):
        xml='<Sub><Hull ID="1" rect="0,4,3,4"/><Hull ID="2" rect="0,4,3,4"/></Sub>'
        with self.assertRaisesRegex(ValueError,'ambiguous hulls'):
            g.extract(gzip.compress(xml.encode()),False)

    def test_hash_change(self):
        with self.assertRaisesRegex(ValueError,'identity mismatch'):
            g.checked(b'altered',g.sha(b'original'))

    def test_wrong_role(self):
        with self.assertRaisesRegex(ValueError,'role mismatch'):
            v.verify(dict(rosterIntentOnly=dict(g.ROLES,hunters=1)),{},[],{})

    def test_spawn(self):
        xml='<Sub name="x"><Hull ID="1" rect="0,32,32,32"/><WayPoint x="0" y="30" ID="3"/></Sub>'
        self.assertEqual([g.extract(gzip.compress(xml.encode()),c)[4]['enabled'] for c in [False,True]],[0,1])


if __name__=='__main__':
    unittest.main(verbosity=2)
