"""Pure reader regressions, including attribution across two same-frame seats."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
from proof import pause_check
from analysis import require, summary, adaptation


def sample(seat='h0', mode='resume', gap=60):
    action=dict(actor=seat,seq=7,origin=8,lastRoom=8,target=10,legal=[9,10],
                start=1,issued=3,end=12,reason='policy_change',outcome='interrupted',
                openPath=3,roomChanges=0,unreachable=0)
    switch=dict(actor=seat,seq=7,next='Listen',safety=False,frame=12)
    rows=[dict(seat=seat,call=17,rankSeq=7,pauseAt=12,frame=12+gap,
               restored=mode=='resume',origin=8,rankFrame=1,rankGoal=10,
               eligible=False,applied=False,activeSeq=0,goal=10,ranked=mode=='single',
               options=0,reason='interrupted',branch='cache' if mode=='resume' else 'no_goal')]
    raw=[dict(channel='switches',frame=12,data=switch),dict(channel='actions',frame=12,data=action),
         dict(channel='enter',frame=12+gap,data=dict(seat=seat,call=17))]
    return rows,raw


def check(rows,raw,mode='resume'):
    return pause_check('offline',mode,rows,raw,lambda origin:[9,10],require)


class Tests(unittest.TestCase):
    def test_adapter(self):
        self.assertTrue(callable(adaptation().reader([27255,27262]).archive))

    def test_partial(self):
        for x in ([],[dict(run='iplcff7108559f6')]):
            with self.assertRaises(ValueError):
                summary(x)

    def test_both_edges(self):
        for gap in (1,60):
            for mode in ('single','resume'):
                self.assertEqual(check(*sample(mode=mode,gap=gap),mode=mode),
                                 dict(qualified=1,restored=int(mode=='resume')))

    def test_discard(self):
        for gap in (0,61):
            with self.assertRaisesRegex(ValueError,'invalid prior'):
                check(*sample(gap=gap))

    def test_interleaved(self):
        a,x=sample()
        b,y=sample('h1')
        self.assertEqual(check(b+a,x[:2]+y[:2]+y[2:]+x[2:]),dict(qualified=2,restored=2))
        # The outer replay already requires this seat's enter. With the right
        # enter and the other seat's closure, this check must reject the join.
        with self.assertRaisesRegex(ValueError,'unbound'):
            check(a,y[:2]+x[2:])

    def test_stale(self):
        a,x=sample()
        x.insert(-1,dict(channel='enter',frame=20,data=dict(seat='h0',call=16)))
        with self.assertRaisesRegex(ValueError,'stale'):
            check(a,x)

    def test_reuse(self):
        a,x=sample()
        with self.assertRaisesRegex(ValueError,'unbound'):
            check(a+deepcopy(a),x)

    def test_prior(self):
        for key,value in [('end',13),('target',9),('legal',[9]),('issued',None),
                          ('unreachable',1),('openPath',0),('roomChanges',1),('lastRoom',42),
                          ('reason','contact'),('outcome','completed')]:
            rows,raw=sample()
            raw[1]['data'][key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):
                check(rows,raw)

    def test_switch(self):
        for key,value in [('next','Return'),('actor','h1'),('seq',8),('frame',1),('safety',True)]:
            rows,raw=sample()
            raw[0]['data'][key]=value
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,'wrong switch'):
                check(rows,raw)

    def test_new_choice(self):
        for key,value in [('options',2),('ranked',True),('goal',9),('branch','no_goal'),
                          ('restored',False),('pauseAt',None),('pauseAt',False),('activeSeq',8),
                          ('eligible',True),('rankFrame',2)]:
            rows,raw=sample()
            rows[0][key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):
                check(rows,raw)


if __name__=='__main__':
    unittest.main()
