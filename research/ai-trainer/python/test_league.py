"""League isolation, shared-policy learning, replay timing and native acceptance."""
import argparse
import hashlib
import json
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import weakref
from unittest.mock import patch

import numpy as np
import torch

import evolve
import selfplay_train as train
from calibrate_arena import calibrate
from combat_override import PolicyArena
from selfplay_env import Arena5v5, domain_scales, replay_partitions
from sim_env import library

with patch.object(sys, "path", [str(train.ROOT / "native"), *sys.path]):
    import eval_arena


def event(t, kind, actor=0, hull=114, progress=0.):
    return dict(t=t, kind=kind, actor=actor, hull=hull, progress=progress)


def raid(*events):
    return dict(schema="dda-player-replay/1", map="deep_close_combat_4", events=list(events))


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.layout = next(m for m in library("train") if m.ship == "deep_close_combat_4")

    def arena(self, rec):
        return Arena5v5(self.layout, 1, 29, n0=2, n1=2, openings=[(142, 114)],
                        atk_archetype="player_replay", replays=[rec])

    def test_two_streams_no_future_shots_or_repeated_effects(self):
        e = self.arena(raid(event(0., "move"), event(.05, "gunshot"), event(.1, "gunshot"),
                            event(.2, "smoke", 1), event(.25, "gunshot", 1)))
        e.smokes[1, 0, 1] = 2
        e.step(e.core, None)
        self.assertEqual(e.metrics["replayEvents"], 1)
        self.assertEqual(e.metrics["replayShotsFired"], 0)
        e.step(e.core, None)
        self.assertEqual(e.metrics["replayShotsFired"], 3)
        np.testing.assert_array_equal(e.shot[1, 0], [True, True])
        self.assertEqual(e.smokes[1, 0, 1], 1)
        e.step(e.core, None)
        self.assertEqual(e.metrics["replayEvents"], 5)
        self.assertFalse(e.shot[1].any())
        self.assertEqual(e.smokes[1, 0, 1], 1)
        json.dumps(e.metrics)

    def test_empty_weapon_no_paid_shot(self):
        e = self.arena(raid(event(0., "gunshot")))
        e.mag.loaded[1, 0, 0] = 0.
        e._replay_events(0.)
        e._fire_replay()
        self.assertEqual(e.metrics["replayShotEvents"], 1)
        self.assertEqual(e.metrics["replayShotsFired"], 0)

    def test_door_events_change_only_operable_local_door(self):
        e = self.arena(raid(event(0., "door_close"), event(1., "door_open")))
        i = e.entry[0]
        j = e.map.links[i][0]
        with patch.object(e.map, "operable", np.zeros_like(e.map.operable)):
            e.map.operable[i, j] = True
            e.door_open[0, i, j] = e.door_open[0, j, i] = True
            e._replay_events(0.)
            self.assertFalse(e.door_open[0, i, j])
            e._replay_events(1.)
            self.assertTrue(e.door_open[0, j, i])
            self.assertEqual(e.metrics["replayDoorChanges"], 2)

    def test_cross_ship_id_collision_and_isolated_room(self):
        e = self.arena(raid(event(0., "move", hull=142)))
        rec = e.ep_replay[0]
        evt = rec["events"][0]
        self.assertEqual(e._replay_room(0, rec, evt), e.core[0])
        self.assertEqual(e._replay_room(0, dict(rec, map="elsewhere"), evt), e.entry[0])
        self.assertNotEqual(e._replay_room(0, rec, dict(evt, hull=153)), e.map.ids.index(153))

    def test_independent_partitions_and_duplicate_rejection(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / "validation").mkdir()
            record = raid(event(0., "move"))
            (p / "raids.jsonl").write_text((json.dumps(record) + "\n") * 2)
            self.assertEqual(replay_partitions(p), ([record], []))
            test = p / "validation/trace.jsonl"
            test.write_text(json.dumps(dict(record, mission="different")))
            with self.assertRaisesRegex(ValueError, "duplicate replay"):
                replay_partitions(p)
            test.write_text(json.dumps(raid(event(1., "move"))))
            self.assertEqual(list(map(len, replay_partitions(p))), [1, 1])
            for invalid in (dict(record, truncated=True), raid(event(2., "move"), event(1., "move"))):
                test.write_text(json.dumps(invalid))
                with self.assertRaisesRegex(ValueError, "invalid replay"):
                    replay_partitions(p)

    def test_cannot_fit_holdout_trajectory(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)
            file = p / "example.jsonl"
            file.write_text(json.dumps(dict(seconds=1, winner="team0", frames=[], job=dict(map="deep_close_combat_3"))))
            with self.assertRaisesRegex(ValueError, "training ship"):
                calibrate(file, p / "fit.json")
            self.assertFalse((p / "fit.json").exists())


