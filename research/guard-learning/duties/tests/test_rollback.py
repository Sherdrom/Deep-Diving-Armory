"""Artificial paired outcomes and disposable pointers. No games."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from harness import rollback as r


def rows(outcomes):
    return [dict(graph=f'r47/{f}/{n}', games={k: [[[x, []], [y, []]] for x, y in outcomes]
            for k in r.a.ROLES}) for f in r.a.sg.FAMILIES for n in range(32, 48)]


class Rollback(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.event = dict(side='runners', before=dict(runners='active', seekers='unchanged'), parent='parent')

    def test_success_only_can_trigger_with_better_net(self):
        report = r.assess(rows([(1, 0), (-1, 0), (-1, 0), (-1, 0)]), False)
        self.assertEqual(report['intervals'], dict(net=[.5, .5], success=[-.25, -.25]))
        self.assertEqual(report['triggers'], ['success'])
        self.assertEqual(report['scores']['total']['matrix'], [[0, 0, 96], [0, 0, 288], [0, 0, 0]])

    def test_strict_upper_bound(self):
        self.assertEqual(r.triggers(dict(net=[-.2, 0], success=[-.1, .1])), [])
        report = r.assess(rows([(0, -1)]*4), False)
        self.assertEqual(report['triggers'], ['net'])
        self.assertEqual(report['intervals']['success'], [0, 0])

    def test_bad_pairs_and_wrong_role_for_drill(self):
        with self.assertRaises(ValueError):
            r.assess(rows([(0, 1)]*3), False)
        with self.assertRaises(ValueError):
            r.assess(rows([(0, 1)]*4), True)

    def test_duplicate_and_bad_pointer(self):
        path = self.root/'current.json'
        goal = r.pointer(self.event, dict(report=r.assess(rows([(1, -1)]*4), False)))
        with patch.object(r, 'validate', return_value=(self.event, goal, [])):
            path.write_bytes(b'bad')
            with self.assertRaises(ValueError):
                r.commit(self.root, {}, False)
            self.assertEqual(path.read_bytes(), b'bad')
            path.write_bytes(r.encode(r.pointer(self.event)))
            self.assertTrue(r.commit(self.root, {}, False))
            self.assertEqual(r.read(path)['pointers'], dict(runners='parent', seekers='unchanged'))
            self.assertFalse(r.commit(self.root, {}, False))
            self.assertEqual(r.read(path), goal)

    def test_broken_decision_link_prevents_publication(self):
        old = self.root/'league'
        (old/'0').mkdir(parents=True)
        r.a.commit(old, 0, dict(step=0, files={}, imported=self.event['before']))
        head = r.a.restore(old, 0)
        (old/'1').mkdir()
        head['decision'] = 'broken'
        (old/'1/decision.json').write_bytes(r.encode(dict(step=1, files={}, previous=head)))
        with self.assertRaisesRegex(ValueError, 'Broken decision chain'):
            r.commit(self.root, {}, False)
        self.assertFalse((self.root/'current.json').exists())
        self.assertEqual(r.a.restore(old, 0)['pointers'], self.event['before'])
