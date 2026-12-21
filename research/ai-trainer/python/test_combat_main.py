"""Regression tests for six-action fine tuning, paired retests and safety-only native runs."""
from copy import deepcopy
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import torch

import combat_block as block
import combat_main as main
from combat_override import PolicyArena
import selfplay_train as train


class MainCombatTests(unittest.TestCase):
    def test_main_updates_both_layers_and_resumes_without_mutating_anchor(self):
        def load(cls, name):
            return cls.restore((train.WEIGHTS / name).read_bytes()).float().requires_grad_(False)
        base = load(train.CombatHead, "combat_model.json")
        nets = (load(train.Policy, "sector_g1_model.json"), load(train.CommandHead, "sector_cmd.json"),
                load(train.Policy, "g1_model.json"), load(train.ModuleHeads, "g2_model.json"), base, None)
        reference = base.export()
        layout = next(m for m in train.library("train") if m.ship == "deep_close_combat_4")

        def short(*args, **kwargs):
            return PolicyArena(*args, **kwargs, openings=[(114, 142)] * args[1], seconds=8.)

        with TemporaryDirectory() as tmp, torch.random.fork_rng(devices=[]), \
                patch.object(train, "sample_roster", return_value=(4, 3)), patch.object(train, "PolicyArena", short), \
                patch.object(block, "library", return_value=[layout]), patch.object(block, "checked_files"):
            out = Path(tmp)
            block.write(out / "config.json", dict(seed=783, rounds=2, batch=12, generations=2, override=False,
                                                  mainKL=.2, legacy=False, lr=.0001))
            (out / "initial.json").write_bytes(reference)
            torch.manual_seed(3841)
            block.fit_range(out, 1, 1, nets, base, {}, block.sha256_file(out / "initial.json"))
            learner, state, digest = block.load_continuation(out, 1)
            self.assertFalse(learner.weapons)
            self.assertEqual(sum(p.numel() for p in learner.parameters()), 2854)
            self.assertEqual(len(state["state"]), 4)
            self.assertFalse(torch.equal(learner.hidden.weight, base.hidden.weight))
            self.assertTrue((learner.logits.weight != base.logits.weight).any(dim=1).all())
            block.fit_range(out, 2, 2, nets, learner, state, digest)
            fit = main.read(out / "gen2/fit.json")
            self.assertEqual(fit["parent"], digest)
            self.assertEqual(fit["optimizerSteps"], 12)
            self.assertGreater(fit["championKL"], 0.)
            self.assertEqual(len(fit["actions"]), 6)
            self.assertEqual(base.export(), reference)
            self.assertTrue(all(p.grad is None for net in nets[:-1] for p in net.parameters()))

    def test_kl_masks_unavailable_actions_and_uses_rollout_temperature(self):
        raw = torch.tensor([[.35, 0., -2., 0., 0., .4]])
        mask = torch.tensor([[True, True, False, False, False, False]])
        anchor = train.combat_distribution(raw, mask)
        self.assertAlmostEqual(float(anchor.probs[0, 0]), float(torch.sigmoid(torch.tensor(1.))), places=6)
        shifted = raw.clone()
        shifted[~mask] = 100.
        kl = torch.distributions.kl_divergence
        self.assertAlmostEqual(float(kl(anchor, train.combat_distribution(shifted, mask))), 0.)
        shifted[0, 1] += 1.
        self.assertGreater(float(kl(anchor, train.combat_distribution(shifted, mask))), 0.)

    def test_disjoint_batches_and_actual_opening_check(self):
        plan = main.schedule(10000)
        fresh = main.schedule(20000)
        self.assertEqual(plan["defense"], plan["attack"])
        self.assertTrue(set(plan["defense"]).isdisjoint(fresh["attack"]))
        rows = {arm: [dict(layout=i, seed=s, opening=str(s), games=n, defense=3, attack=2,
                           timeouts=n-5, seconds=105.) for i, s, n in jobs] for arm, jobs in plan.items()}
        baseline = main.summarize(0, 10000, "parent", deepcopy(rows), None)
        result = main.summarize(1, 10000, "learner", rows, baseline)
        self.assertEqual((baseline["games"], result["games"], result["neuralGames"]), (1440, 2016, 1152))
        self.assertEqual(result["neuralTimeout"], baseline["neuralTimeout"])
        rows["defense"][0]["opening"] = "other"
        with self.assertRaisesRegex(ValueError, "starting conditions"):
            main.summarize(1, 10000, "learner", rows, baseline)

    def test_equal_ship_weights_and_separate_mine(self):
        split = main.validation_plan()
        primary, mine = main.schedule(1091783), main.schedule(1091783, mining=True)
        self.assertEqual(Counter(i for i, _, _ in primary["defense"]), dict.fromkeys(main.MAIN_LAYOUTS, 8))
        self.assertEqual(Counter(i for i, _, _ in mine["attack"]), dict.fromkeys(main.MINING_LAYOUTS, 4))
        self.assertEqual(mine["defense"], mine["attack"])
        self.assertEqual([s for _, s, _ in mine["attack"]],
                         [1091783 + rep * 1000 + i * 100 for rep in range(4) for i in range(1, 6)])
        self.assertTrue({s for jobs in primary.values() for _, s, _ in jobs}.isdisjoint(
            {s for jobs in mine.values() for _, s, _ in jobs}))
        excluded = set(split["mainShips"]) | {split["miningShip"]}
        self.assertTrue(excluded.isdisjoint(m.ship for m in block.library("holdout")))
        self.assertEqual(split["trainingLayouts"], [m.name for m in block.library("train") if m.ship not in excluded])
        rows = {arm: [dict(layout=i, seed=s, opening=str(s), games=n, defense=0, attack=0,
                           timeouts=n, seconds=120.) for i, s, n in jobs] for arm, jobs in mine.items()}
        baseline = main.summarize(0, 1091783, "old", rows, None, mining=True)
        result = main.summarize(1, 1091783, "new", rows, baseline, mining=True)
        self.assertEqual((baseline["neuralEpisodes"], result["neuralEpisodes"]), (480, 960))
        self.assertNotIn("score", result)
        with self.assertRaisesRegex(ValueError, "evaluation group"):
            main.summarize(1, 1091783, "new", rows, None)

    def test_resume_rejects_changed_simulator_and_legacy_schedule(self):
        from argparse import Namespace
        args = Namespace(seed=91783, generations=10, rounds=16, batch=32, lr=.0001, kl=.2)
        with TemporaryDirectory() as tmp:
            out = Path(tmp)
            cfg = main.initialize(out, args)
            self.assertEqual(main.initialize(out, args), cfg)
            main.write(out / "config.json", dict(cfg, repeats=4))
            with self.assertRaisesRegex(ValueError, "schedule changed"):
                main.initialize(out, args)
            main.write(out / "config.json", cfg)
            frozen = main.read(out / "inputs.json")
            frozen["runtime"]["maps.py"] = "changed"
            main.write(out / "inputs.json", frozen)
            with self.assertRaisesRegex(ValueError, "frozen simulator"):
                main.initialize(out, args)

    def test_retest_reranks_only_three_and_faster_losses_do_not_qualify(self):
        def metric(i, timeout, win=.2, score=.21, seed=1):
            return dict(gen=i, sha256=str(i), neuralWin=win, neuralTimeout=timeout, score=score, seed=seed)
        fixed = [metric(0, .7), metric(1, .68), metric(2, .65), metric(3, .66),
                 metric(4, .3, win=.1), metric(5, .55, score=.1)]
        fresh = [metric(i, t, seed=2) for i, t in [(0, .75), (2, .78), (3, .74), (1, .70)]]
        result = main.select(fixed, fresh)
        self.assertEqual(result["topThree"], [2, 3, 1])
        self.assertEqual(result["selected"], 1)
        self.assertTrue(result["eligible"])
        for r in fresh[1:]:
            r["neuralWin"] = .15
        self.assertFalse(main.select(fixed, fresh)["eligible"])
        with self.assertRaisesRegex(ValueError, "top three"):
            main.select(fixed, fresh[:-1])
        with self.assertRaisesRegex(ValueError, "fresh starts"):
            main.select(fixed, [dict(r, seed=1) for r in fresh])
        with self.assertRaisesRegex(ValueError, "model changed"):
            main.select(fixed, [*fresh[:-1], dict(fresh[-1], sha256="wrong")])

    def test_safety_uses_six_games_and_cannot_change_offline_verdict(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp)
            model, dll = out / "combat.json", out / "server.dll"
            model.write_bytes(b"selected")
            dll.write_bytes(b"runtime")
            files = dict(t0_cmb=model, t1_cmb=model)
            main.write(out / "config.json", dict(seed=35))
            result = dict(selected=3, sha256=main.sha256_file(model), eligible=False, published=False)
            main.write(out / "selection.json", result)
            saved = (out / "selection.json").read_bytes()
            team = dict(inferences=2, combatDec=1, sameFrameSafetyYield=0)

            def run(folder, label, models, seeds, workers, *, server_dll, record_traj):
                self.assertFalse(record_traj)
                self.assertEqual(models, files)
                rows = [dict(job=dict(arm="mirror", recordTraj=False, team0Neural=True, team1Neural=True,
                                      map=m, seed=s), neural0=team, neural1=team, winner="timeout")
                        for m in main.GATE_MAPS for s in seeds]
                report = dict(dll=main.sha256_file(server_dll), games=len(rows), rows=rows,
                              weights={k: main.sha256_file(p) for k, p in models.items()})
                main.write(out / "native.json", report)
                return report, None

            with patch.object(main, "run_arena", side_effect=run) as native, \
                    patch.object(main, "checked_files", return_value=files), patch.object(main, "checkpoint", return_value=model):
                self.assertTrue(main.safety(out, result, 1, dll)["passed"])
                data = main.read(out / "native.json")
                data["rows"][0]["neural0"]["sameFrameSafetyYield"] = 1
                main.write(out / "native.json", data)
                self.assertFalse(main.safety(out, result, 1, dll)["passed"])
                self.assertEqual(native.call_count, 1)
                self.assertEqual((out / "selection.json").read_bytes(), saved)
                data["rows"].pop()
                main.write(out / "native.json", data)
                with self.assertRaisesRegex(ValueError, "safety inputs"):
                    main.safety(out, result, 1, dll)
