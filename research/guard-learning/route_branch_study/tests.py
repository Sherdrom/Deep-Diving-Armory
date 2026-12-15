"""Handwritten controls, no native input, model publication, launch or update."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
import decisions as dec
import study
from decisions import key
from window import D, scope


class Cases(unittest.TestCase):
    def test_approval_identity(self):
        release = dict(observation='obs')
        e = dict(allow='x',lanes=['a','b'],collector='fixture',study='test')
        x = scope('fit',release,e,123)
        self.assertNotEqual(key(x),key(scope('check',release,e,123)))
        self.assertFalse(x['training'])
        self.assertEqual((x['games'], x['updates'],x['retries']), (4,0,0))
        self.assertNotEqual(dec.uniform('fit','example',1),dec.uniform('check','example',1))
        self.assertNotEqual(dec.uniform('fit','example',1),dec.uniform('fit','other',1))
        for name,mode in (('a','fit'),('b','check')):
            self.assertEqual(dec.uniform(mode,name,45),
                             dec.branch.head.unit(D[mode]['domain']+'/'+name,45))

    def test_equal_six(self):
        cp = dict(model=dict(theta=[0.]*64,base=[0.]*6))
        model = dict(theta=[0.]*72)
        model['theta'][6] = model['theta'][64] = 1.
        rows = [[1.,0.,0.,1.,0.,.2]]*2
        reach = [.08,.6]
        u = .468
        t = dict(counter=0,rows=rows,draw=u,reach=reach)
        models = {'R':model,'C':model}
        forward = dec.forward(cp,model,rows,reach,u)
        sample = dict(forward,draw=u,counter=0)
        y = dec.predict('check','a',cp,models,t,sample)
        self.assertEqual(y['separatedScores'],1)
        self.assertEqual(y['indices'],dict(R=[1,1],C=[0,0],parent=[0,0]))
        for field,replacement in [('index',0),('draw',.83),('counter',1),('probabilities',[.4,.6]),
                                 ('scores',[1.,2.])]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                dec.predict('check','a',cp,models,t,dict(sample,**{field:replacement}))
        with self.assertRaises(ValueError):
            dec.predict('check','b',cp,models,t,sample)
        z = dec.forward(cp,model,[],[],.99)
        self.assertEqual((z['index'],z['greedy']),(-1,-1))

    def test_pending_and_cutoff(self):
        ex = dict(seat='h1',seq=2,origin=5,goal=4,legal=[4])
        act = dict(actor='h1',seq=2,origin=5,target=4,legal=[4],start=9,end=15,issued=None)
        first = dict(channel='execution',frame=9,data=ex)
        last = dict(channel='actions',frame=15,data=act)
        self.assertIsNone(dec.closures([first,last])['h1',2]['issued'])
        for broken in ([first],[last],[first,last,last], [first,dict(last,data=dict(act,issued=16))],
                       [first,dict(last,data=dict(act,target=6))]):
            with self.assertRaises(ValueError):
                dec.closures(broken)

    def test_consumed_before_outputs(self):
        req = dict(schema='fixture')
        auth = dict(expires=123)
        with (tempfile.TemporaryDirectory() as p,
              patch.object(study,'LIB',Path(p).resolve()),
              patch.object(study.time,'time',return_value=13)):
            dst = study.LIB/'wip'
            dst.mkdir(mode=0o700)
            claim = study.authorize_once(req,auth,dst)
            with self.assertRaisesRegex(ValueError,'consumed'):
                study.authorize_once(req,auth,dst)
            study.save(dst/'claim.json',claim)
            study.save(dst/'receipt.json',{})
            self.assertIsNone(study.authorize_once(req,auth,dst))
            with self.assertRaises(ValueError):
                study.authorize_once(dict(req,extra=1),auth,dst)

    def test_disallow_mixed_sources(self):
        for mode,source in [('fit','frozen-branch/1'), ('check','frozen-six/1')]:
            with self.assertRaisesRegex(ValueError,'wrong native selector'):
                dec.host(mode,'example',[dict(kind='choice',data=dict(source=source))],1)


if __name__=='__main__':
    import os
    os.umask(0o077)
    unittest.main()