class LearningTests(unittest.TestCase):
    def test_eval_pool_order_rng_and_mock(self):
        layouts = library("validation")[:2]
        net = train.Policy.restore((train.WEIGHTS / "sector_g1_model.json").read_bytes()).float()
        pace = []
        jobs = [train._match(layouts, net, None, None, 2, seed, "rush_breach", seconds=8., pace=pace)
                for seed in (33, 17)]
        rng = torch.get_rng_state()
        serial = train.eval_group(jobs)
        expected_pace = pace.copy()
        pace.clear()
        fingerprint = hashlib.sha256()
        with train.eval_pool(2):
            self.assertEqual(train.eval_group(jobs), serial)
            self.assertEqual(pace, expected_pace)
            args, kwargs = jobs[0]
            hashed = train._match(*args, **kwargs, start_hash=fingerprint)
            self.assertEqual(train.eval_group([hashed]), serial[:1])
            self.assertNotEqual(fingerprint.digest(), hashlib.sha256().digest())
            with patch.object(train, "eval_5v5", side_effect=[1, 2]) as mock:
                self.assertEqual(train.eval_group(jobs), [1, 2])
                self.assertEqual(mock.call_count, 2)
        self.assertTrue(torch.equal(rng, torch.get_rng_state()))

    def test_parallel_rollout_stitching_and_mock_fallback(self):
        layout = library("validation")[0]
        net = train.Policy.restore((train.WEIGHTS / "g1_model.json").read_bytes()).float()
        options = dict(n0=4, n1=3, seconds=2., domain_randomization=True)
        def sample():
            return train._collect_g1(train.collect_attacker, layout, 9, 701, options, net, net, None, None)
        with train.eval_pool(2), torch.random.fork_rng(devices=[]):
            state = torch.get_rng_state()
            adj, (lengths, data) = sample()
            self.assertTrue(torch.equal(state, torch.get_rng_state()))
            self.assertEqual(len(lengths), 27)
            self.assertTrue((lengths > 0).all())
            self.assertTrue(all(x.shape[:2] == (max(lengths), 27) for x in data))
            active = torch.arange(len(data[0]))[:, None] < torch.as_tensor(lengths)
            self.assertAlmostEqual(float(data[6][active].mean()), 0., places=5)
            _, (again, repeated) = sample()
            np.testing.assert_array_equal(lengths, again)
            self.assertTrue(all(torch.equal(x, y) for x, y in zip(data, repeated)))
            before = deepcopy(net.state_dict())
            opt, actor, critic = train.make_opt(net)
            train.ppo_update(net, net, opt, actor, critic, adj, (lengths, data), epochs=1, bptt_window=4)
            self.assertTrue(any(not torch.equal(before[k], v) for k, v in net.state_dict().items()))
            with patch.object(train, "PolicyArena", wraps=PolicyArena) as arena:
                sample()
                arena.assert_called_once_with(layout, 9, 701, **options)
            with patch.object(train, "eval_5v5"), patch.object(train, "_layout_path") as path:
                sample()
                path.assert_not_called()
            with train.eval_pool(1), patch.object(train, "_layout_path") as path:
                sample()
                path.assert_not_called()
        live = train._stitch([torch.ones(3, 1, dtype=torch.bool), torch.ones(2, 2, dtype=torch.bool)])
        self.assertEqual(live.sum(0).tolist(), [3, 2, 2])
        self.assertFalse(live[2, 1:].any())

    def test_bptt_full_and_truncated_backward(self):
        base = train.Policy.restore((train.WEIGHTS / "sector_g1_model.json").read_bytes()).float()
        cmd = train.CommandHead.restore((train.WEIGHTS / "sector_cmd.json").read_bytes()).float()
        env = PolicyArena(library("validation")[0], 3, 91, n0=2, n1=2, seconds=17., atk_archetype="rush_breach")
        with torch.random.fork_rng(devices=[]):
            torch.manual_seed(123)
            adj, traj = train.collect_defender(env, base, base, cmd, None)
        self.assertGreater(min(traj[0]), 64)

        # Two successive chunks must commit the same GRU state and legal logits as eight dense ticks.
        x, s, e, mask = traj[1][:4]
        dense = batched = torch.zeros(len(traj[0]), 64)
        with torch.no_grad():
            for start in (0, 4):
                span = slice(start, start + 4)
                block, batched = train._policy_chunk(base, x[span], adj, s[span], e[span], mask[span], batched)
                expected = []
                for i in range(start, start + 4):
                    out = base(x[i], adj, s[i], e[i], dense)
                    dense = train.next_memory(dense, out.hidden, s[i], mask[i])
                    expected.append(train.logits(out.scores, x[i], mask[i]))
                actual = train.logits(block.scores, x[span].flatten(0, 1), mask[span].flatten(0, 1))
                torch.testing.assert_close(actual, torch.cat(expected), rtol=1e-5, atol=1e-6)
                torch.testing.assert_close(batched, dense, rtol=1e-5, atol=1e-6)

        def update(window):
            net, head = deepcopy(base), deepcopy(cmd)
            opt, actor, critic = train.make_opt(net, cmd_head=head)
            saved, previous, grads = [], [], []
            backward = torch.Tensor.backward
            def pack(tensor):
                tensor = tensor.detach()
                saved.append(weakref.ref(tensor))
                return tensor
            def check(loss):
                self.assertTrue(saved)
                # The last GRU commit is detached just after backward, before the next window.
                self.assertFalse(any(ref() is not None for ref in previous))
                backward(loss)
                previous[:] = saved
                saved.clear()
                grad = torch.cat([p.grad.flatten() for p in actor if p.grad is not None])
                self.assertTrue(torch.isfinite(grad).all())
                self.assertGreater(float(grad.norm()), 0.)
                grads.append(grad)
            with torch.autograd.graph.saved_tensors_hooks(pack, lambda x: x), \
                    patch.object(torch.Tensor, "backward", check), patch.object(opt, "step", wraps=opt.step) as step:
                train.ppo_update(net, base, opt, actor, critic, adj, traj, epochs=1, cmd_head=head, bptt_window=window)
                self.assertEqual(step.call_count, 2)
            self.assertFalse(any(ref() is not None for ref in previous))
            return grads, list(net.parameters()) + list(head.parameters())

        full, params = update(0)
        single, same = update(len(traj[1][0]))
        self.assertEqual(len(full), 2)
        self.assertTrue(all(torch.equal(a, b) for a, b in zip(full + params, single + same)))
        truncated, learned = update(64)
        self.assertEqual(len(truncated), 4)
        self.assertTrue(all(torch.isfinite(p).all() for p in learned))

    def test_finished_episodes_preserve_live_g2_draws_and_observations(self):
        env = PolicyArena(library("train")[0], 3, 77, n0=3, n1=4)
        g2 = train.ModuleHeads.restore((train.WEIGHTS / "g2_model.json").read_bytes()).float()
        fused, node = torch.zeros(9, 64), torch.zeros(9, 32)
        action = env.at[0, :, :3].flatten()
        obs = env.observe_defender()
        live = np.array([0, 1, 2, 6, 7, 8])
        with torch.no_grad(), torch.random.fork_rng(devices=[]):
            torch.manual_seed(123)
            full = train.g2_decide(g2, fused, node, obs, action, sample=True, env=env)
            rng = torch.get_rng_state()
            env.live[1] = False
            env.begin_decision()
            partial = env.observe_defender()
            for before, after in zip(obs, partial):
                np.testing.assert_array_equal(before[live], after[live])
            torch.manual_seed(123)
            compact = train.g2_decide(g2, fused, node, partial, action, sample=True, env=env)
            self.assertTrue(torch.equal(rng, torch.get_rng_state()))
            for before, after in zip(full[1], compact[1]):
                self.assertTrue(torch.equal(before[live], after[live]))

    def test_policy_tail_matches_dense_forward(self):
        env = PolicyArena(library("validation")[0], 8, 9, n0=3, n1=5)
        net = train.Policy.restore((train.WEIGHTS / "sector_g1_model.json").read_bytes()).float()
        adj = torch.as_tensor(env.map.adj, dtype=torch.float32)
        memory = torch.zeros(24, 64)
        x, scene, extra, _ = train.tensors(env.observe_defender(), "cpu")
        with torch.no_grad():
            dense = net(x, adj, scene, extra, memory)
            env.live[[0, 2, 3, 5, 7]] = False
            live = np.flatnonzero(env.live.repeat(3))
            compact = train._rollout_policy(net, x, adj, scene, extra, memory, env, 0)
            for before, after in zip(dense, compact):
                torch.testing.assert_close(before[live], after[live], rtol=1e-6, atol=1e-6)

    def test_training_domain_is_single_factor_and_symmetric(self):
        parser = argparse.ArgumentParser()
        evolve.gate_options(parser)
        self.assertEqual(parser.parse_args([]).bptt_window, 128)
        self.assertEqual(parser.parse_args(["--bptt-window", "0"]).bptt_window, 0)
        self.assertFalse(parser.parse_args([]).domain_randomization)
        self.assertTrue(parser.parse_args(["--domain-randomization"]).domain_randomization)
        seeds = {domain_scales(seed): seed for seed in range(128)}
        self.assertEqual(set(seeds), {(1., 1.), (.9, 1.), (1.1, 1.), (1., .88), (1., 1.12)})
        layout = library("train")[0]
        for (speed, hit), seed in seeds.items():
            base = PolicyArena(layout, 2, seed)
            train_env = PolicyArena(layout, 2, seed, domain_randomization=True)
            np.testing.assert_array_equal(train_env.speed, base.speed * speed)
            self.assertAlmostEqual(train_env.hit_chance, base.hit_chance * hit)
            np.testing.assert_array_equal(train_env.at, base.at)
            shard = PolicyArena(layout, 2, 77, domain_randomization=True, domain_seed=seed)
            control = PolicyArena(layout, 2, 77)
            np.testing.assert_array_equal(shard.speed, control.speed * speed)
            self.assertAlmostEqual(shard.hit_chance, control.hit_chance * hit)

    def test_remnant_timeout_is_negative_in_both_rewards_and_ordered_returns(self):
        env = PolicyArena(library("train")[0], 1, 7, n0=1, n1=1, seconds=.25)
        env.last_seen_t[:] = 0.
        env.fire_at[:] = np.inf
        credits = [train.CombatCredit(env, side) for side in (0, 1)]
        live = env.live.copy()
        result = env._substep()
        self.assertTrue(env.remnant_timeout[0])
        for side, credit in enumerate(credits):
            self.assertLess(result[side][0], -1.5)
            self.assertLess(credit.step(env, live)[0], -2.)
        rewards = torch.tensor([[80., -80.], [-80., 80.]])
        _, stats = train.ordered_returns(rewards, torch.ones_like(rewards, dtype=torch.bool), torch.zeros(2), .8)
        for key in ("return", "discounted"):
            self.assertLess(stats[key]["timeout"][1], 0.)

    def test_intent_in_evaluation_both_collectors_and_six_action_ppo(self):
        def model(cls, name):
            return cls.restore((train.WEIGHTS / name).read_bytes()).float()
        d, a = model(train.Policy, "sector_g1_model.json"), model(train.Policy, "g1_model.json")
        cmd, g = model(train.CommandHead, "sector_cmd.json"), model(train.ModuleHeads, "g2_model.json")
        c = train.CombatHead.restore((train.ROOT / "models/combat_intent_2s.json").read_bytes()).float()
        layout = next(m for m in library("train") if m.ship == "deep_close_combat_4")
        arenas = []
        def short(*args, **kwargs):
            env = PolicyArena(*args, **dict(kwargs, openings=[(114, 142)] * args[1], seconds=8.))
            arenas.append(env)
            return env
        with torch.random.fork_rng(devices=[]), patch.object(train, "PolicyArena", short), \
                patch.object(train, "sample_roster", return_value=(4, 3)), \
                patch("selfplay_env.domain_scales", wraps=domain_scales) as scales:
            torch.manual_seed(3841)
            train.eval_5v5([layout], d, cmd, a, 1, 7, combat_def_net=c, combat_atk_net=c)
            train.collect_defender(short(layout, 1, 7), d, d, cmd, a, combat_net=c)
            train.collect_attacker(short(layout, 1, 7), a, a, d, cmd, combat_net=c)
            scales.assert_not_called()
            learner, _, trained = train.fit_combat(c, d, cmd, a, g, [layout], np.random.default_rng(11),
                                                   783, 2, 2, domain_randomization=True)
            self.assertEqual(scales.call_count, 2)
        self.assertGreater(min(trained), 0)
        self.assertFalse(learner.weapons)
        self.assertEqual(learner.movement_intent, c.movement_intent)
        self.assertFalse(torch.equal(learner.logits.weight, c.logits.weight))
        for env in arenas:
            self.assertIsNot(env.movement_intents[0], env.movement_intents[1])
            self.assertEqual(env.movement_intents[0].window, 8)
            if env.atk_archetype == "neural":
                self.assertEqual(env.movement_intents[1].window, 8)

    def test_fresh_preview_uses_existing_weights_without_creating_a_league(self):
        with TemporaryDirectory() as tmp:
            league = Path(tmp) / "league"
            with patch.object(train, "LEAGUE", league):
                manifest = train.ensure_league(preview=True)
                self.assertTrue((league / manifest["championG2"]).is_file())
                self.assertFalse(league.exists())

    def test_prior_matchups_cannot_affect_sampling(self):
        m = dict(matchups={"a_vs_b": {"score0": .2}}, defenders=[dict(elo=1200)], attackers=[dict(elo=800)])
        train.validation_matchups(m)
        self.assertEqual(m["matchups"], {})
        self.assertEqual(m["defenders"][0]["elo"], 1000.)
        m["matchups"]["a_vs_b"] = {"score0": .8}
        train.validation_matchups(m)
        self.assertEqual(m["matchups"]["a_vs_b"]["score0"], .8)
        self.assertEqual(m["legacyMatchups"]["a_vs_b"]["score0"], .2)

    def test_flip_gate_includes_breach_and_rejects_empty_samples(self):
        path = train.WEIGHTS / "g2_model.json"
        heads = ("space", "cooperation", "state", "interaction", "breach")
        obs = dict(g2Sha256=train.sha256_file(path), fusedCos=.99, gCos=.99,
                   samples=dict.fromkeys(heads, 100), flips=dict.fromkeys(heads, .05))
        def check():
            with patch.object(train, "g2_alignment", return_value=obs):
                return train.alignment_gate(None, None, [None], 19, "hunt", path, .05)["passed"]
        self.assertTrue(check())
        obs["flips"]["breach"] = .06
        self.assertFalse(check())
        obs["flips"]["breach"] = 0.
        obs["samples"]["space"] = 0
        self.assertFalse(check())

    def test_shared_heads_have_both_sides_and_finite_gradients(self):
        def model(cls, name):
            return cls.restore((train.WEIGHTS / name).read_bytes()).float()
        d = model(train.Policy, "sector_g1_model.json")
        a = model(train.Policy, "g1_model.json")
        cmd = model(train.CommandHead, "sector_cmd.json")
        g = model(train.ModuleHeads, "g2_model.json")
        c = model(train.CombatHead, "combat_model.json")
        maps = [next(m for m in library("train") if m.ship == "deep_close_combat_4")]
        def short(*args, **kwargs):
            return PolicyArena(*args, **kwargs, openings=[(114, 142)] * args[1], seconds=8.)
        steps = []
        def verify_only(opt):
            grads = [p.grad for group in opt.param_groups for p in group["params"] if p.grad is not None]
            self.assertTrue(grads and all(torch.isfinite(x).all() for x in grads))
            self.assertGreater(sum(float(x.abs().sum()) for x in grads), 0.)
            steps.append(len(grads))
        rng = np.random.default_rng(110)
        with torch.random.fork_rng(devices=[]), patch.object(torch.optim.Adam, "step", verify_only), \
                patch.object(train, "eval_5v5", return_value=dict(defWinRate=.5, atkWinRate=.5)), \
                patch.object(train, "sample_roster", return_value=(4, 3)), patch.object(train, "PolicyArena", short):
            torch.manual_seed(3841)
            g2 = train.fine_tune_g2(g, d, cmd, a, maps, maps, maps, rng, 733, rounds=2, batch=2, combat_net=c)[3]
            learner, _, _, _, cmb = train.fine_tune_combat(c, d, cmd, a, g, maps, maps, maps, rng, 783, rounds=2, batch=2)
        if c.movement_intent is not None:
            self.assertFalse(learner.fallback)
            self.assertEqual(learner.movement_intent, c.movement_intent)
            self.assertEqual(steps[-6:], [4] * 6)  # Six-action hidden + logits weights and biases.
        else:
            self.assertTrue(learner.fallback)
            self.assertEqual(steps[-6:], [2] * 6)  # Only override weights and bias.
        self.assertGreater(min(g2["samplesBySide"] + cmb), 0)
        self.assertEqual(len(steps), 12)

    def test_fine_tune_cmd_captures_live_mask_and_updates_weights(self):
        def model(cls, name):
            return cls.restore((train.WEIGHTS / name).read_bytes()).float()
        d = model(train.Policy, "sector_g1_model.json")
        a = model(train.Policy, "g1_model.json")
        cmd = model(train.CommandHead, "sector_cmd.json")
        g = model(train.ModuleHeads, "g2_model.json")
        c = model(train.CombatHead, "combat_model.json")
        maps = [next(m for m in library("train") if m.ship == "deep_close_combat_4")]
        def short(*args, **kwargs):
            return PolicyArena(*args, **kwargs, openings=[(114, 142)] * args[1], seconds=8.)
        steps = []
        real_step = torch.optim.Adam.step
        def count_step(opt):
            grads = [p.grad for group in opt.param_groups for p in group["params"] if p.grad is not None]
            self.assertTrue(grads and all(torch.isfinite(x).all() for x in grads))
            self.assertGreater(sum(float(x.abs().sum()) for x in grads), 0.)
            steps.append(len(grads))
            return real_step(opt)
        scores = iter([.4, .6, .4, .6])
        with torch.random.fork_rng(devices=[]), patch.object(torch.optim.Adam, "step", count_step), \
                patch.object(train, "eval_5v5", side_effect=lambda *a, **kw: dict(defWinRate=next(scores, .6))), \
                patch.object(train, "sample_roster", return_value=(4, 3)), patch.object(train, "PolicyArena", short):
            torch.manual_seed(3841)
            tuned, _, _, dist = train.fine_tune_cmd(cmd, d, a, g, c, maps, maps, maps, np.random.default_rng(17),
                                                    741, rounds=1, batch=4)
        self.assertEqual(steps, [4, 4, 4])
        self.assertAlmostEqual(sum(dist), 1.0, places=2)
        self.assertFalse(torch.equal(tuned.logits.weight, cmd.logits.weight))


