"""Pure Python negative controls. No engine launch and no substitute world steps."""
from copy import deepcopy
import unittest
from verify import judge, parse

class Checks(unittest.TestCase):
    def setUp(self):
        self.ids=[1,2,3]
        self.row=dict(raw=[f'DDARAID id={n} removed=False dead=False down=False captured=False lastattacker=0 hull=71 entrantVitalityLoss=0.000'
                           for n in self.ids],
                      positions=[dict(id=n,dead=False,down=False,last=0,hull=71) for n in self.ids])

    def decode(self):return parse(self.row,self.ids,set(),set())

    def test_clock(self):
        s=self.decode()
        self.assertEqual(judge(s,self.ids,5370),(False,False))
        self.assertEqual(judge(s,self.ids,5400),(False,True))

    def test_credit(self):
        s=self.decode()
        s['3'].update(down=True,lastattacker=4)
        self.assertEqual(judge(s,self.ids,30),(False,False))
        s['3'].update(lastattacker=2)
        self.assertEqual(judge(s,self.ids,30),(True,True))
        s['3'].update(dead=True,lastattacker=4)
        self.assertEqual(judge(s,self.ids,30),(False,True))

    def test_terminal(self):
        s=self.decode()
        s['1']['dead']=s['2']['dead']=True
        self.assertEqual(judge(s,self.ids,60),(False,True))
        s['1']['dead']=None
        self.assertRaises(ValueError,judge,s,self.ids,60)

    def test_cross_actor(self):
        self.row['raw'].reverse()
        self.assertRaises(ValueError,self.decode)

    def test_malformed(self):
        for k in (' down=True',' bogus=1',' lastattacker=4'):
            with self.subTest(k=k):
                saved=deepcopy(self.row)
                self.row['raw'][0]+=k
                self.assertRaises(ValueError,self.decode)
                self.row=saved

    def test_direct(self):
        self.row['positions'][1]['hull']=72
        self.assertRaises(ValueError,self.decode)

    def test_short(self):
        self.row['positions'][0]=None
        self.row['raw'][0]='DDARAID id=1 removed=True'
        self.assertRaises(ValueError,self.decode)
        gone=set()
        s=parse(self.row,self.ids,{1},gone)
        self.assertEqual(gone,{1})
        self.assertEqual(judge(s,self.ids,30),(False,False))
        s['2']['dead']=True
        self.assertRaises(ValueError,judge,s,self.ids,30)
        self.assertEqual(judge(s,self.ids,5400),(False,True))

if __name__=='__main__':unittest.main()
