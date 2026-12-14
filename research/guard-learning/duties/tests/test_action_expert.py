from dataclasses import replace
from itertools import combinations, permutations
from unittest import TestCase

from harness.action_expert import advise, evidence
from harness.action_rollout import Feedback, Observation, assemble
from tests.test_action_rollout import ledger, move


EXPIRED = Feedback(4, True, 'failed', 'native_deadline', 360)
VIEW = Observation(1, (2, 3, 4), EXPIRED)


def graph(edges):
    # Fixture uses BFS for the topology contract. The oracle below does not use it.
    paths = {i: {} for i in range(1, 5)}
    for source, routes in paths.items():
        todo = [source]
        for room in todo:
            for a, b in edges:
                if room in (a, b):
                    other = b if room == a else a
                    if other != source and other not in routes:
                        routes[other] = routes.get(room, ()) + (other,)
                        todo.append(other)
    return paths


CHAIN = graph([(1, 2), (2, 3), (3, 4)])


def truth(edges, legal):
    # Enumerate every simple route from 1 to 4 independently of path storage.
    routes = [(1, *p, 4) for n in range(3) for p in permutations((2, 3), n)]
    feasible = [p for p in routes if all(tuple(sorted(e)) in edges for e in zip(p, p[1:]))]
    length = min(map(len, feasible), default=0)
    return {p[1] for p in feasible if len(p) == length > 2 and p[1] in legal}


class Checkpoint(TestCase):
    def test_exhaustive_independent_truth(self):
        pairs = list(combinations(range(1, 5), 2))
        kinds = set()
        for mask in range(64):
            edges = {e for i, e in enumerate(pairs) if mask & (1 << i)}
            for legal in ((2, 4), (3, 4), (2, 3, 4)):
                expected = truth(edges, legal)
                kinds.add(len(expected))
                view = replace(VIEW, legal=legal)
                out = advise(view, graph(edges), ranked=True)
                self.assertEqual(out.target, next(iter(expected)) if len(expected) == 1 else None)
                self.assertEqual(out.reason == 'tie', len(expected) > 1)
                self.assertEqual(out, advise(replace(view, legal=legal[::-1]), graph(edges), ranked=True))
        self.assertEqual(kinds, {0, 1, 2})

    def test_only_unique_legal_progress(self):
        out = advise(VIEW, CHAIN, ranked=True)
        self.assertEqual((out.target, out.distance, out.costs), (2, 3, ((2, 2),)))
        for view, reason in [
            (replace(VIEW, legal=None), 'missing_candidates'),
            (replace(VIEW, legal=()), 'no_alternative'),
            (replace(VIEW, legal=(4,)), 'no_alternative'),
            (replace(VIEW, legal=(2, 2, 4)), 'invalid_candidates'),
            (replace(VIEW, legal=(1, 2, 4)), 'invalid_candidates'),
            (replace(VIEW, legal=(2, 3)), 'stale_goal'),
            (replace(VIEW, legal=(2, 4, 9)), 'unknown_room'),
            (replace(VIEW, legal=(3, 4)), 'no_progress'),
            (Observation(4, (1, 2), EXPIRED), 'already_there'),
            (Observation(3, (1, 4), EXPIRED), 'already_adjacent'),
            (replace(VIEW, previous=None), 'no_visible_receipt'),
            (replace(VIEW, previous=replace(EXPIRED, target=True)), 'invalid_receipt'),
            (replace(VIEW, previous=replace(EXPIRED, issued=False)), 'not_issued_deadline'),
            (replace(VIEW, previous=Feedback(4, True, 'interrupted', 'policy_change', 5)),
             'not_issued_deadline')]:
            answer = advise(view, CHAIN, ranked=True)
            self.assertEqual((answer.reason, answer.target), (reason, None))

    def test_no_permission_and_unknown_dispatch_are_distinct(self):
        for ranked, dispatch, reason in [(False, True, 'rank_denied'), (None, None, 'rank_unknown'),
                                         (True, False, 'dispatch_denied'), (True, 0, 'invalid_dispatch')]:
            out = advise(VIEW, CHAIN, ranked=ranked, dispatch=dispatch)
            self.assertEqual((out.reason, out.target), (reason, None))
        self.assertEqual(advise(VIEW, CHAIN, ranked=True, dispatch=None).target, 2)


def records(*, actual=3, issued=6, seen=1, won=True, suffix=True):
    def action(seq, start, end, target, **kw):
        return move(seq=seq, start=start, end=end, origin=1, target=target, legal=[2, 3, 4], **kw)
    rows = [action(1, 1, 6, 4, outcome='failed', reason='native_deadline'),
            action(2, 6, 7, actual, previousSeq=seen, issued=issued, outcome='interrupted',
                   reason='priority')]
    if suffix:
        rows += [action(3, 9, 15, 2, issued=9, previousSeq=2),
                 action(1, 2, 5, 3, actor='b')]
    team = ledger(won=won, counts={'a': 2 + int(suffix), 'b': int(suffix)})
    ranks = [dict(episode='trial', seat=r['actor'], seq=r['seq'], frame=r['start'],
                  room=r['origin'], legal=r['legal'], previousSeq=r.get('previousSeq'),
                  original=r['target']) for r in rows]
    return assemble([team], rows)[0], ranks


class FactualReplay(TestCase):
    def test_delete_suffix_peer_and_verdict_no_hindsight(self):
        def run(**kw):
            return [r for r in evidence(*records(**kw), CHAIN) if r['actor'] == 'a']
        before = run()
        self.assertEqual(before, run())
        self.assertEqual(before[:2], run(issued=None, won=False, suffix=False))
        changed = run(actual=2)[1]
        self.assertFalse(changed.pop('comparison')['different'])
        self.assertTrue(before[1].pop('comparison')['different'])
        self.assertEqual(before[1], changed)
        self.assertEqual((changed['advice']['target'], changed['dispatch']), (2, None))
        self.assertEqual((changed['status'], changed['supervision']), ('shadow_only', 'unknown'))
        self.assertFalse(any(r['trainable'] for r in before))
        self.assertEqual(run(seen=None)[1]['advice']['reason'], 'no_visible_receipt')

    def test_missing_and_contradictory_evidence(self):
        episode, ranks = records(suffix=False)
        first, second, empty = evidence(episode, ranks[:1], CHAIN)
        self.assertEqual(first['advice']['reason'], 'no_visible_receipt')
        self.assertEqual(second['advice']['reason'], 'rank_unknown')
        self.assertEqual((second['status'], second['source']), ('abstain', 'actions_only'))
        self.assertIsNone(second['advice']['target'])
        self.assertEqual((empty['actor'], empty['reason']), ('b', 'no_decision'))
        for bad in (ranks * 2, [ranks[0], dict(ranks[1], previousSeq=None)],
                    [dict(ranks[0], room=2)], [dict(ranks[0], legal=[2, 3])]):
            with self.assertRaises(ValueError):
                list(evidence(episode, bad, CHAIN))

    def test_no_imputed_candidates_from_factual_target(self):
        ep, ranks = records(suffix=False)
        first, second = ep.steps
        missing = replace(second, obs=replace(second.obs, legal=None))
        episode = replace(ep, steps=(first, missing))
        rows = list(evidence(episode, [ranks[0], dict(ranks[1], legal=None)], CHAIN))
        self.assertEqual(rows[1]['advice']['reason'], 'missing_candidates')
        self.assertIsNone(rows[1]['advice']['target'])
