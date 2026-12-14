"""Small synthetic checks, no simulated games or new maps."""
import unittest
from unittest.mock import patch

from harness import distribution as d


class Distribution(unittest.TestCase):
    def test_ties(self):
        def winner(*scores):
            return d.choose([dict(after=dict(net=s)) for s in scores])
        self.assertEqual(winner(1,1,-1,1), 0)
        self.assertEqual(winner(-1,1,1,0), 1)

    def test_aliases_and_stop(self):
        roles = {s:{r:s+r for r in d.a.ROLES} for s in d.a.SIDES}
        picks = {s:dict.fromkeys(d.LABELS,s+'active') for s in d.a.SIDES}
        self.assertFalse(d.needs_test(picks))
        self.assertEqual(len(d.grid(roles,picks)['pairs']), 5)
        picks[d.l.RUN]['A'] = 'other'
        grid = d.grid(roles,picks)
        self.assertTrue(d.needs_test(picks))
        self.assertEqual(len(grid['pairs']), 8)
        self.assertEqual(grid['refs'][d.l.RUN]['active']['B'], grid['refs'][d.l.SEEK]['active']['A'])
        self.assertNotIn(['other','other'],grid['pairs'])

    def test_retire_only_consumed(self):
        def graphs(tag):
            return [dict(family=d.a.sg.FAMILIES[i//16], name=tag+str(i), signature=tag+str(i))
                    for i in range(32)]
        h = lambda x:d.digest(d.encode(x))
        with patch.object(d.a.prev,'invariant',lambda g:g['signature']):
            plan = dict(train=graphs('t'), test=graphs('e'), prior=h({}))
            first = d.l.extend({},plan['train'])
            full = d.l.extend(first,plan['test'])
            plan.update(train_ledger=h(first),test_ledger=h(full))
            self.assertEqual(d.reserve(plan,{},False), first)
            self.assertEqual(d.reserve(plan,{},True), full)
            plan['test'][0]['signature'] = 't0'
            with self.assertRaises(ValueError):
                d.reserve(plan,{},False)

    def assess(self, runner, seeker):
        refs, games = {}, []
        for side,values in zip(d.a.SIDES,(runner,seeker)):
            slots = {}
            for i,label in enumerate(d.LABELS):
                slots[label] = len(games)
                move = [1,1]
                move[int(side==d.l.RUN)] += i
                games.append((values[i]*(-1 if side==d.l.RUN else 1), [[1,1],move]))
            refs[side] = dict.fromkeys(d.a.ROLES, slots)
        return d.assess(dict(refs=refs), [dict(family=f, games=games) for f in d.a.sg.FAMILIES for _ in range(32)])

    def test_paired_weights_and_strict_gates(self):
        up, flat = (0,0,1), (0,0,0)
        improvement = self.assess(up,flat)
        self.assertTrue(improvement['recommend'])
        self.assertEqual(improvement['interval'], [0.5,0.5])
        self.assertFalse(self.assess(flat,flat)['gates']['interval'])
        self.assertFalse(self.assess((1,0,1),flat)['recommend'])

    def test_no_compensation_across_seats(self):
        result = self.assess((0,1,0),(0,-1,1))
        self.assertTrue(result['gates']['interval'])
        self.assertFalse(result['gates']['runners_success'])
        self.assertFalse(result['recommend'])
