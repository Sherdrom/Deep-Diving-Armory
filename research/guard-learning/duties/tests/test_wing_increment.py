"""Only generated records. Test preview, append, reload and failures without native data."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase,main
from harness import wing_increment as w, wing_resume as runner


def fixture(start=100,end=108,winner='01',bits='10'):
    rows=[]
    for s in range(start,end):
        for arm in w.ARMS:
            receipts={}
            for i,(k,r) in enumerate(zip(('resident','hunter'),('outpost','hunter'))):
                receipts[k]=f'DDAWING id={i+1} role={r} bit={bits[i]} bias={arm[i]} weight=0 patrol={arm[i]}'
            final={'3':dict(down=arm==winner,dead=False,removed=False,hull=2)}
            rows.append(dict(build=w.BUILD,seed=s,fixture=dict(mission=w.IDENTITY['mission'],s=s),
                     ids=[1,2,3],arm=arm,receipts=receipts,entrants=[3],exit=5,
                     trace=[[30,final]],end='wipe' if arm==winner else 'draw'))
    return rows


def allow(rows):
    return {str(k):w.key(z) for k,z in w.group(rows).items()}


class TestWorker(TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.rows=fixture()
        self.all=allow(self.rows)
        result=runner.update(self.root/'8',None,w.key(None),self.rows,self.all)
        self.file=self.root/'8/checkpoint.json'
        self.pin=result['head']
        self.old=self.file.read_bytes()
        self.cp=runner.checkpoint(self.file,self.pin)

    def test_rolling(self):
        assert self.cp['weights']['tables']==['00','10']
        b=fixture(108,116,'10','01')
        c=fixture(116,124,'10','01')
        info=runner.update(self.root/'16',self.file,self.pin,b,allow(b))
        self.assertEqual((info['scored'],info['added'],info['results'][0]),(128,8,[108,'00',0,'00',0]))
        path=self.root/'16/checkpoint.json'
        cp=runner.checkpoint(path,info['head'])
        self.assertEqual(cp['weights']['tables'],['10','10'])
        next_info=runner.update(self.root/'24',path,info['head'],c,allow(c))
        self.assertEqual(next_info['results'][0],[116,'10',1,'00',0])
        self.assertEqual(runner.read(self.root/'24/checkpoint.json')['weights']['scores']['10/10'],[24,0,0,-24])
        self.assertEqual(self.file.read_bytes(),self.old)

    def test_noop_and_overlap(self):
        rev=runner.update(self.root/'none',self.file,self.pin,self.rows[::-1],self.all)
        self.assertEqual(rev,dict(head=self.pin,added=0,scored=0,generations=0))
        mixed=self.rows+fixture(108,109)
        change=runner.update(self.root/'9',self.file,self.pin,mixed,allow(mixed))
        self.assertEqual((change['added'],change['scored']),(1,16))
        self.assertEqual(self.file.read_bytes(),self.old)

    def test_faults(self):
        b=fixture(108,116)
        altered=deepcopy(self.rows)
        altered[0]['end']='withdraw'
        bad=deepcopy(b)
        bad[0]['receipts']['hunter']=bad[0]['receipts']['hunter'].replace('role=hunter','role=outpost')
        for error,pin,part,permitted in [
             ('parent digest','0'*64,b,allow(b)),
             ('role or forced duty',self.pin,bad,allow(bad)),
             ('build or mission',self.pin,[dict(b[0],build='old')]+b[1:],{}),
             ('development only',self.pin,fixture(17024,17025),{}),
             ('development only',self.pin,fixture(17152,17153),{}),
             ('incomplete opening',self.pin,b[:-1],{}),
             ('duplicate arm',self.pin,b+b[:4],{}),
             ('committed conflict',self.pin,altered,allow(altered)),
             ('unapproved opening',self.pin,b,{}),
             ('fixture mismatch',self.pin,[dict(b[0],fixture=dict(b[0]['fixture'],s=-1))]+b[1:],{})]:
            with self.assertRaisesRegex(ValueError,error):
                runner.call('append',cp=self.cp,pin=pin,rows=part,approved=permitted,sealed=None)
            with self.assertRaisesRegex(ValueError,error):
                runner.update(self.root/'incorrect',self.file,pin,part,permitted)
            self.assertEqual(self.file.read_bytes(),self.old)
            self.assertFalse((self.root/'incorrect').exists())

    def test_seal_and_reading(self):
        b=fixture(108,116)
        blind=w.inputs(b)
        for row in b:
            row['end']='cleared'
        self.assertEqual(blind,w.inputs(b))
        pick=runner.call('preview',cp=self.cp,pin=self.pin,bits=blind)
        pick['choices'][0][2]='11'
        with self.assertRaisesRegex(ValueError,'unsealed choices'):
            runner.call('append',cp=self.cp,pin=self.pin,rows=b,approved=allow(b),sealed=pick)
        self.assertEqual(w.score(b[0]),[0,-1,-1,0])
        b[1]['receipts']['hunter']=b[1]['receipts']['hunter'].replace('bit=0','bit=1')
        d=runner.update(self.root/'other',self.file,self.pin,b,allow(b))
        self.assertEqual((d['scored'],len(d['results'])),(112,7))

    def test_tie_order(self):
        scores={name:[2,0,0,0] for name in reversed(w.TABLES)}
        self.assertEqual(w.rank(scores),['00','00'])
        for i in range(4):
            scores['11/11'][i]+=1
            self.assertEqual(w.rank(scores),['11','11'])
            scores['11/11'][i]-=1
        with self.assertRaisesRegex(ValueError,'migration evidence'):
            runner.call('migrate',weights=self.cp['weights'],openings=self.all,ticket={})


if __name__=='__main__':
    main()
