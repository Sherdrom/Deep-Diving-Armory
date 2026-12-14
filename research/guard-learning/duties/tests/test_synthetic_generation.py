"""Structural checks and artificial outcomes. No games or fitted policies."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from harness import synthetic_generation as sg


def examples(score):
    return [dict(graph=name, runner=style, stream=seed, games=[[0, []], [score(i), []]])
            for i, (name, style, seed) in enumerate(sg.schedule())]


class SyntheticGeneration(TestCase):
    def test_graph_lock_and_disjoint_topologies(self):
        with patch.object(sg.duel, 'play', side_effect=AssertionError):
            rows = sg.fixtures()
        self.assertEqual(sg.digest(sg.encode(rows)), sg.GRAPHS)
        self.assertEqual(len({(g['n'], len(g['edges'])) for g in rows}), 32)
        self.assertTrue({g['n'] for g in rows}.isdisjoint({31, 53, 92, 124}))
        self.assertEqual({g['name'] for g in rows}, {k[0] for k in sg.schedule()})
        self.assertEqual(len(set(sg.schedule())), 384)
        for edges in [[(1, 1)], [(1, 2)]*2, [(1, 2)], [(1, 4)]]:
            with self.assertRaises(ValueError):
                sg.board(3, edges)

    def test_graph_resampling_and_family_veto(self):
        fixed = sg.scores(examples(lambda i: int(i >= 192)))
        self.assertEqual(fixed['interval'], [.5, .5])
        self.assertTrue(fixed['promote'])
        self.assertEqual(set(fixed['families']), set(sg.FAMILIES))
        sparse = sg.scores(examples(lambda i: int(i < 12)))
        self.assertGreater(sparse['total']['delta'], 0)
        self.assertEqual(sparse['interval'][0], 0)
        self.assertFalse(sparse['promote'])
        veto = sg.scores(examples(lambda i: 1 if i >= 192 else -int(i % 4 == 0)))
        self.assertGreater(veto['interval'][0], 0)
        self.assertFalse(veto['promote'])

    def test_style_guard_and_broken_pairs(self):
        for losses in (12, 13):
            result = sg.scores(examples(lambda i: 1 if i%12 >= 4 else -int(i//12*4+i%4 < losses)))
            self.assertEqual(result['styles']['wander/1']['delta'], -losses/128)
            self.assertEqual(result['promote'], losses == 12)
        rows = examples(lambda i: 1)
        rows[-1] = rows[0]
        for invalid in (rows, rows[:-1], examples(lambda i: True)):
            with self.assertRaises(ValueError):
                sg.scores(invalid)

    def test_replay_mismatch_keeps_parent_and_does_not_unblind(self):
        held = [dict(name=k, n=2, edges=[(1, 2)], start=()) for k in sorted({q[0] for q in sg.schedule()})]
        def batch(folder, *_):
            parent = sg.gen.freeze(folder)
            sg.gen.install(folder, parent)
            (folder/'log').write_text(folder.name)
            return parent, 'fixture'
        with TemporaryDirectory() as tmp, patch.object(sg, 'inputs', return_value=({}, held)), \
                patch.object(sg, 'board'), patch.object(sg, 'batch', side_effect=batch), \
                patch.object(sg, 'scores', side_effect=AssertionError):
            root = Path(tmp)/'experiment'
            with self.assertRaisesRegex(ValueError, 'Non-reproducible'):
                sg.run(None, None, root)
            key = (root/'current').read_text().strip()
            self.assertEqual(sg.gen.load(root, key).version, 'intercept/1')
            self.assertFalse((root/'decision.json').exists())
