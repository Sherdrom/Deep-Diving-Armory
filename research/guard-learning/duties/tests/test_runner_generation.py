"""Synthetic checks only. No training or promotion fixtures are played."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from harness import runner_generation as rg


def sample(score):
    return [dict(graph=f'{family}/{32+i}', games={
        f: [[[0, [[1, 2], [j+3, 7]]], [score(family, i, f, rep), [[1, 2], [j+3, 8]]]]
            for rep in range(4)] for j, f in enumerate(rg.FOES)})
        for family in rg.sg.FAMILIES for i in range(16)]


class Runner(TestCase):
    def test_nomination_ignores_unchanged_and_accepts_earliest_weaker_tie(self):
        rows = [dict(net=20, changed=0), dict(net=20, changed=0)]
        self.assertIsNone(rg.nominate(rows))
        rows.extend([dict(net=14, changed=3), dict(net=14, changed=9)])
        self.assertEqual(rg.nominate(rows), 2)
        with self.assertRaises(ValueError):
            rg.train(None, range(256), {v: None for v in (*rg.FOES, rg.BASE)})
        with self.assertRaises(ValueError):
            rg.diverged([[1, 2]], [[2, 3]], 1)

    def test_center_matches_incumbent_public_view_only(self):
        b = rg.sg.board(6, [(1,2), (1,3), (2,4), (3,4), (3,5), (4,6)])
        for other in (2,3,4,5,6):
            view = rg.duel.observe(b, (3,1,2,1), other, 6)
            for draw in (0., .49, .99):
                self.assertEqual(rg.policy(rg.CENTER).choose(b, view, draw),
                                 rg.FIXED[rg.BASE].choose(b, view, draw))
        with self.assertRaises(ValueError):
            rg.policy([True]*7)

    def test_paired_blocks_foe_and_family_guards(self):
        positive = rg.assess(sample(lambda fam,i,f,r: int(fam == 'two_cycles')))
        self.assertTrue(positive['promote'])
        self.assertEqual(positive['interval'], [.5, .5])
        self.assertEqual(positive['history_vs_fixed'][rg.BASE]['intercept/1']['changed'], 128)
        for data in [sample(lambda fam,i,f,r: -int(r == 0) if f == rg.PAST else 1),
                     sample(lambda fam,i,f,r: 1 if fam == 'two_cycles' else -int(r == 0))]:
            d = rg.assess(data)
            self.assertGreater(d['interval'][0], 0)
            self.assertFalse(d['promote'])
        sparse = rg.assess(sample(lambda fam,i,f,r: int(i == 0 and fam == 'two_cycles')))
        self.assertEqual(sparse['interval'][0], 0)
        self.assertFalse(sparse['promote'])
        data = sample(lambda *args: 1)
        data[0]['games'][rg.PAST].pop()
        with self.assertRaises(ValueError):
            rg.assess(data)

    def test_wrong_seat_or_damaged_lineage_cannot_replace_parent(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            key = rg.store(root, rg.record(rg.BASE))
            rg.install(root, key)
            with self.assertRaises(ValueError):
                rg.install(root, rg.store(root, rg.record(rg.FOES[0])))
            records = root/'training.jsonl'
            records.write_bytes(rg.encode(dict(net=1, changed=1, weights=rg.CENTER))*21)
            candidate = rg.store(root, rg.candidate(root))
            self.assertEqual(rg.load(root, candidate).version, rg.CHILD)
            records.write_bytes(records.read_bytes().replace(b'"net":1', b'"net":0'))
            with self.assertRaises(ValueError):
                rg.install(root, candidate)
            self.assertEqual((root/'current').read_text().strip(), key)
            (root/'trial7.json').write_bytes(b'{}')
            with self.assertRaises(ValueError):
                rg.historical(root)

    def test_replay_failure_never_unblinds(self):
        def batch(folder, *_):
            base = rg.store(folder, rg.record(rg.BASE))
            rg.install(folder, base)
            (folder/'trace').write_text(folder.name)
            return {rg.BASE: base}
        with TemporaryDirectory() as tmp, patch.object(rg, 'inputs', return_value=({}, [])), \
                patch.object(rg, 'batch', side_effect=batch), patch.object(rg, 'assess', side_effect=AssertionError):
            root = Path(tmp)/'experiment'
            with self.assertRaisesRegex(ValueError, 'Reproduction'):
                rg.run(None, None, None, root)
            self.assertEqual(rg.load(root, (root/'current').read_text().strip()).version, rg.BASE)
            self.assertFalse((root/'decision.json').exists())
