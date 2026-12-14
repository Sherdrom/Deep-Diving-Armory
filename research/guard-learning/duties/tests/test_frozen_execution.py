"""Zero-episode tests. Optional tamper tests reuse copies of the two small process fixtures."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from harness import frozen_execution as run, frozen_audit as audit


class FrozenTest(unittest.TestCase):
    def test_asymmetric_interaction(self):
        graphs=[dict(name=f+'1',family=f) for f in run.sg.FAMILIES]
        outcomes=dict(A='timeout',Z='meet',T_G='timeout',T_S='escape',P_G='escape',P_S='meet')
        rows={(i,'fixed','s'):{k:dict(name=k,outcome=outcomes[k.split('/')[0]],trace=[k])
              for k in reversed(run.COLUMNS)} for i in range(2)}
        result=run.summarize(rows,graphs)
        audit.verify_report(result,rows,graphs)
        inter=result['contrasts']['interaction']['all']
        self.assertEqual((inter['wins_ci'],inter['net_delta']),([2,2],3))
        self.assertEqual(result['contrasts']['P_S-P_G']['all']['net_delta'],-2)
        self.assertTrue(result['sampling_advantage'] and result['interaction'])
        inter['wins']*=-1
        with self.assertRaisesRegex(ValueError,'direction'):
            audit.verify_report(result,rows,graphs)
        # A positive interaction can also arise solely from P worsening.
        for data in rows.values():
            for k in data:
                if k.startswith('T_S/'):
                    data[k]['outcome']='timeout'
        result=run.summarize(rows,graphs)
        audit.verify_report(result,rows,graphs)
        self.assertTrue(result['interaction'])
        self.assertFalse(result['sampling_advantage'])
        self.assertEqual(result['contrasts']['T_S-T_G']['all']['wins'],0)
        data['A']['name']='Z'
        with self.assertRaisesRegex(ValueError,'column'):
            run.summarize(rows,graphs)

    def test_single_draw(self):
        v=run.duel.View((1,),(5,4,7),6,None)
        for logits in ([1.,1.,0.],[-1.,2.,-2.]):
            p=audit.probabilities(logits)
            for u in (0.,p[0],0.49999,0.5,0.9,0.999999):
                for sampling in (False,True):
                    expected=(audit.sample(p,v.legal,u) if sampling else audit.ref.greedy(logits,v.legal,u))
                    self.assertEqual(run.net.action(v,u,(logits,p,None,None),sampling),expected)

    @unittest.skipUnless(os.environ.get('FIXTURE91'),'supply audited mini-batch')
    def test_stream_version_and_draw(self):
        source=Path(os.environ['FIXTURE91'])
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'main').mkdir()
            (root/'plan.json').write_bytes((source/'plan.json').read_bytes())
            lines=(source/'main'/'external.jsonl').read_bytes().splitlines(keepends=True)
            for field in ('identity','stream','u'):
                data=json.loads(lines[1])
                if field=='u':
                    data['steps'][0]['u']=-1
                else:
                    data[field]='wrong'
                (root/'main'/'external.jsonl').write_bytes(lines[0]+run.encode(data)+b''.join(lines[2:]))
                r=subprocess.run([sys.executable,'-B','-m','harness.frozen_audit',str(root),'main'],capture_output=True)
                self.assertNotEqual(r.returncode,0)
                self.assertIn(b'private draw' if field=='u' else b'version, stream or pairing',r.stderr)


if __name__=='__main__':
    unittest.main()
