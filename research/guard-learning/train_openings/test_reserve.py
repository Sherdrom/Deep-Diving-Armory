"""Static in-memory contract tests. No launches or file mutations."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reserve as r
import verify as v


class Cases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.meta = r.registry()
        cls.c1 = json.loads((r.HERE/'c1.json').read_bytes())

    def test_two_readers(self):
        docs = r.generate()
        independently = v.verify()
        for k in ('c1', 'c2'):
            rows = docs[k+'.json']['openings']
            self.assertEqual(independently['pairs'][k], [x['seed'] for x in rows])
            self.assertEqual([x['fixture']['hops'] for x in rows], [2, 1])
            self.assertEqual(len({x['fixture'][p] for p in ('home', 'target') for x in rows}), 4)
        self.assertFalse(independently['launchAuthorized'])

    def test_non_train_maps_and_profiles(self):
        for layout in [r.SEEN, r.SEEN+'1', r.geom.C+'3', r.geom.C+'4', 'deep_frozen_armory']:
            bad = deepcopy(self.c1)
            bad['openings'][0]['fixture']['layout'] = layout
            with self.assertRaisesRegex(ValueError, 'layout'):
                v.compare(bad, self.c1)
        for key, value in [('side', 1), ('hunters', 1), ('hunterKit', 1), ('entrantKit', 0),
                           ('home', 62), ('target', 62), ('hops', True)]:
            bad = deepcopy(self.c1)
            bad['openings'][1]['fixture'][key] = value
            with self.assertRaisesRegex(ValueError, 'fixture'):
                v.compare(bad, self.c1)

    def test_identifier_drift(self):
        for key, value, reason in [('schema', 'native-eval-openings/1', 'schema'),
                                   ('set', 'n8trainc2', 'set'), ('openings', [], 'length'),
                                   ('openings', self.c1['openings'][::-1], 'order')]:
            with self.assertRaisesRegex(ValueError, reason):
                v.compare(dict(self.c1, **{key:value}), self.c1)
        for key, value in [('seed', 27255), ('seed', 210058), ('sub', '0'*64)]:
            bad = deepcopy(self.c1)
            bad['openings'][0][key] = value
            with self.assertRaisesRegex(ValueError, key):
                v.compare(bad, self.c1)

    def test_reservations_mirror_and_reverse(self):
        busy, veto = r.exclusions(self.meta)
        self.assertTrue({27255, 27262, 111463, 111783, 210058, 211450} <= busy)
        self.assertEqual((busy, veto), v.history(self.meta))
        a, b = (15, 30, 300, 200), (22, 20, 480, 205)
        mirror = lambda x: (-x[0]-x[2]+7, x[1]+9, x[2], x[3])
        self.assertEqual(r.geom.shape(a, b), r.geom.shape(mirror(b), mirror(a)))

    def test_no_padding_or_fallback(self):
        def row(i, j, d, g):
            return (1, dict(home=i, target=j, hops=d), g)
        for other in [row(2, 3, 1, 'b'), row(3, 4, 1, 'a'), row(3, 4, 2, 'b')]:
            self.assertEqual(r.choose([row(1, 2, 2, 'a'), other]), [])
        graph = r.Layout(self.meta, v.C2)
        self.assertFalse(graph.compatible(302, 123, 2))
        self.assertFalse(graph.compatible(302, 302, 1))
        self.assertFalse(graph.compatible(302, 135, 1))

    def test_six_hop_cut(self):
        g = {i:{j for j in range(10) if abs(i-j) == 1} for i in range(10)}
        stats, counts = r.graph_stats(g)
        self.assertEqual((counts[0], counts[1], stats['kMax']), (6, 7, 9))


if __name__ == '__main__':
    unittest.main()
