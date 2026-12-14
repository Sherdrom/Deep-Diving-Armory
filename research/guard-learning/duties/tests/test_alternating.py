"""Isolated snapshots and artificial results. No rolled games."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from harness import alternating as a


class Alternation(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        origin = self.root/'0'
        r = origin/'runners'
        r.mkdir(parents=True)
        self.parent = a.rg.store(r, a.rg.record(a.rg.BASE))
        (r/'training.jsonl').write_bytes(a.encode(dict(net=0, changed=1, weights=a.rg.CENTER))*21)
        self.active = a.rg.store(r, a.rg.candidate(r))
        a.commit(self.root, 0, dict(step=0, files=a.hashes(origin), fixed=['scan','direct'],
                                  imported=dict(runners=self.active, seekers='seeker')))
        self.step1 = self.root/'1'
        self.step1.mkdir()

    def finish(self, promoted):
        before = a.restore(self.root, 0)
        candidate = report = None
        if promoted is not None:
            info = dict(side='runners', step=1, incumbent=self.active)
            (self.step1/'input.json').write_bytes(a.encode(info))
            runner, model = a.version(self.root, 'runners', self.active)
            dev = dict.fromkeys(a.duel.MAPS, [None]*32)
            with patch.object(a.duel.Board, 'load'), patch.object(a, 'simulate',
                    side_effect=lambda n,b,s,p,f,u: (0, [(1,2), (3,4 if p is runner else 5)])):
                candidate = a.train(self.step1, dev, info, runner, model, [None, None])
            report = dict(gates=dict(interval=promoted, families=True, opponents=True, success=True))
        a.commit(self.root, 1, dict(step=1, previous=before, incumbent=self.active, files=a.hashes(self.step1),
                                   candidate=candidate, report=report, promote=bool(promoted)))
        return candidate

    def next_opponents(self):
        row = a.roster(self.root, 2, a.restore(self.root, 1))
        return row['active'], row['history']

    def test_promotion_resolves_new_hash_and_real_parent_with_same_version_label(self):
        new = self.finish(True)
        self.assertNotEqual(new, self.active)
        self.assertEqual(self.next_opponents(), (new, self.active))
        for key in self.next_opponents():
            self.assertEqual(a.version(self.root, 'runners', key)[0].version, a.rg.CHILD)

    def test_rejection_never_trains_against_rejected_challenger(self):
        loser = self.finish(False)
        self.assertNotIn(loser, self.next_opponents())
        self.assertEqual(self.next_opponents(), (self.active, self.parent))

    def test_no_candidate_preserves_both_generations(self):
        self.finish(None)
        self.assertEqual(self.next_opponents(), (self.active, self.parent))

    def test_bad_pointer_or_missing_decision_cannot_start_second_batch(self):
        self.finish(False)
        path = self.root/'current.json'
        raw, data = path.read_bytes(), a.read(path)
        data['pointers']['runners'] = self.parent
        with patch.object(a, 'batch') as batch:
            path.write_bytes(a.encode(data))
            with self.assertRaises(ValueError):
                a.step(self.root, None, 2)
            path.write_bytes(raw)
            (self.step1/'decision.json').rename(self.step1/'missing')
            with self.assertRaises(FileNotFoundError):
                a.step(self.root, None, 2)
            batch.assert_not_called()
            self.assertFalse((self.root/'2').exists())

    def test_corrupt_training_record_stops_handoff(self):
        self.finish(True)
        (self.step1/'training.jsonl').write_bytes(b'bad')
        with self.assertRaises(ValueError):
            self.next_opponents()

    def test_success_veto_even_when_escapes_turn_into_draws(self):
        rows = [dict(graph=f'r46/2/{f}/{n}', games={role: [[[x, []], [0, []]] for x in (1,-1,-1,-1)]
                for role in a.ROLES}) for f in a.sg.FAMILIES for n in range(32,48)]
        report = a.assess(rows, 2)
        self.assertEqual(report['decisive'], ['success'])
        self.assertEqual(report['scores']['total']['success_delta'], -.25)
        self.assertEqual(report['interval'], [.5, .5])
