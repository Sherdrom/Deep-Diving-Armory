"""Deterministic regressions for the room-level guard simulators."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import torch

from ballistics import grenade_profile, loaded_launcher
from calibrate_arena import calibrate
from eval_sim import decode, logits, next_memory, tensors
from graph_torch import CombatHead, canonical, choose
from guard_runtime import DAMAGE_MODEL, Ammunition, exploration_bonus, footsteps, native_choice, orders, weapon_scale
from selfplay_train import combat_decide
from selfplay_env import Arena5v5, DT as ARENA_DT
from sim_env import ROOT, Batch, DT, handwritten_follow, library
from verify_sim import lock_layout


class GuardRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.m = lock_layout()

    def arena(self, sparring=True, n0=2, n1=1):
        e = Arena5v5(self.m, 1, 50, n0=n0, n1=n1, sparring=sparring, openings=[(1, 6)])
        e.locked[:] = -1
        e.has_thermal[:] = e.trans_wall[:] = False
        e.water[:] = e.breach[:] = e.fire[:] = 0
        e.heard_at[:] = e.last_seen_t[:] = -np.inf
        e.personal_clue[:] = -1
        e.listen_until.fill(0.)
        e._sense_both()
        return e

    def assert_wait(self, obs, at):
        x, s, _, mask = tensors(obs, "cpu")
        self.assertFalse(mask.any() or s[:, 0].any())
        scores = torch.zeros_like(x[:, :, 0], requires_grad=True)
        lp = logits(scores, x, mask).log_softmax(1)
        self.assertTrue(torch.isfinite(lp[:, 0]).all())
        self.assertTrue((lp.exp()[:, 0] == 1).all())
        lp[:, 0].sum().backward()
        self.assertTrue(torch.isfinite(scores.grad).all())
        np.testing.assert_array_equal(decode(lp.argmax(1), x).numpy(), at)
        np.testing.assert_array_equal(handwritten_follow(obs), at)
        h = torch.randn(len(at), 64)
        torch.testing.assert_close(next_memory(h, h + 1, s, mask), h)
        self.assertIsNone(choose([.5, .9], [0, 1], [False, False]))

    def test_wait_and_cooldown_boundary(self):
        e = Batch(self.m, 1, 77, lock_rate=0)
        e.at[:] = e.segment[:] = [2, 3]
        e.goal[:] = [0, 1]
        e.deadline[:] = 6
        e.retry[:] = 1
        obs = e.observe()
        self.assert_wait(obs, e.at)
        e.step(handwritten_follow(obs))
        self.assertTrue((e.goal == -1).all() and (e.travel == 0).all())
        self.assertFalse(np.isfinite(e.claim).any())
        self.assertTrue(e.observe()[3].any(1).all())

    def test_no_phantom_sounds_and_release(self):
        e = self.arena(False)
        e.at[1, 0, 0] = 1
        for t in range(50):
            e.t = t
            e.shot[0, 0, 0] = True  # friendly blind fire
            e._sense_both()
        self.assertEqual(e.clue[0, 0], -1)
        self.assert_wait(e.observe_defender(), e.at[0, 0])
        e.shot[1, 0, 0] = True
        e._sense_both()
        self.assertTrue(e.awake[0].all())
        self.assertFalse(e.confirmed[0, 0])
        e.shot.fill(False)
        e.t += int(4 / ARENA_DT)
        e._sense_both()
        self.assertEqual(e.clue[0, 0], -1)
        self.assertTrue(e.awake[0].all())
        e.t += int(11 / ARENA_DT)
        e._sense_both()
        self.assertFalse(e.awake[0].any())
        self.assertTrue(e.awake[1, 0, 0])
        e.at[1, 0, 0] = 0
        e._sense_both()
        self.assertTrue(e.awake[0].all() and e.confirmed[0, 0])
        e.goal[0] = 1
        e.at[1, 0, 0] = 5
        e.t += int(44.5 / ARENA_DT)
        e._sense_both()
        self.assertTrue(e.awake[0].all())
        e.t += int(.5 / ARENA_DT)
        e._sense_both()
        self.assertFalse(e.awake[0].any())
        self.assertTrue((e.goal[0] == -1).all())

    def test_quiet_patrol_and_sparring(self):
        e = self.arena(False)
        e.idle.next.fill(0)
        e.speed[:] = 1000
        e._substep()
        self.assertNotEqual(e.at[0, 0, 0], 0)
        self.assertEqual(e.at[0, 0, 1], 0)  # StayInHull
        self.assertFalse(e.claimed_by[0].any() or np.isfinite(e.claim0).any())
        self.assertTrue(self.arena(True).observe_defender()[3].any(1).all())

    def test_sector_silence_and_report(self):
        e = Batch(self.m, 1, 46, "sector", 1, lock_rate=0)
        e.at[:] = e.segment[:] = 0
        e.ord_at[:] = e.ord_seg[:] = 0
        e.prey[:] = e.destination[:] = 1
        e.alert_until[:] = e.sweep_until[:] = e.clue_at[:] = -np.inf
        e.wait[:] = 100
        for _ in range(16):
            e._sense(np.array([False]))
            self.assert_wait(e.observe(), e.at)
            e.step(e.at.copy(), np.array([2]))
        self.assertFalse(e.metrics["cmdConverge"] or np.isfinite(e.claim).any())
        e.ord_at[0, 1] = 1
        e._sense(np.array([False]))
        self.assertTrue(e.awake[0] and e.confirmed[0])
        stamp = e.ord_report_at.copy()
        e.t += 1
        e._sense(np.array([False]))
        np.testing.assert_array_equal(e.ord_report_at, stamp)
        e.ord_at[:] = 0
        e.t += int(15 / DT)
        e._sense(np.array([False]))
        self.assertFalse(e.awake[0])

    def test_stride_requires_horizontal_motion(self):
        stride = np.zeros(1)
        def step(dx, water=0.):
            return footsteps(self.m, np.array([0]), np.array([1]), np.array([dx]),
                             np.array([water]), stride)[0]
        self.assertFalse(step(40) or step(0) or step(40))
        self.assertTrue(step(25))
        self.assertFalse(step(90, .8))
        self.m.vertical[0, 1] = True
        self.assertFalse(step(90))

    def test_changed_room_and_destination_broadcast(self):
        e = self.arena()
        e.at[0, 0, 1] = e.seg[0, 0, 1] = 2
        e.goal[0, 0, 0] = 3
        e.speed.fill(0)
        e._substep()
        self.assertEqual(e.claim0[1, 3], ARENA_DT)
        e._substep()
        self.assertEqual(e.peer0[1, 0], ARENA_DT)
        e.goal[0, 0, 0] = 1
        e.speed.fill(1000.)
        e._substep()
        self.assertEqual(e.peer0[1, 1], 3 * ARENA_DT)
        self.assertEqual(e.claim0[1, 1], 3 * ARENA_DT)
        self.assertEqual(e.claim0[1, 3], ARENA_DT)

    def test_resolved_order_exclusion_and_replacement(self):
        positions = np.array([0, 1, 2])
        banned = np.zeros((3, self.m.n), bool)
        banned[0, 4] = banned[1, 3] = True
        def pick(d):
            return orders(self.m, d, 3, 3, positions, range(3), [True, False, False],
                          banned, lambda t, c: 4, lambda t, c: 3)
        self.assertEqual(pick(3), [(2, 3, -1)])
        self.assertEqual(pick(2), [(2, 3, -1)])
        banned[2, 3] = True
        self.assertEqual(pick(0), [(0, 3, -1)])
        banned[0, 3] = True
        self.assertEqual(pick(1), [])

    def test_stop_to_aim_preserves_mid_crossing_position(self):
        e = self.arena(n0=2, n1=1)
        e.map.pt_xy[1, 0] = [800., 240.]
        e.move_chance = 0.
        i = 0, 0, 0
        e.seg[i] = 1
        e.travel[i] = .75 * e.map.cost[0, 1]
        e.local_x[i], e.local_y[i] = 24., -16.
        e.in_contact[i] = True
        e.visual[i] = e.aim_target[i] = 0
        e.combat_act[i] = 0
        e.last_room[i] = 1
        before = e.unit_world_xy(0)[0].copy()
        np.testing.assert_allclose(before[0], [606., 176.])
        for step in range(2):
            e._advance_units(0, step * ARENA_DT)
            np.testing.assert_allclose(e.unit_world_xy(0)[0], before)
            self.assertEqual(e.at[i], 0)
            self.assertEqual(e.interrupted_to[i], 1)
            self.assertEqual(e.travel[i], 0.)
        # Losing sight doesn't teleport the unit while waiting for a new goal.
        e.in_contact[i] = False
        e.visual[i] = -1
        e._advance_units(0, 2 * ARENA_DT)
        np.testing.assert_allclose(e.unit_world_xy(0)[0], before)
        e.goal[i] = 1
        e.speed[i] = 160.
        e._advance_units(0, 3 * ARENA_DT)
        self.assertEqual(e.at[i], 1)
        self.assertEqual(e.travel[i], 0.)
        self.assertEqual(e.interrupted_to[i], -1)

    def test_changed_exit_or_local_step_discards_saved_crossing(self):
        for change_exit in (True, False):
            e = self.arena()
            e.seg[0] = 1
            e.travel[0] = 75.
            e.move_chance = 0.
            i = 0, 0, 0
            e.in_contact[i] = True
            e._advance_units(0, 0.)
            # An unrelated cancelled patrol doesn't acquire a saved route.
            np.testing.assert_array_equal(e.interrupted_to[0, 0], [1, -1])
            if change_exit:
                e.in_contact[i] = False
                e.goal[i] = 2
                e.speed[i] = 100.
            else:
                e.map.widths[0] = 1600.
                e.combat_act[i] = 1
                e.last_room[i] = 0
                e.visual[i] = e.aim_target[i] = 0
                e.last_xy[i] = [500., 0.]
            e._advance_units(0, ARENA_DT)
            self.assertEqual(e.interrupted_to[i], -1)
            if change_exit:
                self.assertEqual(e.seg[i], 2)
                self.assertTrue(0. < e.travel[i] < 75.)
            else:
                self.assertGreater(e.unit_world_xy(0)[0][0, 0], 75.)

    def test_static_unreachable_and_dynamic_stall(self):
        e = self.arena()
        e.at[0, 0, 0] = e.seg[0, 0, 0] = 1
        e.goal[0, 0, 0] = 3
        e.locked[:] = [1, 3]
        e._advance_units(0, 0.)
        self.assertEqual(e.retry[0, 0, 0, 3], 30.)
        self.assertEqual(e.goal[0, 0, 0], -1)
        self.assertFalse(e.observe_defender()[3][0, 3])
        self.assertTrue(e.observe_defender()[3][1, 3])

        e = self.arena()
        e.goal[0] = 1
        e.until[0, 0, 1] = 10.
        e.dyn_lock_a[:], e.dyn_lock_b[:], e.dyn_lock_t[:] = 0, 1, 100.
        for i in range(int(2.5 / ARENA_DT) + 1):
            e._advance_units(0, i * ARENA_DT)
        self.assertLess(e.mag.loaded[0, 0, 0], 1.)  # sidearm can keep readiness full
        self.assertEqual(e.retry[0, 0, 0, 1], 22.5)
        self.assertEqual(e.goal[0, 0, 1], 1)
        for i in range(int(2.5 / ARENA_DT) + 1, int(4 / ARENA_DT) + 1):
            e._advance_units(0, i * ARENA_DT)
        self.assertEqual(e.retry[0, 0, 1, 1], 23.5 + ARENA_DT)
        self.assertEqual(e.order_ready[0, 0, 1], 6.5 + ARENA_DT)
        self.assertEqual(e.until[0, 0, 1], 0.)

    def test_no_target_does_not_reserve_room_zero(self):
        e = self.arena(n0=1, n1=3)
        e.retry.fill(30.)
        for obs, at in ((e.observe_defender(), e.at[0, 0, :1]), (e.observe_attacker(), e.at[1, 0])):
            self.assert_wait(obs, at)
        e.step(e.at[0, 0, :1].copy(), None, e.at[1, 0].copy())
        self.assertFalse(e.claimed_by.any() or (e.goal >= 0).any())

    def test_stalled_order_and_neural_task_share_cooldown(self):
        e = self.arena()
        e.goal[0, 0, 1] = 1
        e.until[0, 0, 1] = 10.
        e.speed.fill(0.)
        for i in range(int(4 / ARENA_DT) + 1):
            e._advance_units(0, i * ARENA_DT)
        e.t = int(4 / ARENA_DT)
        self.assertFalse(e.observe_defender()[3][1, 1])
        # The leader's next directive must not reissue the failed order.
        e.t = int(7.5 / ARENA_DT)
        e.clue[0, 0] = 1
        e.clue_at[0, 0] = e.clue_since[0, 0] = e.t * ARENA_DT
        e.step(np.array([1, 1]), np.array([1]), np.array([4]))
        self.assertEqual(e.until[0, 0, 1], 0.)
        self.assertEqual(e.goal[0, 0, 1], -1)
        e.t = int(24 / ARENA_DT)
        self.assertTrue(e.observe_defender()[3][1, 1])

    def test_discovery_is_local_even_with_sector_fallback(self):
        e = self.arena()
        e.retry[0, 0, 0, :] = 30.
        e.retry[0, 0, 0, 5] = 0.
        e.goal[0, 0, 0] = 1
        e.deadline0[0] = 6.
        x, s, _, mask = e.observe_defender()
        self.assertEqual(s[0, 0], 0.)
        self.assertFalse(x[0, :, 9].any())
        np.testing.assert_array_equal(np.flatnonzero(mask[0]), [5])
        self.assertTrue(mask[1, 1])

    def test_contact_pauses_patrol_and_releases_order(self):
        e = self.arena()
        e.goal[0, 0, 1] = 4
        e.until[0, 0, 1] = 9.
        e.at[1, 0, 0] = 0
        e._sense_both()
        self.assertTrue(e.in_contact[0].all())
        self.assertFalse(e.until[0].any() or (e.goal[0] >= 0).any())
        self.assert_wait(e.observe_defender(), e.at[0, 0])
        self.assertTrue(e.combat_features(0)[2].all())

    def duel(self, n0=1, n1=1):
        self.m.widths[0] = 1400.
        e = self.arena(n0=n0, n1=n1)
        e.at[:] = e.seg[:] = 0
        e.local_x[1] = 500.
        e.move_chance = 0.
        e.hit_chance = 1.
        e.narrow_dmg_mult = e.hub_dmg_mult = 1.  # Guarantee a hit in the fixture, even in narrow rooms.
        e._sense_both()
        e.fire_at[:] = 0.  # Already aimed unless the test explicitly resets contact.
        return e

    def test_combat_upgrade_preserves_parent_and_learns_new_rows(self):
        parent = CombatHead(weapons=False)
        old = parent.export()
        upgraded = CombatHead.restore(old).upgrade()
        h = torch.randn(8, 64, dtype=torch.float64)
        f = torch.randn(8, 24, dtype=torch.float64)
        torch.testing.assert_close(parent(h, f[:, :18]), upgraded(h, f)[:, :6])
        self.assertEqual(CombatHead.restore(old).export(), old)
        self.assertEqual(CombatHead.restore(upgraded.export()).export(), upgraded.export())
        bad = json.loads(upgraded.export())
        bad["actions"][6:8] = reversed(bad["actions"][6:8])
        with self.assertRaisesRegex(ValueError, "ABI"):
            CombatHead.restore(json.dumps(bad).encode())
        upgraded(h, f).sum().backward()
        self.assertTrue((upgraded.logits.weight.grad[6:].abs().sum(1) > 0).all())

    def test_bundled_intent_round_trip_and_native_schema(self):
        raw = (ROOT / "models/combat_intent_2s.json").read_bytes()
        head = CombatHead.restore(raw)
        self.assertEqual(head.movement_intent["window"], 8)
        self.assertEqual(head.export(), canonical(json.loads(raw)))
        self.assertEqual(CombatHead.restore(head.export()).movement_intent, head.movement_intent)
        old = CombatHead(weapons=False)
        old.load_state_dict(head.state_dict())
        self.assertEqual(old.export(), head.export())
        legacy = head.state_dict()
        del legacy["_extra_state"]
        old.load_state_dict(legacy)
        for net in (old, old.upgrade(), old.upgrade(fallback=True)):
            self.assertEqual(CombatHead.restore(net.export()).export(), net.export())
            self.assertNotIn("movementIntent", json.loads(net.export()))
        bad = json.loads(old.upgrade().export())
        bad["movementIntent"] = head.movement_intent
        with self.assertRaisesRegex(ValueError, "combat-head/1"):
            CombatHead.restore(canonical(bad))
        bad = json.loads(raw)
        bad["movementIntent"]["window"] = 6
        with self.assertRaisesRegex(ValueError, "intent window"):
            CombatHead.restore(canonical(bad))

    @torch.no_grad()
    def test_intent_holds_execution_only_and_expires_on_tick_eight(self):
        e = self.duel()
        net = CombatHead(weapons=False).float()
        net.movement_intent = dict(schema="movement-intent/1", mode="fixed", weights=[], window=8)
        h = torch.zeros(1, 64)
        f, legal, _ = e.combat_features(0)
        def choose_move(action, sample=False):
            net.logits.bias.fill_(-20.)
            net.logits.bias[action] = 20.
            return combat_decide(net, h, f, legal, sample, env=e)
        self.assertEqual(choose_move(0)[0][0], 0)
        for tick in range(1, 9):
            e.t = tick
            act, (lp, proposal), _, _ = choose_move(1, sample=True)
            self.assertEqual(act[0], 0 if tick < 8 else 1)
            self.assertEqual(proposal.item(), 1)
            self.assertAlmostEqual(lp.item(), 0.)
        e.t += 1
        e.throw_stun[0] = 1.
        self.assertEqual(choose_move(2)[0][0], 2)
        e.tier = 8
        e.throw_stun[0] = 0.
        self.assertEqual(choose_move(0)[0][0], 0)
        self.assertEqual(choose_move(1)[0][0], 1)

    def test_weapon_choice_spends_only_the_requested_magazine(self):
        i = 0, 0, 0
        for act in (6, 7):
            e = self.duel()
            e.mag.loaded[i], e.mag.spares[i] = 0., 2
            e.mag.backup_loaded[i], e.mag.backup_spares[i] = .5, 1
            f, legal, _ = e.combat_features(0, weapons=True)
            np.testing.assert_array_equal(f[0, 18:23], [0., .5, 1, 1, 0])
            np.testing.assert_array_equal(legal[0, [0, 1, 2, 6, 7]], [False, False, False, True, True])
            e._set_combat(0, np.array([act]))
            if act == 6:
                self.assertTrue(e.mag.secondary[i])
                self.assertEqual((e.mag.loaded[i], e.mag.spares[i], e.mag.backup_spares[i]), (.5, 1, 2))
                self.assertEqual(e.metrics["weaponSwitches"], 1)
                e._substep()
                self.assertFalse(e.shot[i])
            else:
                e.fire_at[:] = np.inf
                for _ in range(round(2. / e.dt)):
                    e._substep()
                self.assertFalse(e.mag.secondary[i])
                self.assertEqual((e.mag.loaded[i], e.mag.spares[i], e.mag.backup_loaded[i]), (1., 1, .5))
                self.assertEqual(e.metrics["reloads"], 1)

    def test_weapon_control_masks_and_cancels(self):
        e = self.duel()
        i = 0, 0, 0
        e.knife[i] = True
        e.mag.loaded[i] = e.mag.backup_loaded[i] = 1.
        e.local_x[1] = 55.
        e._sense_both()
        _, legal, _ = e.combat_features(0, weapons=True)
        np.testing.assert_array_equal(legal[0, 6:], [True, False, True])
        e._set_combat(0, np.array([8]))
        e._substep()
        self.assertTrue(e.melee[i])
        self.assertFalse(e.shot[i])
        # Smoke only breaks contact beyond 140px. The knife no longer backs away.
        e.local_x[1] = 300.
        e.smoke[0, 0] = 10.
        e._sense_both()
        self.assertEqual(e.combat_act[i], -1)
        self.assertFalse(e.combat_features(0, weapons=True)[1][0, 6:].any())
        e = self.duel()
        e.mag.loaded[i] = e.mag.backup_loaded[i] = 0.
        e.mag.spares[i] = e.mag.backup_spares[i] = 0
        self.assertFalse(e.combat_features(0, weapons=True)[1][0, 6:8].any())
        e._set_combat(0, np.array([6]))
        self.assertFalse(e.mag.secondary[i])

    def test_v2_does_not_implicitly_reload_or_swap_during_another_action(self):
        e = self.duel()
        i = 0, 0, 0
        e.mag.loaded[i] = 0.
        e.mag.spares[i] = 2
        e.mag.advance(3., e.alive, controlled=True)
        self.assertEqual(e.mag.loaded[i], 0.)
        e.mag.spares[i] = 0
        e.mag.advance(3., e.alive, controlled=True)
        self.assertFalse(e.mag.secondary[i])
        e.mag.advance(3., e.alive)
        self.assertTrue(e.mag.secondary[i])

    def test_weapon_throw_commits_but_rechecks_allies(self):
        for block in (False, True):
            e = self.duel(n0=2)
            i = 0, 0, 0
            e.grenades[i] = (grenade_profile("deep_f1_weapon"),)
            self.assertTrue(e.combat_features(0, weapons=True)[1][0, 3])
            e._set_combat(0, np.array([3, -1]))
            e._substep()
            if block:
                e.local_x[0, 0, 1] = 350.
            e._substep()
            self.assertEqual(e.metrics["throws"], int(not block))
            self.assertEqual(e.frags[i], int(block))

    def test_roster_and_ammo_inputs_on_both_sides(self):
        e = Arena5v5(self.m, 2, 1, n0=5, n1=5, openings=[(1, 6)] * 2)
        # Exercise the three-stack leader variant regardless of the sampled ItemSet.
        e.mag.spares[0, 1, 0] = e.mag.spares[1, 0, 0] = 6
        e.ammo = e.mag.ratio
        e.at[:] = e.seg[:] = 0
        e._sense_both()
        for side, obs in enumerate((e.observe_defender(), e.observe_attacker())):
            extra = obs[2].reshape(2, 5, -1)
            feats = e.combat_features(side)[0].reshape(2, 5, 18)
            np.testing.assert_array_equal(extra[:, :, 10], 0.)
            np.testing.assert_array_equal(extra[:, :, 11], [[1, 0, 0, 0, 1]] * 2)
            np.testing.assert_array_equal(feats[:, :, 6], extra[:, :, 11])
            np.testing.assert_array_equal(feats[:, :, 1], extra[:, :, 6])
            np.testing.assert_allclose(extra[side, :, 6], [.65] * 4 + [.65 + .35 * 2/3])
            np.testing.assert_allclose(extra[1-side, :, 6], [1.] + [.65 + .35 * 2/3] * 4)

    def test_heat_only_masks_hidden_details_and_never_grants_visual_fire(self):
        e = self.arena(n0=1, n1=2)
        e.has_thermal[0] = True
        e.high_pen_layers[0] = 3
        e.at[1] = e.seg[1] = [1, 2]
        e.local_x[1, 0, 0] = 180.
        e._sense_both()
        f, legal, active = e.combat_features(0)
        self.assertTrue(active[0])
        np.testing.assert_array_equal(legal[0], [0, 0, 1, 0, 0, 1])
        np.testing.assert_array_equal(f[0, [13, 14, 17]], [0., .5, 0.])
        e.hp[1] *= .1
        e.at[1] = e.seg[1] = 1
        e.local_x[1] = [200., 210.]
        e._sense_both()
        np.testing.assert_array_equal(e.combat_features(0)[0], f)
        for action in (0, 1, 5):  # no recent identification for a thermal shot
            e._set_combat(0, np.array([action]))
            e._substep()
            self.assertFalse(e.shot[0].any())

    def test_loss_uses_last_point_until_expiry_and_cannot_track(self):
        e = self.duel()
        e.smoke[:] = 8.
        e.t += 1
        e._sense_both()
        f, legal, active = e.combat_features(0)
        self.assertTrue(active[0] and legal[0, 5])
        np.testing.assert_array_equal(f[0, [11, 13, 14, 15, 17]], [.5, 0., .5, 1., 0.])
        e._set_combat(0, np.array([5]))
        e.at[1] = e.seg[1] = 1
        e.hp[1] *= .8
        e.t += int(.25 / ARENA_DT)
        e._sense_both()
        np.testing.assert_array_equal(e.combat_features(0)[0], f)
        hp = e.hp[1].copy()
        e._substep()
        self.assertTrue(e.shot[0].all())
        np.testing.assert_array_equal(e.hp[1], hp)
        e.t = int((e.lost_at[0, 0, 0] + 3.) / ARENA_DT)
        e._sense_both()
        f, legal, active = e.combat_features(0)
        self.assertFalse(legal.any() or active.any())
        for sample in (True, False):
            act = combat_decide(CombatHead(weapons=False).float(), torch.zeros(1, 64, dtype=torch.float32), f, legal, sample)[0]
            self.assertEqual(act[0], -1)

    def test_smoke_and_visible_priority(self):
        e = self.duel(n1=2)
        e.at[1, 0, 1] = e.seg[1, 0, 1] = 1
        e.local_x[1, 0, 1] = 0.
        e.hp[1, 0, 1] *= .1
        e.smoke[0, 0] = 5.
        e.has_thermal[0] = True
        e._sense_both()
        f, legal, _ = e.combat_features(0)
        np.testing.assert_array_equal(f[0, [11, 14, 15, 17]], [.5, 1., 1., 1.])
        self.assertTrue(legal[0, 0] and legal[0, 1] and not legal[0, 5])
        e.has_thermal[0] = False
        e._sense_both()
        self.assertFalse(e.combat_features(0)[1][0, 0])
        e.local_x[1, 0, 0] = 130.
        e._sense_both()
        self.assertTrue(e.combat_features(0)[1][0, 0])

    def test_room_fire_does_not_hit_a_hidden_low_health_target(self):
        e = self.duel(n1=2)
        e.local_x[1, 0, 0] = 110.
        e.hp[1, 0, 1] *= .6
        e.medicine.fill(0)
        e.smoke[0, 0] = 5.
        e.speed.fill(0.)  # Isolate target selection from the fallback retreat out of smoke range.
        e._sense_both()
        hp = e.hp.copy()
        e._substep()
        self.assertLess(e.hp[1, 0, 0], hp[1, 0, 0])
        self.assertEqual(e.hp[1, 0, 1], hp[1, 0, 1])

    def test_suppression_line_and_ambiguous_heat(self):
        e = self.duel(n0=2, n1=2)
        e.local_x[0, 0, 1] = 250.
        e.smoke[0, 0] = 5.
        e._sense_both()
        self.assertFalse(e.combat_features(0)[1][0, 5])
        e.local_x[0, 0, 1] = -50.
        e._sense_both()
        self.assertTrue(e.combat_features(0)[1][0, 5])
        e.has_thermal[0, 0, 0] = True
        e.high_pen_layers[0, 0, 0] = 1
        # The 280px thermal cell must land inside the test target hull.
        self.m.xy[1, 0] = 560.
        e.at[1] = e.seg[1] = 1
        e.local_x[1] = 400.
        e._sense_both()
        e._set_combat(0, np.array([5, -1]))
        e._substep()
        self.assertFalse(e.shot[0, 0, 0])
        e.local_x[1, 0, 1] = 750.
        e._sense_both()
        e._set_combat(0, np.array([5, -1]))
        e._substep()
        self.assertTrue(e.shot[0, 0, 0])

    def test_throws_recheck_ally_cooldown_and_visibility(self):
        e = self.duel(n0=2)
        self.assertTrue(e.combat_features(0)[1][0, 3])
        e._set_combat(0, np.array([3, -1]))
        e.local_x[0, 0, 1] = 350.
        self.assertFalse(e.combat_features(0)[1][0, 3])
        e._substep()
        self.assertEqual(e.frags[0, 0, 0], 1)
        e.local_x[0, 0, 1] = 0.
        e.frag_cd[0] = e.t * ARENA_DT
        self.assertFalse(e.combat_features(0)[1][0, 3])
        e.frag_cd[0] = -99.
        e.smoke[0, 0] = 10.
        e._substep()
        self.assertEqual(e.frags[0, 0, 0], 1)

    def test_native_retreat_respects_hold_and_spacing_respects_actor_order(self):
        e = self.duel()
        e.local_x[1] = 180.
        e._sense_both()
        e._advance_units(0, 0.)
        self.assertLess(e.local_x[0, 0, 0], 0.)
        e = self.duel()
        e.local_x[1] = 180.
        e._sense_both()
        e._set_combat(0, np.array([0]))
        e._advance_units(0, 0.)
        self.assertEqual(e.local_x[0, 0, 0], 0.)
        e = self.duel(n0=3)
        e.spacing_retry.fill(0.)
        e.spacing_until.fill(0.)
        e.actor_id[0, 0] = [3, 1, 2]
        e._sense_both()
        np.testing.assert_array_equal(e.spacing_until[0, 0], [.85, 0., .85])
        self.assertEqual(e.spacing_x[0, 0, 0], -140.)

    def test_charge_loses_progress_without_a_safe_target(self):
        e = self.duel()
        i = 0, 0, 0
        g = grenade_profile("deep_f1_weapon")
        e.grenades[i] = (g,)
        e._set_combat(0, np.array([3]))
        e._substep()
        self.assertEqual(e.throw_charge[(*i, 0)], e.dt)
        self.assertEqual(e.frags[i], 1)
        e._set_combat(0, np.array([0]))
        e._substep()
        self.assertEqual(e.throw_charge[(*i, 0)], 0.)
        self.assertEqual(e.frags[i], 1)
        for _ in range(2):
            e._set_combat(0, np.array([3]))
            e._substep()
        self.assertEqual(e.frags[i], 0)
        self.assertEqual(len(e.live_grenades), 1)
        due = e.live_grenades[0][0]
        self.assertEqual(due, e.t * e.dt + 4.)
        e.alive[i] = False
        xy = e._positions()
        e._grenade_effects(due - .5, xy)
        self.assertGreater(e.escape_until[1, 0, 0], due - .5)
        before = e.hp[1, 0, 0]
        e._grenade_effects(due, xy)
        self.assertLess(e.hp[1, 0, 0], before)
        self.assertFalse(e.live_grenades)

    def test_launcher_fires_once_and_does_not_spend_a_rifle_magazine(self):
        e = self.duel()
        i = 0, 0, 0
        shell = dict(id="deep_gl40", ammo="deep_40mmgrenade_he", rounds=1, spares=4)
        self.assertIsNone(loaded_launcher(dict(firearms=[dict(shell, rounds=0)])))
        e.launcher[i] = loaded_launcher(dict(firearms=[shell]))
        self.assertEqual((e.launcher[i].direct, e.launcher[i].fragments), (300., 350.))
        before = e.mag.loaded[i]
        e._substep()
        self.assertTrue(e.shot[i])
        self.assertEqual(e.mag.loaded[i], before)
        self.assertIsNone(e.launcher[i])
        e._substep()
        self.assertEqual(e.metrics["launcherShots"], 1)
        self.assertFalse(e.live_grenades)
        self.assertIn(("torso", "Shrapnel_residue"), e.armor[1, 0, 0].corrections)

    def test_holstered_round_counts_as_available_for_combat_head(self):
        e = self.duel()
        e.mag.loaded[0] = 0.
        e.mag.backup_loaded[0] = 1.
        f, legal, _ = e.combat_features(0)
        self.assertTrue(f[0, 2] and legal[0, 1])

    def test_empty_gun_is_not_a_spare_and_cannot_shoot(self):
        e = self.duel()
        e.mag.loaded[0] = e.mag.backup_loaded[0] = 0.
        e.mag.spares[0] = 5
        e.ammo = e.mag.ratio
        f, legal, _ = e.combat_features(0)
        self.assertAlmostEqual(f[0, 1], .35)
        self.assertFalse(f[0, 2] or legal[0, 1])
        e._substep()
        self.assertFalse(e.shot[0].any())
        np.testing.assert_array_equal(e.hp[1], e.max_hp[1])
        mag = Ammunition([0, 1, 3])
        mag.loaded[:] = [0., 0., .4]
        for _ in range(3):
            mag.advance(.5, np.ones(3, bool))
        np.testing.assert_array_equal(mag.loaded, [0., 0., .4])
        mag.advance(.5, np.ones(3, bool))
        np.testing.assert_array_equal(mag.loaded, [0., 1., .4])
        np.testing.assert_array_equal(mag.spares, [0, 0, 3])

    def test_vest_spares_and_sidearm_are_distinct_from_readiness(self):
        e = self.duel()
        mag = e.mag
        i = (1, 0, 0)  # Coalition leader has no top-level spare slots.
        mag.spares[i], mag.backup_spares[i] = 4, 1  # SCAR-H + FN57 reserve counts.
        self.assertEqual(mag.ratio[i], .65)
        mag.loaded[i] = 0.
        self.assertEqual(mag.ratio[i], .65)
        for _ in range(4):
            mag.advance(.5, e.alive)
        self.assertEqual((mag.loaded[i], mag.backup_loaded[i]), (1., 1.))
        self.assertEqual((mag.spares[i], mag.backup_spares[i]), (3, 1))
        self.assertFalse(mag.secondary[i])
        mag.spares[i] = 0
        mag.loaded[i] = 0.
        mag.advance(.5, e.alive)
        self.assertTrue(mag.secondary[i])
        self.assertEqual((mag.loaded[i], mag.backup_loaded[i]), (1., 0.))
        self.assertEqual((mag.spares[i], mag.backup_spares[i]), (1, 0))
        mag.loaded[i] = 0.
        self.assertEqual(mag.ratio[i], 0.)
        for _ in range(4):
            mag.advance(.5, e.alive)
        self.assertEqual((mag.loaded[i], mag.spares[i], mag.backup_spares[i]), (1., 0, 0))
        mag.loaded[i] = 0.
        for _ in range(4):
            mag.advance(.5, e.alive)
        self.assertEqual((mag.loaded[i], mag.spares[i], mag.backup_spares[i]), (0., 0, 0))

    def test_empty_squad_cannot_accumulate_fire_in_hunt_or_sector(self):
        for mode in ("hunt", "sector"):
            e = Batch(self.m, 1, 46, mode, 2, lock_rate=0)
            e.at[:] = e.segment[:] = e.prey[:] = e.destination[:] = 0
            e.wait[:] = 100
            e.mag.loaded[:] = e.mag.spares[:] = 0
            e.ammo = e.mag.ratio
            if e.ord_n:
                e.ord_at[:] = e.ord_seg[:] = 0
                e.ord_mag.loaded[:] = e.ord_mag.spares[:] = 0
            e._sense(np.array([False]))
            for _ in range(4):
                e.step(handwritten_follow(e.observe()), np.array([2]))
            self.assertFalse(e.engage.any() or e.ammo.any())

    def test_stale_commands_are_cleared_on_loss(self):
        e = self.duel()
        e._set_combat(0, np.array([1]))
        e.smoke[0, 0] = 4.
        e._sense_both()
        e.smoke[0, 0] = 0.
        e._sense_both()
        e._advance_units(0, 0.)
        self.assertEqual(e.combat_act[0, 0, 0], -1)
        self.assertEqual(e.local_x[0, 0, 0], 0.)

    def test_hold_and_push_move_without_damage_multipliers(self):
        positions, damage = [], []
        for action in (0, 1):
            e = self.duel()
            e.move_chance = 1.
            e._set_combat(0, np.array([action]))
            e._set_combat(1, np.array([0]))
            e._substep()
            positions.append(e.unit_world_xy(0)[0][0, 0])
            damage.append(e.max_hp - e.hp)
            self.assertTrue(e.shot.all())
            self.assertEqual(e.cover_room[0, 0, 0], -1)
        self.assertEqual(positions[0], 0.)
        self.assertGreater(positions[1], positions[0])
        np.testing.assert_allclose(*damage)
        e = self.duel()
        e.local_x[1] = 139.
        e._sense_both()
        e._set_combat(0, np.array([1]))
        e._advance_units(0, 0.)
        self.assertEqual(e.local_x[0, 0, 0], 0.)

    def test_patrol_sampling_temperature_exploration_and_keep(self):
        scores = np.zeros((8, 3))
        legal = np.ones_like(scores, bool)
        ids = np.arange(1, 9)
        np.testing.assert_array_equal(native_choice(scores, legal, ids, 3.25, 7), [1, 1, 1, 0, 1, 1, 2, 2])
        np.testing.assert_array_equal(native_choice(scores, legal, ids, 3.25, 7, combat=True), [1, 2, 0, 1, 2, 0, 1, 2])
        keep = np.zeros_like(legal)
        keep[:, 2] = True
        legal[0] = False
        np.testing.assert_array_equal(native_choice(scores, legal, ids, 3.25, 8, keep=keep), [-1] + [2] * 7)
        own = np.array([[-np.inf, -np.inf, 5., 20., 21.]] * 2)
        peer = np.array([[-np.inf, 50., 1., 1., 1.]] * 2)
        np.testing.assert_allclose(exploration_bonus(own, peer, 50., np.array([False, True])),
                                   [[.45, .28, .28, .15, 0.], [0.] * 5])

    def test_patrol_deadline_preserves_goal_g2_and_memory(self):
        e = self.arena(n0=1)
        e.speed.fill(0.)
        e.actor_id.fill(7)
        act = np.array([1])
        e.step(act, None, np.array([4]))
        self.assert_wait(e.observe_defender(), np.array([0]))
        self.assertAlmostEqual(e.next_patrol[0, 0, 0], .55)
        g2 = {key: np.array([0.]) for key in ("slot", "claim", "run", "seal", "breach")}
        e.step(np.array([2]), None, np.array([3]), g2_def=g2)
        self.assertEqual(e.goal[0, 0, 0], 1)
        self.assertEqual(e.g2_claim[0, 0, 0], 1.)
        self.assertFalse(e.patrol_due(0).any())
        e.t += 1
        self.assertTrue(e.patrol_due(0).all())
        self.assertEqual(e.observe_defender()[1][0, 9], .75)
        e.next_patrol.fill(4.)
        e.personal_clue[0] = 2
        self.assertTrue(e.patrol_due(0).all())

    def test_high_tier_patrol_combat_and_two_door_entry(self):
        e = Arena5v5(self.m, 1, 1, n0=2, n1=1, tier=8, openings=[(1, 6)])
        e.has_thermal.fill(False)
        e.personal_clue.fill(-1)
        e.listen_until.fill(0.)
        e.actor_id.fill(7)
        e.speed.fill(0.)
        e.step(np.array([1, 1]), np.array([0]), np.array([4]))
        self.assertAlmostEqual(e.next_patrol[0, 0, 0], .2)
        e.at[:] = e.seg[:] = 0
        e._sense_both()
        e._set_combat(0, np.array([0, 0]))
        self.assertTrue((e.combat_act[0] == 0).all())
        e.t += 4
        self.assertFalse(e.combat_features(0)[2].any())
        e._set_combat(0, np.array([-1, -1]))
        self.assertTrue((e.combat_act[0] == 0).all())
        e.t += 1
        self.assertTrue(e.combat_features(0)[2].all())
        e.in_contact.fill(False)
        e.roles[0][1] = 4
        e.at[0] = [0, 2]
        e.goal[0] = e.personal_clue[0] = 1
        e.cue_confirmed[0] = True
        e.map.doors[[0, 2], 1] = True
        e.map.cost[2, 1] = 600.
        np.testing.assert_array_equal(e._entry_wait(0, 2, 2.), [[True, False]])
        self.assertFalse(e._entry_wait(0, 2, 3.5).any())
        self.assertFalse(e._entry_wait(0, 2, 4.).any())

    def test_one_way_report_cannot_issue_order_or_share_readiness(self):
        e = self.arena()
        e.at[0, 0, 1] = e.seg[0, 0, 1] = 5
        e.radio_rx[0, 0, 1] = False
        e.ammo[0, 0] = [1., .1]
        e._sense_both()
        self.assertTrue(e.personal_clue[0, 0, 0] >= 0)
        self.assertEqual(e.visual[0, 0, 0], -1)
        self.assertFalse(e.linked[0, 0, 0, 1])
        self.assertEqual(e.defender_cmd_features(np.array([1]))[0, 10], 0.)
        e.radio_rx[0, 0, 1] = True
        e._sense_both()
        self.assertTrue(e.linked[0, 0, 0, 1])
        self.assertAlmostEqual(e.defender_cmd_features(np.array([1]))[0, 10], .9)
        e.alive[0, 0, 1] = False
        e._sense_both()
        self.assertEqual(e.defender_cmd_features(np.array([1]))[0, 10], 0.)

    def test_no_remote_visits_or_claims_without_radio(self):
        e = self.arena()
        e.at[0, 0, 1] = e.seg[0, 0, 1] = 2
        e.radio_tx[0] = False
        e.speed.fill(0.)
        e.goal[0, 0, 0] = 3
        e._sense_both()
        e._substep()
        self.assertFalse(np.isfinite(e.peer0[1, 0]) or np.isfinite(e.claim0[1, 3]))
        e.at[0, 0, 1] = e.seg[0, 0, 1] = 0
        e._sense_both()
        self.assertTrue(e.linked[0, 0, 0, 1])

    def test_facing_darkness_and_first_shot_delay(self):
        e = self.duel()
        e.facing[0] = -1
        e._sense_both()
        self.assertEqual(e.visual[0, 0, 0], -1)
        e.night_vision.fill(False)
        e.light.fill(0.)
        e.facing[0] = 1
        e._sense_both()
        self.assertEqual(e.visual[0, 0, 0], -1)
        e.night_vision[0] = True
        e.heard_at.fill(-np.inf)
        e.last_seen_t.fill(-np.inf)
        e.lost_at.fill(-np.inf)
        e._sense_both()
        self.assertAlmostEqual(e.fire_at[0, 0, 0], .72)
        e._substep()
        self.assertFalse(e.shot[0].any())
        e._substep()
        e._substep()
        self.assertTrue(e.shot[0].any())

    def test_distinct_footstep_ranges_and_muffling(self):
        e = self.arena(False)
        e.local_x[1] = 300.
        e.hearing_gain[0, 0] = [1., 3.]
        e.motion[1] = True
        e._sense_both()
        np.testing.assert_array_equal(e.awake[0], [[False, True]])
        self.assertEqual(e.cue_xy[0, 0, 1, 0], 640.)
        self.assertFalse(e.patrol_due(0).any())
        e.t += 2
        e._sense_both()
        self.assertTrue(e.patrol_due(0)[0, 1])
        e.shot[1] = True
        e.motion[1] = False
        e.heard_at.fill(-np.inf)
        e._sense_both()
        self.assertFalse(e.awake[0].any())

    def test_cover_bleeding_reload_and_finite_treatment(self):
        e = self.duel()
        i = 0, 0, 0
        e.bleeding[i] = 21.
        e.tac[0]["heavyBleedThreshold"] = 25.
        e._cover(0, 0.)
        self.assertEqual(e.cover_until[i], 0.)
        e.tac[0]["heavyBleedThreshold"] = 20.
        e._cover(0, 0.)
        self.assertEqual(e.cover_until[i], 2.)
        e.mag.loaded[i] = e.mag.backup_loaded[i] = 0.
        e.tac[0]["reloadCoverDuration"] = 1.8
        e._cover(0, 3.)
        e._cover(0, 4.9)
        self.assertLessEqual(e.cover_until[i], 4.9)
        self.assertAlmostEqual(e.next_reload_cover[i], 8.9)
        e.medicine[i] = 1
        e.kit_duration[i] = 0.  # Last single-use bandage, not a multi-dose field kit.
        e.hp[i] = .4
        e.visual[i] = -1
        e._treat_injuries(e.live, 5., e.hp.copy())
        self.assertEqual(e.medicine[i], 0)
        treated = e.hp[i]
        self.assertGreater(treated, .4)
        e._treat_injuries(e.live, 12., e.hp.copy())
        # No second dose. Only the natural decay of the remaining bleeding recovers HP.
        self.assertAlmostEqual(e.hp[i] - treated, .1 * e.dt * .1 / e.vitality[i])

    def test_seal_only_closes_real_operable_doors(self):
        for door in (False, True):
            e = self.arena(n0=1)
            e.map.doors[0, 1] = e.map.operable[0, 1] = door
            e.fire[0, 0] = .9
            e.speed.fill(1000.)
            e.goal[0] = 1
            e._advance_units(0, 0.)
            self.assertEqual(e.metrics["seals"], int(door))
            self.assertFalse(e.door_open[0, 0, 1])
        losses = []
        for seal in (0., 1.):
            e = self.arena(n0=1)
            e.g2_seal[0] = seal
            e.fire[0, 0] = .9
            e._substep()
            losses.append(e.hp[0, 0, 0])
        self.assertEqual(*losses)

    def test_incapacitation_and_mutual_wipe(self):
        e = self.duel()
        e.incapacitated[1] = True
        e._substep()
        self.assertEqual(e.winner[0], 1)
        e = self.duel()
        e.hp.fill(.001)
        e._substep()
        self.assertFalse(e.alive.any())
        self.assertEqual(e.winner[0], 1)

    def test_return_link_loss_releases_active_order(self):
        e = self.arena()
        e.at[0, 0, 1] = e.seg[0, 0, 1] = 2
        e.goal[0, 0, 1] = e.watch[0, 0, 1] = 1
        e.until[0, 0, 1] = 8.
        e._sense_both()
        self.assertEqual(e.until[0, 0, 1], 8.)
        e.channel[0, 0, 1] = 2
        e._sense_both()
        self.assertEqual(e.until[0, 0, 1], 0.)
        self.assertEqual(e.goal[0, 0, 1], -1)
        self.assertEqual(e.watch[0, 0, 1], -1)

    def test_isolated_hulls_and_wide_candidate_sets(self):
        ships = {m.ship: m for m in library("train")}
        close = ships["deep_close_combat_4"]
        i = close.ids.index(153)
        self.assertFalse(close.legal[i].any())
        self.assertNotIn(i, close.spawn)
        self.assertFalse(close.legal[:, i].any())
        for ship in ("deep_frozen_armory", "deep_meet_on_the_battleground"):
            m = ships[ship]
            self.assertGreater(m.pt_count.max(), 12)
            self.assertLessEqual(m.pt_count.max(), 64)
            np.testing.assert_array_equal(m.pt_valid.sum(1), m.pt_count)
        e = Arena5v5(close, 64, 17)
        self.assertTrue(close.reachable[e.core, e.entry].all())

    def test_g2_and_tactics_score_with_current_combat_head(self):
        import selfplay_train as train
        combat, maps = object(), [self.m]
        rng = np.random.default_rng(14)
        g2 = train.ModuleHeads.restore((train.WEIGHTS / "g2_model.json").read_bytes())
        def score(*args, **kwargs):
            self.assertIs(kwargs["combat_def_net"], combat)
            if args[6] == "neural":
                self.assertIs(kwargs["combat_atk_net"], combat)
            return dict(defWinRate=.5, atkWinRate=.5)
        with patch.object(train, "eval_5v5", side_effect=score) as calls:
            train.fine_tune_g2(g2, None, None, None, maps, maps, maps, rng, 21, rounds=0, combat_net=combat)
            self.assertTrue(calls.called)
            calls.reset_mock()
            train.evolve_tactics(train.DEFAULT_TACTICS, None, None, None, g2, maps, maps, rng, combat_net=combat)
            self.assertTrue(calls.called)

    def test_legacy_room_damage_scale_is_not_reused(self):
        self.assertEqual(weapon_scale({"weaponScale": .3}), 1.)
        self.assertEqual(weapon_scale({"weaponScale": .3, "damageModel": DAMAGE_MODEL}), .3)

    def test_calibration_uses_contact_exposure(self):
        def frame(hp):
            return dict(units=[dict(id="1", role="Assault", alive="1", eng="1", hp=hp, ammo=1, hull="1")])
        ep = dict(seconds=1., winner="timeout", frames=[frame(1.), frame(.95)])
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "samples.jsonl"
            path.write_text(json.dumps(ep))
            a = calibrate(path, Path(tmp) / "a.json")
            ep["winner"] = "team0"
            path.write_text(json.dumps(ep))
            b = calibrate(path, Path(tmp) / "b.json")
            self.assertEqual(a["damagePerContactSecond"], .05)
            self.assertEqual(a["damagePerContactSecond"], b["damagePerContactSecond"])
            ep["job"] = dict(map="deep_close_combat_4", seed=1, home=114, target=142)
            path.write_text(json.dumps(ep))
            paired = Path(tmp) / "paired.json"
            row = dict(map="deep_close_combat_4", seed=1, home=114, entry=142, hpLost=1., contactSeconds=10.)
            paired.write_text(json.dumps(dict(damageModel=DAMAGE_MODEL, weaponScale=1., rows=[row])))
            fit = calibrate(path, Path(tmp) / "fit.json", paired=paired)
            self.assertEqual(fit["weaponScale"], .5)
            for mismatch in (dict(seed=2), dict(tier=9)):
                with self.subTest(mismatch=mismatch):
                    paired.write_text(json.dumps(dict(damageModel=DAMAGE_MODEL, weaponScale=1., rows=[row | mismatch])))
                    with self.assertRaisesRegex(ValueError, "matching training starts"):
                        calibrate(path, Path(tmp) / "bad.json", paired=paired)


if __name__ == "__main__":
    unittest.main()
