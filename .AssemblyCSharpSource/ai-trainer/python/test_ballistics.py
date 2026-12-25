"""Deterministic checks against the active DDA presets and arena firing clock."""
from dataclasses import replace
import unittest
from unittest.mock import Mock

import numpy as np

from ballistics import (Protection, effective_vitality, field_kit, grenade_profile, grenades,
                        gun_profile, layer, loadout, passive_multiplier)
from calibrate_arena import hull_samples, round_drops
from guard_runtime import weapon_scale
from selfplay_env import Arena5v5
from verify_sim import lock_layout, native_tempo


def vest(plate, condition=100):
    return dict(shell=dict(id="deep_tactec"), plates=[dict(id=plate, condition=condition), None, None])


class BallisticTests(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(5)
        self.rifle = gun_profile("deep_c8-sfw", "556x45round_tit", 30)
        self.pistol = gun_profile("deep_m1911", "45acpround_tit", 7)

    def test_projectile_falloff_and_underwater_chip(self):
        args = "deep_m4_super90", "deep_12shell_tit", 7
        shell = gun_profile(*args)
        self.assertEqual((shell.pellets, shell.penetration, shell.damage), (9, 5, 14.))
        for distance, expected in [(10, 1.), (600, 1.), (900, .525), (1200, .05), (2000, .05)]:
            self.assertAlmostEqual(shell.falloff(distance), expected)
            self.assertAlmostEqual(shell.falloff(distance, True), expected * .5)
        self.assertEqual(self.rifle.falloff(2000), 1.)
        self.assertEqual(gun_profile(*args, ("chip_gun_in_water",)).falloff(100, True), 1.)

    def test_high_penetration_requires_round_and_structural_capacity(self):
        ap = gun_profile("deep_ak12", "545x39round_7n39", 30)
        upgraded = gun_profile("deep_ak12", "545x39round_7n39", 30, ("chip_bodyshot",))
        self.assertEqual((ap.layers, ap.penetration, upgraded.penetration), (1, 9, 10))
        self.assertEqual(gun_profile("deep_ak12", "545x39round_phy", 30).layers, 0)

    def test_plate_is_before_carrier_and_breaking_hit_passes(self):
        full = Protection(vest("deep_plate_composite_6"), None)
        worn = Protection(vest("deep_plate_composite_6", .1), None)
        blocked, bleed = full.impact(self.pistol, "torso", self.rng)
        self.assertAlmostEqual(blocked, .015)
        self.assertEqual(bleed, 0.)
        hit, bleed = worn.impact(self.pistol, "torso", self.rng)
        self.assertGreater(hit, blocked)
        self.assertGreater(bleed, 0.)
        self.assertEqual(worn.slots["body"][1][0].condition, 0.)
        self.assertAlmostEqual(full.slots["body"][1][0].condition, 100 - 1.5 * 100 / 80)
        # Matching class penetrates, with both after-effect multipliers.
        loss, _ = full.impact(self.rifle, "torso", self.rng)
        bare = Protection(dict(shell=dict(id="deep_tactec")), None)
        self.assertAlmostEqual(loss, .5 * bare.impact(self.rifle, "torso", self.rng)[0])

    def test_inserted_plate_requires_an_actual_carrier(self):
        plate = dict(id="deep_plate_metal_9")
        naked = Protection(dict(plates=[plate]), None)
        helmet = Protection(None, dict(shell=dict(id="deep_altyn"), plates=[plate]))
        self.assertIsNone(naked.slots["body"][1][0])
        self.assertIsNone(helmet.slots["head"][1][0])
        self.assertAlmostEqual(naked.impact(self.pistol, "torso", self.rng)[0],
                               Protection(None, None).impact(self.pistol, "torso", self.rng)[0])
        vest_only = Protection(dict(shell=dict(id="deep_tactec"), plates=[plate]), None)
        self.assertIsNotNone(vest_only.slots["body"][1][0])
        self.assertIsNone(vest_only.slots["body"][1][1])

    def test_limb_slots_correction_limit_and_visor(self):
        body = vest("deep_plate_metal_9")
        body["plates"][1] = dict(id="deep_plate_metal_arm_8")
        p = Protection(body, dict(shell=dict(id="deep_altyn", raised=True)))
        self.assertIsNone(p.slots["head"][0])
        self.assertAlmostEqual(p.impact(self.pistol, "torso", self.rng)[0], .03)
        self.assertAlmostEqual(sum(p.impact(self.pistol, "leftarm", self.rng)[0] for _ in range(8)), .10)
        self.assertGreater(p.impact(self.pistol, "rightarm", self.rng)[0], 0.)
        self.assertAlmostEqual(p.impact(self.pistol, "leftleg", self.rng)[0], .0825)
        self.assertEqual(p.slots["body"][1][0].condition, 100.)
        smg = gun_profile("deep_mac10", "45acpround_tit", 30)
        naked = Protection(None, None)
        self.assertAlmostEqual(naked.impact(smg, "leftleg", self.rng)[0],
                               1.5 * naked.impact(smg, "torso", self.rng)[0])

    def test_correction_recovery_is_capped_and_smoke_spares_bleeding(self):
        p = Protection(vest("deep_plate_metal_9"), None)
        loss, bleed = p.impact(self.pistol, "torso", self.rng)
        self.assertEqual(bleed, 0.)
        self.assertAlmostEqual(p.recover(2.), .004)
        self.assertAlmostEqual(p.recover(30.), loss - .004)
        self.assertFalse(p.corrections)
        bare, bleeding = p.impact(self.pistol, "leftleg", self.rng)
        obscured, other = p.impact(self.pistol, "leftleg", self.rng, smoke=True)
        self.assertEqual((obscured, other), (.5 * bare, bleeding))
        self.assertEqual(p.recover(30.), 0.)

    def test_ceramic_ricochet_and_force_override(self):
        plate = layer(dict(id="deep_plate_ceramic_6", condition=50))
        rng = Mock()
        rng.random.return_value = 0.
        self.assertEqual(plate.apply(50., 7, rng), (0, 0., 0.))
        self.assertEqual(plate.condition, 50.)
        self.assertEqual(plate.apply(50., 8, rng), (8, .8, 0.))
        self.assertAlmostEqual(plate.condition, 50. - 2.5 * 10000 / 60 / 50)
        rng.random.assert_called_once()

    def test_new_and_legacy_openings_do_not_invent_pending_items(self):
        old = dict(guns=["deep_FN57"], items=["deep_FN57", "ghost_suit"])
        guns, armor = loadout("ghost", 1, old, self.rng)
        self.assertEqual([g.ammo for g, _, _ in guns], ["57x28round_phy"])
        self.assertIsNone(armor.slots["body"][0])
        snap = dict(old, body=vest("deep_plate_ceramic_6", 15), suit=None, head=None, maxVitality=120,
                    firearms=[dict(id="deep_FN57", ammo="57x28round_phy", rounds=20, capacity=20, spares=2),
                              dict(id="deep_AWM", ammo="338lmround_tit", rounds=4, capacity=10, spares=1)])
        guns, armor = loadout("ghost", 1, snap, self.rng)
        self.assertEqual((guns[0][0].name, guns[0][1:]), ("deep_awm", (.4, 1)))
        self.assertEqual(armor.slots["body"][1][0].condition, 15.)
        self.assertEqual(armor.vitality, 120.)
        snap["firearms"][0]["rounds"] = 21
        with self.assertRaises(ValueError):
            loadout("ghost", 1, snap, self.rng)

    def arena(self, tier=7):
        return Arena5v5(lock_layout(), 1, 5, n0=1, n1=1, openings=[(1, 6)], tier=tier)

    def test_trigger_cadence_across_ticks_and_no_banked_rounds(self):
        i = (0, 0, 0)
        for tier in (7, 9):
            e = self.arena(tier)
            e.armament[i] = (replace(self.rifle, interval=.1), self.pistol)
            samples = [e._trigger(i, t * e.dt) for t in range(round(3. / e.dt))]
            self.assertEqual(sum(samples), 13)
            self.assertEqual(samples[-1], 0)
            self.assertAlmostEqual(e.mag.loaded[i], 17 / 30)
            self.assertEqual(e._trigger(i, 12.), 3 if tier == 7 else 1)
            self.assertEqual(e._trigger(i, 12.), 0)

    def test_sniper_uses_xml_interval_without_an_extra_burst_delay(self):
        i = (0, 0, 0)
        for tier in (7, 9):
            e = self.arena(tier)
            e.armament[i] = (gun_profile("deep_awm", "338lmround_tit", 10), self.pistol)
            self.assertEqual(e._trigger(i, 0.), 1)
            self.assertEqual(e._trigger(i, 1.), 0)
            self.assertEqual(e._trigger(i, 1.4), 1)
            self.assertEqual(e._trigger(i, 3.), 1)

    def test_field_kit_spends_condition_and_continues_after_recontact(self):
        e, i = self.arena(), (0, 0, 0)
        self.assertEqual(field_kit("grizzly", 1), (5, 8., .0375, 5.))
        self.assertIsNone(field_kit("co", 1))
        self.assertEqual(e.medicine[i], 5)
        e.hp[i], e.visual[i] = .3, -1
        e._treat_injuries(e.live, 1., e.hp.copy())
        self.assertEqual(e.medicine[i], 4)
        e.visual[i] = 0
        e._treat_injuries(e.live, 1.25, e.hp.copy())
        self.assertAlmostEqual(e.hp[i], .3 + .0375 * 2 * e.dt)
        self.assertEqual(e.medicine[i], 4)
        previous = e.hp.copy()
        e._treat_injuries(e.live, 9., previous)
        self.assertEqual(e.hp[i], previous[i])

    def test_sidearm_switch_and_last_round(self):
        e, i = self.arena(), (0, 0, 0)
        e.armament[i] = (self.rifle, self.pistol)
        e.mag.spares[i] = 0
        e.mag.loaded[i] = 1. / 30
        self.assertEqual(e._trigger(i, 0.), 1)
        self.assertEqual(e._trigger(i, .25), 0)
        e.mag.advance(.25, e.alive)
        self.assertEqual(e._gun(i), self.pistol)
        self.assertEqual(e._spend(i, 20), 7)
        self.assertEqual(e.metrics["roundsFired"], 8)

    def dry_duel(self, gap):
        e = self.arena()
        e.at[:] = e.seg[:] = 0
        e.at_slot[:] = 0
        e.local_x[1] = gap
        e.facing[0], e.facing[1] = 1, -1
        e.move_chance = 0.
        e.mag.loaded[:] = e.mag.backup_loaded[:] = 0.
        e.mag.spares[:] = e.mag.backup_spares[:] = 0
        e.knife[1] = False
        e._sense_both()
        e.fire_at[:] = 0.
        return e

    def test_dry_knife_needs_visible_target_and_obeys_cooldown(self):
        e = self.dry_duel(30.)
        e.armor[1, 0, 0] = Protection(vest("deep_plate_metal_9"), None)
        e._substep()
        self.assertEqual(e.metrics["knifeHits"], 1)
        # 20 x 11, then the vest and human ragdoll, plus bleeding vitality loss.
        self.assertAlmostEqual(e.weapon_loss[1, 0, 0], .275)
        self.assertAlmostEqual(e.weapon_bleed[1, 0, 0], 24.75)
        self.assertLess(e.hp[1, 0, 0], .725)
        self.assertEqual(e.armor[1, 0, 0].slots["body"][1][0].condition, 100.)
        for _ in range(3):
            e._substep()
        self.assertEqual(e.metrics["knifeHits"], 1)
        e._substep()
        self.assertEqual(e.metrics["knifeHits"], 2)
        self.assertEqual(e.metrics["roundsFired"], 0)
        self.assertFalse(e.shot.any() or e.ammo.any())
        self.assertFalse(np.isfinite(e.reload_since).any())

    def test_no_knife_through_doors_at_distance_or_while_reloading_out_of_reach(self):
        for case in ("hidden", "wall", "far", "reload", "missing"):
            with self.subTest(case=case):
                e = self.dry_duel(350. if case in ("far", "reload") else 30.)
                if case == "hidden":
                    e.visual[:] = -1
                elif case == "wall":
                    e.at[1] = e.seg[1] = 1
                    e.door_open[:] = False
                elif case == "reload":
                    e.mag.backup_spares[0] = 1
                elif case == "missing":
                    e.knife[:] = False
                e._substep()
                self.assertEqual(e.metrics["knifeHits"], 0)
                self.assertEqual(e.hp[1, 0, 0], 1.)

    def test_loose_shells_reload_only_existing_cartridges(self):
        e, i = self.arena(), (0, 0, 0)
        e.mag.refill_cost[i] = 7
        e.mag.spares[i] = 10
        e.mag.backup_loaded[i] = e.mag.backup_spares[i] = 0
        for expected in (1., 3. / 7, 0.):
            e.mag.loaded[i] = 0.
            e.mag.advance(2., e.alive)
            self.assertEqual(e.mag.loaded[i], expected)
        self.assertEqual(e.mag.spares[i], 0)

    def test_passive_talents_use_opening_not_post_release_hp(self):
        self.assertEqual([effective_vitality("ghost", i, {}) for i in range(5)], [250, 250, 270, 250, 270])
        self.assertEqual(effective_vitality("grizzly", 1, {"maxVitality": 100}), 270.)
        self.assertEqual(effective_vitality("grizzly", 1, {"talents": []}), 100.)
        self.assertEqual(effective_vitality("ghost", 0, {"talents": ["DEEP_TALENT_GHOST_LEADER"]}), 250.)
        self.assertEqual(effective_vitality("ghost", 0, {"maxVitality": 250}), 250.)
        self.assertEqual(passive_multiplier("sep", 3, None, "MeleeAttackMultiplier"), 11.)

    def test_simple_collider_and_limb_use_different_penetration(self):
        armor = Protection(vest("deep_plate_composite_6"), None, 250.)
        _, plates = armor.slots["body"]
        damage, bleed = armor.impact(self.rifle, "leftleg", self.rng, simple=True)
        self.assertGreater(damage, 0.)
        self.assertIn(("torso", "deep_bullet_injury"), armor.corrections)
        self.assertEqual((bleed, plates[0].condition), (0., 100.))
        _, bleed = armor.impact(self.rifle, "torso", self.rng)
        self.assertLess(plates[0].condition, 100.)
        self.assertGreater(bleed, 0.)
        self.assertTrue(self.arena().simple_physics)
        self.assertFalse(Arena5v5(lock_layout(), 1, 1, "player_replay", n0=1, n1=1, replays=[dict(events=[])],
                                 openings=[(1, 6)]).simple_physics)

    def test_grenade_kind_falloff_and_fragment_cap(self):
        flash, frag = grenades("co", 0, {"items": ["deep_stun_grenade_weapon", "deep_m18_weapon", "deep_F1_weapon"]})
        self.assertEqual(frag, grenade_profile("deep_f1_weapon"))
        a = Protection(None, None, 250.)
        self.assertEqual(a.explosion(flash, 0.), (0., 3.))
        self.assertEqual(a.explosion(frag, frag.radius), (0., 0.))
        self.assertAlmostEqual(a.explosion(frag, 0.)[0], 1.2)
        self.assertAlmostEqual(a.explosion(frag, 0.)[0], .8)
        self.assertAlmostEqual(a.recover(2.), .004)
        self.assertAlmostEqual(Protection(vest("deep_plate_metal_9"), None, 250., "grizzlies_suit").explosion(frag, 0.)[0], .68)

    def test_loaded_primary_beats_close_bonus_but_reachable_knife_beats_pistol(self):
        e = self.dry_duel(30.)
        e.mag.loaded[0] = e.mag.backup_loaded[0] = 1.
        e._substep()
        self.assertFalse(e.melee.any())
        self.assertGreater(e.metrics["roundsFired"], 0)
        self.assertLess(e.mag.loaded[0, 0, 0], 1.)
        self.assertEqual(e.mag.backup_loaded[0, 0, 0], 1.)
        e = self.dry_duel(180.)
        e.mag.secondary[0] = e.knife_before_backup[0] = True
        e.mag.loaded[0] = 1.
        e._substep()
        self.assertTrue(e.melee[0, 0, 0])
        self.assertEqual(e.metrics["roundsFired"], 0)
        self.assertEqual(e.mag.loaded[0, 0, 0], 1.)

    def test_knife_rechecks_room_and_vertical_reach_before_next_weapon_scan(self):
        i = 0, 0, 0
        for wall in (False, True):
            with self.subTest(wall=wall):
                e = self.dry_duel(45.)
                e.local_y[1] = 75.
                e.mag.secondary[i] = e.knife_before_backup[i] = True
                e.mag.loaded[i] = 1.
                e._sense_both()
                e._substep()
                self.assertTrue(e.melee[i])
                if wall:
                    e.at[1] = e.seg[1] = 1
                    e.door_open[:] = True
                else:
                    e.local_y[1] = 76.
                e._sense_both()
                self.assertFalse(e.combat_features(0, weapons=True)[1][0, 8])
                e._substep()
                self.assertFalse(e.melee[i])
                self.assertTrue(e.shot[i])

    def test_melee_approach_never_backs_up_with_loaded_gun(self):
        e = self.dry_duel(90.)
        e.map.widths[0] = 800.
        e.mag.loaded[0] = 1.
        e.can_back_off[0] = True
        e._shooting_move(0, 0, e.at[0, :, 0], np.array([True]))
        self.assertGreater(e.local_x[0, 0, 0], 0.)

    def test_empty_primary_switches_to_loaded_pistol_for_high_target(self):
        e = self.dry_duel(60.)
        i = 0, 0, 0
        e.mag.spares[i], e.mag.backup_loaded[i] = 2, 1.
        e.local_y[1] = 76.
        e._sense_both()
        e._substep()
        self.assertFalse(e.melee[i])
        self.assertTrue(e.mag.secondary[i])
        self.assertEqual(e.mag.backup_spares[i], 2)
        e._substep()
        self.assertTrue(e.shot[i])

    def test_blood_loss_and_reversible_down(self):
        e, i = self.arena(), (0, 0, 0)
        e.blood_loss[i] = 45.
        e._treat_injuries(e.live, 1., e.hp.copy())
        self.assertAlmostEqual(e.hp[i], 1. - .75 * (40. - .1 * e.dt) / 40.)
        e, i = self.arena(), (0, 0, 0)
        e.hp[i] = -.001
        e._treat_injuries(e.live, 1., e.hp.copy())
        self.assertTrue(e.unconscious[i])
        self.assertFalse(e.alive[i])
        e.hp[i] += .002
        e._treat_injuries(e.live, 2., e.hp.copy())
        self.assertTrue(e.alive[i])
        e.hp[i] = -1.
        e._treat_injuries(e.live, 3., e.hp.copy())
        e.hp[i] = 1.
        e._treat_injuries(e.live, 4., e.hp.copy())
        self.assertFalse(e.alive[i])

    def test_off_graph_samples_retain_unknown_and_external_hulls(self):
        units = [dict(id=str(i), hull=str(i), alive="1") for i in range(5)]
        ep = dict(opening=dict(hulls=[dict(id=1), dict(id=2)]),
                  frames=[dict(units=units, observations=[dict(id=3, hull=3, scope="external")])])
        self.assertEqual(hull_samples(ep, [1]), dict(aliveSamples=5, outsideLayoutSamples=4,
                         noHullSamples=1, externalHullSamples=1, nonPathSamples=1, unknownHullSamples=1))
        ep["frames"][0]["observations"][0]["hull"] = 2
        with self.assertRaisesRegex(ValueError, "inconsistent hull"):
            hull_samples(ep, [1])

    def test_legacy_scaling_and_censored_events(self):
        self.assertEqual(weapon_scale(dict(damageModel="individual-fire/1", weaponScale=.1)), 1.)
        unit = dict(id="5", hp="1.00", eng="1", alive="1")
        ep = dict(opening=dict(units=[dict(firearms=[dict(rounds=10)])]), frames=[
            dict(t=.5, units=[unit], rounds=[[7]]),
            dict(t=1., units=[dict(unit, hp="0.88")], rounds=[[10]]),
            dict(t=1.5, units=[unit], rounds=[[8]])])
        self.assertEqual(round_drops(ep), 5)
        self.assertEqual(native_tempo(ep), dict(nativeInjury=1., nativeDown=None,
                                               nativeRoundDrops=5, nativeContactSeconds=1.5))
        ep["frames"].append(dict(t=2., units=[]))
        self.assertIsNone(round_drops(ep))
        self.assertEqual(native_tempo(ep)["nativeDown"], 2.)
