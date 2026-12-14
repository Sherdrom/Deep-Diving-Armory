"""Small non-production graphs and hand calculations, no scheduled openings."""
import json
from math import log
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from harness import escape_study as lab,escape_head as model
from harness import escape_audit as audit


class Head(unittest.TestCase):
    def setUp(self):
        self.board=lab.sg.board(7,[(1,2),(1,3),(2,4),(3,4),(4,5),(5,6),(6,7)])
        self.v=lab.duel.observe(self.board,(1,),7,5)
        self.w=model.initial(90001)

    def test_frozen_ties_and_isolation(self):
        p=model.actor(self.w)
        for draw,goal in [(0,2),(0.49,2),(0.5,3),(0.99,3)]:
            self.assertEqual(p.choose(self.board,self.v,draw),goal)
            self.assertEqual(lab.duel._avoid(self.board,self.v,draw),goal)
        other=lab.duel.observe(self.board,(1,),6,5)
        self.assertEqual(model.features(self.board,self.v),model.features(self.board,other))
        with self.assertRaises(ValueError):
            model.features(self.board,{'task':'n8-route-options/1'})
        good=model.checkpoint('T',90001,self.w,'a'*64)
        for bad in ['crew-value/1','crew-value/2','n8-patrol/1','route-descriptor/1']:
            wrong=dict(good,contract=dict(model.SPEC,version=bad))
            with self.assertRaises(ValueError):
                model.restore(wrong,model.sha(wrong),'T',90001)
        with self.assertRaises(ValueError):
            model.restore(good,model.sha(good),'P',90001)
        with self.assertRaises(ValueError):
            model.actor([float('nan')]+self.w[1:])

    def test_gradient(self):
        v=lab.duel.observe(self.board,(1,2,4),3,6)
        self.w[-8:]=[0.2,-0.4,0.3,0.7,0.2,-0.5,0.15,-0.24]
        calc=lambda: model.forward(self.w,self.board,v)
        actual=model.backward(self.w,calc(),1)
        self.assertGreater(max(map(abs,actual)),0.1)
        for j,z in enumerate(self.w):
            self.w[j]=z+1e-5
            up=log(calc()[1][1])
            self.w[j]=z-1e-5
            down=log(calc()[1][1])
            self.w[j]=z
            self.assertAlmostEqual(actual[j],(up-down)/2e-5,places=8)
        mono=lab.duel.observe(self.board,(7,),1,2)
        self.assertFalse(any(model.backward(self.w,model.forward(self.w,self.board,mono),0)))

    def test_named_gates(self):
        graphs=[dict(family=f,name=str(j)) for j,f in enumerate(lab.sg.FAMILIES)]
        blocks={}
        for g in (0,1):
            for seat in lab.SEATS:
                for rep in (0,1):
                    outcome={'A':'timeout','I':'escape','T':'escape','P':'meet'}
                    blocks[g,seat,rep]={k:dict(name=k,outcome=outcome[k[0]],trace=[k]) for k in reversed(lab.names())}
        report=lab.compare(blocks,graphs)
        self.assertEqual(report,audit.independent_summary(blocks,graphs))
        self.assertEqual(report['T-P']['all']['wins_ci'],[1,1])
        self.assertEqual(report['T-P']['all']['net_ci'],[2,2])
        self.assertEqual(report['P-A']['all']['net_delta'],-1)
        self.assertTrue(all(lab.gates(report,True).values()))
        report['T-P']['all']['wins_ci'][0]=0
        self.assertFalse(lab.gates(report,True)['interval'])
        blocks[0,'active',0]['T/90001']['name']='P/90001'
        with self.assertRaises(ValueError):
            lab.compare(blocks,graphs)

    def test_pipeline_and_faults(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            cmd=[sys.executable,'-B','-m','harness.escape_study',tmp]
            run=subprocess.check_output(cmd+['fixture','synthetic'])
            self.assertEqual(run,subprocess.check_output(cmd+['fixture-verify','synthetic']))
            receipt=lab.read(root/'receipt.json')
            self.assertTrue(receipt['engineering'] and receipt['tested'])
            report=lab.read(root/'report.json')
            self.assertNotEqual(report['T-P']['all']['wins'],0)
            self.assertEqual(receipt['training'],256)
            self.assertEqual(receipt['external'],288)
            print('synthetic controller through receipt',run.decode().strip())
            path=root/'main'/'updates.jsonl'
            values=list(audit.rows(path))
            values[0]['assigned'][0]=1-values[0]['assigned'][0]
            path.write_bytes(b''.join(map(model.encode,values)))
            failed=subprocess.run(cmd+['fixture-verify','synthetic'],capture_output=True)
            self.assertNotEqual(failed.returncode,0)
            self.assertIn(b'training evidence',failed.stderr)


if __name__=='__main__':
    unittest.main()
