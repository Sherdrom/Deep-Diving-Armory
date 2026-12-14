"""Isolated receipts with no matches or real-league updates."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from harness import relay as q


def fixture(promote):
    old = dict(version='avoid/1',rules=q.a.duel.RULES)
    fixed = dict(version='direct/1',rules=q.a.duel.RULES)
    past = dict(version='wander/1',rules=q.a.duel.RULES)
    foe = dict(version='intercept/1',rules=q.a.duel.RULES)
    key,k,id0 = map(q.sha,(old,fixed,foe))
    state = dict(step=0,models={q.RUN:{key:old,k:fixed,q.sha(past):past},q.SEEK:{id0:foe}},
                 pointers={q.RUN:key,q.SEEK:id0},fixed={q.RUN:k,q.SEEK:'scan'},
                 former={q.RUN:q.sha(past),q.SEEK:None},rejected={q.RUN:[],q.SEEK:['previous']})
    child = dict(side=q.RUN,challenged=key,interface=q.API,rules=q.a.duel.RULES,plan=q.PLAN,source=q.CODE,
                 parent=None,init='zero',seed=q.SEED,scale=2,theta=[0.1]*4,base=[0.25]*7)
    scores = {s:dict(delta=0.1) for s in (*q.a.sg.FAMILIES,*q.ROLES)}
    report = dict(interval=[0.01 if promote else 0,0.4],scores=dict(scores,total=dict(success_delta=0)))
    report['gates'] = q.l.gates(report)
    decision = dict(side=q.RUN,step=1,incumbent=key,candidate=q.sha(child),
                    action='promote' if promote else 'retain',report=report)
    return state,decision,child


class RelayTests(TestCase):
    def test_both_receipt_paths_from_disk(self):
        for promote in (False,True):
            state,decision,child = fixture(promote)
            with TemporaryDirectory() as tmp:
                folder = Path(tmp)
                q.l.write(folder,'current.json',q.transition(state,decision,child))
                after = q.read(folder/'current.json')
                roster = q.l.roster(after)
                self.assertEqual(roster['active'],decision['candidate' if promote else 'incumbent'])
                self.assertEqual(roster['history'],decision['incumbent'] if promote else state['former'][q.RUN])
                self.assertEqual(q.player(after,q.RUN,roster['active']).version,'motion/1' if promote else 'avoid/1')
                self.assertEqual(decision['candidate'] in after['rejected'][q.RUN],not promote)

    def test_wrong_scale_missing_model_or_predictor(self):
        state,decision,child = fixture(True)
        after = q.transition(state,decision,child)
        key = decision['candidate']
        for field,value in [('scale',4),('theta',None),('base',[0]*7)]:
            bad = deepcopy(after)
            bad['models'][q.RUN][key][field] = value
            with self.assertRaises(ValueError):
                q.player(bad,q.RUN,key)
        del after['models'][q.RUN][key]
        with self.assertRaises(KeyError):
            q.player(after,q.RUN,key)

    def test_bad_decision_and_duplicate(self):
        state,decision,child = fixture(False)
        with self.assertRaises(ValueError):
            q.transition(state,dict(decision,action='promote'),child)
        after = q.transition(state,decision,child)
        with self.assertRaises(ValueError):
            q.transition(after,decision,child)
        with self.assertRaises(ValueError):
            q.step(None,None,3,None,False)

    def test_seal_chain_and_duplicate_publish(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            line = root/'line'
            line.mkdir()
            folder = root/'pending'
            folder.mkdir()
            q.l.write(folder,'current.json',{})
            head = q.publish(line,folder,0,None,True)
            folder.mkdir()
            with self.assertRaises(ValueError):
                q.publish(line,folder,0,None,True)
            (line/'0/current.json').write_text('{"step":1}')
            with self.assertRaisesRegex(ValueError,'Damaged commit'):
                q.restore(line,{},0,head)

    def test_integer_and_full_precision_paths(self):
        state,decision,child = fixture(True)
        legacy = dict(side=q.SEEK,weights=list(q.a.gen.START),rules=q.a.duel.RULES)
        state['models'][q.SEEK][q.sha(legacy)] = legacy
        self.assertEqual(q.player(state,q.SEEK,q.sha(legacy)).version,'linear/1')
        for scale in q.u.GRID:
            model = dict(child,scale=scale)
            state['models'][q.RUN][q.sha(model)] = model
            self.assertEqual(q.player(state,q.RUN,q.sha(model)).version,'motion/1')
        for bad in (dict(child,scale=3),dict(child,base=[0]*7),dict(child,theta=[])):
            state['models'][q.RUN][q.sha(bad)] = bad
            with self.assertRaises(ValueError):
                q.player(state,q.RUN,q.sha(bad))
