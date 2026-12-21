"""Exercise unattended scheduling with real checkpoints and a simulated server response."""
from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import torch

import combat_block as block
from test_league import native_fixture


class LongRunTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        tmp = Path(stack.enter_context(TemporaryDirectory()))
        stack.enter_context(torch.random.fork_rng(devices=[]))
        self.args = SimpleNamespace(out=tmp / "run", seed=81753, rounds=2, batch=1, generations=20,
                                    workers=1, server_dll=tmp / "test.dll")
        self.args.server_dll.write_bytes("combat-head/3".encode("utf-16-le"))
        self.out = self.args.out / "long"
        base = block.CombatHead(weapons=False).float()
        block.save(base, tmp / "old.json", block.CombatHead)
        paths = dict(t0_cmb=tmp / "old.json", t1_cmb=tmp / "old.json")
        stack.enter_context(patch.multiple(
            block, inputs=lambda: (paths, {}), models=lambda _: (None,) * 4 + (base, None),
            library=lambda _: [], replay_partitions=lambda: ([], []), GATE_MAPS=("map",),
            fit_combat=self.fit, validate=self.validate, run_arena=self.arena))
        self.generations, self.screens, self.draws = [], [], []
        self.crash = None

    def fit(self, *args, initial, continuation, report, freeze_original, legacy_reward, lr):
        self.assertEqual((initial.fallback, freeze_original, legacy_reward, lr), (True, True, False, .0003))
        gen = int(continuation["state"][0]["step"]) + 1 if continuation else 1
        draw = float(torch.rand(()))
        if gen == self.crash:
            self.interrupted_draw = draw
            raise InterruptedError
        self.draws.append(draw)
        self.generations.append(gen)
        with torch.no_grad():
            initial.override.weight[:, 32] += .01
        for side in (0, 1):
            report(dict(round=side + 1, games=1, wins=0, timeouts=1))
        continuation.update(state={0: {"step": torch.tensor(gen)}})
        return initial, {}, [1, 1]

    def validate(self, out, gen, workers, end):
        folder, seed, members = block.block_info(out, end)
        self.assertIn(gen, members)
        folder.mkdir(exist_ok=True)
        score = .208 if end == 1 or gen == 0 else .22
        arms = {k: dict(games=144 if i < 2 else 72, defWinRate=score, atkWinRate=score, timeoutRate=.2)
                for i, k in enumerate(block.ARMS)}
        path = folder / ("untrained.json" if gen < 0 else f"validation{gen}.json")
        self.assertFalse(path.exists())
        block.write(path, dict(gen=gen, seed=seed, games=360 if gen == 0 else 504, arms=arms,
                               sha256=block.sha256_file(block.checkpoint(out, gen)),
                               score=block.combat_score(*arms.values()), neuralTimeout=.2))

    def arena(self, folder, label, candidate, seeds, workers, files, *, server_dll, record_traj):
        self.assertFalse(record_traj)
        end = self.generations[-1]
        self.assertEqual(folder, self.out / f"gate{end}")
        self.assertEqual(candidate["t0_cmb"], block.checkpoint(self.out, end))
        self.screens.append(end)
        data = native_fixture()
        for row in data["rows"]:
            job = row["job"]
            job.update(seed=seeds[data["seeds"].index(job["seed"])], recordTraj=False)
            if job["arm"] == "attacker":
                row["winner"] = "team0"
        weights = dict(candidate, **{"old_" + k: v for k, v in files.items()})
        data.update(dll=block.sha256_file(server_dll), seeds=seeds,
                    weights={k: block.sha256_file(v) for k, v in weights.items()})
        block.write(folder / "paired.json", data)
        return data, None

    def test_rejection_continues_and_completed_screen_is_not_repeated(self):
        block.run_long(self.args)
        self.assertEqual(self.screens, [10, 20])
        self.assertEqual(self.generations, list(range(1, 21)))
        progress = json.loads((self.out / "progress.json").read_bytes())
        self.assertEqual((progress["phase"], progress["screenedThrough"]), ("complete", 20))
        self.assertTrue(all(not r["native"]["passed"] and not r["published"] for r in progress["screens"]))
        self.assertNotEqual(*[r["seeds"] for r in progress["screens"]])
        # A crash after paired.json but before decision.json must reuse the original games.
        (self.out / "gate20/decision.json").unlink()
        block.run_long(self.args)
        self.assertEqual(self.screens, [10, 20])
        self.assertEqual(len(self.generations), 20)
        self.args.generations = 30
        block.run_long(self.args)
        self.assertEqual(self.screens, [10, 20, 30])
        self.assertEqual(self.generations, list(range(1, 31)))

    def test_restart_restores_adam_rng_and_rejects_changed_inputs(self):
        self.crash = 6
        with self.assertRaises(InterruptedError):
            block.run_long(self.args)
        self.assertFalse((self.out / "gen6").exists())
        self.assertFalse(self.screens)
        torch.manual_seed(921)
        self.args.batch = 2
        with self.assertRaisesRegex(ValueError, "schedule"):
            block.run_long(self.args)
        self.args.batch, self.crash = 1, None
        block.run_long(self.args)
        self.assertEqual(self.draws[5], self.interrupted_draw)
        self.assertEqual(self.generations, list(range(1, 21)))
        self.assertEqual(self.screens, [10, 20])
        self.args.server_dll.write_bytes(self.args.server_dll.read_bytes() + b"changed")
        with self.assertRaisesRegex(ValueError, "DLL"):
            block.run_long(self.args)

    def test_invalid_schedule_and_incompatible_runtime_fail_before_training(self):
        self.args.generations = 15
        with self.assertRaisesRegex(ValueError, "ten"):
            block.run_long(self.args)
        self.args.generations = 20
        self.args.server_dll.write_bytes(b"old")
        with self.assertRaisesRegex(ValueError, "combat-head/3"):
            block.run_long(self.args)
        self.assertFalse(self.generations)
        self.assertFalse(self.screens)
