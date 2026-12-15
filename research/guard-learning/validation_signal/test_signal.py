"""Handwritten, in-memory examples. No archive, scheduler, model training or game."""
import sys
from pathlib import Path
import unittest

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
import measures as m
from diagnose import v


class Signal(unittest.TestCase):
    def test_policy_identity_and_tied_action(self):
        # Identical vectors: an arbitrary sampled index is not a distinct gradient.
        x=[.1,.2,.1,.5,.1,.2]
        p=dict(theta=[.01]*64,base=[1,0,0,4,1,.5])
        s,probs,_=m.forward(p,[x,x])
        req=dict(rows=[x,x],seat='h1',draw=.5,index=1,counter=2,scores=s,probabilities=probs)
        g,d=m.ticket(p,p,req,-1)
        self.assertEqual(g,[0.]*64)
        self.assertTrue(d['greedyTie'])
        self.assertFalse(d['drawChange'])
        self.assertEqual(d['tv'],0)
        start,base=m.endpoint_drift(p,p,[('one',[x,x],.5)])
        self.assertEqual(start,base)
        self.assertEqual(base['gamesDraw'],0)
        with self.assertRaisesRegex(ValueError,'parent policy'):
            m.ticket(p,p,dict(req,index=0),1)

    def test_distribution_not_greedy(self):
        # Same peak. Coupling intervals differ on more mass than TV.
        a=[.6,.2,.2]
        b=[.5,.2,.3]
        d=m.drift(a,a,b,b,.55)
        self.assertFalse(d['greedyChange'])
        self.assertTrue(d['drawChange'])
        self.assertAlmostEqual(d['tv'],.1)
        self.assertAlmostEqual(d['expectedDrawChange'],.2)

    def test_two_term_jacobian(self):
        p=dict(theta=[.1]*64,base=[1,0,0,4,1,.5])
        rows=[[.2,.1,0,.25,.3,.2],[.1,.1,1,.5,.3,.8]]
        _,prob,h=m.forward(p,rows)
        g=m.log_gradient(p,rows,h,prob,1)
        self.assertAlmostEqual(g[56],prob[0]*(h[1][0]-h[0][0]))
        self.assertAlmostEqual(g[0],.1*prob[0]*(rows[1][0]*(1-h[1][0]**2)-rows[0][0]*(1-h[0][0]**2)))
        self.assertEqual(m.policy_summary([])['means']['h'],None)

    def test_cancellation_and_momentum(self):
        self.assertEqual(m.combine([1.],[-1.])['cancel'],1.)
        self.assertIsNone(m.combine([0.],[0.])['cancel'])
        self.assertIsNone(m.combine([1.],[0.])['cosine'])
        cp=dict(optimizer=dict(rate=.24,momentum=.5),velocity=[2.]*64,model=dict(theta=[0.]*64))
        child=dict(velocity=[1.]*64,model=dict(theta=[.24]*64))
        d=m.decompose(cp,child,[.5]*64,[-.5]*64)
        self.assertEqual(d['feedbackLength'],0.)
        self.assertAlmostEqual(d['stepLength'],1.92)
        child['velocity'][3]+=.01
        with self.assertRaisesRegex(ValueError,'update check'):
            m.decompose(cp,child,[.5]*64,[-.5]*64)

    def test_union_and_boundary(self):
        d=m.coverage(11,[(1,3),(2,4),(6,6),(4,5),(9,11)])
        self.assertEqual((d['covered'],d['tail'],d['gap']),(6,0,[5,9]))
        with self.assertRaisesRegex(ValueError,'interval'):
            m.coverage(10,[(6,11)])
        t=m.opportunity(800,[2,2],{2,500},{4,500},[(4,800)])
        self.assertEqual((t['multiFrames'],t['last600New'],t['flight']['last600']),(1,0,600))
        self.assertEqual(t['lag'],798)
        blank=m.opportunity(600,[],set(),set(),[])
        self.assertIsNone(blank['lag'])
        self.assertEqual(blank['flight']['tail'],600)

    def test_unissued_censored_and_restore(self):
        rows=[]
        def emit(t,k,**d):
            rows.append((len(rows)+1,t,k,d))
        def fresh(s):
            emit(2,'enter',seat=s)
            emit(2,'ranks',seat=s,seq=1,legal=[7,8],pick=dict(actual=7))
            emit(2,'execution',seat=s,seq=1,legal=[7,8],goal=7)
        def sent(s,n,t):
            for k in ('callback','callback_return'):
                emit(t,k,seat=s,seq=n,goal=7)
        def close(s,n,t,issued,start=2):
            emit(t,'actions',actor=s,seq=n,start=start,target=7,issued=issued,end=t,
                 legal=[7,8] if n==1 else None,outcome='censored' if t==30 else 'interrupted')
        fresh('h0')
        fresh('h1')
        sent('h0',1,5)
        close('h0',1,10,5)
        emit(11,'execution',seat='h0',seq=2,legal=None,goal=7)
        sent('h0',2,11)
        close('h1',1,26,None)
        close('h0',2,30,11,11)
        ep=dict(requests=[dict(seat=s,rows=[[],[]],index=0) for s in m.SEATS])
        proof=dict(choose=2,new=2,valid=1,closed=3,cache=0,callbackRows=2,freshIssued=1,
                   dispatched=2,resumed=1,feedback=0,freshFeedback=0)
        t=m.timing(30,rows,ep,proof)
        self.assertEqual((t['directFrames'],t['restoredExtra'],t['multiFrames']),(5,19,1))
        self.assertEqual((t['censored'],t['freshCensored'],t['delayed']),(1,0,1))
        with self.assertRaisesRegex(ValueError,'count valid'):
            m.timing(30,rows,ep,dict(proof,valid=2))
        with self.assertRaisesRegex(ValueError,'timeline completeness'):
            m.timing(30,[r for r in rows if r[2]!='callback_return'],ep,proof)

    def test_first_terminal_and_duplicates(self):
        def judge(dead=False,down=False,attacker=0,hunters=False,t=30):
            e=dict(dead=dead,down=down,lastattacker=attacker)
            return v.terminal([dict(dead=hunters),dict(dead=hunters),e],[10,11,12],t)
        self.assertIsNone(judge(down=True))
        self.assertFalse(judge(dead=True))
        self.assertFalse(judge(t=5400))
        self.assertTrue(judge(down=True,attacker=10,hunters=True))
        with self.assertRaisesRegex(ValueError,'duplicate'):
            v.decode(b'{"ticket":0,"ticket":1}')


if __name__=='__main__':
    unittest.main()
