"""No engine, optimizer, production registry or network in this suite."""
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import controller as ctl
import pairs
import pool


class ScriptedPair:
    def __init__(self):
        self.launches = []
        self.inspected = []
        self.authorized = True
        self.skip = False

    def check_code(self):
        pass

    def authorize(self):
        ctl.require(self.authorized, 'revoked')

    def prepare(self, parent, index):
        return dict(window=dict(state=parent['state'], model=parent['model'], step=parent['step'],
                                start=parent['cursor'], batch='batch'+str(index)))

    def execute(self, proposal, job, before_native):
        before_native()
        self.launches.append(job.name)
        result = job/'finished.json'
        ctl.save(result, proposal)
        return result

    def verify(self, item, job):
        self.inspected.append(job.name)
        w = ctl.read(Path(item['path']), item['hash'])['window']
        child = dict(step=w['step']+int(not self.skip), cursor=w['start']+6,
                     state=job.name, model='policy-'+job.name)
        return dict(status='SKIP' if self.skip else 'PASS', child=child,
                    batch=w['batch'], previous=w['state'], start=w['start'],
                    draws=5, retired=1, multi=4, valid=3)


class DispatcherTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.backend = ScriptedPair()
        self.plan = dict(parent=dict(state='a',model='b',step=23,cursor=793), seconds=900, batches=3)
        self.loop = self.new()

    def new(self):
        return ctl.Dispatcher(self.root,self.plan,self.backend)

    def test_fifty_pairs_and_duplicate_invocation(self):
        p = dict(self.plan,batches=50)
        result = ctl.Dispatcher(self.root,p,self.backend).drive()
        self.assertEqual(result,ctl.Dispatcher(self.root,p,self.backend).drive())
        counts = ctl.summary(result)
        self.assertEqual((counts['batches'],counts['accepted'],counts['updates'],counts['draws'],
                          counts['retired'],counts['valid']), (50,100,50,250,50,150))
        self.assertEqual(result['parent']['cursor'],1093)
        self.assertEqual(len(self.backend.launches),50)

    def test_pause_at_barrier_and_resume(self):
        run = self.backend.execute
        def pause(*args):
            if not self.backend.launches:
                ctl.control(self.loop.folder,'pause')
            return run(*args)
        self.backend.execute = pause
        self.assertEqual(self.loop.drive()['phase'], 'PAUSED')
        self.assertEqual(self.new().drive()['phase'], 'PAUSED')
        self.assertEqual(len(self.backend.launches),1)
        ctl.control(self.loop.folder,'resume')
        self.assertEqual(self.new().drive()['phase'], 'COMPLETE')
        self.assertEqual(len(set(self.backend.launches)),3)

    def test_stop_not_cleared_by_resume(self):
        self.loop.start()
        ctl.control(self.loop.folder,'stop')
        ctl.control(self.loop.folder,'resume')
        self.assertEqual(self.loop.drive()['phase'],'STOPPED')
        self.assertFalse(self.backend.launches)

    def test_resident_pause_waits_for_resume(self):
        self.loop.wait_paused = True
        self.loop.start()
        ctl.control(self.loop.folder,'pause')
        def wake(seconds):
            self.assertEqual(ctl.read(self.loop.file)['phase'], 'PAUSED')
            self.assertFalse(self.backend.launches)
            ctl.control(self.loop.folder,'resume')
        with patch('controller.time.sleep',side_effect=wake) as sleep:
            self.assertEqual(self.loop.drive()['phase'], 'COMPLETE')
            sleep.assert_called_once()

    def test_rejected_review_never_advances(self):
        with patch.object(self.backend,'verify',side_effect=ValueError('rejected')):
            with self.assertRaisesRegex(ValueError,'rejected'):
                self.loop.drive()
        self.assertEqual(self.new().drive()['parent'], self.plan['parent'])
        self.assertEqual(len(self.backend.launches),1)
        self.assertTrue(self.loop.active.is_file())

    def test_drift_in_frozen_child(self):
        verify = self.backend.verify
        def drift(*args):
            result = verify(*args)
            result['child']['cursor'] += 1
            return result
        self.backend.verify = drift
        with self.assertRaisesRegex(ValueError,'advancement'):
            self.loop.drive()
        self.assertEqual(len(self.backend.launches),1)

    def test_deadline_during_proposal(self):
        prepare = self.backend.prepare
        def slow(*args):
            self.loop.limit = 0
            return prepare(*args)
        self.backend.prepare = slow
        self.assertEqual(self.loop.drive()['phase'],'EXPIRED')
        self.assertFalse(self.backend.launches)

    def test_revoked_at_run_gate(self):
        run = self.backend.execute
        def revoke(*args):
            self.backend.authorized = False
            return run(*args)
        self.backend.execute = revoke
        with self.assertRaisesRegex(ValueError,'revoked'):
            self.loop.drive()
        self.assertFalse(self.backend.launches)
        self.assertEqual(self.new().drive()['phase'],'FAILED')

    def test_hard_interrupt_during_review_only_rechecks(self):
        with patch.object(self.backend,'verify',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.loop.drive()
        self.assertEqual(ctl.read(self.loop.file)['phase'],'SEALED')
        self.assertEqual(self.new().drive()['phase'],'COMPLETE')
        self.assertEqual(self.backend.launches,self.backend.inspected)
        self.assertEqual(len(self.backend.launches),3)

    def test_hard_interrupt_without_seal_quarantines(self):
        with patch.object(self.backend,'execute',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.loop.drive()
        self.assertEqual(self.new().drive()['phase'],'UNCERTAIN')
        with self.assertRaisesRegex(ValueError,'unresolved'):
            ctl.Dispatcher(self.root,dict(self.plan,batches=1),self.backend).drive()
        self.assertFalse(self.backend.launches)

    def test_interrupt_after_checkpoint_before_unlock(self):
        with patch.object(self.loop,'release',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.loop.drive()
        self.assertEqual(self.new().drive()['phase'],'COMPLETE')
        self.assertEqual(len(self.backend.launches),3)

    def test_corrupt_seal(self):
        with patch.object(self.backend,'verify',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.loop.drive()
        Path(ctl.read(self.loop.file)['pending']['path']).write_bytes(b'bad')
        with self.assertRaisesRegex(ValueError,'changed'):
            self.new().drive()
        self.assertEqual(self.new().drive()['phase'],'FAILED')
        self.assertEqual(len(self.backend.launches),1)

    def test_no_feedback_no_successor(self):
        self.backend.skip = True
        state = self.loop.drive()
        self.assertEqual((state['phase'],state['parent']['step'],len(self.backend.launches)),
                         ('SKIPPED',23,1))

    def test_wrong_head(self):
        self.loop.start()
        state = ctl.read(self.loop.file)
        state['parent']['cursor'] += 1
        ctl.save(self.loop.file,state,replace=True)
        with self.assertRaisesRegex(ValueError,'head drift'):
            self.new().drive()

    def test_second_owner(self):
        with ctl.exclusive(self.root):
            with self.assertRaises(BlockingIOError):
                self.loop.drive()
        self.assertFalse(self.backend.launches)

    def test_source_collision(self):
        src,dst = self.root/'source',self.root/'dest'
        src.write_bytes(b'one')
        pin = ctl.digest(b'one')
        pairs.publish(src,dst,pin)
        pairs.publish(src,dst,pin)
        src.write_bytes(b'two')
        with self.assertRaisesRegex(ValueError,'collision'):
            pairs.publish(src,dst,ctl.digest(b'two'))
        self.assertEqual(dst.read_bytes(),b'one')

    def test_approval_is_external_expiring_and_revocable(self):
        grant = dict(schema='bounded-pair-approval/1', plan=self.loop.pin,
                     expires=int(time.time())+600, scope='collect-and-update-only')
        b = pairs.Training(self.plan,ctl.digest(ctl.encode(grant)))
        folder = self.root/'scheduler-approvals'
        folder.mkdir()
        with patch.object(pairs,'ARCH',self.root),patch.object(b,'check_code'):
            with self.assertRaisesRegex(ValueError,'missing'):
                b.authorize()
            ctl.save(folder/(self.loop.pin+'.json'),grant)
            b.authorize()
            with patch('time.time',return_value=grant['expires']):
                with self.assertRaisesRegex(ValueError,'expiry'):
                    b.authorize()
            (folder/(self.loop.pin+'.revoked')).touch()
            with self.assertRaisesRegex(ValueError,'revoked'):
                b.authorize()


class Waves(unittest.TestCase):
    def test_parallel_second_game(self):
        x = pool.Wave(dict(a=['A','B'], b=['C','D']), 2)
        for slot,pid,index,game in [('b',20,0,'C'),('a',10,0,'A'),('b',20,1,'D'),('a',10,1,'B')]:
            x.accept(slot,pid,index,game,game,released=True)
        x.retire('b',20,True)
        with self.assertRaisesRegex(ValueError,'incomplete'):
            x.collect()
        x.retire('a',10,True)
        self.assertEqual(x.collect(),list('ABCD'))

    def test_bad_release_order_and_ownership(self):
        x = pool.Wave(dict(a=['A','B'],b=['C','D']),2)
        for args in [('a',1,1,'B',True),('a',1,0,'A',False),('b',2,0,'A',True)]:
            with self.assertRaises(ValueError):
                x.accept(*args[:4],None,released=args[4])
        x.accept('a',1,0,'A',None,released=True)
        for args in [('a',1,0,'A'),('a',2,1,'B'),('b',1,0,'C'),('a',1,2,'X')]:
            with self.assertRaises(ValueError):
                x.accept(*args,None,released=True)
        with self.assertRaises(ValueError):
            x.retire('a',1,True)
        x.accept('a',1,1,'B',None,released=True)
        with self.assertRaises(ValueError):
            x.retire('a',1,False)

    def test_baseline_cannot_issue_training(self):
        self.assertEqual(pool.topology('pair',False)['maxGamesPerProcess'],2)
        self.assertEqual(pool.topology('duo',True)['maxParallel'],2)
        for mode in ('pair','warm','bench','diagnose'):
            with self.assertRaisesRegex(ValueError,'no resident learner'):
                pool.topology(mode,True)


if __name__ == '__main__':
    unittest.main()
