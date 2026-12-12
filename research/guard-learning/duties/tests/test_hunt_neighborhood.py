from copy import deepcopy
from unittest import TestCase

from patrol import hunt_neighborhood as hunt


class HuntOpeningTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = hunt.replay()

    def test_primary_endpoint_is_independent_of_room_sharing(self):
        self.assertEqual(len(self.rows),48)
        hand = [r for r in self.rows if r["arm"]=="patrol"]
        self.assertEqual(hunt.summary(hand)["winsWithoutSharedRoom"],4)
        self.assertEqual([r["seed"] for r in hand if not r["win"]],[17157,17165])
        self.assertEqual(hunt.summary(hand)["lossesAtUnvisitedNeighbor"],2)
        early = next(r for r in self.rows if r["arm"]=="wing" and r["seed"]==17157)
        self.assertTrue(early["moved"] and early["win"])
        self.assertNotIn(early["initial"],early["visited"])

    def test_three_versions_at_shared_start(self):
        examples = [r for r in self.rows if r["seed"]==17165]
        self.assertEqual(len(examples),3)
        for r in examples:
            self.assertEqual(r["neighbors"],[71,144,371])
            self.assertEqual(r["first"],[71])
            self.assertEqual(set(r["visited"]),{71})
            self.assertFalse(r["moved"] or r["win"])
            self.assertEqual(r["ticks"],5400)

    def test_corrupt_timestamp_or_mismatched_final_hull(self):
        nodes = {1:(11,None,[2]),2:(12,None,[1])}
        row = dict(fixture=dict(home=11,target=12,hunters=1),hunters=[1],entrant=2,
                   movement=[[0,11,12],[30,12,12]],ticks=30,seed=1,arm="patrol",
                   at90=dict(ticks=30,win=True,final={"1":dict(hull=12),"2":dict(hull=12)}))
        self.assertEqual(hunt.opening(row,nodes)["shared"],30)
        for bad in ([0,12,12],[30,11,12],[60,12,12]):
            r = deepcopy(row)
            r["movement"][-1] = bad
            with self.assertRaises(ValueError):
                hunt.opening(r,nodes)


class AdjacentTests(TestCase):
    def test_adjacent_gain_trades_away_general_discovery(self):
        from patrol import adjacent
        rows = adjacent.verified()
        self.assertEqual([r["n"] for r in rows],[139,139,81,81])
        for r in rows:
            self.assertGreater(r["adjacent"][2]-r["adjacent"][1],.03)
            self.assertLess(r["original"][2],r["original"][1])
            self.assertFalse(r["passed"])

    def test_each_graph_and_its_optimum_must_be_paired(self):
        import json
        from patrol import adjacent
        data = list(map(json.loads,adjacent.FILE.read_bytes().splitlines()))
        with self.assertRaisesRegex(ValueError,"Missing"):
            adjacent.screen(data[1:])
        with self.assertRaisesRegex(ValueError,"Unmatched"):
            adjacent.screen(data+[data[0]])
        first = data[0]["starts"][0]["original"]
        first[2] = first[3]+.001
        with self.assertRaisesRegex(ValueError,"Impossible"):
            adjacent.screen(data)
