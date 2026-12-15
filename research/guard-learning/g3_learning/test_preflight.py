"""Only hand inputs, public sampling vectors and (optionally) the pinned synthetic BCL suite."""
from copy import deepcopy
from io import BytesIO
import math
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import bcl
import core as c
import fixture
import learner
import native

PY = [sys.executable,'-I','-B','-S']


def run_batch(batch,**kwargs):
    raw = c.encode(batch)
    return learner.preflight(raw,c.sha(raw),**kwargs)


def numerical(raw,pin):
    """Hold advantages and action identities fixed. Perturb scalar logits / V, never parameters."""
    calls = []
    readouts = c.readouts

    def observe(*args):
        features = readouts(*args)
        calls.append(features)
        return features

    with patch.object(c,'readouts',observe):
        result = learner.preflight(raw,pin,detail=True)
    assert len(calls)==result['samples']

    def objective(k,offset):
        loss = []
        for t,(acts,prob,pick,units) in zip(result['terms'],calls):
            v = t['V']
            if k<32:
                # Independent log-sum-exp; no derivative from the implementation.
                logq = [math.log(p)+offset*x[k] for x,p in zip(acts,prob)]
                lp = logq[pick]-math.log(math.fsum(map(math.exp,logq)))
            else:
                lp = math.log(prob[pick])
                v += offset*units[k-32]
            loss.append((t['V']-t['R'])*lp+.5*(v-t['R'])**2)
        return math.fsum(loss)/200

    eps = 1e-5
    errors = [abs((objective(i,eps)-objective(i,-eps))/(2*eps)-result['gradient'][i])
              for i in range(65)]
    return max(errors)


class Behavioral(unittest.TestCase):
    def test_shared_vectors(self):
        # Compare independent implementation with frozen outputs, not its sampler.
        raw = subprocess.check_output(PY+[str(c.ROOT/'intent_batch/vectors.py')])
        self.assertEqual(c.sha(raw),bcl.VECTORS)
        cases = c.ref.strict(raw)['cases']
        self.assertEqual(len(cases),16)
        for key,case in cases.items():
            with self.subTest(key=key):
                if 'reject' in case:
                    with self.assertRaisesRegex(ValueError,case['reject']):
                        c.behavior(**case['inputs'])
                else:
                    c.verify_decision(case,c.behavior(**case['inputs']))

    def test_tail_strict_and_mask(self):
        self.assertEqual(c.categorical([.1,.2,.3],.1),1)
        self.assertEqual(c.categorical([.2,.3,.4999999999999999],.9999999999999999),2)
        with self.assertRaisesRegex(ValueError,'domain'):
            c.behavior(tag='a0',seat='h0',nextDraw=1,cueUsed=False,keep=None,keepScore=None,
                       signal=None,legal=[1,1],mask=[True,True],scores=[1.,2.])

    def test_rounding_cannot_change_winner(self):
        u = c.uniform('a0','h0',1)
        want = dict(index=0,choice='patrol',goal=1,
                    g3=dict(u=u,pKeep=None,p=[u+1e-14,1-u-1e-14],chosenProb=u+1e-14,
                            logProb=math.log(u+1e-14),reason='open',tag='a0',draw=1,
                            contract=c.PIN,schema='intent-behavior/1'))
        other = deepcopy(want)
        other['g3'].update(p=[u,1-u],chosenProb=u,logProb=math.log(u))
        with self.assertRaisesRegex(ValueError,'CDF'):
            c.verify_decision(other,want)


