"""Standalone synthetic observations. No sampled games or training data."""
from unittest import TestCase
from harness import crossover as f


class CrossoverTests(TestCase):
    def setUp(self):
        self.board = f.a.sg.board(5,[(1,2),(1,3),(2,4),(3,4),(4,5)])
        self.rule = dict(feature=0,lo=0,hi=1,left=False)
        self.calls = []
        def propose(j):
            def choose(b,v,draw):
                self.calls.append((j,id(v),draw))
                return 2 if draw<0.25 else j
            return f.a.duel.Policy(str(j),choose)
        self.actor = f.combined(propose(2),propose(3),self.rule)

    def choose(self,n,visible,draw):
        v = f.a.duel.View((1,)*n,(2,3),5,2 if visible else None)
        value = self.actor.choose(self.board,v,draw)
        self.assertEqual(self.calls[-2:],[(2,id(v),draw),(3,id(v),draw)])
        return value

    def test_first_turn_lock_and_reset_in_both_directions(self):
        self.assertEqual(self.choose(1,True,0.3),3)
        self.assertEqual(self.choose(2,False,0.5),3)
        self.assertEqual(self.choose(1,False,0.4),2)
        self.assertEqual(self.choose(2,True,0.9),2)
        self.assertEqual(self.choose(1,True,0.4),3)

    def test_identical_and_last_turn_shared_draw(self):
        for n in range(1,13):
            self.assertEqual(self.choose(n,True,n/100),2)
        for n in range(1,12):
            self.assertEqual(self.choose(n,False,0.1),2)
        self.assertEqual(self.choose(12,True,0.8),3)
        self.assertEqual(len(self.calls),48)
        self.assertFalse(f.take(self.rule,None))

    def test_feature_order_and_signs(self):
        b = f.a.sg.board(5,[(1,2),(1,3),(3,4),(4,5)])
        v = f.a.duel.View((2,1,2,1),(2,3),5,None)
        self.assertEqual(f.features(b,v,2,3),[0,-2,-2,1])
        self.assertEqual(f.features(b,v,3,2),[0,2,2,-1])

    def test_sorted_ties_denominator_and_stop(self):
        rows = [dict(P=0,R=1,x=[0,-1,0,0]),dict(P=0,R=-1,x=[1,1,0,0]),dict(P=1,R=1,x=None)]*2
        search = f.fit(rows)
        self.assertEqual(search['best'],0)
        self.assertEqual(search['rule'],dict(self.rule,left=True))
        self.assertEqual(search['baseline']['net'],2)
        self.assertEqual(search['trials'][0]['net'],4)
        self.assertIsNone(f.fit([dict(row,R=row['P']) for row in rows])['rule'])
        self.assertIsNone(f.fit(rows[2::3])['rule'])

    def test_constraints_are_independent(self):
        def row(x,p,r): return dict(x=[x,0,0,0],P=p,R=r)
        a = [row(0,1,0),row(0,-1,0),row(1,0,-1)]
        b = [row(0,-1,0),row(0,-1,0),row(1,0,-1)]
        self.assertIsNone(f.fit(a+b)['rule'])  # loses an escape
        a[0] = row(0,0,-1)
        a[1] = row(0,0,0)
        self.assertIsNone(f.fit(a+b)['rule'])  # first family declines

    def test_chains_and_both_gate_outcomes(self):
        p = dict(version='avoid/1',rules=f.a.duel.RULES)
        r = dict(version='direct/1',rules=f.a.duel.RULES,challenged=f.sha(p))
        pk,rk = f.sha(p),f.sha(r)
        state = dict(step=2,models={f.RUN:{pk:p,rk:r},f.SEEK:{'active':{}}},
                     pointers={f.RUN:pk,f.SEEK:'active'},rejected={f.RUN:[rk],f.SEEK:['old']},
                     fixed={f.SEEK:'fixed'},former={f.SEEK:None})
        src = dict(state=f.sha(state),roster=f.l.roster(state),rejected=rk,head=f.HEAD)
        child = dict(parent=pk,rejected=rk,previous=f.HEAD,side=f.RUN,rules=f.a.duel.RULES,rule=self.rule,
                     interface=f.API,source=f.CODE,plan=f.PLAN)
        key = f.sha(child)
        for field in ('parent','rejected','previous'):
            bad = dict(child,**{field:'other'})
            with self.assertRaises(ValueError):
                f.load(state,src,f.sha(bad),bad)
        for ok in (False,True):
            scores = {k:dict(delta=0) for k in (*f.a.sg.FAMILIES,*f.ROLES)}
            report = dict(scores=dict(scores,total=dict(success_delta=0)),interval=[int(ok),1])
            report['gates'] = f.l.gates(report)
            verdict = dict(action='promote' if ok else 'retain',candidate=key,report=report)
            after = f.transition(state,src,child,verdict)
            self.assertEqual(after['pointers'][f.RUN],key if ok else pk)
            self.assertIn(rk,after['rejected'][f.RUN])
            self.assertEqual(f.load(after,src,key,after['models'][f.RUN][key]).version,f.API)
            with self.assertRaises(ValueError):
                f.transition(after,src,child,verdict)
        self.assertEqual(f.transition(state,src,None,dict(action='stop',candidate=None,report=None)),state)
