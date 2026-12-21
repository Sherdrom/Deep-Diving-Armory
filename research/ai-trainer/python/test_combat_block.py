"""Terminal credit, five-generation isolation and native screening regressions."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import torch

import combat_block as block
import evolve
from selfplay_train import CombatCredit, CombatHead, executable_weapons, ordered_returns, sha256_file


def arena(b=1, horizon=100):
    alive = np.ones((2, b, 2), dtype=bool)
    alive[1, :, 1] = False  # Unequal roster with a padded slot.
    return SimpleNamespace(b=b, n0=2, n1=1, hp=alive.astype(float), max_hp=np.ones_like(alive, float),
                           visual=np.full_like(alive, -1, dtype=int), alive=alive, t=0, horizon=horizon,
                           winner=np.zeros(b, int), live=np.ones(b, bool))


class CreditTests(unittest.TestCase):
    def test_episode_order_with_legacy_farming_early_deaths_and_discount(self):
        raw = torch.tensor([[-99., 300., -300., 100., 5.], [0., -300., 300., 50., 0.]])
        live = torch.tensor([[True] * 5, [False, True, True, True, False]])
        r, stats = ordered_returns(raw, live, torch.tensor([1, 0, 0, -1, 1]), .73)
        self.assertEqual(stats["adjusted"], 4)
        for name in ("return", "discounted"):
            self.assertGreater(stats[name]["win"][0], stats[name]["timeout"][1])
            self.assertGreater(stats[name]["timeout"][0], stats[name]["loss"][1])
        self.assertEqual(r[0, 4], 5.)
        self.assertTrue(torch.all(r[~live] == 0))

    def test_actor_filters_unavailable_weapons_without_modifying_arena(self):
        env = arena(6)
        env.dt = .25
        env.throw_stun, env.knife_at, env.fire_at = [np.zeros_like(env.hp) for _ in range(3)]
        env.stall, env.speed = np.zeros_like(env.hp), np.ones_like(env.hp)
        env.fire = env.breach = env.water = np.zeros((6, 1))
        env.ep = np.arange(6)
        env.last_xy = np.zeros((*env.hp.shape, 2))
        env.unit_world_xy = lambda side: (np.zeros((6, 2)), np.zeros(6, int))
        env.combat_act, env.next_combat = np.zeros_like(env.hp), np.zeros_like(env.hp)
        env.throw_stun[1, 4, 0] = 1
        env.knife_at[1, 3, 0] = 1
        f, legal = np.zeros((6, 24)), np.ones((6, 9), bool)
        f[:, [17, 19, 23]] = 1
        f[1, 11], f[2, 12], f[5, 19] = .2, 1, 0
        mask = executable_weapons(f, legal, env, 1)
        np.testing.assert_array_equal(mask[:, 6], [1, 1, 1, 1, 0, 0])
        np.testing.assert_array_equal(mask[:, 8], [1, 0, 0, 0, 0, 1])
        self.assertTrue(legal.all() and mask[:, :6].all())
        f[0, 11] = .14
        env.combat_act[1, 0, 0] = 8
        moving = executable_weapons(f, legal, env, 1)
        self.assertTrue(moving[0, 8] and not moving[0, :8].any())
        env.stall[1, 0, 0] = .5
        self.assertFalse(executable_weapons(f, legal, env, 1)[0, 8])
        env.stall[1, 0, 0] = 0
        env.knife_at[1, 0, 0] = .2
        self.assertTrue(executable_weapons(f, legal, env, 1)[0, 0])

    def test_only_sustained_victory_receives_the_finish_bonus(self):
        def at(t):
            env = arena(4)
            d, a = CombatCredit(env, 0), CombatCredit(env, 1)
            was_live = env.live.copy()
            env.t = t
            env.winner[:] = [1, -1, 0, 1]
            env.live[:] = False
            env.alive[1, 0] = env.alive[0, 1] = env.alive[:, 3] = False
            rd = d.step(env, was_live).reshape(-1, 2)
            ra = a.step(env, was_live)
            np.testing.assert_array_equal(rd[:, 0], rd[:, 1])
            self.assertAlmostEqual(rd[0, 0], ra[1])
            self.assertAlmostEqual(rd[1, 0], ra[0])
            self.assertGreater(rd[0, 0], rd[2, 0])
            self.assertGreater(rd[2, 0], rd[1, 0])
            self.assertLess(rd[3, 0], rd[2, 0])
            self.assertLess(ra[3], ra[2])
            np.testing.assert_array_equal(d.step(env, env.live.copy()), 0.)
            return rd[0, 0]
        self.assertGreater(at(20), at(100))

    def test_contact_clock_cannot_be_reset_by_hiding_or_more_frequent_actions(self):
        for horizon in (100, 500):
            env = arena(2, horizon)
            env.visual[0, 0, 0] = 0
            c = CombatCredit(env, 0)
            env.visual.fill(-1)
            for t in range(1, horizon + 1):
                env.t = t
                c.step(env, env.live.copy())
            np.testing.assert_allclose(c.delay, [1.2, .3])
            np.testing.assert_array_equal(c.progress, 0.)

    def test_healing_and_repeated_downs_cannot_farm_credit(self):
        env = arena()
        c = CombatCredit(env, 0)
        for hp, expected in ((.5, .75), (1., 0.), (.5, 0.), (0., .75), (1., 0.), (0., 0.)):
            env.hp[1, 0, 0] = hp
            env.alive[1, 0, 0] = hp > 0
            np.testing.assert_allclose(c.step(env, env.live.copy()), expected)
        np.testing.assert_allclose(c.progress, 1.5)


class BlockTests(unittest.TestCase):
    def test_pilot_freeze_rejects_old_drift_or_untouched_new_action(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp)
            base = CombatHead(weapons=False).float().upgrade()
            block.save(base, out / "initial.json", CombatHead)
            path = out / "after.json"
            with torch.no_grad():
                base.logits.bias[6:] += .01
                block.save(base, path, CombatHead)
                block.check_frozen(out, path)
                for layer in (base.hidden.weight, base.logits.weight):
                    row = layer[0].clone()
                    layer[0] += .01
                    block.save(base, path, CombatHead)
                    with self.assertRaisesRegex(ValueError, "incumbent"):
                        block.check_frozen(out, path)
                    layer[0].copy_(row)
                with self.assertRaisesRegex(ValueError, "inactive"):
                    block.check_frozen(out, out / "initial.json")

    def test_regression_stops_before_training_or_screening(self):
        with TemporaryDirectory() as tmp, patch.object(block, "train") as train, \
                patch.object(block, "screen") as screen, \
                patch.object(block, "compare_pilots", return_value={"continueFrom": None}):
            out = Path(tmp)
            block.continue_pilots(out, 1, None)
            train.assert_not_called()
            screen.assert_not_called()
            self.assertFalse((out / "continued").exists())
        with self.assertRaisesRegex(ValueError, "pilot"):
            block.train(out, 1, 2, 1, generations=5, pilot="new")

    def test_pilot_comparison_uses_unrounded_scores_and_matching_conditions(self):
        with TemporaryDirectory() as tmp, patch.object(block, "checkpoint"), \
                patch.object(block, "check_frozen"), patch.object(block, "select") as select:
            root = Path(tmp)
            for name, (legacy, lr) in block.PILOTS.items():
                d = root / name
                d.mkdir()
                block.write(d / "config.json", dict(seed=1, batch=32, rounds=16, pilot=name,
                                                     generations=1, legacy=legacy, lr=lr))
                block.write(d / "inputs.json", {})
                block.write(d / "initial.json", {})
            arms = {k: dict(games=1) for k in block.ARMS}
            old = dict(score=.208, arms=arms, seed=1)
            row = dict(score=.208 - 1e-10, games=len(arms), arms=arms, neuralTimeout=.2, sha256="")
            select.return_value = row, old
            self.assertIsNone(block.compare_pilots(root)["continueFrom"])
            select.side_effect = [(row, old), (row, old), (dict(row, score=old["score"]), old)]
            self.assertEqual(block.compare_pilots(root)["continueFrom"], "small")
            select.side_effect = None
            block.write(root / "small/initial.json", dict(bad=True))
            with self.assertRaisesRegex(ValueError, "unmatched"):
                block.compare_pilots(root)

    def test_accepted_pilot_resumes_adam_and_sampler_for_five_more_generations(self):
        base = CombatHead(weapons=False).float()
        samples = []
        def fit(*args, initial, continuation, report, freeze_original, legacy_reward, lr):
            n = len(samples)
            self.assertEqual(freeze_original, n < 5)
            self.assertEqual((legacy_reward, lr), (False, .0003))
            if n:
                self.assertEqual(int(continuation["state"][0]["step"]), n)
            samples.append(float(torch.rand(())))
            with torch.no_grad():
                initial.logits.bias[6:] += .01
            continuation.update(state={0: {"step": torch.tensor(n + 1)}})
            for i in (1, 2):
                report(dict(round=i, games=1, wins=0, timeouts=0))
            return initial, {}, [1, 1]

        with TemporaryDirectory() as tmp, torch.random.fork_rng(devices=[]), \
                patch.object(block, "inputs", return_value=({}, {})), \
                patch.object(block, "models", return_value=(None,) * 4 + (base, None)), \
                patch.object(block, "library", return_value=[]), \
                patch.object(block, "replay_partitions", return_value=([], [])), \
                patch.object(block, "fit_combat", side_effect=fit), \
                patch.object(block, "compare_pilots", return_value={"continueFrom": "small"}), \
                patch.object(block, "validate") as validate, patch.object(block, "screen") as screen:
            out = Path(tmp)
            block.train(out / "small", 7, 2, 1, generations=1, pilot="small")
            expected = torch.rand(5).tolist()
            torch.manual_seed(42)
            block.continue_pilots(out, 1, None)
            self.assertEqual(samples[1:], expected)
            self.assertEqual([c.args[1] for c in validate.call_args_list], [0, 2, 3, 4, 5, 6])
            screen.assert_called_once_with(out / "continued", 1, None, 6)
            self.assertEqual(block.checkpoint(out / "continued", 6).parent.name, "gen6")

    def test_screen_cadence_preserves_learner_and_optimizer(self):
        base = CombatHead(weapons=False).float()
        calls, screens = [], []

        def fake_fit(*args, initial, continuation, report, freeze_original, legacy_reward, lr):
            n = len(calls)
            self.assertEqual((freeze_original, legacy_reward, lr), (n < 5, False, .0012))
            if n:
                self.assertEqual(continuation["state"][0]["step"], n)
                self.assertEqual(float(initial.logits.bias[6].detach()), calls[-1])
            with torch.no_grad():
                initial.logits.bias[6:] += .01
            calls.append(float(initial.logits.bias[6].detach()))
            continuation.update(state={0: {"step": n + 1}})
            for i in (1, 2):
                report(dict(round=i, games=1, wins=0, timeouts=0))
            return initial, {}, [1, 1]

        with TemporaryDirectory() as tmp, torch.random.fork_rng(devices=[]), \
                patch.object(block, "inputs", return_value=({}, {})), \
                patch.object(block, "models", return_value=(None,) * 4 + (base, None)), \
                patch.object(block, "library", return_value=[]), \
                patch.object(block, "replay_partitions", return_value=([], [])), \
                patch.object(block, "fit_combat", side_effect=fake_fit):
            out = Path(tmp) / "cycle"
            block.train(out, 1, 2, 1, generations=10, after_block=lambda end: screens.append((end, len(calls))))
            self.assertEqual(screens, [(5, 5), (10, 10)])
            self.assertEqual(block.checkpoint(out, 10), out / "gen10" / "combat.json")

    def test_disjoint_screen_boundaries_and_seeds(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp)
            block.write(out / "config.json", dict(seed=5, generations=10))
            _, first_seed, first = block.block_info(out, 5)
            folder, second_seed, second = block.block_info(out, 10)
            self.assertEqual(first, (0, 1, 2, 3, 4, 5))
            self.assertEqual(second, (0, 6, 7, 8, 9, 10))
            self.assertNotEqual(first_seed, second_seed)
            self.assertEqual(folder, out / "gate10")
            for invalid in (0, 4, 6, 15):
                with self.assertRaisesRegex(ValueError, "boundary"):
                    block.block_info(out, invalid)

    def test_only_complete_linked_blocks_are_screened(self):
        with TemporaryDirectory() as tmp, torch.random.fork_rng(devices=[]):
            out = Path(tmp)
            base = CombatHead(weapons=False).float()
            net = base.upgrade()
            block.write(out / "config.json", dict(seed=5))
            block.save(net, out / "initial.json", CombatHead)
            prior = sha256_file(out / "initial.json")
            parent = out / "parent.json"
            block.save(base, parent, CombatHead)
            files = dict(t0_cmb=parent, t1_cmb=parent)
            def row(gen, weights, rate):
                arms = {k: dict(defWinRate=rate, atkWinRate=rate, timeoutRate=0.) for k in block.ARMS}
                block.write(out / f"validation{gen}.json", dict(
                    gen=gen, sha256=sha256_file(weights), seed=100005, arms=arms,
                    score=block.combat_score(*arms.values()), neuralTimeout=0.))
            row(0, parent, .1)
            with patch.object(block, "checked_files", return_value=files), \
                    patch.object(block, "models", return_value=(None,) * 4 + (base, None)), \
                    patch.object(block, "run_arena") as native:
                for i in range(1, 6):
                    path = out / f"gen{i}"
                    path.mkdir()
                    with torch.no_grad():
                        net.logits.bias[6] += .01
                    candidate = path / "combat.json"
                    block.save(net, candidate, CombatHead)
                    block.write(path / "fit.json", dict(gen=i, samples=[1, 1], parent=prior,
                                                       sha256=sha256_file(candidate)))
                    prior = sha256_file(candidate)
                    row(i, candidate, .35 if i == 3 else .2)
                    if i < 5:
                        with self.assertRaises(FileNotFoundError):
                            block.screen(out, 2, None)
                        native.assert_not_called()
                self.assertEqual(block.select(out)[0]["gen"], 3)
                (out / "gen2" / "combat.json").write_bytes(b"corrupt")
                with self.assertRaisesRegex(ValueError, "checkpoint chain"):
                    block.screen(out, 2, None)
                native.assert_not_called()

    def test_native_screen_disables_trajectory_collection(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp)
            weights = out / "model.json"
            weights.write_bytes(b"fixture")
            def run(cmd, check):
                self.assertTrue(check)
                self.assertIn("--no-traj", cmd)
                block.write(out / "paired.json", dict(maps=list(evolve.GATE_MAPS), seeds=[12],
                                                      weights={"t0_cmb": sha256_file(weights)}))
            with patch.object(evolve.subprocess, "run", side_effect=run):
                _, traj = evolve.run_arena(out, "paired", dict(t0_cmb=weights), [12], 1, record_traj=False)
            self.assertIsNone(traj)
            self.assertFalse((out / "paired.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
