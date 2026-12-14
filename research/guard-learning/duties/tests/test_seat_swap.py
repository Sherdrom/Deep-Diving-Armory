"""No matches. Synthetic scores and identities for the training-seat contrast."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from harness import seat_swap as s


def example():
    options = [s.content(s.SEEK,[i]*7) for i in range(9)]
    spec = dict(input=dict(side=s.SEEK),options=options,selected=1)
    old,new = [],[]
    for t in range(9):
        for j in range(16):
            for score in (int(t==1),-int(t==2)):
                old.append(dict(game=[score,[]],player='source-'+str(t)))
            new.append(dict(game=[int(t==2),[]]))
    return spec,old,new


class SeatSwap(unittest.TestCase):
    def test_shared_fixed_and_incumbent_tie(self):
        out = s.select(*example())
        self.assertEqual([out['picks'][k]['trial'] for k in 'AB'],[1,0])
        self.assertEqual(out['table'][2]['B'],0)
        self.assertTrue(out['changed'])

    def test_provenance_does_not_change_policy(self):
        spec,old,new = example()
        spec['options'][1] = spec['options'][0]
        self.assertFalse(s.select(spec,old,new)['changed'])
        self.assertNotEqual(s.content(s.RUN,[0]*7),spec['options'][0])

    def test_bad_old_winner_or_truncation(self):
        spec,old,new = example()
        with self.assertRaises(ValueError):
            s.select(spec,old,new[:-1])
        with self.assertRaises(ValueError):
            s.select(dict(spec,selected=2),old,new)

    def test_parent_must_match_actual_predecessor(self):
        m = s.h.zero(s.RUN)
        key = s.sha(m)
        child = dict(s.content(s.RUN,[1]*7),parent=key)
        active = s.sha(child)
        state = dict(pointers={s.RUN:active},models={s.RUN:{key:m,active:child}},former={s.RUN:[key]})
        args = state,dict(foe=s.RUN,active=active),{s.RUN:key}
        self.assertEqual(s.parent(*args),key)
        state['former'][s.RUN] = ['unrelated']
        with self.assertRaises(ValueError):
            s.parent(*args)

    def test_equal_sides_and_strict_lower(self):
        result = s.bootstrap({'2':[4]*32,'3':[-2]*32,'4':[0]*32},58025)
        self.assertEqual(result['interval'],[0,0])
        sides = {k:dict(total=dict(delta=0,success_delta=0)) for k in s.a.SIDES}
        self.assertFalse(all(s.gates(result,sides).values()))
        result['interval'] = [0.01,0.1]
        self.assertTrue(all(s.gates(result,sides).values()))
        sides[s.RUN]['total']['success_delta'] = -0.01
        self.assertFalse(all(s.gates(result,sides).values()))

    def test_identical_picks_skip_external_absolutes(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            s.write(root,'tests.json',{})
            s.write(root,'retired.json',{})
            s.write(root,'frozen.json',{k:dict(changed=False) for k in s.STEPS})
            report = s.report(root,{})
            self.assertEqual(report['test_new'],0)
            self.assertIsNone(report['external'])
            self.assertFalse(report['supported'])
