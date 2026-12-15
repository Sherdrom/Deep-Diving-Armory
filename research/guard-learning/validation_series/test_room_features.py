"""Pure hand-built graphs and optional signed development archives."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from room_features import Layout, collisions, local_trace, report

BANK = '--bank' in sys.argv
if BANK:
    sys.argv.remove('--bank')


class GraphInputs(unittest.TestCase):
    def test_reach_and_degree(self):
        graph = Layout(dict(ids=[11,22,34,40], links=[[1],[0,2],[1],[]]))
        reach = graph.column(11, [22,34], [[1,1,1,1,1,.4],[1,1,1,.5,1,.2]])
        self.assertEqual(reach, [2/3, .5])
        self.assertEqual(graph.reach[0], graph.reach[2])
        self.assertEqual(graph.reach[3], 0)

    def test_cutoff_and_relabeled_graph(self):
        path = [[j for j in range(8) if abs(i-j)==1] for i in range(8)]
        ring = dict(ids=list(range(8)), links=path)
        g = Layout(ring)
        self.assertEqual(g.reach[0], (60+30+20+15+12+10)/420)
        self.assertNotIn(7, g.hops[0])
        perm = [2,3,5,7,1,0,4,6]
        changed = [sorted(perm.index(j) for j in path[i]) for i in perm]
        variant = Layout(dict(ids=list(range(100,108)), links=changed))
        self.assertEqual(variant.reach, [g.reach[i] for i in perm])

    def test_reject_invalid_graph(self):
        for ids, links in [([1,1], [[1],[0]]), ([1,2], [[1],[]]), ([1,2], [[0,1],[0]]),
                           ([1,2], [[True],[0]]), ([1,2], [[1,1],[0]]), ([1,2], [[1],[2]])]:
            with self.subTest(ids=ids, links=links), self.assertRaises(ValueError):
                Layout(dict(ids=ids, links=links))

    def test_reject_inconsistent_candidates(self):
        g = Layout(dict(ids=[2,3,4],links=[[1,2],[0],[0]]))
        row = [1,1,1,1,1,.2]
        for ids, rows in [([3,4],[row]), ([3],[row]), ([4,3],[row,row]),
                          ([3,4],[row,[1,1,1,.5,1,.2]]), ([3,4],[row,row[:-1]+[.4]])]:
            with self.assertRaises(ValueError):
                g.column(2, ids, rows)

    def test_received_only(self):
        ctx = dict(game='g',seat='h1',seq=2,frame=7,legal=[1,2,3])
        p = dict(actor='h1',episode='g',seq=1,start=1,end=7,origin=1,target=3)
        self.assertEqual(local_trace(ctx,p),[1,0,2])
        self.assertEqual(local_trace(dict(ctx,seq=1),None), [0]*3)
        for bad in [None,dict(p,actor='h0'),dict(p,episode='f'),dict(p,seq=2),dict(p,end=8)]:
            with self.assertRaises(ValueError):
                local_trace(ctx, bad)

    def test_pair_counts(self):
        self.assertEqual(collisions([[1],[2],[1],[1],[2],[5]],5),
                         dict(withDuplicates=1,distinct=3,tiedPairs=4,chosenTied=0))
        self.assertEqual(collisions([[1],[1]],0)['chosenTied'], 1)
        with self.assertRaises(ValueError):
            collisions([[1]],-1)

    @unittest.skipUnless(BANK, 'requires the local archive library')
    def test_bank(self):
        r = report()
        self.assertEqual((r['requests'],r['candidates']),(624,21233))
        self.assertEqual(r['extra'],'43571f607373dd7ccd8c2bd13d6fc118100e22b6712a4c24164b0618395c8cd4')
        for name, p, c in [('six',10302,181),('previous',10093,174),('reach6',535,7),('both',529,7)]:
            self.assertEqual((r['groups'][name]['tiedPairs'],r['groups'][name]['chosenTied']), (p,c))


if __name__ == '__main__':
    unittest.main()
