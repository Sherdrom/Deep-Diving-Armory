"""Synthetic outcome grids only."""
from unittest import TestCase
from harness import discrimination as h


def scores():
    return {f'61006/{i}':{m:{k:0 for k in h.SEATS} for m in h.DEV} for i in range(32)}


class DiscriminationTests(TestCase):
    def test_either_baseline_already_separates(self):
        x,y = dict(A=1,B=-1,H=0),dict(A=1,B=-1,H=1)
        self.assertEqual(h.hits(x,y,['H']),dict(blind=1,H=1))
        for k in 'AB':
            self.assertEqual(h.hits(x,dict(y,**{k:0}),['H']),dict(blind=0,H=0))

    def test_fixed_denominator_and_earliest_tie(self):
        grid = scores()
        for g in grid.values():
            g['current']['A'] = 1
            for k in h.POOL[1:3]:
                g['avoid'][k] = 1
        result = h.choose(grid)
        self.assertEqual(result['chosen'],h.POOL[1])
        self.assertEqual(result['counts']['n'],192)
        self.assertEqual(result['counts']['blind'],96)
        self.assertEqual(result['counts'][h.POOL[1]],64)

    def test_tie_with_h_stops(self):
        grid = scores()
        for g in grid.values():
            g['direct']['H'] = g['direct'][h.POOL[2]] = 1
        self.assertIsNone(h.choose(grid)['chosen'])

    def test_weak_high_d_cannot_win(self):
        grid = scores()
        for g in grid.values():
            g['avoid'][h.POOL[1]] = -1
        result = h.choose(grid)
        self.assertEqual(result['counts'][h.POOL[1]],96)
        self.assertFalse(result['scores'][h.POOL[1]]['eligible'])
        self.assertIsNone(result['chosen'])

    def test_no_test_cells_or_incomplete_slots(self):
        grid = scores()
        grid['61006/0']['W59001'] = grid['61006/0'].pop('avoid')
        with self.assertRaises(ValueError):
            h.choose(grid)
        row = dict(stream='u',runner='m',seat='A',game=[1,[]])
        for rows in ([row],[row,row],[dict(row,seat='H')]):
            with self.assertRaises(ValueError):
                h.score_grid(rows,['u'],['m'],['A','B'])

    def test_content_ignores_receipt(self):
        a = dict(rules='room-duel/1',weights=[1]*7,source='original')
        b = dict(a,weights=[1.0]*7,source='another')
        self.assertEqual(h.content(h.RUN,a),h.content(h.RUN,b))
        self.assertNotEqual(h.content(h.RUN,a),h.content(h.SEEK,b))

    def test_same_seed_pairs_only_and_graph_bootstrap(self):
        plan = dict(graphs=[dict(name=str(i),family=h.a.sg.FAMILIES[i//16]) for i in range(32)],
                    streams=[[f'{i}/{j}' for j in range(2)] for i in range(32)],bootstrap=61025)
        rows = [dict(stream=stream,runner=m,seat=k,game=[int(k=='C' and m[0]=='W'),[]])
                for two in plan['streams'] for stream in two for m in h.TEST for k in h.FINAL]
        result = h.assess(rows,plan)
        group = result['groups']['total']
        self.assertEqual((group['n'],group['C_only'],group['graphs_C_only']),(768,512,32))
        self.assertEqual(result['interval'],[2/3,2/3])
        self.assertTrue(result['supported'])
