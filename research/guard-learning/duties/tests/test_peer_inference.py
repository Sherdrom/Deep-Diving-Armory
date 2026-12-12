from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from harness import research_check
from patrol import first_fork, peer_inference as peer, schedule


class InferenceTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = peer.verified()
        cls.origins = list(map(json.loads, first_fork.ORIGIN.read_bytes().splitlines()))
        cls.clocks = list(map(json.loads, schedule.FILE.read_bytes().splitlines()))

    def test_all_groups_and_reachable_forks(self):
        self.assertEqual(len(self.rows), 200)
        r = peer.summarize(self.rows, "paired", "slow", radio=True)
        self.assertEqual(r["n"], 4908)
        self.assertEqual(r["hits"], [1710, 1648, 1809, 1823, 1819])
        self.assertEqual(tuple(r["audit"][k] for k in peer.COUNTS), (20355, 1290, 2941, 110, 2, 6))
        self.assertEqual(r["away"]["Forks"], 108)
        self.assertEqual(r["changedPaths"], 96)

    def test_upper_bound_counts_each_opening_once(self):
        paired = peer.summarize(self.rows, "paired", "slow")
        self.assertEqual((paired["n"], paired["union"], paired["target"]), (6144, 2332, 2339))
        self.assertLess(max(paired["hits"][2:]), paired["union"])
        swapped = peer.summarize(self.rows, "swapped", "slow")
        self.assertEqual(swapped["union"] - swapped["target"], 1)

    def test_truncated_observations_are_separate_from_a_missed_stop(self):
        r = peer.summarize(self.rows, "paired", "slow", radio=True)
        self.assertEqual(r["second"], dict(short=765, stayed=140, otherFirst=59, headOnly=151,
                                          reported=108, estimated=35, otherSecond=32))
        rows = deepcopy(self.rows)
        rows[0]["audit"][1]["Followed"][0] += 1
        with self.assertRaisesRegex(ValueError, "sender observations"):
            peer.validate(rows, self.origins, self.clocks)

    def test_same_origin_after_departure_is_not_an_initial_reply(self):
        r = peer.summarize(self.rows, "same", "slow", radio=True)
        self.assertEqual((r["away"]["Eligible"], r["away"]["WrongTail"], r["away"]["Forks"]),
                         (21732, 1525, 46))
        self.assertEqual((r["away"]["Gains"], r["away"]["Losses"]), (5, 3))

    def test_reject_schedule_drift_and_duplicate_rows(self):
        rows = deepcopy(self.rows)
        rows[1]["frequencies"].reverse()
        with self.assertRaisesRegex(ValueError, "Unpaired"):
            peer.validate(rows, self.origins, self.clocks)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            peer.validate(self.rows + self.rows[:1], self.origins, self.clocks)
        with self.assertRaisesRegex(ValueError, "Missing"):
            peer.validate(self.rows[1:], self.origins, self.clocks)

    def test_reject_wrong_baseline_or_impossible_attribution(self):
        rows = deepcopy(self.rows)
        rows[0]["expected"][1] += .25
        with self.assertRaisesRegex(ValueError, "Unpaired"):
            peer.validate(rows, self.origins, self.clocks)
        rows = deepcopy(self.rows)
        cell = rows[0]["audit"][1]
        cell["Gains"] += 1
        with self.assertRaisesRegex(ValueError, "Discovery"):
            peer.validate(rows, self.origins, self.clocks)
        cell["WrongTail"] = 0
        with self.assertRaisesRegex(ValueError, "Exit"):
            peer.validate(rows, self.origins, self.clocks)

    def test_rebuilt_bytes_must_match(self):
        with self.assertRaisesRegex(ValueError, "rebuilding"):
            peer.verified(lambda name, variant: b"")


class HandoffCheckTests(TestCase):
    def test_archive_path_never_starts_a_process(self):
        out = StringIO()
        with patch("subprocess.Popen", side_effect=AssertionError), redirect_stdout(out):
            research_check.screen()
        self.assertIn("暂缓", out.getvalue())
        self.assertIn("2332", out.getvalue())

    def test_replay_uses_recordings(self):
        out = StringIO()
        with patch("subprocess.Popen", side_effect=AssertionError), redirect_stdout(out):
            research_check.replay()
        self.assertIn("74.62%", out.getvalue())
        self.assertIn("144 段", out.getvalue())
        self.assertIn("467 次", out.getvalue())

    def test_missing_or_different_baseline_is_reported(self):
        with TemporaryDirectory() as folder, patch.object(research_check, "BASELINE", {
                "present": research_check.sha256(b"original").hexdigest(), "missing": "0"*64}):
            root = Path(folder)
            (root/"present").write_bytes(b"original")
            self.assertEqual(research_check.changed(root), ["missing"])
            (root/"present").write_bytes(b"new")
            self.assertEqual(research_check.changed(root), ["present", "missing"])
