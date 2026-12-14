"""Synthetic registries and score blocks. No game rollouts."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from harness import seeker_generation as g


class Continuation(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = root = Path(tmp.name)
        parent = g.rg.store(root, g.rg.record(g.rg.BASE))
        (root/'training.jsonl').write_bytes(g.encode(dict(net=1, changed=1, weights=g.rg.CENTER))*21)
        active = g.rg.store(root, g.rg.candidate(root))
        (root/'versions.json').write_bytes(g.encode({g.rg.BASE: parent, g.rg.CHILD: active}))
        (root/'current').write_text(parent+'\n')
        decision = dict(current=active, promote=True, replay=g.sg.fingerprints(root))
        (root/'decision.json').write_bytes(g.encode(decision))
        (root/'current').write_text(active+'\n')
        self.keys = active, parent

    def blocked(self):
        with patch.object(g, 'train') as train, self.assertRaises(ValueError):
            g.batch(None, None, None, self.path)
        train.assert_not_called()

    def test_resolves_lineage_and_blocks_wrong_pointer(self):
        self.assertEqual(g.lineage(self.path), self.keys)
        (self.path/'current').write_text(self.keys[1]+'\n')
        self.blocked()

    def test_missing_parent_proof_or_modified_training_never_falls_back(self):
        original = g.read(self.path/'decision.json')
        original['replay']['current'] = '0'*64
        (self.path/'decision.json').write_bytes(g.encode(original))
        self.blocked()
        original['replay']['current'] = g.digest((self.keys[1]+'\n').encode())
        (self.path/'decision.json').write_bytes(g.encode(original))
        with (self.path/'training.jsonl').open('ab') as f:
            f.write(b' ')
        self.blocked()

    def test_wrong_archive_stops_before_training(self):
        with patch.object(g, 'train') as train, self.assertRaisesRegex(ValueError, 'archive'):
            g.execute(None, self.path/'current', None, self.path)
        train.assert_not_called()

    def test_structure_is_invariant_to_relabeling(self):
        self.assertEqual(g.invariant(dict(n=4, edges=[(1,2),(1,3),(1,4)])),
                         g.invariant(dict(n=4, edges=[(1,3),(2,3),(3,4)])))

    def test_net_and_capture_rate_are_distinct(self):
        result = g.compare([(-1, 0), (-1, 0), (1, 0)])
        self.assertEqual(result['delta'], 1/3)
        self.assertEqual(result['catch_delta'], -1/3)
        self.assertEqual(result['matrix'], [[0,1,0],[0,0,0],[0,2,0]])

    def test_role_veto_and_whole_graph_resampling(self):
        def fixture(score):
            return [dict(graph=f'r45/{fam}/{32+i}', games={
                r: [[[0, [[1, 2], [3, j+5]]], [score(i,j,k), [[1, 2], [4, j+5]]]]
                    for k in range(4)] for j,r in enumerate(g.ROLES)})
                for fam in g.sg.FAMILIES for i in range(16)]
        self.assertTrue(g.assess(fixture(lambda *args: 1))['promote'])
        veto = g.assess(fixture(lambda i,j,k: -int(k == 0) if j == 1 else 1))
        self.assertGreater(veto['interval'][0], 0)
        self.assertFalse(veto['promote'])
        self.assertEqual(veto['parent_to_current']['incumbent']['changed'], 128)
        sparse = g.assess(fixture(lambda i,j,k: int(i == 0)))
        self.assertEqual(sparse['interval'][0], 0)
        self.assertFalse(sparse['promote'])
