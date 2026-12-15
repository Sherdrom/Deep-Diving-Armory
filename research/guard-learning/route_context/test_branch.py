"""Small deterministic CPU tests. No native archives needed."""
import copy
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
import branch
from branch import head


class BranchTests(unittest.TestCase):
    def setUp(self):
        self.cp=head.start()
        self.pin=head.digest(self.cp)
        self.b=branch.attach(self.cp,self.pin)
        self.x=[[0.,0.,0.,1.,0.,.4],[0.,0.,0.,1.,0.,.4],
                [0.,1.,1.,.5,.2,.6],[.4,.8,.1,.5,0.,.2]]
        self.m=[True,True,False,True]
        self.z=[.35,.72,.8,.25]

    def update(self):
        g=branch.log_gradient(self.b,self.x,self.m,self.z,1)
        return branch.apply_gradient(self.b,g,rate=.2,momentum=.5)

    def test_import_and_missing(self):
        core=head.encode(self.cp)
        v=head.forward(self.cp['model'],self.x,self.m)[:3]
        self.assertEqual(v,branch.evaluate(self.b,self.x,self.m,self.z)[:3])
        next_b=self.update()
        self.assertEqual(v,branch.evaluate(next_b,self.x,self.m,None)[:3])
        self.assertEqual(next_b['previous'],head.digest(self.b))
        self.assertEqual(head.encode(next_b['base']),core)
        self.assertEqual(self.b['updates'],0)
        self.cp['cursor']=999
        self.assertEqual(head.encode(self.b['base']),core)

    def test_derivatives(self):
        first=self.update()
        self.assertEqual(self.b['theta'][:64],first['theta'][:64])
        g=branch.log_gradient(first,self.x,self.m,self.z,1)
        def objective(i,dx):
            changed=copy.deepcopy(first)
            changed['theta'][i]+=dx
            return math.log(branch.evaluate(changed,self.x,self.m,self.z)[1][1])
        h=1.e-5
        diffs=[abs((objective(i,h)-objective(i,-h))/(2*h)-v) for i,v in enumerate(g)]
        self.assertEqual(len(diffs),72)
        self.assertLess(max(diffs),1.e-9)
        second=branch.apply_gradient(first,g,rate=.2,momentum=.5)
        self.assertNotEqual(first['theta'][:64],second['theta'][:64])
        self.assertEqual(head.encode(second['base']),head.encode(self.cp))

    def test_resize_and_restore(self):
        before=self.update()
        for width in (9,16,32):
            bigger=branch.widen(before,width)
            self.assertEqual(bigger['previous'],head.digest(before))
            self.assertEqual(bigger['updates'],1)
            for key in ('theta','velocity'):
                self.assertEqual(bigger[key][:64],before[key][:64])
                self.assertEqual(bigger[key][8*width:8*width+8],before[key][-8:])
                self.assertFalse(any(bigger[key][8*width+8:]))
            reloaded=branch.restore(head.encode(bigger),head.digest(bigger),self.pin)
            self.assertEqual(reloaded,bigger)
            for col in (self.z,None):
                self.assertEqual(head.encode(branch.evaluate(before,self.x,self.m,col)[:3]),
                                 head.encode(branch.evaluate(reloaded,self.x,self.m,col)[:3]))
        for width in (0,1,8,True,8.,33):
            with self.assertRaises(ValueError):
                branch.widen(before,width)

    def test_no_signal(self):
        b=self.update()
        self.assertIsNone(branch.log_gradient(b,self.x,self.m,None,1))
        self.assertIsNone(branch.log_gradient(b,self.x,[True,False,False,False],self.z,0))
        self.assertEqual(b,branch.apply_gradient(b,None,rate=.2,momentum=.5))
        for invalid in (-1,2,False,1.0,4):
            with self.assertRaises(ValueError):
                branch.log_gradient(b,self.x,self.m,self.z,invalid)

    def test_masks(self):
        b=self.update()
        for n in (0,1,64):
            x,m,z=[self.x[0]]*n,[True]+[False]*(n-1) if n else [],[.35]*n
            s,p,j,_=branch.evaluate(b,x,m,z)
            self.assertEqual(len(s),n)
            self.assertEqual(p,[1.]+[0.]*(n-1) if n else [])
            self.assertEqual(j,0 if n else -1)
        d=branch.evaluate(b,self.x,self.m,self.z)
        self.assertEqual(d[1][2],0.)
        self.assertNotEqual(d[2],2)
        self.assertAlmostEqual(math.fsum(d[1]),1.)
        for m in ([False]*4,[True], [True,True,0,True]):
            with self.assertRaises(ValueError):
                branch.evaluate(b,self.x,m,self.z)
        for z in ([],[.5], [1.,1.,1.,1.1],[0.,.1,.1,.1], [.2,True,.3,.6],
                  [float('nan')]*4,[float('inf')]*4):
            with self.assertRaises(ValueError):
                branch.evaluate(b,self.x,self.m,z)

    def test_frozen_inputs(self):
        b=self.update()
        for path,value in ((('extra',),1),(('anchor',),'1'*64),(('base','cursor'),1),
                           (('base','velocity',20),.5),(('base','model','theta',0),3.),
                           (('base','optimizer','rate'),.1),(('theta',0),4.1),
                           (('feature',),'foreign'),(('width',),9),(('updates',),False),
                           (('previous',),None),(('velocity',),[0.]*8)):
            bad=copy.deepcopy(b)
            dst=bad
            for k in path[:-1]:
                dst=dst[k]
            dst[path[-1]]=value
            with self.assertRaises(ValueError):
                branch.restore(head.encode(bad),head.digest(bad),self.pin)
        with self.assertRaises(ValueError):
            branch.restore(head.encode(b),head.digest(b),'0'*64)
        with self.assertRaises(ValueError):
            branch.restore(head.encode(b),head.digest(self.b),self.pin)
        with self.assertRaises(ValueError):
            branch.attach(self.cp,'0'*64)

    def test_invalid_step(self):
        for g,r,m in (([0.]*71,.1,.5),([float('nan')]*72,.1,.5),([0.]*72,-1.,.5),
                      ([0.]*72,.1,1.),([1e6]*72,.2,.5)):
            with self.assertRaises(ValueError):
                branch.apply_gradient(self.b,g,rate=r,momentum=m)


if __name__=='__main__':
    unittest.main()
