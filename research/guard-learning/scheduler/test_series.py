"""No engine, permanent locks, or policy updates."""
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from controller import Dispatcher, read, require, save, summary
import series
from series import lease, key


class Fake:
    def __init__(self, arch, plan):
        self.calls = 0
        self.width = 2
        self.arch = arch
        self.id = key(plan)
        grant = dict(schema='bounded-pair-approval/1', plan=self.id, expires=int(time.time())+60,
                     scope='collect-and-update-only')
        self.grant_pin = key(grant)
        self.grants = arch/'scheduler-approvals'
        self.grants.mkdir()
        save(self.grants/(self.id+'.json'),grant)

    def prepare(self, parent, index):
        auth = dict(wave=index+1, plan=self.id, grant=self.grant_pin, firstBatch=143+2*index)
        w = dict(batch='test-%d'%index, authorization=auth, state=parent['state'],
                 step=parent['step'], model=parent['model'], start=parent['cursor'])
        return dict(window=w)

    def execute(self, proposal, job, before):
        before()
        self.calls += 1
        w = proposal['window']
        request = dict(authorization=w['authorization'], parent=w['state'], fork=w['state'],
                       officialUpdates=2,privateUpdates=0,groups=[['a','b']])
        save(job/'release.json',dict(request=key(request)))
        gate = lease.Lease(request)
        state = w['state']
        for i in (0,1):
            games = [f'{self.calls}-{i}-{g}' for g in 'ab']
            local = dict(n=i,state=state,games=games,step=w['step']+i,model=w['model'],start=w['start']+4*i)
            path = job/('batch-%05d'%(i+1))
            path.mkdir()
            save(path/'window.json',local)
            gate.reserve(local,path)
            save(path/'input.json',games)
            gate.consume(local,path,key(games))
            child = dict(parent=state,cursor=local['start']+4)
            save(path/'child.json', child)
            state = key(child)
        self.gate,self.w,self.job = gate,local,path
        result = dict(state=state,step=w['step']+2,cursor=w['start']+8,model=key(state))
        save(job/'seal.json',result)
        return job/'seal.json'

    def verify(self,item,job):
        w = item['window']
        child = read(job/'seal.json',item['hash'])
        require(series.verify_locks(job, self.gate.release,w['authorization'],w['state'])==child['state'], 'head')
        return dict(batch=w['batch'],status='PASS',pairs=self.width,start=w['start'],previous=w['state'],
                    child=child,draws=7,retired=1,multi=6,valid=5)

    def check_code(self):
        pass

    authorize = check_code


class Test(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.arch = Path(d.name)
        for module,k in ((series,'ARCH'),(lease,'ARCH'),(lease,'TMP')):
            task = patch.object(module,k,self.arch)
            task.start()
            self.addCleanup(task.stop)
        p = dict(schema=series.SCHEMA,parent=dict(state=key(1),model=key(2),step=23,cursor=793),
                 pairsPerWindow=2,firstBatch=143,batches=2,seconds=300)
        self.backend = Fake(self.arch,p)
        self.d = Dispatcher(self.arch/'scheduler',p,self.backend)

    def test_complete_and_reentry(self):
        state = self.d.drive()
        out = summary(state)
        self.assertEqual((state['phase'],out['batches'],out['accepted'],out['updates'],
                          out['parent']['cursor'],out['parent']['step']), ('COMPLETE',4,8,4,809,27))
        self.assertEqual(self.d.drive(),state)
        self.assertEqual(self.backend.calls,2)
        self.assertEqual(len(list(self.arch.glob('dda-*'))),24)

    def test_partial_window(self):
        self.backend.width = 1
        with self.assertRaisesRegex(ValueError,'partial window'):
            self.d.drive()
        self.assertEqual(self.d.drive()['phase'],'FAILED')
        self.assertEqual(self.backend.calls,1)

    def test_revocation_or_reuse(self):
        self.d.drive()
        with self.assertRaisesRegex(ValueError,'expired lease'):
            self.backend.gate.check()
        with patch.object(self.backend.gate,'check'):
            with self.assertRaisesRegex(ValueError,'prior claim'):
                self.backend.gate.reserve(self.backend.w,self.backend.job)
            with self.assertRaisesRegex(ValueError,'different consumption'):
                self.backend.gate.consume(self.backend.w,self.backend.job,key(1))

    def test_unknown_parent_and_odd_budget(self):
        with self.assertRaisesRegex(ValueError,'whole four-game'):
            series.plan('x','x',3,60)
        with self.assertRaisesRegex(ValueError,'parent name'):
            series.plan('../x','x',2,60)


if __name__ == '__main__':
    unittest.main()
