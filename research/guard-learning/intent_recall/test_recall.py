"""Synthetic tests only. Does not instantiate an optimizer or start a game."""
from dataclasses import replace
import json
from pathlib import Path
import sys
import unittest
import torch

if __package__ in (None, ''):
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from audit import FROZEN, identical, pair
    from fit import adjacency, hops, layout, observe, setup, tensor
    from read_policy import bind, gate, ordered_mask
    from recall import D, HERE, Memory, Recall, Signal, canonical, load
else:
    from .audit import FROZEN, identical, pair
    from .fit import adjacency, hops, layout, observe, setup, tensor
    from .read_policy import bind, gate, ordered_mask
    from .recall import D, HERE, Memory, Recall, Signal, canonical, load
from intent_graph.network import choose

KEY = ('game','h0',7,1)
IDS = (101,202,303)
UNKNOWN = (0.,None,None)
ZERO = ((0.,0.),)*3


def setUpModule():
    setup()


class Personal(unittest.TestCase):
    def setUp(self):
        self.b = Memory(KEY)

    def see(self,now,s=None,own=UNKNOWN,at=101,ids=IDS):
        return self.b.preview(KEY,now,ids,at,own,s)

    def done(self,*a,**kw):
        p = self.see(*a,**kw)
        self.b.commit(KEY,p)
        return p.rows

    def test_return_and_disappearance(self):
        cue = Signal(202,.5,True,True)
        p = self.see(1.,cue)
        self.assertEqual(p.rows,ZERO)
        self.b.discard(KEY,p)
        self.assertEqual(self.done(1.), ZERO)
        self.assertEqual(self.done(1.,cue),ZERO)
        self.assertEqual(self.done(1.5)[1],(.75,.75))
        self.assertEqual(self.done(2.,Signal(202,1.5,True,False)),ZERO)
        self.assertEqual(self.done(3.,Signal(202,3.,True,False)),ZERO)
        self.assertEqual(self.done(3.5)[1],(.25,.25))
        self.assertEqual(self.done(4.5),ZERO)

    def test_personal_multiple_and_recency(self):
        self.done(1.,Signal(303,0.,True,False))
        self.done(1.,Signal(202,0.,True,True))
        self.done(1.5,Signal(202,.25,True,False))
        self.assertEqual(self.done(2.),((0.,0.),(.8125,0.),(.75,0.)))
        self.assertEqual(self.done(2.,Signal(202,.1,False,True))[1],(0.,0.))
        self.assertEqual(self.done(2.)[1],(.8125,0.))

    def test_not_recordable(self):
        for cue in [Signal(202,.1,False,True),Signal(101,.1,True,True),
                    Signal(900,.1,True,True),Signal(202,4.,True,False)]:
            self.done(6.,cue)
            self.assertEqual(self.done(6.),ZERO)

    def test_visit_timing(self):
        s = Signal(202,1.,True,False)
        self.done(2.,s,own=(0.,1.000005,None))
        self.assertEqual(self.done(2.),ZERO)
        self.done(2.,s,own=(0.,1.00002,None))
        self.assertEqual(self.done(2.)[1],(.75,0.))
        self.assertEqual(self.done(2.25,own=(0.,.125,None)),ZERO)
        self.assertEqual(self.done(2.5),ZERO)
        self.done(3.,s)
        self.assertEqual(self.done(3.1,at=202),ZERO)
        self.assertEqual(self.done(3.2),ZERO)

    def test_reorder_and_reused_id(self):
        self.done(1.,Signal(202,0.,True,False))
        self.assertEqual(self.done(2.,ids=(101,303,202))[2],(.75,0.))
        self.done(2.,ids=(101,303),own=(0.,None))
        self.assertEqual(self.done(2.25),ZERO)

    def test_cancel_and_stale(self):
        self.done(1.,Signal(202,0.,True,False))
        preempted = self.see(1.5,Signal(303,0.,True,True),at=202)
        self.b.discard(KEY,preempted)
        with self.assertRaises(ValueError):
            self.b.commit(KEY,preempted)
        old = self.see(2.)
        self.assertEqual(self.done(2.),((0.,0.),(.75,0.),(0.,0.)))
        with self.assertRaises(ValueError):
            self.b.commit(KEY,old)
        p = self.see(2.)
        self.b.commit(KEY,p)
        with self.assertRaises(ValueError):
            self.b.commit(KEY,p)

    def test_scope_and_end(self):
        p = self.see(1.,Signal(202,0.,True,False))
        for other in [('another','h0',7,1),('game','h1',7,1),('game','h0',8,1),('game','h0',7,2)]:
            with self.assertRaises(ValueError):
                self.b.commit(other,p)
            with self.assertRaises(ValueError):
                self.b.preview(other,1.,IDS,101,UNKNOWN)
            seat = Memory(other)
            self.assertEqual(seat.preview(other,1.,IDS,101,UNKNOWN).rows,ZERO)
            with self.assertRaises(ValueError):
                seat.commit(other,p)
        self.b.commit(KEY,p)
        lost = self.see(1.)
        self.b.close(KEY)
        with self.assertRaises(ValueError):
            self.b.commit(KEY,lost)
        with self.assertRaises(ValueError):
            self.see(1.)

    def test_bad_fields(self):
        self.done(2.)
        for now in (1.,-1.,float('nan'),float('inf')):
            with self.assertRaises(ValueError):
                self.see(now)
        for args in [dict(ids=(101,101,303)),dict(own=(0.,-1.,None)),dict(own=(0.,float('nan'),None)),
                     dict(at=123),dict(s=Signal(202,-.1,True,False)),dict(s=Signal(202,0.,1,False))]:
            with self.assertRaises(ValueError):
                self.see(3.,**args)


class PolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.models = bind()

    def setUp(self):
        self.m = layout('three',0)
        o = observe(self.m,self.m.length,1,1,False)
        self.x = tensor([o.x])
        self.s = tensor([o.scene])
        self.a = ordered_mask(3,o.legal,o.mask)[None]
        self.rows = tensor([[[0.,0.],[.75,0.],[.5,.5]]])
        self.args = (self.x,tensor([adjacency(self.m)]),self.s,tensor([o.extra]),torch.zeros(1,64,dtype=D))

    def test_disabled_and_zero(self):
        parent,heads,net = self.models
        ref = parent(*self.args)
        for result in (Recall()(parent,*self.args,self.rows),net(parent,*self.args,self.rows,enabled=False),
                       net(parent,*self.args,torch.zeros_like(self.rows))):
            self.assertTrue(identical(ref,result))
        self.assertTrue(torch.equal(ref.hidden,net(parent,*self.args,self.rows).hidden))
        self.assertEqual(sum(p.numel() for p in net.parameters()),64)
        self.assertEqual(sum(p.numel() for mod in self.models for p in mod.parameters()),69334)

    def test_real_masks_and_ties(self):
        self.assertIsNone(choose([0.],[],[]))
        self.assertEqual(choose([4.,4.,4.],[2,1],[True,True]),2)
        self.assertEqual(choose([4.,4.,4.],[2,1],[True,True],0),0)
        self.assertEqual(choose([0.,4.,3.],[1,2],[False,True]),2)
        for a in (None,ordered_mask(3,[1,2],None),ordered_mask(3,[],[])[None],
                  ordered_mask(3,[1,2],[True,False])[None]):
            self.assertFalse(gate(self.x,self.s,self.rows,a).any())
        for legal,mask in (([1,1],[True,True]),([3],[True]),([1],[1]),([2],[])):
            with self.assertRaises(ValueError):
                ordered_mask(3,legal,mask)

    def test_priority_no_mutation(self):
        for flag,node in ((0,9),(8,None),(10,10)):
            x,s,a = self.x.clone(),self.s.clone(),self.a.clone()
            s[:,flag] = 1.
            if node is not None:
                x[:,1,node] = 1.
            if flag==0:
                a[:,1] = False
            before = [v.clone() for v in (x,s,a,self.rows)]
            self.assertFalse(gate(x,s,self.rows,a).any())
            self.assertTrue(identical(before,(x,s,a,self.rows)))
        x,s,a = self.x.clone(),self.s.clone(),self.a.clone()
        for node in (9,10):
            x = self.x.clone()
            x[:,1,node] = 1.
            with self.assertRaisesRegex(ValueError,'scene/node'):
                gate(x,s,self.rows,a)
        for flag in (0,10):
            bad = s.clone()
            bad[:,flag] = 1.
            with self.assertRaisesRegex(ValueError,'scene/node'):
                gate(self.x,bad,self.rows,a)

    def test_fresh_claim_partial_and_expiry(self):
        self.x[0,1,4:6] = tensor([.9999,1.])
        rows = gate(self.x,self.s,self.rows,self.a)
        self.assertFalse(rows[0,1].any())
        self.assertTrue(torch.equal(rows[0,2],self.rows[0,2]))
        self.assertTrue(self.a[0,1])
        self.x[0,1,4] = 1.
        self.assertTrue(torch.equal(gate(self.x,self.s,self.rows,self.a),self.rows))
        self.x[0,1,4:6] = tensor([0.,0.])
        self.assertTrue(torch.equal(gate(self.x,self.s,self.rows,self.a),self.rows))

    def test_six_hop_and_exclusion(self):
        chain = [[j for j in (i-1,i+1) if 0<=j<=7] for i in range(8)]
        self.assertEqual(hops(chain,0),[0,1,2,3,4,5,6,0])
        x = tensor([[[0.]*14 for _ in chain]])
        x[0,0,8]=1.
        x[0,:,6]=tensor([0.,1.,.5,1/3,.25,.2,1/6,0.])
        rows = tensor([[[.75,0.]]*8])
        a = ordered_mask(8,[7,6,5,4,2,1],[True]*6)[None]
        self.assertEqual(gate(x,self.s,rows,a)[0,:,0].tolist(),[0.,.75,.75,0.,.75,.75,.75,0.])

    def test_write_while_read_closed(self):
        b = Memory(KEY)
        issued = b.preview(KEY,1.,IDS,101,UNKNOWN,Signal(202,0.,True,False))
        b.commit(KEY,issued)
        p = b.preview(KEY,2.,IDS,101,UNKNOWN,Signal(303,0.,True,True))
        x,s = self.x.clone(), self.s.clone()
        x[:,2,10] = s[:,10] = 1.
        self.assertFalse(gate(x,s,tensor([p.rows]),self.a).any())
        b.commit(KEY,p)
        view = b.preview(KEY,2.,IDS,101,UNKNOWN)
        self.assertEqual(view.rows,((0.,0.),(.75,0.),(1.,1.)))
        self.assertTrue(torch.equal(gate(self.x,self.s,tensor([view.rows]),self.a),tensor([view.rows])))

    def test_renumber_and_permute(self):
        p,_,r = self.models
        b = r(p,*self.args,self.rows)
        perm = [2,0,1]
        x,adj,s,e,h = self.args
        alt = r(p,x[:,perm],adj[:,perm][:,:,perm],s,e,h,self.rows[:,perm])
        torch.testing.assert_close(b.scores[:,perm],alt.scores,rtol=0.,atol=1e-12)
        a = pair(self.models,self.m,1,False)
        other = pair(self.models,replace(self.m,ids=(987,2347,35)),1,False)
        self.assertEqual([v['newScore'] for v in a['results']],[v['newScore'] for v in other['results']])
        self.assertTrue(a['oldSame'] and a['both'] and other['both'])

    def test_model_guards(self):
        raw = (HERE/'model.json').read_bytes()
        self.assertEqual(self.models[-1].export(),raw)
        with self.assertRaises(ValueError):
            load(raw,'b'*64)
        for field,val in (('parent','0'*64),('modules','0'*64),('columns',['wrong']),('bias',False),
                          ('projection',[[33.,1.]]*32),('projection',[[1.,1.]]*33)):
            obj = json.loads(raw)
            obj[field] = val
            with self.assertRaises(ValueError):
                Recall.restore(canonical(obj))
        with self.assertRaises(ValueError):
            Recall.restore(raw+b' ')


if __name__=='__main__':
    unittest.main(verbosity=2)
