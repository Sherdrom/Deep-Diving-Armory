"""Matched-scale tests on synthetic tuples only."""
from unittest import TestCase
from harness import coefficient as c


class CoefficientTests(TestCase):
    def test_effects_and_diagnostic_direction(self):
        v = c.contrasts(dict(L2=5,U2=1,L4=-1,U4=-3),8)
        self.assertEqual(v,dict(main=0.375,d2=0.5,d4=0.25,selected=1,interaction=-0.25))

    def test_pair_alignment(self):
        rows = [dict(arm=k,j=0,stream='a',seed='s',foe='f',game=[0,[]]) for k in c.ARMS]
        self.assertEqual(tuple(c.unpack(rows)),c.ARMS)
        for field in ('stream','foe','seed','j','arm'):
            with self.assertRaises(ValueError):
                c.unpack(rows[:-1]+[{**rows[-1],field:'unexpected'}])
        with self.assertRaises(ValueError):
            c.unpack(rows[:-1])

    def test_escape_and_transition_orientation(self):
        caught = [1,[[1,3],[2,2]]]
        escaped = [-1,[[1,3],[2,4]]]
        draw = [0,[[1,3],[2,5]]]
        x = c.summarize([dict(L2=escaped,U2=caught,L4=draw,U4=caught)])
        self.assertEqual(x['pairs']['2']['transitions'],{'caught>escape':1})
        self.assertEqual(x['pairs']['4']['transitions'],{'caught>draw':1})
        self.assertEqual((x['effects']['main'],x['escape_delta']),(1.5,0.5))

    def test_gates_at_boundaries(self):
        x = dict(effects=dict(main=0,d2=0,d4=0),escape_delta=0)
        self.assertTrue(all(c.gates(x,[x,x],[0.01,1]).values()))
        self.assertFalse(c.gates(x,[x,x],[0,1])['lower'])
        self.assertFalse(c.gates(dict(x,escape_delta=-0.01),[x,x],[1,1])['escape'])
        bad = dict(x,effects=dict(main=-0.1,d2=-0.2,d4=0))
        self.assertFalse(c.gates(x,[x,bad],[1,1])['families'])
        self.assertFalse(c.gates(bad,[x,x],[1,1])['scales'])

    def test_draws_preserve_families_and_scales(self):
        graphs = [dict(n=32,stats={k:dict(net=(32 if j<16 else -32) if k=='L2' else 0)
                                  for k in c.ARMS}) for j in range(32)]
        draws = c.m.draws(64025)
        self.assertEqual(len(draws),4000)
        boot,ci = c.bootstrap(graphs,draws)
        self.assertEqual(ci['main'],[0,0])
        self.assertTrue(all(v['d2']==v['interaction']==0 for v in boot))
        with self.assertRaises(ValueError):
            c.bootstrap(graphs[:-1],draws)

    def test_no_alias_for_old_foe(self):
        actors = {k:dict(id=k+'00',content=k) for k in ('A','B','H')+c.FOES}
        old = {role:actors[k]['id'] for role,k in zip(c.u.ROLES,'ABH')}
        c.isolated(actors,old)
        actors[c.FOES[0]]['content'] = 'A'
        with self.assertRaises(ValueError):
            c.isolated(actors,old)
