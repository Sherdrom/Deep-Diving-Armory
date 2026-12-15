"""Small offline guards for the conditioning and binding rules."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import diagnose as d


class TestConditional(unittest.TestCase):
    def test_separate_interventions(self):
        x, adj, s, e, h = [d.torch.ones(shape, dtype=d.torch.float64) for shape in
                           [(1, 3, 14), (1, 3, 3), (1, 16), (1, 6), (1, 64)]]
        x[:, :, 2] = x[:, :, 4] = 0.3
        args = x, adj, s, e, h
        before = [v.clone() for v in args]
        variants = dict(d.variants(*args))
        self.assertEqual(set(variants), set(d.PROBES))
        self.assertTrue(all(v.equal(w) for v, w in zip(args, before)))
        for name, altered in variants.items():
            self.assertIs(altered[1], adj)
            changes = [int((a != b).sum()) for a, b in zip(altered, args)]
            self.assertEqual(changes, dict(history=[0,0,0,0,64], claim=[6,0,0,1,0],
                received_visit=[6,0,0,0,0], clue=[3,0,5,0,0], path=[0,0,2,0,0],
                progress=[0,0,2,0,0])[name])
        self.assertEqual(list(d.variants(*(v*0 for v in args))), [])

    def test_named_mask_and_score(self):
        # Keep is a node index. 77 is masked as a new target, 42 is still selectable.
        ob = dict(ids=[77, 91, 42], at=1, origin=91, links=[[1],[0,2],[1]],
                  dest=0, canKeep=True, legal=[77,42], mask=[False, True],
                  x=[[0]*14]*3, scene=[0]*16, extra=[0]*6, before=[0]*64)
        scores = d.tensor([1,99,1])
        net = Mock(return_value=Mock(scores=scores, hidden=d.tensor([0]*64),
                                    fused=d.tensor([0]*64), value=d.tensor(0)))
        p = dict(choice="keep", source="graph", goal=77, viaRank=False, index=None,
                 scores=[1,1], mask=ob["mask"], keepScore=1, legal=ob["legal"],
                 after=[0]*64, fused=[0]*64, value=0)
        turn = d.replay(net, ob, p, {})
        self.assertEqual((turn.node, turn.eligible), (0, [0,2]))
        for patch in (dict(goal=42), dict(scores=[1,2]), dict(legal=[42,77]),
                      dict(after=[1]*64), dict(fused=[1]*64), dict(mask=[True, True])):
            with self.assertRaises(ValueError):
                d.replay(net, ob, dict(p, **patch), {})
        turn.eligible = [0]
        turn.args = (*turn.args[:-1], d.tensor([1]*64))
        self.assertEqual(d.probe_turn(None, None, turn), ({}, []))

    def test_ineligible_query_is_not_a_negative_vote(self):
        r = dict(schema="intent-modules/1", game="u", seat="h0", actor=11, ordinal=1,
                 mode="active", module="state", kind="query",
                 data=dict(reason="inside", requested=False, local=None, score=None))
        args = None, {}, [r], "u", {"h0": 11}, "active"
        self.assertEqual(d.bind_heads(*args), 0)
        r["data"]["score"] = -1
        with self.assertRaisesRegex(ValueError, "ineligible"):
            d.bind_heads(*args)

    def test_repeated_queries_have_one_anchor(self):
        row = dict(options=3, tests={}, error=0, legalG2=d.Counter(state=2),
                   suggestions=[dict(head="state", before=False, after=True)]*2)
        result = d.summarize([row])["g2"]
        self.assertEqual(result["state"], dict(legal=2, eligible=2, flips=2,
                                               proposals=1, changedProposals=1))
        self.assertEqual(result["interaction"]["eligible"], 0)


if __name__ == "__main__":
    unittest.main()
