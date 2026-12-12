from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from unittest.mock import Mock
from zipfile import ZipFile
import gzip
import json
import unittest

from patrol.platform_probe import load_pairs, platform_times
from patrol.quiet_reset import settle
from patrol.run_quiet import check_copy


def sample(room, x, *, climbing=0, selected=0, ground=0):
    frame = [0] * 18
    frame[0], frame[1], frame[7], frame[8], frame[13] = room, x, climbing, selected, ground
    return frame


def score(rows):
    return platform_times(rows, upper=115, ladder=167, ladder_x=-432, target_x=-589)


class PlatformTests(unittest.TestCase):
    def test_ground_and_horizontal_clearance_are_separate(self):
        frames = [sample(158, -432, climbing=1, selected=167),
                  sample(115, -432, climbing=1, selected=167),
                  sample(115, -432), sample(115, -432, ground=1)]
        goal = sample(115, -589, ground=1)
        frames += [goal] * 14
        self.assertEqual(score(frames), dict(mounted=1, entered=2, off=3, grounded=4, arrived=None))
        frames.extend([sample(158, -589)] + [goal] * 15)
        self.assertEqual(score(frames)["arrived"], 34)

    def test_wrong_ladder_no_mount_and_overshoot(self):
        stop = sample(115, -589, ground=1)
        self.assertIsNone(score([stop] * 20)["arrived"])
        self.assertIsNone(score([sample(158, -432, climbing=1, selected=9)] + [stop] * 20)["arrived"])
        first = sample(158, -432, climbing=1, selected=167)
        self.assertIsNone(score([first] + [sample(115, -655, ground=1)] * 15)["arrived"])
        self.assertEqual(score([first] + [sample(115, -654, ground=1)] * 15)["arrived"], 16)

    def test_unassigned_endpoint_accepts_either_direction(self):
        first = sample(158, -432, climbing=1, selected=167)
        for x in (-512, -352, -353):
            frames = [first] + [sample(115, x, ground=1)] * 15
            result = platform_times(frames, upper=115, ladder=167, ladder_x=-432)
            self.assertEqual(result["arrived"], None if x == -353 else 16)

    def test_matching_rejects_unpaired_and_mismatched_offsets(self):
        rows = [dict(worker=i, slot=j, seed=100+j, dx=0, key=k, load=i+1)
                for i, keys in enumerate(("AA", "BA")) for j, k in enumerate(keys)]
        self.assertEqual(load_pairs(rows), {("A", 1, 101, 0): dict(same=1, changed=2)})
        with self.assertRaises(ValueError):
            load_pairs(rows[1:])
        with self.assertRaises(ValueError):
            load_pairs(rows + rows)
        rows[3]["dx"] = 40
        with self.assertRaises(ValueError):
            load_pairs(rows)


class QuietResetTests(unittest.TestCase):
    baseline = dict(chars=0, items="base", wet="", doors="111,143")

    def test_no_cleanup_if_occupancy_changes(self):
        server = Mock()
        with self.assertRaises(ValueError):
            settle(server, self.baseline, 42, lambda _: dict(self.baseline, chars=2))
        server.call.assert_not_called()

    def test_two_consecutive_matches_and_only_newly_open_door(self):
        scene = self.baseline
        server = Mock()
        server.call.side_effect = [dict(queuedIds=[42]), dict(entityId=210, newValue=False)]
        observe = Mock(side_effect=[dict(scene, chars=1), dict(scene, doors="111,143,210"),
                                    scene, dict(scene, items="pending"), scene, scene])
        reset = settle(server, scene, 42, observe)
        self.assertTrue(reset["ready"])
        self.assertEqual(reset["frames"], 50)
        self.assertEqual(reset["closed"], [210])
        server.call.assert_called_with("set_component_field", entityId=210, component="Door",
                                       field="ShouldBeOpen", value=False)

    def test_residual_state_blocks_reuse(self):
        server = Mock()
        server.call.return_value = dict(queuedIds=[42])
        observe = Mock(side_effect=[dict(self.baseline, chars=1)] + [dict(self.baseline, wet="3")] * 12)
        reset = settle(server, self.baseline, 42, observe)
        self.assertFalse(reset["ready"])
        self.assertEqual(reset["frames"], 120)

    def check_segments(self, rows):
        self.assertEqual(len(rows), 8)
        self.assertEqual({(r["worker"], r["key"]) for r in rows},
                         {(i, k) for i in range(4) for k in ("A", "B")})
        for row in rows:
            self.assertEqual(len(row["tracks"]), 5)
            self.assertEqual(len(row["resets"]), 4)
            for check in row["resets"]:
                self.assertTrue(check["ready"])
                self.assertEqual(check["checks"][-2:], [row["before"]] * 2)

    def test_recheck_accepted_segments(self):
        archive = Path(__file__).resolve().parents[1] / "archives/patrol-platform-native.zip"
        with ZipFile(archive) as z, z.open("reset.jsonl") as source:
            self.check_segments(list(map(json.loads, source)))

    def test_live_runner_saved_measurements(self):
        path = Path(__file__).resolve().parents[1] / "results/patrol/quiet-check.jsonl.gz"
        with gzip.open(path) as raw:
            rows = list(map(json.loads, raw))
        self.check_segments(rows)
        cold = [r["load"] + r["tracks"][0]["seconds"] for r in rows]
        warm = [a["elapsed"] + t["seconds"] for r in rows for a, t in zip(r["resets"], r["tracks"][1:])]
        self.assertAlmostEqual(median(cold), 10.795, places=3)
        self.assertAlmostEqual(median(warm), 1.722, places=3)

    def test_live_runner_rejects_wrong_settings_before_launch(self):
        with TemporaryDirectory() as temp:
            game = Path(temp)
            config = game / "serversettings.xml"
            config.write_text('<settings port="29830" queryport="29831" IsPublic="True" '
                              'RequireAuthentication="False" enableupnp="false" password="test"/>')
            with self.assertRaisesRegex(RuntimeError, "settings"):
                check_copy(game, 0)
            config.write_text(config.read_text().replace('IsPublic="True"', 'IsPublic="False"'))
            with self.assertRaisesRegex(RuntimeError, "settings"):
                check_copy(game, 1)
            config.write_text(config.read_text().replace('password="test"', 'password=""'))
            with self.assertRaisesRegex(RuntimeError, "settings"):
                check_copy(game, 0)
