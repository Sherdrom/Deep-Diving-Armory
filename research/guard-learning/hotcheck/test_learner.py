"""Synthetic arithmetic only. Run with python3 -I -B -S test_learner.py."""
import copy
import importlib.util
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import learner

# Use only the original scorer, draw and log-gradient primitives. Never call
# start, migrate, restore, update or any archive/transaction reader.
spec = importlib.util.spec_from_file_location('head110', HERE.parent / 'policy110/head.py')
head = importlib.util.module_from_spec(spec)
spec.loader.exec_module(head)

A = [0., .8, .2, 1/3, .4, .6]
B = [.7, 1., .5, .5, 1., .2]
C = [1., .1, .3, .25, .5, 1.]


def synthetic():
    m = dict(schema='ordered-six-residual/1', base=[1, 0, 0, 4, 1, .5],
             step=7, parent='a'*64, theta=[(i % 13 - 6)/23 for i in range(64)])
    return dict(schema='six-checkpoint/1', model=m, policy=head.digest(m), step=7, previous='b'*64,
                optimizer=head.OPT.copy(), cursor=41, seed=110, velocity=[(i-31)/500 for i in range(64)])


def episode(cp, slot, matrices):
    requests, calls = [], dict(h0=0, h1=0)
    for k, rows in enumerate(matrices):
        seat = ('h1', 'h0', 'h0')[k % 3]
        calls[seat] += 1
        counter = cp['cursor'] + 2*k + slot
        scores, p, best, _ = head.forward(cp['model'], rows, [True]*len(rows))
        draw = head.unit('sample', counter)
        index, _ = head.pick(p, best, draw)
        requests.append(dict(seat=seat, call=calls[seat], counter=counter, rows=copy.deepcopy(rows),
                             scores=scores, probabilities=p, draw=draw, index=index))
    return dict(game='synthetic-'+str(slot), slot=slot, model=cp['policy'], start=cp['cursor'],
                reward=1-2*slot, requests=requests)


def reference(cp, pair):
    """132 read_pair signed sums, then pair_tx worker order, entirely in memory."""
    sums = []
    for ep in pair:
        terms = []
        for r in ep['requests']:
            rows = r['rows']
            terms.append(head.log_gradient(cp['model'], rows, [True]*len(rows), r['index'])
                         if len(rows) > 1 else [0.]*64)
        sums.append([ep['reward']*math.fsum(t[j] for t in terms) for j in range(64)])
    grad = [math.fsum(row)/2 for row in zip(*sums)]
    v = [.5*x + y for x, y in zip(cp['velocity'], grad)]
    w = [x + .24*y for x, y in zip(cp['model']['theta'], v)]
    model = dict(cp['model'], parent=cp['policy'], step=cp['step']+1, theta=w)
    boundary = cp['cursor'] + 2*max(len(ep['requests']) for ep in pair)
    return dict(cp, velocity=v, step=model['step'], previous=head.digest(cp), cursor=boundary,
                policy=head.digest(model), model=model), grad


