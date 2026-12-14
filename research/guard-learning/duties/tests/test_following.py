"""Isolated fixtures. No old matches, simulation or candidate selection from scores."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from harness import following as f, follow_audit as audit


class PairedLineTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.plan = dict(zero={s:f.sha(f.b.zero(s)) for s in f.SIDES},
                         source=dict(fixed={},fallback={},banned=[]))
        models = {}
        for side,fixed,back in [(f.RUN,'direct/1','avoid/1'),(f.SEEK,'scan/1','intercept/1')]:
            models[side] = {}
            for kind,version in [('fixed',fixed),('fallback',back)]:
                actor = dict(rules=f.a.duel.RULES,version=version)
                self.plan['source'][kind][side] = f.sha(actor)
                models[side][f.sha(actor)] = actor
        self.st = f.initial(self.plan,models,'D')

    def test_separate_training_and_gate(self):
        actor = dict(side=f.RUN,rules=f.a.duel.RULES,weights=[1]*7)
        key = f.sha(actor)
        self.st['models'][f.RUN][key] = actor
        zero = self.st['pointers'][f.RUN]
        self.st['pointers'][f.RUN] = key
        self.st['former'][f.RUN] = [zero]
        self.st['step'] = 1
        D = f.roster(self.st,self.plan,'D-head')
        F = f.roster(dict(self.st,arm='F'),self.plan,'F-head')
        self.assertEqual((D['train'],F['train']),(key,zero))
        for info in (D,F):
            self.assertEqual((info['active'],info['history']),(key,zero))
            self.assertEqual(info['history_role'],'former')

    def test_history_skips_identical_content(self):
        same = dict(f.b.zero(f.SEEK),origin='distinct')
        other = dict(same,weights=[-1]*7)
        for m in (same,other):
            self.st['models'][f.SEEK][f.sha(m)] = m
        self.st['former'][f.SEEK] = [f.sha(same)]
        self.st['rejected'][f.SEEK] = [f.sha(other)]
        self.assertEqual(f.roster(self.st,self.plan,'h')['history'],f.sha(other))
        self.plan['source']['banned'] = [f.content(f.SEEK,other)]
        with self.assertRaises(ValueError):
            f.roster(self.st,self.plan,'h')

    def test_hard_stop_and_chain(self):
        line = self.folder/'D'
        (line/'pending').mkdir(parents=True)
        head = f.commit(line,self.st,'origin')
        self.assertEqual(f.restore(line,0,head),self.st)
        (line/'0/current.json').write_bytes(b'{}')
        with self.assertRaises(ValueError):
            f.restore(line,0,head)
        with self.assertRaises(ValueError):
            f.roster(dict(self.st,step=4),self.plan,'head')

    def test_zero_uniform_both_sides(self):
        board = f.a.sg.board(5,[(1,2),(1,3),(1,4),(4,5)])
        view = f.a.duel.observe(board,(1,),3,5)
        for side in f.SIDES:
            _,actor = f.player(self.st,side,self.plan['zero'][side])
            for draw in [0.,.333,.334,.666,.667,.999]:
                self.assertEqual(actor.choose(board,view,draw),view.legal[int(draw*3)])

    def test_reuse_needs_two_contents_and_context(self):
        pool = f.Pool(self.folder,self.plan)
        self.addCleanup(pool.close)
        def ref(seat='s',foe='r',seed='seed',start=(1,2,3)):
            return pool.get(f.a.duel.MAPS[0],None,start,seed,f.SEEK,(seat,None),(foe,None))
        with patch.object(f.a.gen,'game',return_value=(0,[(1,2),(2,3)])) as fake:
            self.assertEqual([ref(),ref(),ref(seat='s1'),ref(foe='r1'),ref(seed='other'),ref(start=(2,1,3))],
                             [0,0,1,2,3,4])
            self.assertEqual(fake.call_count,5)

    def test_paired_bootstrap_and_decision(self):
        rows = [[(0,[[1,2]]),(int(i<4),[[1,2]])] for i in range(128)]
        result = audit.contrast(rows,('x','y'),0,1,70030)
        self.assertEqual(result['blocks'],[4]+[0]*31)
        self.assertEqual(f.interval(result['blocks'],128,70030),result['interval'])
        self.assertEqual(result['interval'][0],0)
        self.assertEqual(f.b.r.winner([3,3,2]),0)
        self.assertEqual(f.b.r.winner([3,4,4]),1)

    def test_offsets_share_center(self):
        for i in range(1,5):
            w = [i]*7
            proposals = f.b.r.proposals(w,f.offsets(i))
            for x,y in zip(proposals[::2],proposals[1::2]):
                self.assertEqual([u+v for u,v in zip(x,y)],[2*i]*7)
