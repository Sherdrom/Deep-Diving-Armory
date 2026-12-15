"""Handwritten examples only. No game archives or persistent checkpoints."""
from copy import deepcopy
import json
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
BEFORE = sys.path[:]
import fit
AFTER = sys.path[:]


def sample(rows, reach, draw, chosen, n=0):
    return dict(counter=n, rows=deepcopy(rows), mask=[True]*len(rows), reach=reach,
                draw=draw, chosen=chosen)


def example():
    """Synthetic checkpoint at step 2. Each game owns its counter domain."""
    head = fit._library().head
    model = dict(schema='ordered-six-residual/1', base=[1,0,0,4,1,.5],
                 theta=[.125]*56+[.25]*8, step=2, parent='a'*64)
    parent = dict(schema='six-checkpoint/1', seed=110, optimizer=head.OPT.copy(),
                  model=model, policy=head.digest(model), step=2, cursor=17,
                  previous='b'*64, velocity=[-.25]*64)
    row = [0, 1, 0, .5, 1, .2]
    a0 = [sample([], [], .1, -1),
          sample([row], [.3], .75, 0, 1),
          sample([row, row], [.75, .125], .49, 0, 2)]
    games = [dict(game=s, lane=s[0], seed=27255 if s[1]=='0' else 27262,
                  reward=r, tickets=[]) for s,r in zip(('a0','a1','b0','b1'), (1,-1,1,-1))]
    games[0]['tickets'] = a0
    return parent, head.digest(parent), games


def mixed():
    parent, pin, games = example()
    x = [0, 0, 1, 1, 0, .4]
    y = [0, .5, 0, .25, .1, .6]
    games[1]['tickets'] = [sample([x,y], [.2,.6], .01, 0)]
    games[2]['tickets'] = [sample([y,x,x], [.8,.625,.1], .999, 2),
                           sample([x,y], [.6,.9], .01, 0, 1)]
    games[3]['tickets'] = [sample([x], [.8], 0., 0)]
    return parent, pin, games


class PairTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.branch = fit._library()
        cls.head = cls.branch.head

    def test_import_and_loader_leave_paths_alone(self):
        self.assertEqual(BEFORE, AFTER)
        self.assertEqual(AFTER, sys.path)

    def test_closed_form_and_divisor(self):
        p, pin, gs = example()
        with patch.object(self.branch, 'apply_gradient', side_effect=AssertionError), \
             patch.object(self.branch, 'log_gradient', side_effect=AssertionError):
            e = fit.estimate(p, pin, gs)
        self.assertEqual(e['denominator'], 4)
        self.assertEqual([r['count'] for r in e['games']], [3,0,0,0])
        self.assertEqual(e['multi'], 1)
        self.assertEqual(e['gradients']['C'], [0.]*72)
        self.assertEqual(e['gradients']['R'][:64], [0.]*64)
        # Two equal six-vectors, so p0=p1=1/2. Only a0 has a multi-choice.
        t = gs[0]['tickets'][2]
        self.assertEqual(e['games'][0]['tickets'][2]['probability'], .5)
        for j in range(8):
            w = [self.head.unit('route-reach6/1/hidden', 8*j+i)-.5 for i in range(8)]
            vals = [math.tanh(math.fsum(x*y for x,y in zip(w,t['rows'][0]+[r,1.])))
                    for r in t['reach']]
            self.assertAlmostEqual(e['gradients']['R'][64+j], (vals[0]-vals[1])/8, places=15)
        gs[0]['reward'] = -1
        self.assertEqual(fit.estimate(p,pin,gs)['gradients']['R'], [-x for x in e['gradients']['R']])

    def test_tied_pair_separates(self):
        p, pin, gs = example()
        e = fit.estimate(p, pin, gs)
        b, r = fit.update_pair(p, pin, gs, e)
        t = r['comparison']['tickets'][0]
        self.assertEqual(t['predictions']['parent']['chosenP'], .5)
        self.assertEqual(t['predictions']['C'], t['predictions']['parent'])
        self.assertGreater(t['predictions']['R']['chosenP'], .5)
        self.assertEqual(r['comparison']['summary']['parent_to_C']['maxTV'], 0.)
        self.assertEqual(r['arms']['C']['changedReadouts'], 0)
        self.assertEqual(b['C']['updates'], 1)
        self.assertNotEqual(b['R']['theta'], b['C']['theta'])

    def test_same_draw_is_reused(self):
        p,pin,gs = example()
        gs[0]['tickets'][2]['draw'] = .4995
        gs[0]['reward'] = -1
        e = fit.estimate(p,pin,gs)
        _,r = fit.update_pair(p,pin,gs,e)
        for pair, value in [('parent_to_R', 1), ('parent_to_C', 0), ('R_to_C', 1)]:
            stat = r['comparison']['summary'][pair]
            self.assertEqual(stat['greedyChanged'], value)
            self.assertEqual(stat['sameDrawChanged'], value)

    def test_real_api_and_independent_readback(self):
        args = mixed()
        e = fit.estimate(*args)
        before = self.head.encode([args,e])
        with patch.object(self.branch,'apply_gradient',wraps=self.branch.apply_gradient) as apply, \
             patch.object(self.branch,'log_gradient',wraps=self.branch.log_gradient) as log:
            b, r = fit.update_pair(*args, e)
            self.assertEqual(apply.call_count, 2)
            self.assertEqual(log.call_count, 2*e['multi'])
        self.assertEqual(before, self.head.encode([args,e]))
        self.assertEqual([row['multi'] for row in e['games']], [1,1,2,0])
        self.assertNotEqual(b['C']['theta'][64:], [0.]*8)
        for arm in 'RC':
            child = b[arm]
            self.assertEqual(self.head.encode(child['base']), self.head.encode(args[0]))
            self.assertIsNot(child['base'], args[0])
            self.assertEqual(child['previous'], e['initial'])
            self.assertEqual(child['velocity'][:64], [0.]*64)
            self.assertEqual(self.head.digest(child), r['arms'][arm]['snapshot'])
            for k in range(64,72):
                self.assertAlmostEqual(child['velocity'][k], e['gradients'][arm][k], places=14)
                self.assertEqual(child['theta'][k], .24*child['velocity'][k])
        self.assertEqual(r['multi'], 4)
        self.assertEqual(set(r['comparison']['summary']), {'parent_to_R','parent_to_C','R_to_C'})
        for stats in r['comparison']['summary'].values():
            self.assertEqual(stats['multi'], 4)
        with patch.object(self.branch,'apply_gradient',side_effect=AssertionError), \
             patch.object(self.branch,'log_gradient',side_effect=AssertionError):
            data = json.loads(self.head.encode([*args,e,b]))
            self.assertEqual(self.head.encode(fit.verify_pair(*data)), self.head.encode(r))

    def test_skip(self):
        p,pin,gs = example()
        for n in (2,0):
            gs[0]['tickets'] = gs[0]['tickets'][:n]
            e = fit.estimate(p,pin,gs)
            b,r = fit.update_pair(p,pin,gs,e)
            self.assertEqual(r['status'], 'SKIP')
            self.assertIsNone(r['comparison']['summary']['R_to_C']['meanTV'])
            for a in 'RC':
                self.assertEqual(self.head.digest(b[a]), e['initial'])
                self.assertEqual(r['arms'][a]['updates'], 0)
                self.assertEqual(e['gradients'][a], [0.]*72)
            self.assertEqual(fit.verify_pair(p,pin,gs,e,b), r)

    def test_ticket_and_game_domains(self):
        p,pin,gs = example()
        for change in [
            dict(reward=True), dict(reward=0), dict(lane='b'), dict(seed=27262),
            dict(game='a1'), dict(game=''), dict(unlisted=True), dict(tickets=None)
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                fit.estimate(p,pin,[dict(gs[0],**change)]+gs[1:])
        for change in [
            dict(counter=1), dict(chosen=1), dict(chosen=False), dict(mask=[True,False]),
            dict(mask=[1,1]), dict(reach=[.3]), dict(reach=[.3,None]), dict(reach=None),
            dict(reach=[0.,.1]), dict(reach=[math.nan,.7]), dict(draw=math.inf),
            dict(draw=None), dict(draw=1.), dict(sent=False), dict(rows=[[0]*6]*2),
            dict(rows=[[0,0,0,1,.5,.2]]*65,mask=[True]*65,reach=[.6]*65)
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                bad = deepcopy(gs)
                bad[0]['tickets'][2].update(change)
                fit.estimate(p,pin,bad)
        for field, val in [('chosen',0), ('draw',-1.), ('draw',True)]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                bad = deepcopy(gs)
                bad[0]['tickets'][0][field] = val
                fit.estimate(p,pin,bad)
        for bad in (gs[:3], gs[::-1], gs+[gs[0]]):
            with self.assertRaises(ValueError):
                fit.estimate(p,pin,bad)
        with self.assertRaises(ValueError):
            fit.estimate(p,'f'*64,gs)

    def test_mismatch_before_either_apply(self):
        p,pin,gs = mixed()
        expected = fit.estimate(p,pin,gs)
        with patch.object(self.branch,'apply_gradient',side_effect=AssertionError):
            # Both counters and picks remain valid after crossing games.
            bad = deepcopy(gs)
            bad[1]['tickets'][0], bad[2]['tickets'][0] = bad[2]['tickets'][0], bad[1]['tickets'][0]
            with self.assertRaisesRegex(ValueError,'expected'):
                fit.update_pair(p,pin,bad,expected)
            wrong = deepcopy(expected)
            wrong['gradients']['C'][-1] = math.nextafter(wrong['gradients']['C'][-1], 1.)
            with self.assertRaisesRegex(ValueError,'expected'):
                fit.update_pair(p,pin,gs,wrong)
            original = self.branch.log_gradient
            def corrupt(*a):
                v = original(*a)
                if all(c == .25 for c in a[3]):
                    v[0] = .1
                return v
            with patch.object(self.branch,'log_gradient',side_effect=corrupt), \
                 self.assertRaisesRegex(ValueError,'C a0:2 gradient'):
                fit.update_pair(p,pin,gs,expected)

    def test_invalid_child_from_updater_fails_inside_call(self):
        args = example()
        e = fit.estimate(*args)
        original = self.branch.apply_gradient
        def corrupt(*a, **kwargs):
            b = original(*a, **kwargs)
            b['base']['cursor'] += 1
            return b
        with patch.object(self.branch, 'apply_gradient', side_effect=corrupt), \
             self.assertRaisesRegex(ValueError, 'R.base.cursor'):
            fit.update_pair(*args, e)

    def test_resealed_mutations(self):
        args = mixed()
        e = fit.estimate(*args)
        branches, _ = fit.update_pair(*args, e)
        for field, i in [('theta',71),('theta',1),('velocity',68),('velocity',0)]:
            with self.subTest(field=field, i=i):
                b = deepcopy(branches)
                child = b['R']
                child[field][i] = math.nextafter(child[field][i], 1.)
                # Self-resealed bytes pass the upstream format reader alone.
                b['R'] = self.branch.restore(self.head.encode(child), self.head.digest(child), args[1])
                with self.assertRaisesRegex(ValueError, field):
                    fit.verify_pair(*args,e,b)
        for change in [dict(previous='0'*64), dict(updates=True), dict(width=7), dict(feature='v0')]:
            with self.assertRaises(ValueError):
                fit.verify_pair(*args,e,dict(branches,C=dict(branches['C'],**change)))
        with self.assertRaises(ValueError):
            fit.verify_pair(*args,e,dict(R=branches['C'], C=branches['R']))


if __name__ == '__main__':
    unittest.main()
