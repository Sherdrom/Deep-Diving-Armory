"""Synthetic score blocks and ephemeral registries only. No training or map games."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from harness import duel_generation as gen


def scores(change=lambda m, g, s, r: 1):
    return {name: [[[(0, change(m, g, s, r)) for r in range(4)] for s in range(3)]
                   for g in range(16)] for m, name in enumerate(gen.duel.MAPS)}


class Generation(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.parent = gen.freeze(self.root)
        gen.install(self.root, self.parent)
        self.child = gen.freeze(self.root, self.parent, [2, 1, 3, 4, 1, 0, 2], gen.digest(b'fixture'))
        self.pointer = self.root / 'current'

    def decide(self, data):
        return gen.decide(self.root, self.parent, self.child, data)

    def test_promote_reload_then_restore_prior_version(self):
        result = self.decide(scores())
        self.assertEqual(result['interval'], [1, 1])
        self.assertEqual(result['total']['candidate']['wins'], 384)
        self.assertEqual(result['total']['incumbent']['draws'], 384)
        self.assertEqual(self.pointer.read_text().strip(), self.child)
        self.assertEqual(gen.load(self.root, self.child).version, 'linear/1')
        gen.install(self.root, self.parent)
        self.assertEqual(gen.load(self.root, self.pointer.read_text().strip()).version, 'intercept/1')
        self.assertTrue((self.root/self.child).is_file())

    def test_blocks_stay_paired_and_maps_stay_stratified(self):
        fixed = gen.summary(scores(lambda m,g,s,r: m))
        self.assertEqual(fixed['interval'], [.5, .5])
        self.assertTrue(fixed['promote'])
        sparse = self.decide(scores(lambda m,g,s,r: int(m == 0 and g == 0)))
        self.assertEqual(sparse['interval'][0], 0)
        self.assertGreater(sparse['total']['delta'], 0)
        self.assertFalse(sparse['promote'])
        self.assertEqual(self.pointer.read_text().strip(), self.parent)

    def test_negative_map_and_style_veto_positive_lower_bound(self):
        for data in (scores(lambda m,g,s,r: 1 if m else -int(r == 0)),
                     scores(lambda m,g,s,r: 1 if s else -int(r == 0))):
            result = self.decide(data)
            self.assertGreater(result['interval'][0], 0)
            self.assertFalse(result['promote'])
            self.assertEqual(self.pointer.read_text().strip(), self.parent)

    def test_damaged_candidate_does_not_replace_incumbent(self):
        path = self.root/self.child
        data = json.loads(path.read_bytes())
        data['weights'][0] += 1
        path.write_bytes(gen.encode(data))
        with self.assertRaisesRegex(ValueError, 'integrity'):
            self.decide(scores())
        self.assertEqual(self.pointer.read_text().strip(), self.parent)
        self.assertFalse((self.root/'decision.json').exists())

    def test_malformed_scores_or_changed_input_fail_closed(self):
        missing = scores()
        missing[gen.duel.MAPS[0]][0][1].pop()
        for data in (missing, scores(lambda *args: True)):
            with self.assertRaises(ValueError):
                self.decide(data)
        with self.assertRaisesRegex(ValueError, 'protocol'):
            gen.run(self.pointer, self.root/'output')
        self.assertEqual(self.pointer.read_text().strip(), self.parent)
        self.assertFalse((self.root/'output').exists())

    def test_insufficient_one_map_stops_before_any_games_or_versions(self):
        ledger = self.root/'synthetic'
        ledger.write_bytes(gen.encode(dict.fromkeys(gen.duel.MAPS, {})))
        with patch.object(gen, 'LEDGER', gen.digest(ledger.read_bytes())), \
             patch.object(gen.duel.Board, 'load', return_value=None), \
             patch.object(gen, 'inventory', side_effect=[dict(available=list(range(n))) for n in (15, 100)]), \
             patch.object(gen, 'freeze', side_effect=AssertionError), \
             patch.object(gen.duel, 'play', side_effect=AssertionError):
            out = self.root/'empty'
            self.assertEqual(gen.run(ledger, out), 'insufficient_openings')
            self.assertEqual(list(out.iterdir()), [out/'split.json'])
            split = json.loads((out/'split.json').read_bytes())
            self.assertEqual(split['held'], dict.fromkeys(gen.duel.MAPS, []))
