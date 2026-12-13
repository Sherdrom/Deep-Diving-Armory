from dataclasses import replace
from unittest import TestCase

from harness.action_replay import (ExecutionModel, NoCounterfactual, Replay, STATES, Verdict,
                                   benchmark, evaluate, playback)
from harness.action_rollout import assemble
from tests.test_action_rollout import ledger, move, rows


def fixture(actions=None, **kwargs):
    return assemble([ledger(**kwargs)], rows() if actions is None else actions)[0]


class EventReplay(TestCase):
    def test_asynchronous_jump_delay_and_single_verdict(self):
        env = Replay(fixture())
        self.assertEqual(env.step(until=0), ({}, None))
        frame, verdict = env.step()
        self.assertEqual((env.frame, set(frame), verdict), (1, {'a', 'b'}, None))
        self.assertEqual([e.kind for e in frame['a']], ['decide'])
        self.assertEqual(env.step(until=2), ({}, None))
        with self.assertRaises(ValueError):
            env.step(until=1)
        self.assertEqual(env.step()[0]['b'][0].kind, 'issue')
        self.assertEqual(env.frame, 3)
        self.assertEqual(set(env.step()[0]), {'b'})
        self.assertEqual(env.frame, 5)
        self.assertEqual(env.step()[0]['a'][0].result.reason, 'priority')
        self.assertEqual(env.step(until=9), ({}, None))
        next_choice = env.step()[0]['a'][0].view
        self.assertEqual((next_choice.last_target, next_choice.obs.previous.reason), (20, 'priority'))
        self.assertEqual(env.step()[0]['a'][0].kind, 'issue')
        self.assertEqual(env.step()[0]['a'][0].kind, 'close')
        self.assertEqual(env.step(), ({}, Verdict(False, False)))
        with self.assertRaises(StopIteration):
            env.step()
        env.reset()
        self.assertEqual(env.step(), (frame, None))

    def test_same_frame_visibility_is_not_inferred_from_close(self):
        for seen in (1, None):
            action = move(seq=2, start=6, issued=6, target=30, previousSeq=seen)
            env = Replay(fixture([move(), rows()[0], action]))
            while env.frame < 5:
                env.step()
            views = []
            events, verdict = env.step(choose={'a': lambda v: views.append(v) or 30})
            self.assertIsNone(verdict)
            self.assertEqual([e.kind for e in events['a']], ['close', 'decide', 'issue', 'close'])
            self.assertEqual(views[0].last_target, 20)
            self.assertEqual(views[0].obs.previous is not None, seen is not None)

    def test_only_personal_view_even_when_peer_and_outcome_change(self):
        def observed(other, won):
            env = Replay(fixture([other, *rows()[1:]], won=won))
            seen = []
            env.step(choose={'a': lambda v: seen.append(v) or 20})
            return seen[0]
        v = observed(rows()[0], True)
        self.assertEqual(v, observed(move(actor='b', target=30, end=1, issued=1), False))
        self.assertEqual(set(vars(v)), {'obs', 'last_target'})
        self.assertEqual(set(vars(v.obs)), {'origin', 'legal', 'previous'})

    def test_divergence_blocks_current_frame_and_future_even_at_terminal(self):
        env = Replay(fixture([move(actor='a', issued=1, end=1)], end=1, counts={'a':1, 'b':0}))
        with self.assertRaises(NoCounterfactual) as exc:
            env.step(choose={'a': lambda v: 30})
        self.assertEqual(exc.exception.args, (1, 'a', 1))
        with self.assertRaises(StopIteration):
            env.step()
        env.reset()
        self.assertEqual(env.step()[1], Verdict(False, False))

    def test_empty_and_lost(self):
        ep = fixture([], counts={'a':0, 'b':0}, truncated=True, won=None)
        self.assertEqual(playback(ep), [])
        self.assertEqual(Replay(ep).step(), ({}, Verdict(None, True)))
        missing = move(outcome='censored', reason='record_lost')
        later = dict(rows()[-1], previousSeq=None)
        first, _, last = playback(fixture([missing, rows()[0], later]))
        self.assertIsNone(first.state(5))
        self.assertIsNone(last.view.obs.previous)


