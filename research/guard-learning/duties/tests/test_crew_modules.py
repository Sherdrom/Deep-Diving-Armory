"""No historical inputs. Use the synthetic v1 identity and the real controller/process path."""
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from harness import crew_gru as v1,crew_modules as api,crew_example as ex,module_study as flow
from harness.crew_train import update


def fresh():
    return api.Model.import_v1(api.trial_parent(),fixture=True)


class Modules(unittest.TestCase):
    def test_controller_resume_audit_and_reentry(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            def run(mode):
                return subprocess.run([sys.executable,'-B','-m','harness.module_study',directory,mode,'synthetic'],
                                      capture_output=True)
            completed=run('fixture')
            self.assertEqual(completed.returncode,0,completed.stderr.decode()[-1700:])
            audit=flow.read(root/'audit.json')
            self.assertTrue(audit['passed'])
            self.assertEqual(audit['updates'],21)
            self.assertEqual(len(audit['negative']),20)
            self.assertEqual(audit['compatibility']['sequences'],256)
            def hashes():
                return {p:flow.digest(p.read_bytes()) for p in root.rglob('*') if p.is_file()}
            before=hashes()
            replay=run('fixture-verify')
            self.assertEqual((replay.returncode,replay.stdout),(0,completed.stdout),replay.stderr.decode()[-900:])
            self.assertEqual(hashes(),before)
            receipt=flow.read(root/'receipt.json')
            receipt['models']='0'*64
            (root/'receipt.json').write_bytes(v1.dump(receipt))
            self.assertNotEqual(run('fixture-verify').returncode,0)

    def test_new_names_order_shapes_train_and_unload(self):
        r=api.Registry().add('extra','feature',width=2,version=2).add('flag','binary')
        b=fresh().adapt(r)
        self.assertFalse(b.status('head.flag')['inference'])
        b.select('head.flag',['head.flag'])
        old=deepcopy(b.state)
        sample=dict(frames=[dict(role=0,executed_duty=1,own_bit=0,changed_room=0,extra=[.1,.2])],target=1)
        update(b,[sample])
        self.assertEqual(b.state['enabled'],old['enabled'])
        self.assertEqual(list(b.state['moments']),['head.flag'])
        b.enable('head.flag')
        out=api.Session(b).observe(0,sample['frames'][0])
        self.assertGreater(api.Session.output(out,'flag',0.),.5)
        self.assertEqual(b.adapt(api.Registry()).state['moments'],{})
        with TemporaryDirectory() as d:
            path=Path(d)/'test.json'
            h=b.save(path)
            other=api.Registry().add('flag','binary').add('extra','feature',width=2,version=2)
            self.assertEqual(b.state,api.Model.load(path,h,other,fixture=True).state)
            with self.assertRaises(ValueError):
                api.Model.load(path,h,other)
            with self.assertRaises(ValueError):
                api.Model.load(path,h,api.Registry().add('extra','feature',width=2).add('flag','binary'),fixture=True)

    def test_unfreeze_individual_legacy_heads(self):
        sample=ex.batch(ex.HEAD,extra=False)[0]
        for name,y,keys in [('correction',[.1],['duty']),('coordination',[0.,1.,.1,.5],['coord']),
                            ('candidate',.75,['rank','utility'])]:
            m=fresh().select('head.'+name,['head.'+name])
            item=dict(sample,target=y)
            if name=='candidate':
                item['option']=([0.]*6,False)
                before=v1.pin(m.state)
                with self.assertRaises(ValueError):
                    update(m,[item])
                self.assertEqual(v1.pin(m.state),before)
                item['option']=([1.]*6,True)
            update(m,[item])
            self.assertEqual(sorted(m.state['moments']),keys)
            self.assertFalse(m.status('head.'+name)['inference'])

    def test_width_and_optimizer(self):
        m=fresh().select('head.value',['encoder1','encoder2'])
        update(m,ex.batch('head.value',extra=False))
        old=deepcopy(m.state)
        expanded=m.widen(96)
        for q in ('m','v'):
            self.assertEqual(expanded.state['moments']['first'][q][:64],old['moments']['first'][q])
            for before,after in zip(old['moments']['second'][q],expanded.state['moments']['second'][q]):
                self.assertEqual(after,before[:-1]+[0.]*32+before[-1:])
        with self.assertRaises(ValueError):
            m.widen(80)
        expanded.select('head.value',['encoder1'])
        update(expanded,ex.batch('head.value',extra=False))
        self.assertEqual(m.state,old)
        self.assertEqual(expanded.state['moments']['second']['t'],1)
        self.assertEqual(expanded.state['moments']['first']['t'],2)

    def test_input_group_mask_and_reset(self):
        m=fresh()
        frame=ex.frames(0,1,1,(),extra=False)[0]
        m.enable('feature.own_bit',False)
        self.assertEqual(api.Session(m).observe(0,frame),api.Session(m).observe(0,dict(frame,own_bit=0)))
        with self.assertRaises(ValueError):
            api.Session(m).observe(0,dict(frame,role=1))
        with self.assertRaises(ValueError):
            m.select('head.value',['encoder1','encoder1'])
        with self.assertRaises(ValueError):
            m.enable('head.unknown')
        self.assertEqual(m.state['mask'],[1,0,1,1]+[0]*20)


if __name__=='__main__':
    unittest.main()
