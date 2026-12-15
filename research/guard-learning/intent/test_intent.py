"""No assets or engine required. python3 -I -B -S intent/test_intent.py"""
import copy
from pathlib import Path
import random
import sys
import unittest

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = 'intent'

from .bank import project
from .fit import checkpoint, resume
from .head import Head
from .try_head import arrival_sequences
from .model import (ZERO, TRUNK, attach, dump, forward, initialize, load, parse, sha,
                    tensors, validate)
from .optimize import Sample, objective, train_batch
from .perception import History, Observation, Outcome
from .session import Access, LEGACY, KEEP, RENEW, Session, dispatch

FIRST = Observation('g', 'h0', 2, 1, 71)
SECOND = Observation('g', 'h0', 92, 2, 71)
VALUES = (.25, .5, 1., .75, 0., .125)
CHOSEN = Outcome(True, 40, 12, VALUES)
CACHED = Outcome(False, 40, 0, None)
EMPTY = Outcome(True, None, 0, None)
BOTH = Access(True, True)


def sample_model():
    model = initialize(55)
    rng = random.Random(4321)
    for mat in model['heads'].values():
        mat[0] = [rng.uniform(-.5, .5) for _ in mat[0]]
    return model


def sequences():
    rng = random.Random(133)
    return [[Sample(tuple(rng.random() for _ in ZERO), dict(renew=j%2, move=int(j == 1))
                    if j+1 < n else dict(renew=j%2)) for j in range(n)] for n in (4, 2, 0)]


class Boundaries(unittest.TestCase):
    def test_only_known_prefix(self):
        hist = History()
        self.assertEqual(hist.enter(FIRST), ZERO)
        prior = hist.complete(FIRST, CHOSEN)
        self.assertEqual(prior.enter(SECOND), (1., 0., 1., 0., .25, .25, .25, 0., 1., 12/64, *VALUES))
        cached = prior.complete(SECOND, CACHED)
        third = Observation('g', 'h0', 460, 3, 40)
        self.assertEqual(cached.enter(third), (1., 1., 1., 1., 1., 0., 1., 1/32, 1., 12/64, *VALUES))
        again = third._replace(call=4)
        self.assertEqual(cached.complete(third, EMPTY).enter(again), (1.,) + (0.,)*15)

    def test_no_same_step_or_cross_seat_signal(self):
        def replay(change):
            session = Session('g', sample_model())
            a = session.begin(FIRST)
            b = session.begin(FIRST._replace(seat='h1', origin=500))
            session.complete(b, change)
            session.complete(a, CHOSEN)
            c = session.begin(SECOND)
            d = session.begin(SECOND._replace(seat='h1'))
            return a, b, c, d
        normal, altered = replay(CHOSEN), replay(EMPTY)
        self.assertEqual(normal[:3], altered[:3])
        self.assertNotEqual(normal[3].x, altered[3].x)

    def test_labels_only_look_ahead_inside_one_role(self):
        def row(obs, result):
            return {**obs._asdict(), **result._asdict()}
        a = row(FIRST, CHOSEN)
        b = row(SECOND, CACHED)
        c = row(FIRST._replace(seat='h1', origin=300), EMPTY)
        seq = project('g', 1, [a, c, b]).sequences
        self.assertEqual(seq['h0'][0].labels, {'move': 0, 'renew': 1})
        self.assertEqual(seq['h0'][1].labels, {'renew': 0})
        self.assertEqual(seq['h1'][0].labels, {'renew': 1})
        altered = project('g', 1, [a, row(SECOND, EMPTY)]).sequences
        self.assertEqual([s.x for s in seq['h0']], [s.x for s in altered['h0']])
        with self.assertRaises(ValueError):
            project('g', 1, [{**a, 'reward': 1}])

    def test_foreign_and_stale_tickets(self):
        s, t = (Session('g', sample_model()) for _ in range(2))
        a, b = s.begin(FIRST), t.begin(FIRST)
        for operation in [lambda: s.begin(FIRST), lambda: s.end(), lambda: s.retire('h0'),
                          lambda: t.complete(a, CHOSEN), lambda: s.action(b, BOTH)]:
            with self.assertRaises(ValueError):
                operation()
        s.complete(a, CHOSEN)
        with self.assertRaises(ValueError):
            s.complete(a, CHOSEN)
        for obs in [FIRST, SECOND._replace(game='other'), SECOND._replace(frame=0),
                    SECOND._replace(call=3), SECOND._replace(seat='h2')]:
            with self.assertRaises(ValueError):
                s.begin(obs)

    def test_lifetime(self):
        s = Session('g', sample_model())
        first = s.begin(FIRST)
        s.complete(first, CHOSEN)
        s.retire('h0')
        with self.assertRaises(ValueError):
            s.begin(SECOND)
        h1 = s.begin(FIRST._replace(seat='h1'))
        self.assertEqual(first.scores, h1.scores)
        s.complete(h1, CHOSEN)
        s.end()
        with self.assertRaises(ValueError):
            s.begin(SECOND._replace(seat='h1'))
        new = Session('b', sample_model()).begin(FIRST._replace(game='b'))
        self.assertEqual(new.hidden, first.hidden)

    def test_return_validation_and_copy(self):
        prior = History()
        chosen = list(VALUES)
        saved = prior.complete(FIRST, CHOSEN._replace(selected=chosen))
        chosen[0] = .75
        self.assertEqual(saved.enter(SECOND)[10], .25)
        for result in [CACHED, CHOSEN._replace(goal=None), CHOSEN._replace(options=65),
                       CHOSEN._replace(selected=None), CHOSEN._replace(selected=[float('nan')]*6),
                       CHOSEN._replace(selected=(0.,)*7), EMPTY._replace(goal=40),
                       CHOSEN._replace(ranked=1), CHOSEN._replace(options=True)]:
            with self.assertRaises(ValueError):
                prior.complete(FIRST, result)


