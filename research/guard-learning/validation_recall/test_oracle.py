"""Local controls for the reviewer. No game, optimizer, or projection builder."""
import unittest
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from review import audit, read, SYN, ENG
from oracle import Observation, history, restrict, strict

ZERO=(0.,0.)


def view(t, cue=None, here=1, ids=(1,2,3), visit=None):
    return Observation(t,ids,here,tuple(visit if n==2 else None for n in ids),cue)


class Memory(unittest.TestCase):
    note=view(3,(2,1.,True,True))

    def test_age_and_visit(self):
        self.assertEqual(history([self.note],view(5))[1],(.25,.25))
        self.assertEqual(history([self.note],view(6))[1],ZERO)
        self.assertEqual(history([self.note],view(4,visit=2.00002))[1],(.5,.5))
        self.assertEqual(history([self.note],view(4,visit=2.000001))[1],ZERO)
        self.assertEqual(history([self.note,view(4,here=2)],view(5))[1],ZERO)

    def test_key_not_index(self):
        self.assertEqual(history([self.note],view(4,ids=(2,3,1)))[0],(.5,.5))
        self.assertEqual(history([self.note,view(4,ids=(1,3))],view(5))[1],ZERO)
        self.assertRaises(ValueError,history,[self.note],view(2))

    def test_local_prefix_only(self):
        self.assertEqual(history([],self.note),[ZERO]*3)
        self.assertEqual(history([view(3,(2,1.,False,True))],view(4)),[ZERO]*3)
        self.assertEqual(history([self.note],view(4,(2,1.,False,True))),[ZERO]*3)
        self.assertEqual(history([self.note],view(4))[1],(.5,.5))

    def test_guarded_domain(self):
        obs=dict(ids=list(range(1,9)),at=0,links=[[j for j in (i-1,i+1) if 0<=j<8]
                 for i in range(8)],x=[[0]*14 for _ in range(8)],scene=[0]*16,
                 legal=list(range(2,9)),mask=[True]*7)
        vals=[(.5,0.)]*8
        self.assertEqual(restrict(obs,vals),[ZERO]+vals[1:7]+[ZERO])
        obs['x'][2][5]=1
        obs['mask'][0]=False
        self.assertEqual(restrict(obs,vals)[:4],[ZERO]*3+vals[3:4])
        obs['x'][2][4]=1
        self.assertEqual(restrict(obs,vals)[2],vals[2])
        self.assertEqual(restrict(obs,vals,False),[ZERO]*8)
        for flag in (0,8,10):
            obs['scene'][flag]=1
            if flag!=8:
                obs['x'][1][9 if flag==0 else 10]=1
            self.assertEqual(restrict(obs,vals),[ZERO]*8)
            obs['scene'][flag]=0
            obs['x'][1]=[0]*14
        obs['mask']=[False]*6+[True]
        self.assertEqual(restrict(obs,vals),[ZERO]*8)

    def test_seat_and_release(self):
        syn,eng=read(S,SYN),read(E,ENG)
        cases=strict(eng['sample/cases.json'])
        self.assertEqual(len(set(cases['passes'])),68)
        self.assertTrue({'closed life','retired ticket','double release','other session ticket'}
                        <=set(cases['passes']))
        # Inject into the replay only, after checking both original archives.
        k='sample/input.jsonl'
        lines=eng[k].splitlines(True)
        a=strict(lines[0])
        eng[k]=lines[0].replace(b'"h0"',b'"h1"')+b''.join(lines[1:])
        self.assertNotEqual(a['scope'],strict(eng[k].splitlines()[0])['scope'])
        with self.assertRaisesRegex(ValueError,'lifecycle'):
            audit(syn,eng)
        i=next(j for j,r in enumerate(lines) if strict(r).get('op')=='release')
        eng[k]=b''.join(lines[:i+1]+[lines[0]]+lines[i+2:])
        with self.assertRaisesRegex(ValueError,'lifecycle'):
            audit(syn,eng)


if __name__=='__main__':
    S,E=map(Path,sys.argv[1:3])
    unittest.main(argv=sys.argv[:1])
