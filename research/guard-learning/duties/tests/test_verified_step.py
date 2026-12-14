"""Synthetic transactions only. No game invocation and no edits to prior generations."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from harness import verified_step as s


class GateTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)/'base'
        self.batch = self.base.parent/'pending'
        self.base.mkdir()
        self.batch.mkdir()
        st = dict(step=2,pointers={},former={},fixed={},models={},rejected={})
        for side,versions in [(s.RUN,('avoid/1','direct/1')),(s.SEEK,('intercept/1','scan/1'))]:
            models = [dict(rules=s.a.duel.RULES,version=v,side=side) for v in versions]
            models.append(dict(models[0],trial=1))
            keys = list(map(s.sha,models))
            st['pointers'][side],st['fixed'][side] = keys[:2]
            st['models'][side] = dict(zip(keys,models))
            st['former'][side] = None
            st['rejected'][side] = [keys[-1]]
        self.state = st
        self.plan = dict(anchor=dict(state=s.sha(st),roster=s.validate(st)))
        s.l.write(self.base,'current.json',st)

    def setup_batch(self,promote):
        parent = self.state['pointers'][s.RUN]
        child = dict(side=s.RUN,rules=s.a.duel.RULES,parent=parent,weights=[1]*7)
        report = dict(interval=[.01 if promote else 0.,.3],scores={
            k:dict(delta=.2,success_delta=0) for k in (*s.a.sg.FAMILIES,*s.ROLES,'total')})
        report['gates'] = s.l.gates(report)
        decision = dict(step=3,side=s.RUN,incumbent=parent,action='promote' if promote else 'retain',
                        candidate=s.sha(child),report=report)
        out = s.transition(self.state,decision,child)
        self.tickets = {}
        for t in s.TRACKS:
            stage = self.batch/t
            stage.mkdir()
            for key,obj in [('candidate',child),('decision',decision),('current',out)]:
                s.l.write(stage,key+'.json',obj)
            nonce = t*12
            proof = dict(status='PASS',checks=dict.fromkeys(s.CHECKS,True),
                         binding=s.binding(self.plan,self.base,stage,nonce))
            proof['id'] = s.sha(proof)
            s.l.write(self.batch,t+'-audit.json',proof)
            self.tickets[t] = dict(audit=s.sha(proof),nonce=nonce)
        return decision,child,out

    def publish(self):
        return s.publish(self.plan,self.base,self.batch,self.tickets,'synthetic')

    def test_promote(self):
        decision,child,out = self.setup_batch(True)
        self.publish()
        self.assertEqual(out['pointers'][s.RUN],s.sha(child))
        self.assertEqual(out['former'][s.RUN],self.state['pointers'][s.RUN])
        with self.assertRaises(ValueError):
            s.transition(out,decision,child)

    def test_reject(self):
        _,child,out = self.setup_batch(False)
        self.publish()
        self.assertEqual(out['pointers'],self.state['pointers'])
        self.assertEqual(out['rejected'][s.RUN][0],s.sha(child))

    def test_no_nomination(self):
        old = self.state['pointers'][s.RUN]
        decision = dict(incumbent=old,step=3,side=s.RUN,action='retain',report=None,candidate=None)
        self.assertEqual(s.transition(self.state,decision,None),dict(self.state,step=3))

    def test_failed_status_despite_passing_metrics(self):
        self.setup_batch(True)
        fn = self.batch/'main-audit.json'
        proof = s.read(fn)
        proof['status'] = 'STOP'
        proof['id'] = s.sha({k:v for k,v in proof.items() if k!='id'})
        fn.write_bytes(s.encode(proof))
        self.tickets['main']['audit'] = s.sha(proof)
        with self.assertRaises(ValueError):
            self.publish()
        self.assertFalse((self.base.parent/'commit').exists())

    def test_missing_or_exit_code_only(self):
        for fake in [None,{},dict(exit=0,challenge=True)]:
            with self.assertRaises(ValueError):
                s.permit(fake,{})
        self.setup_batch(True)
        (self.batch/'replay-audit.json').unlink()
        with self.assertRaises(FileNotFoundError):
            self.publish()
        self.assertFalse((self.base.parent/'commit').exists())

    def test_stale_and_wrong_binding(self):
        self.setup_batch(True)
        receipt = s.read(self.batch/'main-audit.json')
        for field in ('nonce','previous','plan','materials','track','event','origin'):
            other = deepcopy(receipt['binding'])
            other[field] = 'other'
            with self.assertRaises(ValueError):
                s.permit(receipt,other)
        self.tickets['main']['nonce'] = 'fresh challenge'
        with self.assertRaises(ValueError):
            self.publish()

    def test_changed_after_audit_even_if_replicas_still_match(self):
        self.setup_batch(False)
        for t in s.TRACKS:
            path = self.batch/t/'candidate.json'
            path.write_bytes(path.read_bytes()+b' ')
        with self.assertRaises(ValueError):
            self.publish()
        self.assertFalse((self.base.parent/'commit').exists())

    def test_mismatched_replica(self):
        self.setup_batch(True)
        (self.batch/'replay/current.json').write_bytes(b'{}')
        with self.assertRaises(ValueError):
            self.publish()