class ExecutionDistribution(TestCase):
    def test_inclusive_boundaries_and_absorbing_closure(self):
        a, b, _ = playback(fixture())
        self.assertEqual([a.state(t) for t in (1, 2, 4, 5, 60)],
                         ['waiting', 'executing', 'executing', 'interrupted', 'interrupted'])
        self.assertEqual(b.state(4), 'completed')
        unissued = replace(a, issued=None, result=replace(a.result, issued=False))
        self.assertEqual([unissued.state(t) for t in (4, 5)], ['waiting', 'interrupted'])
        cut = replace(a, result=replace(a.result, outcome='censored', reason='episode_end'))
        self.assertEqual([cut.state(t) for t in (4, 5, 360)], ['executing', None, None])
        expired = replace(a, result=replace(a.result, outcome='failed', reason='native_deadline'))
        self.assertEqual(expired.state(5), 'native_deadline')

    def test_probabilities_support_and_fallback(self):
        a, b, c = playback(fixture())
        model = ExecutionModel([a, b, c])
        q = model.predict(c.view, c.target, 60)
        self.assertEqual((q['level'], q['exact'], set(q['probabilities'])), ('feedback', 1, set(STATES)))
        self.assertAlmostEqual(sum(q['probabilities'].values()), 1)
        self.assertAlmostEqual(q['probabilities']['completed'], 1.5/3.5)
        other = replace(c.view, obs=replace(c.view.obs, previous=b.result))
        miss = model.predict(other, c.target, 60)
        self.assertEqual((miss['level'], miss['exact'], miss['support']), ('relation', 0, 1))
        self.assertEqual(model.predict(c.view, 20, 60)['level'], 'all')
        self.assertEqual(model.predict(c.view, 30, 60, feedback=False),
                         model.predict(other, 30, 60, feedback=False))
        self.assertEqual(ExecutionModel([]).predict(c.view, 30, 60)['level'], 'uniform')
        for target, h in [(10, 60), (20, 59)]:
            with self.assertRaises(ValueError):
                model.predict(c.view, target, h)

    def test_forecast_ignores_ids_and_future(self):
        a, _, c = playback(fixture())
        v = replace(c.view, obs=replace(c.view.obs, origin=555, legal=(100, 200),
                    previous=replace(c.view.obs.previous, target=100, frames=999)), last_target=100)
        model = ExecutionModel([a, c])
        self.assertEqual(model.predict(c.view, 30, 60), model.predict(v, 200, 60))
        changed = replace(c, end=999, issued=None, seq=777, actor='x')
        self.assertEqual(model.predict(c.view, 30, 60), model.predict(changed.view, changed.target, 60))

    def test_fold_isolation_equal_weight_and_full_refits(self):
        a, b, _ = playback(fixture())
        cut = replace(a, result=replace(a.result, outcome='censored', reason='episode_end'))
        games = [('x','one',[a,b]), ('x','two',[a]*10), ('y','three',[b]),
                 ('z','four',[]), ('w','five',[cut])]
        result = benchmark(games, 'two')
        full = result['full']
        x = full['folds']['x']
        self.assertEqual(full['comparable'], 2)
        self.assertIsNone(full['folds']['z']['feedback'])
        self.assertEqual((full['times'][60]['n'], full['times'][60]['unknown']), (13, 1))
        self.assertEqual(x['games']['one'][60]['predictions'][0]['masked']['support'], 1)
        self.assertEqual(x['feedback'], sum(g[60]['feedback'] for g in x['games'].values())/2)
        def support(split):
            return result[split]['folds']['y']['games']['three'][60]['predictions'][0]['feedback']['support']
        self.assertEqual([support(k) for k in ('full', 'drop_run', 'drop_layout')], [12,2,0])
        self.assertFalse(result['passed'])
        self.assertEqual(evaluate(games[:-1])['feedback'], full['feedback'])
