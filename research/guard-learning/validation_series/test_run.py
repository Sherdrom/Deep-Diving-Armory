"""Offline checks for explicit trial anchors; no current checkpoint is read."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
import verify_run as run


class Anchors(unittest.TestCase):
    def setUp(self):
        self.ids=['1'*64,'2'*64,'3'*64,222]

    def test_historical_only_when_implicit(self):
        with self.assertRaisesRegex(ValueError,'wrong or repeated'):
            run.check_chain(self.ids[:1])
        with self.assertRaisesRegex(ValueError,'wrong or repeated'):
            run.check_chain([self.ids[0]]*2,initial=self.ids)

    def test_bad_anchors_before_open(self):
        with patch.object(run,'read',side_effect=AssertionError('unexpected read')):
            for i,value in enumerate([run.raw.PLAN,'xx',run.raw.FIRST,149]):
                a=self.ids.copy()
                a[i]=value
                with self.assertRaisesRegex(ValueError,'invalid new trial'):
                    run.check_chain(a[:1],initial=a)

    def test_new_anchor_does_not_expand_limits(self):
        plan,grant,key,first=self.ids
        ref={'state':key,'step':95,'cursor':5461}
        cfg=dict(schema='bounded-resident/1',maxGames=100,maxUpdates=50,firstBatch=first,
                 pairBatches=50,batches=25,scenario=27255,retries=0,promotion=False,
                 deployment=False,parent=ref)
        permit=dict(plan=plan,scope='collect-and-update-only')
        state=dict(id=plan,phase='COMPLETE',grant=grant,history=[],parent=ref,started=1,changed=2,pending=None)
        for c,s,cause in [(dict(cfg,maxGames=104),state,'budget'),
                          (dict(cfg,firstBatch=first+1),state,'budget'),
                          (cfg,dict(state,grant='7'*64),'initial anchors'),
                          (cfg,state,'early stop')]:
            with self.subTest(cause=cause),patch.object(run,'read',side_effect=[c,s,permit]):
                with self.assertRaisesRegex(ValueError,cause):
                    run.check_chain([plan],partial=True,initial=self.ids)


if __name__=='__main__':
    unittest.main()
