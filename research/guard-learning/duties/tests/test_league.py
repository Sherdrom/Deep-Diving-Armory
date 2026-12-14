"""Isolated synthetic transitions. No actual games, old archives or holdouts."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from harness import league as l


class League(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/'league'
        self.root.mkdir()
        models = {side: {} for side in l.a.SIDES}

        def add(side, **model):
            model.update(rules=l.a.duel.RULES)
            key = l.digest(l.encode(model))
            models[side][key] = model
            return key

        self.runner = add(l.RUN, version='avoid/1')
        self.seeker = add(l.SEEK, version='intercept/1')
        state = dict(step=0, models=models, pointers=dict(runners=self.runner, seekers=self.seeker),
                     fixed=dict(runners=add(l.RUN, version='direct/1'), seekers=add(l.SEEK, version='scan/1')),
                     former=dict.fromkeys(l.a.SIDES),
                     rejected=dict(runners=[add(l.RUN, parent=self.runner, weights=[1]*7)],
                                   seekers=[add(l.SEEK, parent=self.seeker, weights=[1]*7)]))
        folder = self.root.parent/'origin'
        folder.mkdir()
        l.write(folder, 'current.json', state)
        l.write(folder, 'retired.json', {})
        self.first = l.publish(self.root, folder, None)
        self.job = dict(step=1, dev={m: [[1,2,3]]*16 for m in l.a.duel.MAPS},
                        graphs=[dict(name=str(i), signature=str(i), family=l.a.sg.FAMILIES[i//16],
                                     n=3, edges=[], start=[1,2,3]) for i in range(32)])
        for p in (patch.object(l.a.duel.Board, 'load'), patch.object(l.a.sg, 'board'),
                  patch.object(l.a.prev, 'invariant', side_effect=lambda g: g['signature']),
                  patch.object(l.a.duel, 'openings', side_effect=lambda b,s,n: [(1,2,3)]*n),
                  patch.object(l.a.duel, 'play', side_effect=AssertionError('No real games'))):
            p.start()
            self.addCleanup(p.stop)

    def trial(self, score, expected=None):
        def fake(side, b, start, actor, opponent, seed):
            if actor.version == 'avoid/1' or score is None:
                return 0, [(1,2), (3,4)]
            return score, [(1,2), (3,5)]
        with patch.object(l, 'play', side_effect=fake):
            l.advance(self.root, self.job, expected)
        return l.restore(self.root)

    def test_promote_then_resume_with_learned_weights(self):
        state, _, _ = self.trial(1)
        info = l.roster(state)
        self.assertEqual((info['side'], info['history']), (l.SEEK, self.runner))
        self.assertNotEqual(info['active'], self.runner)
        self.assertEqual(l.policy(state, l.RUN, info['active']).version, 'runner-linear/1')
        learned = state['models'][l.RUN][info['active']]
        self.assertEqual(learned['trial'], 1)
        with patch.object(l, 'play', return_value=(0, [(1,2), (3,4)])):
            l.advance(self.root, dict(self.job, step=2, graphs=self.graphs(32)))
            l.advance(self.root, dict(self.job, step=3, graphs=self.graphs(64)))
        trial = l.read(self.root/'00000003/search.json')['trials'][1]
        rng = l.Random(48003+300)
        self.assertEqual(trial['weights'], [w+rng.randint(-r, r) for w, r in zip(learned['weights'], l.a.rg.WIDTH)])

    def graphs(self, offset):
        return [dict(g, name=str(offset+j), signature=str(offset+j)) for j,g in enumerate(self.job['graphs'])]

    def test_rejected_is_history_only_and_duplicate_cannot_advance(self):
        state, _, head = self.trial(-1)
        info = l.roster(state)
        self.assertEqual((info['active'], info['history_role']), (self.runner, 'rejected'))
        self.assertEqual(info['history'], state['rejected'][l.RUN][0])
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            l.advance(self.root, self.job)
        self.assertEqual(l.restore(self.root)[2], head)

    def test_monitor_rollback_can_feed_the_same_next_turn(self):
        state, retired, head = self.trial(1)
        old = state['pointers'][l.RUN]
        decision = dict(action='rollback', side=l.RUN, incumbent=old, target=self.runner)
        with self.assertRaises(ValueError):
            l.transition(state, dict(decision, target=self.seeker), None)
        folder = self.root.parent/'monitor'
        folder.mkdir()
        l.write(folder, 'decision.json', decision)
        l.write(folder, 'candidate.json', None)
        l.write(folder, 'retired.json', retired)
        l.write(folder, 'current.json', l.transition(state, decision, None))
        key = l.publish(self.root, folder, head)
        info = l.segment(self.root, [], 0, key)['next']
        self.assertEqual((info['step'], info['active'], info['history']), (2, self.runner, old))
        self.assertEqual(info['incumbent'], self.seeker)

    def test_no_change_skips_holdout(self):
        with patch.object(l, 'evaluate', side_effect=AssertionError('Unexpected reveal')):
            state, retired, _ = self.trial(None)
        self.assertFalse(retired)
        self.assertEqual(state['pointers'][l.RUN], self.runner)

    def test_bad_link_stops_before_play(self):
        self.trial(1)
        path = self.root/'00000001/seal.json'
        path.write_bytes(l.encode(dict(l.read(path), previous='broken')))
        with patch.object(l, 'play', side_effect=AssertionError('Ran on a broken chain')):
            with self.assertRaises(ValueError):
                l.advance(self.root, dict(self.job, step=2))
        self.assertFalse((self.root/'00000002').exists())

    def test_mismatched_verification_preserves_head(self):
        with self.assertRaisesRegex(ValueError, 'before verdict'):
            self.trial(1, dict(payload='corrupt'))
        self.assertEqual(l.restore(self.root)[2], self.first)