class Rehearsal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.batch = fixture.fixture()
        cls.raw = c.encode(cls.batch)
        cls.pin = c.sha(cls.raw)
        cls.report = run_batch(cls.batch,detail=True)

    def test_cue_only_once_and_credit(self):
        out = self.report
        self.assertEqual((out['samples'],out['denominator']),(8,200))
        proposals = [r for r in self.batch['games'][0]['graph']
                     if r['kind']=='proposal' and r['seat']=='h0']
        self.assertEqual([r['data']['g3']['reason'] for r in proposals],['open','cue','greedy'])
        self.assertEqual([r['data']['g3']['draw'] for r in proposals],[1,2,None])
        keep = [t for t in out['terms'] if t['choice']=='keep']
        self.assertEqual(len(keep),4)
        self.assertTrue(all(t['prior']==t['actual'] and t['reason']=='cue' for t in keep))
        self.assertEqual(out['games'][3]['seats']['h0']['calls'],0)
        self.assertEqual(out['games'][1]['seats']['h0']['rankCalls'],2)  # empty also bound
        self.assertEqual(out['games'][1]['seats']['h0']['commits'],1)
        self.assertAlmostEqual(out['terms'][0]['R'],.99**(119/60))
        self.assertLess(out['norm'],1.)
        self.assertEqual(out['clipped'],out['gradient'])
        self.assertLess(numerical(self.raw,self.pin),1e-8)

    def test_no_future_label_in_forward(self):
        change = deepcopy(self.batch)
        change['games'][0]['terminal']['win'] = False
        terms = run_batch(change,detail=True)['terms']
        for a,b in zip(self.report['terms'],terms):
            for k in ('draw','u','choice','goal','logProb','V'):
                self.assertEqual(a[k],b[k])
            self.assertEqual(a['R'], -b['R'] if a['tag']=='a0' else b['R'])

    def test_numeric_lane_order_and_zero_seats(self):
        games = self.report['games']
        self.assertEqual([g['tag'] for g in games],
                         [s+str(i) for s in 'abcd' for i in range(25)])
        self.assertEqual(sum(not any(t['calls'] for t in g['seats'].values()) for g in games),96)
        self.assertEqual(games[99]['seats']['h1']['calls'],1)
        self.assertEqual(c.sha(c.encode(self.report['terms'])),self.report['termsSha256'])
        for j in range(65):
            want = math.fsum(row['gradient'][j] for row in self.report['terms'])/200
            self.assertAlmostEqual(self.report['gradient'][j],want,places=14)

    def test_group_clip_after_aggregation(self):
        totals = [(0.,0.,6.,8.,*([0.]*63))]*100
        sums = c.combine(totals,100)
        self.assertEqual(sums['norm'],5.)
        self.assertAlmostEqual(math.hypot(*sums['clipped']),1.)
        self.assertAlmostEqual(sums['clipped'][0],.6)
        self.assertAlmostEqual(sums['clipped'][1],.8)

    def test_stream_chunk_boundaries(self):
        class Pipe(BytesIO):
            def seekable(self):
                return False
            def read(self,n=-1):
                if n<0:
                    raise AssertionError('unbounded read')
                return super().read(n)
        cfg,_ = c.parents()
        edited = c.ref.strict(self.raw)
        edited['games'][10]['game'] = '第十局 } " a2, [👋]'
        raw = c.encode(edited)
        games = list(learner.game_stream(Pipe(raw),c.sha(raw),cfg,block=7))
        self.assertEqual(games,edited['games'])
        with self.assertRaisesRegex(ValueError,'batch digest'):
            list(learner.game_stream(Pipe(raw),'0'*64,cfg))
        with self.assertRaises(ValueError):
            list(learner.game_stream(Pipe(raw[:-20]),c.sha(raw[:-20]),cfg))

    def test_swap_missing_duplicate_and_old_batch(self):
        cfg,_ = c.parents()
        for key,edit,reason in [
            ('missing',lambda g:g.pop(),'missing game d24'),
            ('duplicate',lambda g:g[24].update(game=g[23]['game']),'duplicate'),
            ('lexical',lambda g:g.sort(key=lambda x:x['tag']),'game tag a2'),
            ('extra',lambda g:g.append(g[-1]),'extra game'),
            ('alias',lambda g:g[50].update(tag='c00'),'game tag c0'),
            ('old size',lambda g:g.__delitem__(slice(4,None)),'missing game a4')]:
            obj=c.ref.strict(self.raw)
            edit(obj['games'])
            raw=c.encode(obj)
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,reason):
                learner.check_batch(raw,c.sha(raw),cfg)
        old = dict(self.batch,batch='g3-first-001')
        with self.assertRaisesRegex(ValueError,'batch identity'):
            run_batch(old)

    def test_zero_step_reload(self):
        report = self.report
        again = run_batch(self.batch,detail=True,resume=report['checkpoint'])
        self.assertEqual(c.encode(again),c.encode(report))
        for field,value in [('step',1),('committed',True),('cursor',1),('authorized',True),
                            ('program','a'*64),('data','a'*64),('outputs',['x'])]:
            with self.subTest(field=field), self.assertRaisesRegex(ValueError,'zero-step'):
                run_batch(self.batch,resume=dict(report['checkpoint'],**{field:value}))

    def test_fresh_interpreter_readback(self):
        raw = subprocess.check_output(PY+[str(HERE/'learner.py'),'preflight','-',
                                          '--sha256',self.pin,'--detail'],input=self.raw)
        self.assertEqual(raw,c.encode(self.report))
        program = """import sys
sys.path.insert(0,sys.argv[1])
import learner as l
original,prior=sys.stdin.buffer.readlines()
old=l.c.ref.strict(prior)
new=l.preflight(original,old['checkpoint']['data'],resume=old['checkpoint'],detail=True)
sys.stdout.buffer.write(l.c.encode(new))
"""
        reread = subprocess.check_output(PY+['-c',program,str(HERE)],input=self.raw+raw)
        self.assertEqual(raw,reread)

    def test_empty_seats_are_not_an_empty_batch(self):
        change = deepcopy(self.batch)
        for g in change['games']:
            if g['tag']!='d24':
                g['graph'] = []
        with self.assertRaisesRegex(ValueError,'no sampled decisions'):
            run_batch(change)

    def test_rehashed_mutations(self):
        def turn(batch,kind,j=0):
            return [r for r in batch['games'][0]['graph'] if r['kind']==kind][j]
        changes = [
            ('native',lambda b:b.update(source='native',archive='0'*64),'synthetic only'),
            ('undisclosed',lambda b:b.update(trainable=True),'batch fields'),
            ('contract',lambda b:b.update(contract='c'*64),'contract'),
            ('parent',lambda b:b.update(graphModel='0'*64),'graphModel'),
            ('side',lambda b:b.update(modulesModel='0'*64),'modulesModel'),
            ('slot',lambda b:b['games'].reverse(),'game tag'),
            ('roster',lambda b:b['games'][0].update(actors=[7,7]),'roster'),
            ('terminal',lambda b:b['games'][0]['terminal'].update(frame=0),'event clock'),
            ('clock',lambda b:b['games'][1]['terminal'].update(frame=5410),'terminal'),
            ('game',lambda b:turn(b,'return').update(game='wrong'),'row owner'),
            ('actor',lambda b:turn(b,'observation').update(actor=99),'actor'),
            ('stale',lambda b:turn(b,'observation',2)['data']['before'].__setitem__(0,.3),'GRU'),
            ('rank',lambda b:turn(b,'rank_bind')['data'].update(rankCall=2),'rank identity'),
            ('bound',lambda b:turn(b,'rank_bind')['data'].update(rankSeq=True),'rank identity'),
            ('binding',lambda b:turn(b,'commit')['data'].update(binding='b'*64),'commit source'),
            ('skipped',lambda b:b['games'][0]['graph'].pop(2),'adoption sequence'),
            ('no_return',lambda b:b['games'][0]['graph'].pop(),'truncated turn'),
            ('frame',lambda b:turn(b,'commit').update(frame=2),'overlapping turn'),
            ('prob',lambda b:turn(b,'proposal')['data']['g3']['p'].__setitem__(1,.2),'behavior p'),
            ('draw',lambda b:turn(b,'proposal')['data']['g3'].update(draw=True),'behavior draw'),
            ('redraw',lambda b:turn(b,'proposal',4)['data']['g3'].update(reason='cue'),'behavior reason'),
            ('actor head',lambda b:turn(b,'proposal')['data'].update(value=10.),'G1 value'),
            ('legal',lambda b:turn(b,'proposal')['data']['mask'].__setitem__(0,False),'mask'),
            ('keep',lambda b:turn(b,'keep')['data'].update(deadline=20.0),'held deadline'),
            ('wrong return',lambda b:turn(b,'return')['data'].update(goal=4),'actual return'),
        ]
        for key,change,reason in changes:
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,reason):
                # Mutate one serialized field only. The generator shares lists in memory.
                edited = c.ref.strict(self.raw)
                change(edited)
                run_batch(edited)

    def test_duplicate_and_unpinned(self):
        with self.assertRaisesRegex(ValueError,'digest'):
            learner.preflight(self.raw,'0'*64)
        doubled = b'{"source":"native",'+self.raw[1:]
        with self.assertRaisesRegex(ValueError,'duplicate key'):
            learner.preflight(doubled,c.sha(doubled))

    def test_pure_rejections_only(self):
        with self.assertRaisesRegex(ValueError,'native archive'):
            learner.check_batch(self.raw,self.pin,c.parents()[0],native_archive='c'*64)
        with self.assertRaisesRegex(ValueError,'already reserved'):
            native.require_fresh(HERE)  # existing directory; never creates a lock
        with self.assertRaisesRegex(ValueError,'approval fields'):
            native.check_approval({}, {})
        with self.assertRaisesRegex(ValueError,'native review schema'):
            native.check_review(self.report,learner.identity())
        ref = dict(schema='intent-gradient/1',data=self.pin,denominator=200,
                   samples=8,loss=self.report['loss'],gradient=self.report['gradient'][:])
        native.check_reference(ref,dict(data=self.pin),self.report)
        with self.assertRaisesRegex(ValueError,'gradient source'):
            native.check_reference(dict(ref,denominator=8),dict(data=self.pin),self.report)
        ref['gradient'][64] += 1e-6
        with self.assertRaisesRegex(ValueError,r'gradient\[64\]'):
            native.check_reference(ref,dict(data=self.pin),self.report)


def cross_check(root):
    raw,report = bcl.audit(root)
    assert report['groups']==132 and report['decisions']==843 and report['ranks']==209
    assert report['main']['samples']==99 and report['main']['denominator']==200
    last = report['main']['games'][-1]
    assert (last['tag'],last['game'],last['terminal'])==('d24','bcl_multi-d-24-L',dict(frame=600,win=True))
    assert [g['terminal'] for g in report['main']['games']]==[
        dict(frame=600*(1+i%4),win=i%2==0) for _ in range(4) for i in range(25)]
    err = numerical(raw,bcl.BATCH)
    assert err<1e-8
    first = next((k,g) for k,g in bcl.load(root) if k=='samples/a0')[1]
    for field in ('actual','choice','proposal','input'):
        edited = deepcopy(first)
        edited['records'][0][field] += 1
        with unittest.TestCase().assertRaisesRegex(ValueError,'record tickets'):
            bcl.tickets(edited)
    print('BCL 132/843, 209 tickets; pinned 100-game synthetic max abs error:',err)


if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--bcl':
        path = Path(sys.argv[2])
        cross_check(path)
        del sys.argv[1:]
    unittest.main()
