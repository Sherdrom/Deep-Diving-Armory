"""Exercise overnight window boundaries without running a dedicated server."""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import combat_main as main
import combat_overnight as night


class OvernightTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "source"
        self.source.mkdir()
        self.dll = self.root / "server.dll"
        self.dll.write_bytes(b"server")
        self.cfg = dict(generations=10, mainKL=.2, validationPlan=main.validation_plan(),
                        validationSeeds=[1091783, 2091783], repeats=main.REPEATS, seed=91783)
        main.write(self.source / "config.json", self.cfg)
        main.write(self.source / "inputs.json", dict(runtime=dict.fromkeys(main.RUNTIME)))
        main.write(self.source / "progress.json", dict(stage="complete"))
        main.write(self.source / "safety.json", dict(passed=True, serverDLL=main.sha256_file(self.dll)))
        for name in ("initial.json", "fixed/gen0.json", "mining/fixed/gen0.json"):
            (self.source / name).parent.mkdir(exist_ok=True, parents=True)
            main.write(self.source / name, {})
        for i in range(1, 11):
            self.generation(self.source, i)
        for name, obj in [("checked_files", {"t0_cmb": self.source / "initial.json"}),
                          ("load_continuation", (None, {}, "checkpoint")), ("models", ())]:
            mock = patch.object(main, name, return_value=obj)
            mock.start()
            self.addCleanup(mock.stop)

    @staticmethod
    def generation(out, gen):
        folder = out / f"gen{gen}"
        folder.mkdir()
        main.write(folder / "fit.json", dict(gen=gen))

    @staticmethod
    def evaluate(out, pool, stage, seed, gen, reference, mining=False):
        return dict(gen=gen, seed=seed, sha256=str(gen), neuralTimeout=.8-.01*gen,
                    neuralWin=.1, score=.1)

    def exercise(self, passed):
        def fit(out, first, last, *args, on_generation, until):
            history.append(("train", first, last))
            for gen in range(first, last+1):
                self.generation(out, gen)
                on_generation(gen)

        def safety(out, result, workers, dll):
            chosen = main.read(out / "selection.json")
            self.assertEqual(chosen, result)
            history.append(("safety", result["selected"]))
            return dict(passed=passed)

        history = []
        with patch.object(main, "fit_range", fit), patch.object(main, "validate", self.evaluate), \
                patch.object(main, "safety", safety), patch.object(night, "time", side_effect=[1, 2, 4]):
            night.run(self.source, self.root, self.dll, datetime.fromtimestamp(3, timezone.utc), 1)
        return history

    def test_two_windows_only_rank_new_generations_and_retest_with_new_seeds(self):
        self.assertEqual(self.exercise(True), [("train", 11, 20), ("safety", 20),
                                               ("train", 21, 30), ("safety", 30)])
        for end in (20, 30):
            out = self.root / f"through{end}"
            result = main.read(out / "selection.json")
            self.assertEqual([r["gen"] for r in result["fixed"]], [0, *range(end-9, end+1)])
            self.assertEqual(result["topThree"], [end, end-1, end-2])
            self.assertEqual(result["fresh"][0]["seed"], 2091783 + (end-10)*1000)
        self.assertFalse((self.source / "gen11").exists())
        self.assertEqual(main.read(self.root / "progress.json")["trained"], 30)

    def test_failed_safety_stops_before_next_window(self):
        with self.assertRaisesRegex(RuntimeError, "safety"):
            self.exercise(False)
        self.assertFalse((self.root / "through30").exists())

    def test_pause_and_resume_same_window(self):
        out = self.root / "through20"
        cfg = night.prepare(self.source, out)
        self.generation(out, 11)
        with patch.object(main, "fit_range") as fit, patch.object(main, "validate", self.evaluate):
            self.assertIsNone(main.offline(out, cfg, 1, until=0))
            self.assertEqual(fit.call_args.args[1:3], (12, 20))
            self.assertEqual(fit.call_args.kwargs["until"], 0)
        self.assertEqual(main.read(out / "progress.json")["trained"], 11)
        self.assertFalse((out / "selection.json").exists())
        self.assertEqual(night.prepare(self.source, out), cfg)
        main.write(out / "gen10/fit.json", dict(gen=9))
        with self.assertRaisesRegex(ValueError, "source changed"):
            night.prepare(self.source, out)
