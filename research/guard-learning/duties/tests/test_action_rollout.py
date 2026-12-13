from collections import Counter
from dataclasses import asdict
from unittest import TestCase

from harness.action_rollout import assemble, summarize
from patrol import feedback_control as control


def ledger(**changes):
    team = dict(episode="trial", layout="ship/fork", actors=["a", "b"],
                counts={"a": 2, "b": 1}, end=30, won=False, truncated=False)
    return dict(team, **changes)


def move(**changes):
    action = dict(episode="trial", actor="a", seq=1, start=1, issued=3, end=6,
                  origin=10, target=20, legal=[20, 30], outcome="completed", reason="entered")
    return dict(action, **changes)


def rows():
    return [move(actor="b", end=5),
            move(outcome="interrupted", reason="priority"),
            move(seq=2, start=10, issued=11, end=18, target=30, previousSeq=1)]


class ActionRollout(TestCase):
    def test_local_feedback_and_team_ledger_are_separate(self):
        episode, = assemble([ledger()], rows())
        a, b, retry = episode.steps
        self.assertEqual((a.result.frames, a.elapsed, b.elapsed, retry.elapsed), (5, 9, 29, 20))
        self.assertEqual(a.next_obs, retry.obs)
        self.assertEqual(retry.obs.previous, a.result)
        self.assertIsNone(a.obs.previous)
        self.assertIsNone(b.obs.previous)
        self.assertFalse(a.terminated)
        self.assertTrue(b.terminated and retry.terminated)
        self.assertEqual(set(asdict(retry.obs)), {"origin", "legal", "previous"})
        # Same observations after reversing the referee's decision and the peer's choice.
        changed, = assemble([ledger(won=True)], [move(actor="b", target=30), *rows()[1:]])
        self.assertEqual(episode.steps[-1].obs, changed.steps[-1].obs)
        summary = summarize([episode, changed])
        self.assertEqual((summary["endpoints"], summary["wins"]), (2, 1))
        self.assertEqual((summary["joint_episodes"], summary["joint_layouts"]), (2, 1))

    def test_same_frame_retry_after_rejection_is_distinct(self):
        first = move(issued=None, outcome="failed", reason="rejected")
        episode, = assemble([ledger()], [first, rows()[0], move(seq=2, start=6, issued=6, previousSeq=1)])
        a, _, retry = episode.steps
        self.assertFalse(a.result.issued)
        self.assertEqual(a.elapsed, a.result.frames)
        self.assertEqual(retry.obs.previous.reason, "rejected")
        self.assertEqual(summarize([episode])["issued"], 2)

    def test_no_hindsight_from_the_current_selection(self):
        first = move(outcome="interrupted", reason="reassigned")
        same = move(seq=2, start=6, issued=6, target=30)
        ep, = assemble([ledger()], [first, rows()[0], same])
        self.assertIsNone(ep.steps[-1].obs.previous)
        for seen in (True, 0, 1, 2):
            with self.subTest(seen=seen), self.assertRaises(ValueError):
                assemble([ledger()], [first, rows()[0], dict(same, previousSeq=seen)])
        previous, = assemble([ledger()], [*rows()[:2], dict(rows()[-1], previousSeq=None)])
        self.assertIsNone(previous.steps[-1].obs.previous)

    def test_censored_breaks_chain_without_fabricating_loss_or_previous_state(self):
        team = ledger(truncated=True, won=None)
        batch = [move(outcome="censored", reason="gap"), rows()[0], dict(rows()[-1], previousSeq=None)]
        episode, = assemble([team], batch)
        a, b, retry = episode.steps
        self.assertEqual(a.elapsed, a.result.frames)
        self.assertIsNone(a.next_obs)
        self.assertIsNone(retry.obs.previous)
        self.assertTrue(all(s.truncated and not s.terminated for s in (a, b, retry)))
        self.assertEqual(summarize([episode])["endpoints"], 0)
        ended, = assemble([ledger()], batch)
        self.assertEqual(summarize([ended])["joint_episodes"], 0)
        self.assertTrue(ended.complete)

    def test_no_action_and_unknown_mask_remain_visible(self):
        idle, = assemble([ledger(counts={"a": 0, "b": 0})], [])
        unknown, = assemble([ledger()], [move(legal=None), *rows()[::2]])
        self.assertIsNone(unknown.steps[0].obs.legal)
        self.assertEqual(summarize([idle, unknown])["joint_episodes"], 0)
        self.assertEqual(summarize([idle, unknown])["unknown_mask"], 1)
        self.assertEqual(summarize([idle, unknown])["endpoints"], 2)

    def test_rejects_gaps_overlaps_and_invalid_actions(self):
        for change in (dict(seq=2), dict(start=-1), dict(end=11), dict(issued=9),
                       dict(issued=None), dict(legal=[]), dict(legal=[20, 20]), dict(target=10),
                       dict(legal=[True, 20]), dict(reason=""), dict(outcome="unknown"),
                       dict(actor="c"), dict(episode="wrong"), dict(seq=True)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                assemble([ledger()], [move(**change), *rows()[::2]])
        for batch in (rows()[1:], rows()[:-1], rows()+[rows()[0]], rows()[::-1]):
            with self.assertRaises(ValueError):
                assemble([ledger()], batch)

    def test_rejects_ambiguous_or_duplicate_ledger(self):
        for change in (dict(won=1), dict(actors=["a", "a"]), dict(truncated=True),
                       dict(layout=""), dict(end=16), dict(counts={"a": 2})):
            with self.subTest(change=change), self.assertRaises(ValueError):
                assemble([ledger(**change)], rows())
        with self.assertRaises(ValueError):
            assemble([ledger(), ledger()], rows())

    def test_native_evidence_and_transient_unreachable(self):
        proof = dict(requests=2, samples=3, roomChanges=1, openPath=1, unreachable=1, lastRoom=20)
        ep, = assemble([ledger()], [move(**proof), *rows()[::2]])
        self.assertEqual(ep.steps[0].result.outcome, "completed")
        for changes in (dict(lastRoom=15), dict(requests=0), dict(requests=10), dict(samples=1),
                        dict(openPath=None), dict(reason="native_deadline"), dict(outcome="interrupted")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                assemble([ledger()], [move(**dict(proof, **changes)), *rows()[::2]])


class FeedbackControl(TestCase):
    def test_team_gradient_matches_finite_difference(self):
        episodes = control.fixture()
        weights = Counter(initial=.35, interrupted=.2, failed=-.4)
        _, grad = control.objective(episodes, weights, True)
        for key in weights:
            plus, minus = weights.copy(), weights.copy()
            plus[key] += 1e-5
            minus[key] -= 1e-5
            diff = control.objective(episodes, plus, True)[0] - control.objective(episodes, minus, True)[0]
            self.assertAlmostEqual(grad[key], diff / 2e-5, places=8)
        with self.assertRaises(ValueError):
            control.objective(episodes[1:], weights, True)

    def test_feedback_can_change_a_shared_policy(self):
        self.assertEqual(control.train(True, 0), .625)
        self.assertTrue(.625 < control.train(False) < .75)
        self.assertGreater(control.train(True), .95)