class Routing(unittest.TestCase):
    def test_dispatch_is_exclusive(self):
        actions = []
        def executors():
            def record(name, result):
                return lambda: actions.append(name) or result
            return dict(original=record(LEGACY, CACHED), keep=record(KEEP, CACHED),
                        renew=record(RENEW, CHOSEN._replace(goal=21)))
        dispatch(None, None, None, **executors())
        for enabled, control, bias in [(None, False, 10.), (['move'], True, 10.),
                                        (None, True, -10.), (None, True, 10.)]:
            model = initialize(2)
            model['heads']['renew'][0][-1] = bias
            s = Session('g', model, enabled=enabled, control=control)
            s.complete(s.begin(FIRST), CHOSEN)
            dispatch(s, SECOND, BOTH, **executors())
        self.assertEqual(actions, [LEGACY, LEGACY, LEGACY, KEEP, RENEW])

    def test_native_veto_and_terminal(self):
        s = Session('g', sample_model(), control=True)
        first = s.begin(FIRST)
        self.assertEqual(s.action(first, BOTH), LEGACY)
        s.complete(first, CHOSEN)
        second = s.begin(SECOND)
        for access in [Access(False, True), Access(True, False), Access(True, True, True)]:
            self.assertEqual(s.action(second, access), LEGACY)
        s.complete(second, CACHED)
        reached = s.begin(SECOND._replace(call=3, origin=40))
        self.assertEqual(s.action(reached, BOTH), LEGACY)
        s.complete(reached, EMPTY._replace(goal=0))
        self.assertEqual(s.action(s.begin(SECOND._replace(call=4)), BOTH), LEGACY)

    def test_unknown_or_corrupt_modules(self):
        model = sample_model()
        raw = dump(model)
        self.assertEqual(load(raw, sha(raw)), model)
        changes = [('route', 'bad'), ('schema', 'x'), ('features', 'other'), ('extra', 5),
                   ('heads', {'update': [[0.]*17]}), ('width', True)]
        for key, value in changes:
            with self.assertRaises(ValueError):
                validate({**model, key:value})
        for malformed in [b'{"x":1,"x":2}', b'[NaN]']:
            with self.assertRaises(ValueError):
                parse(malformed)
        with self.assertRaises(ValueError):
            load(raw, '0'*64)
        with self.assertRaises(ValueError):
            Session('g', model, enabled=['bad'])


