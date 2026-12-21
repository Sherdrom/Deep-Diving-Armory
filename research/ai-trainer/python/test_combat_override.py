"""Policy-only weapon overrides, replay probability and acceptance tests."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import torch

import combat_block as block
from combat_override import PolicyArena, choose_override, override_logits
from graph_torch import CombatHead
from verify_sim import lock_layout


class OverrideTests(unittest.TestCase):
    def test_backbone_and_six_weapon_inputs_are_separate(self):
        old = CombatHead(weapons=False)
        net = old.upgrade(fallback=True)
        h = torch.randn(12, 64, dtype=torch.float64)
        f = torch.rand(12, 24, dtype=torch.float64)
        self.assertEqual(sum(p.numel() for p in net.parameters() if p.requires_grad), 117)
        torch.testing.assert_close(net(h, f)[:, :6], old(h, f[:, :18]), atol=0, rtol=0)
        raw = net(h, f)
        legal = torch.ones_like(raw, dtype=torch.bool)
        p = torch.softmax(override_logits(raw, legal) / .35, 1)
        self.assertTrue(((p[:, 0] > .9999) & (p[:, 0] < 1)).all())
        optimizer = torch.optim.Adam(net.override.parameters(), lr=.0003)
        optimizer.zero_grad()
        loss = torch.nn.functional.cross_entropy(override_logits(raw, legal), torch.arange(12) % 4)
        loss.backward()
        optimizer.step()
        self.assertTrue(net.override.weight[:, 32:].ne(0).all())
        self.assertTrue(all(p.grad is None for p in net.hidden.parameters()))
        self.assertTrue(all(p.grad is None for p in net.logits.parameters()))
        restored = CombatHead.restore(net.export())
        self.assertEqual(restored.export(), net.export())
        torch.testing.assert_close(restored(h, f)[:, :6], old(h, f[:, :18]), atol=0, rtol=0)
        changed = f.clone()
        changed[:, 18:] += 1
        self.assertFalse(torch.equal(restored(h, f)[:, 6:], restored(h, changed)[:, 6:]))
        for fallback in (False, True):
            head = old.upgrade(fallback=fallback)
            self.assertEqual(CombatHead.restore(head.export()).fallback, fallback)
        bad = json.loads(net.export())
        bad["layers"]["override"][0].pop()
        with self.assertRaises(ValueError):
            CombatHead.restore(json.dumps(bad).encode())

    def test_gate_and_v1_draw_match_native_vectors(self):
        env = SimpleNamespace(n0=16, n1=16, dt=.25, t=5, tier=7,
                              actor_id=np.tile(np.arange(11, 27), (2, 1, 1)))
        raw = torch.tensor([.4, 0, -.1, -.3, -.4, 0, -.2, -.3, -.4]).repeat(16, 1)
        legal = torch.ones_like(raw, dtype=torch.bool)
        act, _ = choose_override(raw, legal, False, env, 0)
        np.testing.assert_array_equal(act, [7, 0, 6, 7, 1, 6, 8, 1, 6, 8, 2, 7, 0, 6, 7, 0])
        legal[:, 6:] = False
        act, _ = choose_override(raw, legal, False, env, 0)
        np.testing.assert_array_equal(act, [0, 0, 3, 0, 1, 4, 0, 1, 5, 0, 2, 5, 0, 2, 0, 0])
        legal[0] = False
        legal[1] = False
        legal[1, 8] = True
        act, _ = choose_override(raw, legal, False, env, 0)
        np.testing.assert_array_equal(act[:2], [-1, 8])

    def test_ppo_replays_only_the_gate(self):
        raw = torch.randn(256, 9)
        legal = torch.rand(256, 9) > .4
        legal[:, 2] = True
        act, (olp, gate_choice) = choose_override(raw, legal, True, None, 0)
        replay = torch.distributions.Categorical(logits=override_logits(raw, legal))
        torch.testing.assert_close(olp, replay.log_prob(gate_choice))
        raw[:, :6] += 20
        torch.testing.assert_close(replay.logits,
            torch.distributions.Categorical(logits=override_logits(raw, legal)).logits)
        np.testing.assert_array_equal(np.where(act >= 6, act - 5, 0), gate_choice.numpy())
        self.assertTrue(legal[torch.arange(256), act].all())

    @staticmethod
    def encounter():
        m = lock_layout()
        m.widths[0] = 1400.
        e = PolicyArena(m, 1, 50, n0=2, n1=1, openings=[(1, 6)])
        e.at[:] = e.seg[:] = 0
        e.local_x[1] = 500.
        e.locked[:] = -1
        e.has_thermal[:] = e.trans_wall[:] = False
        e.water[:] = e.breach[:] = e.fire[:] = 0
        e.move_chance = 0
        e._sense_both()
        e.fire_at[:] = np.inf
        e.mag.backup_loaded[:] = .5
        return e

    def test_mixed_orders_leave_native_reload_and_swap_active(self):
        net = CombatHead(fallback=True)
        for reserve in (0, 2):
            e = self.encounter()
            e.mag.loaded[0, 0] = [1., 0.]
            e.mag.spares[0, 0, 1] = reserve
            _, v1, _ = e.combat_features(0, False)
            _, legal, _ = e.policy_features(0, net)
            np.testing.assert_array_equal(legal[:, :6], v1)
            self.assertTrue(legal[0, 6] and legal[1, 0])
            e._set_combat(0, [6, 0])
            np.testing.assert_array_equal(e.weapon_control[0, 0], [True, False])
            for _ in range(round(2. / e.dt)):
                e._substep()
            self.assertTrue(e.mag.secondary[0, 0, 0])
            self.assertEqual(bool(e.mag.secondary[0, 0, 1]), reserve == 0)
            self.assertEqual(e.mag.loaded[0, 0, 1], 1. if reserve else .5)

    def test_native_melee_and_independent_command_hold(self):
        e = self.encounter()
        e.knife[:] = True
        e.close_melee[:] = True
        e.mag.loaded[0, 0] = [0., 1.]
        e.mag.spares[0, 0, 0] = 1
        net = CombatHead(fallback=True)
        e.policy_features(0, net)
        e._set_combat(0, [7, 0])
        e._substep()
        self.assertTrue(e.melee[0, 0, 1])
        e.t += 1
        e.policy_features(0, net)
        e._set_combat(0, [-1, 0])
        np.testing.assert_array_equal(e.weapon_control[0, 0], [True, False])
        self.assertEqual(e.combat_act[0, 0, 0], 7)
        self.assertEqual(e.next_combat[0, 0, 0], 2.)
        np.testing.assert_array_equal(e.overrides, [0, 1, 0])

    def test_only_complete_override_run_starts_one_screen(self):
        args = SimpleNamespace(out=Path("trial"), workers=5, server_dll=Path("staged.dll"),
                               seed=12, rounds=16, batch=32, phase="override")
        stages = ("prepare_override", "first_override", "extend_override", "screen")
        for stop in range(4):
            calls = []
            def stage(name):
                def run(*params):
                    calls.append(name)
                    return name != stages[stop]
                return run
            with patch.multiple(block, **{name: stage(name) for name in stages}):
                if stop < 3:
                    with self.assertRaises(SystemExit):
                        block.run_override(args)
                else:
                    block.run_override(args)
                self.assertEqual(calls, list(stages[:stop + 1]))
        args.phase = "extend"
        with patch.object(block, "extend_override", return_value=True), patch.object(block, "screen") as screen:
            block.run_override(args)
            screen.assert_not_called()

    def test_untrained_and_first_generation_gates(self):
        with TemporaryDirectory() as tmp, torch.random.fork_rng(devices=[]), \
                patch.object(block, "checked_files", return_value={}):
            out = Path(tmp)
            parent = CombatHead(weapons=False)
            init = parent.upgrade(fallback=True)
            block.save(parent, out / "parent.json", CombatHead)
            block.save(init, out / "initial.json", CombatHead)
            with torch.no_grad():
                init.override.weight[:, 32] += .01
            block.save(init, out / "trained.json", CombatHead)
            block.write(out / "config.json", dict(seed=5, override=True))
            def path(_, gen):
                return out / {0:"parent.json", -1:"initial.json", 1:"trained.json"}[gen]
            def record(gen, name, score):
                arms = {k:dict(games=144 if i < 2 else 72, defWinRate=score, atkWinRate=score)
                        for i, k in enumerate(block.ARMS)}
                block.write(out / name, dict(gen=gen, seed=100005, sha256=block.sha256_file(path(out, gen)),
                                            games=360 if gen == 0 else 504, arms=arms,
                                            score=block.combat_score(*arms.values())))
            with patch.object(block, "models", return_value=(None,)*4+(parent, None)), \
                    patch.object(block, "checkpoint", side_effect=path), patch.object(block, "train") as train:
                record(0, "validation0.json", .208)
                record(-1, "untrained.json", .20299)
                self.assertFalse(block.first_override(out, 1))
                train.assert_not_called()
                for score in (.203, .213, .21301):
                    record(-1, "untrained.json", score)
                    self.assertEqual(block.override_gate(out, 0), score <= .213)
                record(-1, "untrained.json", .21)
                self.assertTrue(block.override_gate(out, 0))
                record(1, "validation1.json", .21 - 1e-10)
                self.assertFalse(block.override_gate(out, 1))
                record(1, "validation1.json", .21)
                self.assertTrue(block.override_gate(out, 1))
                (out / "trained.json").write_bytes(b"corrupt")
                with self.assertRaisesRegex(ValueError, "mismatched"):
                    block.override_gate(out, 1)
