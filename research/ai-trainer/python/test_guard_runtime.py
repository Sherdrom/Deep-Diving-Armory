"""Deterministic regressions for the room-level guard simulators."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
import torch

from calibrate_arena import calibrate
from eval_sim import decode, logits, next_memory, tensors
from graph_torch import CombatHead, choose
from guard_runtime import Ammunition, footsteps, orders
from selfplay_train import combat_decide
from selfplay_env import Arena5v5, DT as ARENA_DT
from sim_env import Batch, DT, handwritten_follow
from verify_sim import lock_layout


class GuardRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.m = lock_layout()

    def arena(self, sparring=True, n0=2, n1=1):
        e = Arena5v5(self.m, 1, 50, n0=n0, n1=n1, sparring=sparring, openings=[(1, 6)])
        e.locked[:] = -1
        e.has_thermal[:] = e.trans_wall[:] = False
        e.water[:] = e.breach[:] = e.fire[:] = 0
        e.clue_at[:] = e.last_seen_t[:] = -np.inf
        e.clue[:] = -1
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
        e.t += 1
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
        self.assertEqual(e.claim0[1, 3], .5)
        e._substep()
        self.assertEqual(e.peer0[1, 0], .5)
        e.goal[0, 0, 0] = 1
        e.speed.fill(1000.)
        e._substep()
        self.assertEqual(e.peer0[1, 1], 1.5)
        self.assertEqual(e.claim0[1, 1], 1.5)
        self.assertEqual(e.claim0[1, 3], .5)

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
        for i in range(6):
            e._advance_units(0, i * ARENA_DT)
        self.assertLess(e.mag.loaded[0, 0, 0], 1.)  # sidearm can keep readiness full
        self.assertEqual(e.retry[0, 0, 0, 1], 22.5)
        self.assertEqual(e.goal[0, 0, 1], 1)
        for i in range(6, 9):
            e._advance_units(0, i * ARENA_DT)
        self.assertEqual(e.retry[0, 0, 1, 1], 24.)
        self.assertEqual(e.order_ready[0, 0, 1], 7.)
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
        for i in range(9):
            e._advance_units(0, i * ARENA_DT)
        e.t = 8
        self.assertFalse(e.observe_defender()[3][1, 1])
        # The leader's next directive must not reissue the failed order.
        e.t = 15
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
        e._sense_both()
        return e

    def test_roster_and_ammo_inputs_on_both_sides(self):
        e = Arena5v5(self.m, 2, 1, n0=5, n1=5, openings=[(1, 6)] * 2)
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
            act = combat_decide(CombatHead().float(), torch.zeros(1, 64, dtype=torch.float32), f, legal, sample)[0]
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
        e.smoke[0, 0] = 5.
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
        self.assertEqual(mag.ratio[i], .65)
        mag.loaded[i] = 0.
        self.assertEqual(mag.ratio[i], .65)
        mag.advance(.5, e.alive)
        self.assertEqual((mag.loaded[i], mag.backup_loaded[i]), (1., 0.))
        self.assertEqual((mag.spares[i], mag.backup_spares[i]), (1, 4))
        mag.loaded[i] = 0.
        self.assertEqual(mag.ratio[i], 0.)
        for _ in range(4):
            mag.advance(.5, e.alive)
        self.assertEqual((mag.loaded[i], mag.spares[i], mag.backup_spares[i]), (1., 0, 4))
        mag.loaded[i] = 0.
        for _ in range(4):
            mag.advance(.5, e.alive)
        self.assertEqual((mag.loaded[i], mag.spares[i], mag.backup_spares[i]), (1., 3, 0))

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
            paired.write_text(json.dumps(dict(weaponScale=1., rows=[row])))
            fit = calibrate(path, Path(tmp) / "fit.json", paired=paired)
            self.assertEqual(fit["weaponScale"], .5)
            row["seed"] = 2
            paired.write_text(json.dumps(dict(weaponScale=1., rows=[row])))
            with self.assertRaises(ValueError):
                calibrate(path, Path(tmp) / "bad.json", paired=paired)


if __name__ == "__main__":
    unittest.main()