class Learner(unittest.TestCase):
    def setUp(self):
        self.cp = synthetic()
        self.pair = [episode(self.cp, 0, [[A, B], [], [C], [B, C, A], [A, A], [C, A], [B, C], [A]*63+[B]]),
                     episode(self.cp, 1, [[C, B, A], [A], []])]

    def test_two_slots_exact_bytes_and_ownership(self):
        cp, pair = self.cp, self.pair
        before = head.encode([cp, pair])
        want, g = reference(cp, pair)
        child, m = learner.advance(cp, pair[::-1])
        self.assertEqual(head.encode(child), head.encode(want))
        self.assertEqual((child, m), learner.advance(cp, pair))
        self.assertEqual(m['gradient'], head.digest(g))
        self.assertEqual((m['parentState'], m['childState']), (head.digest(cp), head.digest(want)))
        self.assertEqual((m['parentModel'], m['childModel']), (cp['policy'], child['policy']))
        self.assertEqual((m['counts'], m['multi'], m['draws'], m['updates']), ([8, 3], [6, 1], 11, 1))
        self.assertEqual((m['start'], m['next'], m['skipped']), (41, 57, [48, 50, 52, 54, 56]))
        self.assertEqual(m['used'], sorted(set(range(41, 57))-set(m['skipped'])))
        self.assertEqual(m['slots'][0]['calls'], dict(h0=5, h1=3))
        for field in ('maxGradientError', 'maxThetaError', 'maxVelocityError', 'maxScoreError',
                      'maxProbabilityError'):
            self.assertLessEqual(m[field], 2e-12)
        child['model']['base'][0] = child['velocity'][0] = child['optimizer']['rate'] = 123
        self.assertEqual(head.encode([cp, pair]), before)

    def test_zero_slot_full_denominator(self):
        pair = [episode(self.cp, 0, []), self.pair[1]]
        child, m = learner.advance(self.cp, pair)
        self.assertEqual(head.encode(child), head.encode(reference(self.cp, pair)[0]))
        self.assertEqual((m['denominator'], m['skipped']), (2, [41, 43, 45]))

    def test_skip_and_retire(self):
        for matrices in ([], [[], [A], []]):
            pair = [episode(self.cp, 0, matrices), episode(self.cp, 1, [])]
            child, m = learner.advance(self.cp, pair)
            self.assertEqual(m['status'], 'SKIP')
            self.assertFalse(m['updated'])
            self.assertEqual(child, dict(self.cp, cursor=41+2*len(matrices)))
            self.assertIsNot(child['model']['theta'], self.cp['model']['theta'])
            self.assertEqual(m['skipped'], [42, 44, 46][:len(matrices)])

    def test_cancelled_gradient_still_applies_momentum(self):
        # Identical rows give zero log-gradient, but both are genuine multi-choice calls.
        pair = [episode(self.cp, i, [[A, A]]) for i in (0, 1)]
        child, m = learner.advance(self.cp, pair)
        self.assertTrue(m['updated'])
        self.assertEqual(child['velocity'], [x/2 for x in self.cp['velocity']])
        self.assertEqual(child['step'], 8)

    def test_observed_rounding_never_enters_gradient(self):
        expected, _ = learner.advance(self.cp, self.pair)
        r = self.pair[0]['requests'][0]
        r['scores'][0] += 1e-13
        r['probabilities'][0] -= 1e-13
        r['probabilities'][1] += 1e-13
        child, m = learner.advance(self.cp, self.pair)
        self.assertEqual(child, expected)
        self.assertGreater(m['maxScoreError'], 0)

    def test_invalid_checkpoint(self):
        for change in (dict(step=True), dict(seed=111), dict(previous=None), dict(cursor=2**63-3),
                       dict(optimizer=dict(head.OPT, momentum=.1)), dict(velocity=[0.]*63),
                       dict(velocity=[float('inf')]*64), dict(velocity=[True]*64), dict(policy='a'*64),
                       dict(extra=0), dict(schema='fixture-checkpoint/132')):
            with self.subTest(change=change), self.assertRaises(ValueError):
                cp = dict(self.cp, **change)
                pair = [dict(e, start=cp['cursor']) for e in self.pair]
                learner.advance(cp, pair)
        for change in (dict(step=6), dict(theta=[5.]*64), dict(base=[1.]*6), dict(parent='?')):
            with self.subTest(change=change), self.assertRaises(ValueError):
                m = dict(self.cp['model'], **change)
                cp = dict(self.cp, model=m, policy=head.digest(m))
                learner.advance(cp, [dict(e, model=cp['policy']) for e in self.pair])

    def test_bad_slot_and_episode(self):
        for change in (dict(slot=True), dict(slot=1), dict(game='synthetic-1'), dict(game=''),
                       dict(model='a'*64), dict(start=40), dict(reward=True), dict(reward=0),
                       dict(extra=0), dict(requests=None)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                learner.advance(self.cp, [dict(self.pair[0], **change), self.pair[1]])
        with self.assertRaises(ValueError):
            learner.advance(self.cp, self.pair[:1])

    def test_bad_request(self):
        r = self.pair[0]['requests'][0]
        for change in (dict(counter=42), dict(call=True), dict(call=2), dict(seat='h2'),
                       dict(draw=math.nextafter(r['draw'], 1.)), dict(index=1-r['index']),
                       dict(index=False), dict(rows=[A]*65), dict(rows=[A[:-1], B]),
                       dict(rows=[[True]+A[1:], B]), dict(rows=[A[:3]+[.7]+A[4:], B]),
                       dict(rows=[A[:-1]+[.3], B]), dict(probabilities=[.1, .9]),
                       dict(scores=[float('nan'), 1.]), dict(scores=[.1, 1.]), dict(mask=[True, True])):
            pair = copy.deepcopy(self.pair)
            pair[0]['requests'][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                learner.advance(self.cp, pair)
        for k, field, value in [(1, 'index', 0), (2, 'call', 1), (2, 'index', -1), (6, 'counter', 41)]:
            pair = copy.deepcopy(self.pair)
            pair[0]['requests'][k][field] = value
            with self.subTest(k=k, field=field), self.assertRaises(ValueError):
                learner.advance(self.cp, pair)

    def test_independent_jacobian_detects_single_bad_coordinate(self):
        original = learner._sample

        def broken(*args):
            result = original(*args)
            result[-1][42] += 1e-8
            return result

        with patch.object(learner, '_sample', broken), self.assertRaisesRegex(ValueError, 'maxGradientError'):
            learner.advance(self.cp, self.pair)


if __name__ == '__main__':
    unittest.main()
