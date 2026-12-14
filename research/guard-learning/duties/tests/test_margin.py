"""Arithmetic and pairing tests. No simulated games."""
from unittest import TestCase
from harness import margin as m


class MarginTests(TestCase):
    def test_score_orientation_and_denominators(self):
        grid = {j:{tag:{k:{'W':-1,'G':1,'F':0}[tag[0]] for k in 'ABHC'} for tag in m.h.TEST}
                for j in range(64)}
        streams = [[2*i,2*i+1] for i in range(32)]
        old = {key:m.graph_sums(grid,streams,'AB'+key) for key in 'HC'}
        current = m.graph_sums(grid,streams,'ABHC')
        self.assertEqual(old['H'][0][:3],[12,6,-6])
        self.assertEqual(current[0][:3],[16,8,-8])
        rows = m.point(old,current,range(32))['rows']
        self.assertEqual([(k['H'],k['measured']) for k in rows[:3]],[(2,2),(1,1),(-1,-1)])
        self.assertEqual(len(rows),12)

    def test_square_after_aggregation_and_error_sign(self):
        a,b,z = [6]*12,[-6]*12,[0]*12
        matrices = {'H':[a,a],'C':[a,b]}
        first = m.point(matrices,[z,z],[0,1])
        self.assertEqual(first['delta'],1)
        self.assertEqual(first['mse_C'],0)
        self.assertEqual(m.point(matrices,[[8]*12]*2,[0,1])['delta'],-1)
        with self.assertRaises(ValueError):
            m.errors(a[:-1],a,a)

    def test_shared_old_and_independent_new(self):
        old,new = m.draws(62025),m.draws(62026)
        self.assertNotEqual(old,new)
        for batch in (old,new):
            self.assertEqual(len(batch),4000)
            self.assertTrue(all(len(s)==32 and max(s[:16])<16<=min(s[16:]) for s in batch))
        h = [[i%3]*12 for i in range(32)]
        self.assertEqual(m.resample(dict(H=h,C=h),h,dict(old=old,new=new)),[0]*4000)
        samples = m.resample(dict(H=h,C=[[0]*12]*32),h,dict(old=old,new=new))
        u,v = [sum(i%3 for i in batch[0]) for batch in (old,new)]
        self.assertEqual(samples[0],12*((4*u-3*v)**2-(3*v)**2))

    def test_gate_left_challenges_and_ties_are_not_opposite(self):
        streams = [[2*i,2*i+1] for i in range(32)]
        grid = {j:{tag:{k:int(tag[0]=='G') for k in 'ABHC'} for tag in m.h.TEST} for j in range(64)}
        mat = m.forecast(grid,streams)['graphs']
        row = m.diagnostics(grid,streams,mat,[list(range(32))]*4000)
        self.assertTrue(row[0]['C']['promote'])
        self.assertFalse(row[2]['H']['promote'])
        self.assertFalse(any(v['changed'] for v in row))
        self.assertEqual(m.direction(1,0),'measured_tie')
        self.assertEqual(m.direction(-1,1),'opposite')

    def test_shared_content_is_rejected(self):
        roles = {k:dict(id=k,content=k) for k in m.h.SEATS}
        m.isolated(roles,'b3537c9b')
        roles[m.MEASURE[0]]['content'] = roles['H']['content']
        with self.assertRaises(ValueError):
            m.isolated(roles,'b3537c9b')
