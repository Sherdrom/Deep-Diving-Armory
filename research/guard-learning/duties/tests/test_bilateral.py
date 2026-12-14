"""Synthetic gates, history and commit tests without actual matches."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from harness import bilateral as h


class Bilateral(unittest.TestCase):
    def setUp(self):
        src = dict(fixed={},fallback={},external={})
        models = {}
        for s in h.a.SIDES:
            src['fixed'][s] = s+'-fixed'
            src['fallback'][s] = s+'-fallback'
            src['external'][s] = dict(left=s+'-left',right=s+'-right')
            models[s] = {src[k][s]:{} for k in ('fixed','fallback')}
        self.plan = dict(source=src,zero={s:h.sha(h.zero(s)) for s in h.a.SIDES})
        self.state = h.initial(self.plan,models)
        self.info = h.roster(self.state,self.plan,'start')
        self.child = dict(side=h.RUN,parent=self.info['incumbent'])
        scores = {k:dict(delta=0.2,success_delta=0) for k in ('total',*h.a.sg.FAMILIES,*h.a.ROLES)}
        self.report = dict(interval=[0.01,0.3],scores=scores)
        self.report['gates'] = h.l.gates(self.report)

    def test_uniform_and_paired_offsets(self):
        b = h.a.sg.board(4,[(1,2),(1,3),(1,4)])
        v = h.a.duel.observe(b,(1,),3,4)
        for side in h.a.SIDES:
            actor = h.reload_player(self.state,side,self.plan['zero'][side])
            for draw in (0,0.33,0.5,2/3,0.9999):
                self.assertEqual(actor.choose(b,v,draw),v.legal[int(draw*3)])
        for step in range(1,5):
            offsets = h.offsets(step)
            for a,b in zip(offsets[::2],offsets[1::2]):
                self.assertEqual(a,[-x for x in b])
                self.assertTrue(all(abs(x)<=8 for x in a))

    def test_history_after_promotion(self):
        out,dec = h.transition(self.state,self.info,self.child,self.report)
        self.assertEqual(dec['action'],'promote')
        out['rejected'][h.RUN].insert(0,'other')
        info = h.roster(out,self.plan,'step')
        self.assertEqual(info['active'],h.sha(self.child))
        self.assertEqual(info['history'],self.info['incumbent'])
        self.assertEqual(info['history_role'],'former')

    def test_rejected_is_only_history(self):
        self.report['interval'][0] = 0
        self.report['gates'] = h.l.gates(self.report)
        out,dec = h.transition(self.state,self.info,self.child,self.report)
        self.assertEqual(dec['action'],'retain')
        info = h.roster(out,self.plan,'step')
        self.assertEqual(info['active'],self.info['incumbent'])
        self.assertEqual(info['history'],h.sha(self.child))
        self.assertEqual(info['history_role'],'rejected')

    def test_no_gain_and_stop(self):
        state = self.state
        for i in range(4):
            info = h.roster(state,self.plan,'head')
            self.assertEqual(info['history_role'],'fallback')
            state,_ = h.transition(state,info,None,None)
        self.assertEqual(state['pointers'],self.plan['zero'])
        with self.assertRaises(ValueError):
            h.roster(state,self.plan,'head')

    def test_bad_commit_and_external_exclusion(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'pending').mkdir()
            head = h.commit(root,0,h.PLAN,self.state,{},True,None)
            self.assertEqual(h.restore(root,0,head)[0],self.state)
            (root/'0/current.json').write_bytes(b'{}')
            with self.assertRaises((ValueError,KeyError)):
                h.restore(root,0,head)
        self.state['models'][h.SEEK][self.plan['source']['external'][h.RUN]['left']] = {}
        with self.assertRaises(ValueError):
            h.roster(self.state,self.plan,'head')

    def test_shared_record_and_bilateral_gates(self):
        roles = ['active','previous']
        rows = [dict(role=k,game=(0,[])) for _ in range(64) for k in roles]
        same = h.assess(rows,h.SEEK,roles,5)
        self.assertEqual(same['interval'],[0,0])
        results = {s:self.report for s in h.a.SIDES}
        promoted = {s:['example'] for s in h.a.SIDES}
        self.assertTrue(all(h.system_gates(True,promoted,results).values()))
        results[h.SEEK] = same
        self.assertFalse(all(h.system_gates(True,promoted,results).values()))
