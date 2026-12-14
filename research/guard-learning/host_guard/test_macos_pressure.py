"""Offline regression tests for the monitor and journal replay."""
import hashlib
import json
from pathlib import Path
import unittest
import zipfile

from macos_pressure import PressureGuard, blocks_pressure


R125 = (Path.home() / "Library/Application Support/Deep-Diving-Armory"
        / "ResearchArchives/probe125-stop-20261214-IOagH2Mw.zip")


class PressureTests(unittest.TestCase):
    def test_warning_never_expires_or_blocks_launch(self):
        guard = PressureGuard()
        for t, site in enumerate(("preseal", "batch.before", "private.start",
                                  "private.ready", "intent", "host.before_open",
                                  "dispatch", "peer.account", "gate.decode", "gate.send",
                                  "host.before_sample", "host.account", "wait4.peak")):
            with self.subTest(site=site):
                result = guard.observe(2, t * 100, site)
                self.assertEqual(result, "warning")
                self.assertFalse(blocks_pressure(result))

    def test_critical_blocks_new_work_immediately(self):
        for site in ("preseal", "batch.before", "private.start", "private.ready",
                     "intent", "host.before_open", "dispatch", "peer.account", "gate.send"):
            with self.subTest(site=site):
                guard = PressureGuard()
                self.assertFalse(blocks_pressure(guard.observe(1, 0, site)))
                self.assertTrue(blocks_pressure(guard.observe(4, 1, site)))

    def test_critical_duration_is_shared_across_workers(self):
        guard = PressureGuard()
        self.assertEqual(guard.observe(4, 0, "host.before_sample"), "critical-grace")
        self.assertFalse(blocks_pressure(guard.observe(4, 4.999, "host.account")))
        self.assertTrue(blocks_pressure(guard.observe(4, 5, "host.before_sample")))

    def test_recovery_restarts_the_timer_and_replay_is_identical(self):
        readings = [(4, 1), (2, 4), (4, 6), (1, 10), (4, 11), (4, 16)]
        for _ in range(2):
            guard = PressureGuard()
            actions = [guard.observe(level, at, "host.account") for level, at in readings]
            self.assertEqual(actions, ["critical-grace", "warning", "critical-grace",
                                       "normal", "critical-grace", "critical-stop"])

    def test_invalid_readings_and_unknown_decisions_block(self):
        for level in (None, False, True, 0, -1, 3, 8, 2.0, "2"):
            with self.subTest(level=level):
                self.assertTrue(blocks_pressure(PressureGuard().observe(level, 0, "dispatch")))
        self.assertTrue(blocks_pressure("unknown"))

    def test_clock_must_be_monotonic_and_finite(self):
        for at in (None, -1, 9, True, float("nan"), float("inf")):
            with self.subTest(at=at):
                guard = PressureGuard()
                guard.observe(4, 10, "host.account")
                with self.assertRaises(ValueError):
                    guard.observe(2, at, "host.account")

    @unittest.skipUnless(R125.is_file(), "requires the original local R125 archive")
    def test_original_cold_start_stop_is_a_warning(self):
        self.assertEqual(hashlib.sha256(R125.read_bytes()).hexdigest(),
                         "3f25eaa99833c6258d4e270fb8286ae6eb5c50339c68f9da0639fd1f9e5bd721")
        guard = PressureGuard()
        with zipfile.ZipFile(R125) as archive:
            samples = archive.read("evidence/native/resources.jsonl").splitlines()
        self.assertEqual(len(samples), 543)
        for seq, line in enumerate(samples, 1):
            row = json.loads(line)["data"]
            self.assertEqual(row["seq"], seq)
            self.assertFalse(row["errors"] or row["injected"])
            self.assertEqual(row["hit"], [] if seq < 541 else ["pressure"])
            decision = guard.observe(row["raw"]["pressure"], row["at"], row["site"])
            self.assertEqual(decision, "normal" if seq < 541 else "warning")
            self.assertFalse(blocks_pressure(decision))


if __name__ == "__main__":
    unittest.main()
