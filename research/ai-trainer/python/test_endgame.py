import unittest
from types import SimpleNamespace

import numpy as np
import torch

from combat_intent import Intent, INITIAL, config
from endgame_plan import scoring
from endgame_report import measure, paired, passed
from endgame_rollout import eligible, fresh, probabilities, returns, World
from endgame_train import choose, CombatCritic, mixture, optimize


class EndgameTests(unittest.TestCase):
    def test_mask_before_proposal(self):
        intent = Intent(10, config('learned', INITIAL, 8))
        intent.age[:] = [0, 1, 7, 8, 0, 0, 0, 0, 0, 0]
        mask = np.ones((10, 6), bool)
        mask[4, 1:] = False
        expected = [True, False, False, True, False] + [False]*5
        self.assertEqual(fresh(intent, mask, np.array([True, False])).tolist(), expected)
        # Even a special action or a successful early break inside the window
        # cannot add a sample retrospectively.
        for proposal in range(6):
            i = Intent(10, config('learned', INITIAL, 8))
            i.age[:] = intent.age
            i.target[:] = 0
            i.previous[:] = 0
            action = i.apply(np.full(10, proposal), np.ones((10, 18)), mask, np.zeros(10),
                             np.ones(10, bool), np.arange(10), 20)
            np.testing.assert_array_equal(action[expected], proposal)

    def test_categorical_temperature_floor_and_mask(self):
        logits = torch.tensor([[.35, .0, -200., 1000., 1., 1.]], requires_grad=True)
        legal = torch.tensor([[1,1,1,0,0,0]], dtype=torch.bool)
        p = probabilities(logits, legal)
        ref = np.exp([0., -1., -20., -np.inf, -np.inf, -np.inf])
        np.testing.assert_allclose(p.detach().numpy()[0], ref/ref.sum(), rtol=1e-6)
        p[0, 1].log().backward()
        self.assertTrue(logits.grad[0, 1] > 0)
        self.assertTrue(torch.all(logits.grad[0, 2:] == 0))

    def test_only_live_contact_with_both_sides(self):
        counts = np.array([[1, 2, 5, 3, 0, 1, 2], [2, 5, 2, 3, 1, 2, 4]])
        live = np.array([True]*6+[False])
        self.assertEqual(eligible(live, np.array([1]*5+[-1,1]), counts).tolist(),
                         [True, True, True, False, False, False, False])

    def test_fork_leader_views_and_rng(self):
        env = SimpleNamespace(**{k: np.zeros((2, 3, 5)) for k in
                                 ('personal_clue','heard_at','cue_since','cue_confirmed')})
        w = World(env, [], None, np.random.default_rng(42), np.ones(3), np.arange(3))
        v = w.snapshot()
        self.assertEqual(v.rng.random(), w.rng.random())
        v.low[0] = 0
        self.assertEqual(w.low[0], 1)
        for alias, base in [('clue','personal_clue'),('clue_at','heard_at'),
                            ('clue_since','cue_since'),('confirmed','cue_confirmed')]:
            getattr(v.env, alias)[0, 0] = 2
            self.assertEqual(getattr(v.env, base)[0, 0, 0], 2)
            self.assertEqual(getattr(env, base)[0, 0, 0], 0)

    def test_all_suffix_return_ranges_separate(self):
        ordered = [returns(k, np.array([0., 1.]), np.array([[1.,0.],[0.,1.]]), np.array([120.,0.]))
                   for k in (-1, 0, 1)]
        self.assertLess(ordered[0].max(), ordered[1].min())
        self.assertLess(ordered[1].max(), ordered[2].min())

    def test_independent_critic_and_balanced_groups(self):
        ctx = torch.zeros((8, 8))
        ctx[4:, -1] = 1
        w, sizes = mixture(ctx, torch.tensor([0,1,1,1,0,0,0,1]))
        self.assertAlmostEqual(float(w.sum()), 1)
        self.assertEqual(sizes['defenseFork'], 3)
        self.assertEqual(float(w[0]), .25)
        self.assertEqual(float(w[-1]), .25)
        net = CombatCritic()
        x = torch.randn(8, 58)
        v = net(x)
        self.assertTrue(torch.all(v == 0))
        (v - 1).square().mean().backward()
        self.assertGreater(abs(float(net.mlp[-1].bias.grad)), 0.)

    def test_advantage_changes_actor_direction(self):
        h = torch.ones((4, 32))
        legal = torch.ones((4,6), dtype=torch.bool)
        for sign in (-1., 1.):
            head = torch.nn.Linear(32,6)
            torch.nn.init.zeros_(head.weight)
            torch.nn.init.zeros_(head.bias)
            old = probabilities(head(h), legal).detach()
            optimize(head, torch.optim.Adam(head.parameters(), lr=.001), h, legal,
                     torch.zeros(4, dtype=torch.long), old, old, torch.ones(4).double()/4,
                     torch.full((4,), sign).double())
            self.assertGreater(float(head.bias[0].detach()) * sign, 0)

    def test_selection_and_threshold(self):
        scores = {k:dict(wins=w, timeouts=t) for k,w,t in [(0,10,20),(4,9,1),(8,11,18),(12,11,18)]}
        self.assertEqual(choose(scores), 8)
        base = dict(wins=800, timeouts=900, games=2304)
        self.assertFalse(passed(base, dict(base, timeouts=785)))
        self.assertTrue(passed(base, dict(base, timeouts=784)))
        self.assertFalse(passed(base, dict(base, wins=799, timeouts=784)))

    def test_all_timeout_classes_and_pairing(self):
        self.assertEqual(len({seed for b,m,seed in scoring()}), 48)
        games = [dict(game=i, outcome=0, seconds=120, sight=None if i < 8 else 7,
                      alive0=5, alive1=2 if i >= 16 else 3) for i in range(24)]
        totals = measure(dict(games=games, side=0, stats=dict(choices=0)))
        np.testing.assert_equal(totals, [0,0,24,2880,8,8,8])
        rows = {(0,'map',j,s,a):totals for j in range(8) for s in (0,1) for a in ('baseline','candidate')}
        result = paired(rows, [((0,'map'),list(range(8)))], [0,1], dict(bootstrapSeed=1,replicates=100))
        self.assertEqual(result['ci95']['timeouts'], [0.,0.])
        self.assertEqual(result['baseline']['games'], 384)
        games[0]['seconds'] = 119
        with self.assertRaises(ValueError):
            measure(dict(games=games, side=0, stats=dict(choices=0)))

    def test_equal_logit_gradients(self):
        raw = torch.zeros((1, 6), dtype=torch.double, requires_grad=True)
        p = probabilities(raw, torch.ones_like(raw, dtype=torch.bool))
        p[0, 0].log().backward()
        expected = torch.tensor([[5.] + [-1.]*5], dtype=torch.double) / (6*.35)
        torch.testing.assert_close(raw.grad, expected)

    def test_transition_pairs_by_lane_and_side(self):
        from endgame_audit import transition_table
        def row(role, arm, outcomes):
            return dict(layout='m', seed=1, mode=arm, side=role,
                        games=[dict(game=i, outcome=k) for i, k in enumerate(outcomes)])
        rows = [row(0,'baseline',[1,0]), row(1,'candidate',[0,1]),
                row(0,'candidate',[-1,1]), row(1,'baseline',[-1,0])]
        rows[2]['games'].reverse()
        table = transition_table(rows)
        self.assertEqual(table['both'], [[0,1,0],[0,0,1],[2,0,0]])
        self.assertEqual(table['defense'][0][1], 1)
        with self.assertRaises(ValueError):
            transition_table(rows + rows)