class Training(unittest.TestCase):
    def test_detachable_layer(self):
        model = sample_model()
        layer = Head(model, 'later')
        saved = layer.save()
        self.assertEqual(Head.restore(model, saved, sha(saved)).export(), layer.export())
        with self.assertRaises(ValueError):
            Head.restore(initialize(33), saved, sha(saved))
        with self.assertRaises(ValueError):
            Head.restore(model, saved, '0'*64)
        seqs = sequences()
        seqs[0][1].labels['later'] = 0
        layer.train(seqs)
        self.assertEqual(dump(layer.detach()), dump(model))
        self.assertNotEqual(layer.save(), saved)
        bad = parse(layer.save())
        bad['optimizer']['move'] = bad['optimizer'].pop('later')
        with self.assertRaises(ValueError):
            Head.restore(model, dump(bad), sha(dump(bad)))

    def test_optional_arrival_head_masks_tail_and_missing_goal(self):
        a = {**FIRST._asdict(), **CHOSEN._asdict()}
        b = {**SECOND._asdict(), **CHOSEN._replace(goal=30)._asdict()}
        c = {**SECOND._replace(call=3, frame=100, origin=40)._asdict(),
             **CACHED._replace(goal=30)._asdict()}
        seqs = arrival_sequences([project('g', 1, (a, b, c))])
        self.assertEqual([s.labels for s in seqs[0]], [{}, {'arrival': 1}, {}])
        self.assertEqual(seqs[1], [])

    def test_bptt_gradient(self):
        model = sample_model()
        seqs = sequences()
        losses = {'renew': 1., 'move': .35}
        loss, grads, support = objective(model, seqs, losses)
        self.assertEqual(support, dict(move=4, renew=6))
        self.assertGreater(loss, 0.)
        eps = 1e-5
        errors = []
        for name, mat in tensors(model).items():
            for i, j in [(0,0), (-1,-1), (len(mat)//2,len(mat[0])//2), (0,-2)]:
                saved = mat[i][j]
                mat[i][j] = saved + eps
                plus = objective(model, seqs, losses, gradients=False)[0]
                mat[i][j] = saved - eps
                minus = objective(model, seqs, losses, gradients=False)[0]
                mat[i][j] = saved
                errors.append(abs((plus - minus)/(2*eps) - grads[name][i][j]))
        self.assertLess(max(errors), 1e-9)
        print('gradient probes', len(errors), 'max abs', max(errors))

    def test_register_freeze_switch_and_missing_targets(self):
        m = sample_model()
        seq = sequences()
        slots = {}
        train_batch(m, slots, seq, {'move': 1.})
        old = dump([m, slots])
        pred = forward(m, ZERO)
        attach(m, 'later')
        self.assertEqual(forward(m, ZERO).logits['later'], 0.)
        only_new = ['later']
        rec = train_batch(m, slots, seq, {'later': 1.}, selected=only_new)
        self.assertEqual(rec['updated'], [])
        seq[0][1].labels['later'] = 1
        train_batch(m, slots, seq, {'later': 1.}, selected=only_new)
        self.assertNotEqual(forward(m, ZERO).logits['later'], 0.)
        self.assertEqual(pred, forward(m, ZERO, enabled=('move', 'renew')))
        del m['heads']['later'], slots['later']
        self.assertEqual(dump([m, slots]), old)

    def test_resume_optimizer_and_slots(self):
        model, slots, seq = sample_model(), {}, sequences()
        objective_heads = {'move': .35, 'renew': 1.}
        for _ in range(20):
            train_batch(model, slots, seq, objective_heads)
        state = checkpoint('a', model, slots, 1)
        data = dump(state)
        m2, s2, epoch = resume(data, dump(model), sha(data), 'a')
        self.assertEqual(epoch, 1)
        for m, s in [(model, slots), (m2, s2)]:
            train_batch(m, s, seq, objective_heads)
        self.assertEqual(dump([model, slots]), dump([m2, s2]))
        with self.assertRaises(ValueError):
            resume(data, dump(model), sha(data), 'a')
        frozen = copy.deepcopy(slots)
        train_batch(model, slots, seq, {'renew':1.}, selected=['renew'])
        for k in (*TRUNK, 'move'):
            self.assertEqual(slots[k], frozen[k])

    def test_no_labels_no_momentum(self):
        m = sample_model()
        slots = {}
        train_batch(m, slots, sequences(), {'move':1.})
        before = dump([m, slots])
        train_batch(m, slots, [[], [Sample(ZERO, {})]], {'move':1.})
        self.assertEqual(dump([m, slots]), before)


if __name__ == '__main__':
    unittest.main()