def native_fixture():
    seeds = [710, 711]
    rows = []
    for arm in evolve.ARMS:
        for i, seed in enumerate(seeds):
            job = dict(map="map", seed=seed, arm=arm, tier=7, home=1, target=2, side=-1, maxFrames=7200,
                       team0Faction="co", team1Faction="sep", team0Neural=True, team1Neural=not arm.endswith("rule"))
            for side in (0, 1):
                is_parent = arm in ("parent", "parent-rule") or (arm == "attacker" if side == 0 else arm in ("defender", "vs-rule"))
                prefix = "old_" if is_parent else ""
                for field, tag in (("G1", "g1"), ("Cmd", "cmd"), ("G2", "g2"), ("Combat", "cmb"), ("Tactics", "tac")):
                    active = side == 0 or job["team1Neural"] or field == "Tactics"
                    job[f"team{side}{field}"] = f"{prefix}t{side}_{tag}.json" if active else None
            team = dict(sameFrameSafetyYield="0", inferences="20")
            rows.append(dict(job=job, winner=f"team{i}", seconds=20., neural0=team, neural1=team.copy()))
    return dict(games=len(rows), maps=["map"], seeds=seeds, rows=rows)


class GateTests(unittest.TestCase):
    def test_native_dedup_reuse_and_trajectory_assignments(self):
        data = native_fixture()
        jobs, lines, weights = [], [], {}
        for row in data["rows"]:
            row.update(alive0=3, alive1=2)
            job = row["job"]
            job["recordTraj"] = True
            jobs.append(eval_arena.job_spec(job))
            for field in eval_arena.WEIGHT_FIELDS:
                if job.get(field):
                    name = Path(job[field]).stem
                    weights[name] = name.removeprefix("old_")
            lines.append(json.dumps(dict(row, frames=[])))
        weights["t1_g1"] = "new attacker"
        data.update(engine="fixture", dll="build", weights=weights)
        with TemporaryDirectory() as tmp, patch.object(eval_arena, "run_batch") as run:
            report = Path(tmp) / "paired.json"
            report.write_text(json.dumps(data))
            report.with_suffix(".jsonl").write_text("\n".join(lines))
            _, rows, trajs, stats = eval_arena.evaluate_jobs(jobs, None, "build", {}, weights, 4, [report])
            run.assert_not_called()
            self.assertEqual((stats["executed"], stats["reused"], stats["deduplicated"]), (0, 6, 6))
            self.assertTrue(evolve.native_verdict(dict(data, rows=rows))["passed"])
            for job, row, line in zip(jobs, rows, trajs, strict=True):
                self.assertEqual(eval_arena.job_spec(row["job"]), job)
                self.assertEqual(json.loads(line)["job"], row["job"])
            keys = {eval_arena.job_key(j, "build", weights) for j in jobs}
            other = dict(weights, t1_g1="another challenger")
            wanted = {eval_arena.job_key(j, "build", other) for j in jobs}
            self.assertEqual(len(eval_arena.load_results([report], wanted, True)), 4)
            # A legacy run might have independent measurements for equivalent arms.
            data["rows"][-1]["neural0"]["sameFrameSafetyYield"] = "1"
            report.write_text(json.dumps(data))
            _, unsafe, _, _ = eval_arena.evaluate_jobs(jobs, None, "build", {}, weights, 4, [report])
            self.assertIn("safetyYield", evolve.native_verdict(dict(data, rows=unsafe))["reasons"])
            report.with_suffix(".jsonl").unlink()
            self.assertFalse(eval_arena.load_results([report], keys, True))
            self.assertEqual(len(eval_arena.load_results([report], keys, False)), 6)

    def test_native_dispatch_longest_first_with_private_mailbox(self):
        # A minimal stand-in for the already booted probe. No game files or processes.
        jobs = [dict(arm="mirror", map="fixture", seed=i, team0Faction="co", team1Faction="sep",
                     maxFrames=frames) for i, frames in enumerate((7200, 10800, 7200))]

        class Probe:
            pid = 0
            returncode = None

            def __init__(self, cwd, **kwargs):
                self.game = cwd
                (cwd / "ready").touch()

            def poll(self):
                path = self.game / "next"
                if path.exists():
                    index = int(path.read_text())
                    path.unlink()
                    if index < 0:
                        self.returncode = 0
                    else:
                        row = dict(job=jobs[index], neural0={}, neural1={}, winner="team0", seconds=1,
                                   alive0=3, alive1=0)
                        with (self.game / "results.jsonl").open("a") as f:
                            f.write(json.dumps(row) + "\n")
                return self.returncode

            def wait(self):
                return self.returncode

        def prepare(work, dll, batch, files, *, dispatch):
            self.assertTrue(dispatch)
            game = work / "game"
            game.mkdir(parents=True)
            return dict(cwd=game)

        with TemporaryDirectory() as tmp, patch.object(eval_arena, "prepare_arena", prepare), \
                patch.object(eval_arena.subprocess, "Popen", Probe):
            rows, lines = eval_arena.run_batch(Path(tmp), [("dll", jobs)], {}, 1)
        self.assertEqual([row["job"]["seed"] for row in rows], [1, 0, 2])
        self.assertEqual(lines, [])

    def test_native_cache_key_covers_settings_and_all_weight_slots(self):
        job = native_fixture()["rows"][0]["job"]
        digests = {Path(job[k]).stem: k for k in eval_arena.WEIGHT_FIELDS if job.get(k)}
        key = eval_arena.job_key(job, "dll", digests)
        self.assertNotEqual(key, eval_arena.job_key(job, "changed", digests))
        for name in digests:
            self.assertNotEqual(key, eval_arena.job_key(job, "dll", dict(digests, **{name: "changed"})))
        for name in ("map", "seed", "home", "target", "side", "tier", "maxFrames", "team0Faction",
                     "team1Faction", "team0Neural", "team1Neural", "openingStats"):
            self.assertNotEqual(key, eval_arena.job_key(dict(job, **{name: "changed"}), "dll", digests))
        self.assertEqual(key, eval_arena.job_key(dict(job, arm="other", recordTraj=False), "dll", digests))

    def test_native_execution_telemetry_excludes_parent_and_rule_teams(self):
        data = native_fixture()
        self.assertIsNone(evolve.native_verdict(data)["candidateActions"])
        for row in data["rows"]:
            for side in (0, 1):
                row[f"neural{side}"].update(combatDec="11", switchDec="2", reloadDec="1", meleeDec="3",
                                           combatFrag="3", combatSmoke="2", switchDone="1", reloadDone="1",
                                           meleeDone="2", throwDone="0")
        counts = evolve.native_verdict(data)["candidateActions"]
        # Two mirror sides, one defender, one attacker, one vs-rule per start.
        self.assertEqual(counts["combatDec"], 110)
        self.assertEqual((counts["switchDec"], counts["switchDone"]), (20, 10))
        self.assertEqual((counts["combatFrag"], counts["throwDone"]), (30, 0))
        self.assertNotIn("meleeAbort", counts)
        for row in data["rows"]:
            for side in (0, 1):
                row[f"neural{side}"].update(switchAbort="1", meleeAbort="1")
        counts = evolve.native_verdict(data)["candidateActions"]
        self.assertEqual((counts["switchAbort"], counts["meleeAbort"]), (10, 10))

    def test_reject_each_regression_and_timeout(self):
        self.assertTrue(evolve.native_verdict(native_fixture())["passed"])
        for arm, loss, reason in (("attacker", "team0", "attacker.regression"),
                                  ("defender", "team1", "defender.regression"),
                                  ("mirror", "team0", "mirror.t1.regression"),
                                  ("vs-rule", "team1", "vs-rule.loss"),
                                  ("vs-rule", "timeout", "vs-rule.timeouts")):
            with self.subTest(arm=arm, reason=reason):
                data = native_fixture()
                for r in data["rows"]:
                    if r["job"]["arm"] == arm:
                        r["winner"] = loss
                self.assertIn(reason, evolve.native_verdict(data)["reasons"])
        # A deadlocked parent-only timeout must not block a decisive challenger.
        data = native_fixture()
        for r in data["rows"]:
            if r["job"]["arm"] == "parent":
                r["winner"] = "timeout"
        self.assertTrue(evolve.native_verdict(data)["passed"])

    def test_gate_requires_complete_paired_active_and_safe_results(self):
        data = native_fixture()
        data["rows"][0]["neural1"]["sameFrameSafetyYield"] = "1"
        self.assertIn("safetyYield", evolve.native_verdict(data)["reasons"])
        for r in data["rows"]:
            r["neural0"]["inferences"] = "0"
        self.assertIn("mirror.neural0.inactive", evolve.native_verdict(data)["reasons"])
        data["rows"][-1]["job"]["home"] += 1
        with self.assertRaisesRegex(ValueError, "mismatched"):
            evolve.native_verdict(data)
        data["rows"].pop()
        with self.assertRaisesRegex(ValueError, "incomplete"):
            evolve.native_verdict(data)
        data["rows"].append(data["rows"][0])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            evolve.native_verdict(data)

    def test_wrong_hot_loaded_side_is_rejected(self):
        data = native_fixture()
        data["rows"][0]["job"]["team1Combat"] = "t1_cmb.json"
        with self.assertRaisesRegex(ValueError, "assignment"):
            evolve.native_verdict(data)

    def test_human_playtest_requires_matching_weights_and_separate_roles(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "paired.json"
            pairs = [dict(id=str(i), aiSide=f"team{i}", parent="team0", candidate="team1") for i in (0, 1)]
            path.write_text(json.dumps(dict(weights={"key": "digest"}, pairs=pairs)))
            with self.assertRaisesRegex(ValueError, "weights"):
                evolve.human_verdict(path, {}, .05, .5)
            self.assertFalse(evolve.human_verdict(path, {"key": "digest"}, .05, .5)["passed"])


class TransactionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.league = self.root / "league"
        self.league.mkdir()
        self.mf, self.cal = self.league / "manifest.json", self.root / "cal.json"
        self.before = dict(generation=7, championDef="D", championAtk="A", championG2="old.json")
        self.mf.write_text(json.dumps(self.before))
        self.cal.write_text("original")
        self.args = argparse.Namespace(max_regression=.05, max_g2_flip=.05, max_timeout_rate=.5, deploy=False,
                                       always_eval_server=False, skip_server=False, human_results=None)
        patches = patch.multiple(evolve, LEAGUE=self.league, CAL_OUT=self.cal, RUNS=self.root / "runs",
                                 EVO_LOG=self.league / "log.jsonl", ensure_league=lambda **kw: deepcopy(self.before),
                                 train_generation=self.propose)
        patches.start()
        self.addCleanup(patches.stop)

    def propose(self, args, proposal, output):
        proposal.update(generation=8, championG2="new.json")
        (output / "league").mkdir()
        (output / "league/new.json").write_text("candidate")
        scores = dict(cand=dict(composite=.6, worstRegression=-.01))
        return dict(gen=8, promotedG2="new.json", replayEvaluation=None, defender=scores, attacker=scores, elo={})

    def check_original(self):
        self.assertEqual(self.mf.read_text(), json.dumps(self.before))
        self.assertEqual(self.cal.read_text(), "original")
        self.assertFalse((self.league / "new.json").exists())

    def test_failed_deployment_restores_all_weights(self):
        weights = self.root / "Weights"
        weights.mkdir()
        existing = weights / "g1_model.json"
        existing.write_bytes(b"original")
        sample = self.root / "candidate.json"
        sample.write_bytes(b"candidate")
        stack = dict.fromkeys(("t0_g1", "t0_cmd", "t1_g1", "t0_g2", "t0_cmb", "t0_tac"), sample)
        gate = dict(passed=True, weights=dict.fromkeys(stack, train.sha256_file(sample)))
        with patch.object(evolve, "WEIGHTS", weights), patch.object(evolve, "stack_files", return_value=stack), \
                patch.object(evolve.subprocess, "run", side_effect=RuntimeError("build")):
            with self.assertRaisesRegex(RuntimeError, "build"):
                evolve.deploy_champions({}, gate)
            self.assertEqual(list(weights.iterdir()), [existing])
            self.assertEqual(existing.read_bytes(), b"original")

    def test_preview_rejection_and_crash_do_not_publish(self):
        with patch.object(evolve, "stage_calibration") as fit, patch.object(evolve, "run_live_server_gate") as gate:
            self.args.skip_server = True
            self.assertEqual(evolve.run_generation(self.args)["status"], "preview")
            gate.assert_not_called()
            self.check_original()
            self.args.skip_server = False
            gate.return_value = dict(passed=False)
            self.assertEqual(evolve.run_generation(self.args)["status"], "native-rejected")
            self.check_original()
            gate.side_effect = RuntimeError("probe")
            with self.assertRaisesRegex(RuntimeError, "probe"):
                evolve.run_generation(self.args)
            fit.assert_not_called()
            self.check_original()

    def test_validation_raid_regression_stops_before_server(self):
        def with_regression(*args, **kwargs):
            sim = self.propose(*args, **kwargs)
            sim["replayEvaluation"] = dict(passed=False)
            return sim
        with patch.object(evolve, "train_generation", with_regression), patch.object(evolve, "run_live_server_gate") as gate:
            self.assertEqual(evolve.run_generation(self.args)["status"], "replay-rejected")
            gate.assert_not_called()
            self.check_original()

    def test_calibration_seeds_must_be_disjoint(self):
        with self.assertRaisesRegex(ValueError, "overlap"), patch.object(evolve, "run_arena") as run:
            evolve.stage_calibration(8, {}, dict(seeds=[30034]), self.args, self.root)
        run.assert_not_called()
        self.check_original()

    def test_calibration_and_publish_failure_restore_both(self):
        def fit(*args):
            self.check_original()
            p = self.root / "fit.json"
            p.write_text("fresh")
            return p
        with patch.object(evolve, "run_live_server_gate", return_value=dict(passed=True)), \
                patch.object(evolve, "stage_calibration") as stage:
            stage.side_effect = RuntimeError("calibration")
            with self.assertRaisesRegex(RuntimeError, "calibration"):
                evolve.run_generation(self.args)
            self.check_original()
            stage.side_effect = fit
            real = evolve.replace_bytes
            def fail_manifest(path, data):
                if path == self.mf:
                    raise OSError("write")
                real(path, data)
            with patch.object(evolve, "replace_bytes", fail_manifest), self.assertRaisesRegex(OSError, "write"):
                evolve.run_generation(self.args)
            self.check_original()
            self.assertTrue(evolve.run_generation(self.args)["accepted"])
            self.assertEqual(self.cal.read_text(), "fresh")
            self.assertEqual(json.loads(self.mf.read_bytes())["championG2"], "new.json")
            self.assertEqual((self.league / "new.json").read_text(), "candidate")


if __name__ == "__main__":
    unittest.main()
