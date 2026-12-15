"""Hand checks plus an optional end-to-end read of the fixed metadata."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import capacity as cap


class Calculations(unittest.TestCase):
    def test_overlapping_workers(self):
        # 9 worker seconds, 7 elapsed, both=2 and solo=5.
        self.assertEqual(cap.split([(0, 5), (3, 7)]), (2, 5, 0))
        self.assertEqual(cap.split([(3, 7), (0, 5)]), (2, 5, 0))
        self.assertEqual(cap.split([(1, 7), (2, 4)]), (2, 4, 0))

    def test_idle_and_touching(self):
        self.assertEqual(cap.split([(3, 5), (0, 2)]), (0, 4, 1))
        self.assertEqual(cap.split([(0, 2), (2, 3)]), (0, 3, 0))
        with self.assertRaises(ValueError):
            cap.split([(1, 0), (0, 1)])

    def test_partial_last_wave(self):
        cost = cap.parts(500, 8, 30, 10)
        self.assertEqual(cost["waves"], 63)
        self.assertEqual(cost["games"], 1000)
        self.assertEqual(cost["hours"] * 3600, 63 * 30 + 500 * 10)
        with self.assertRaises(ValueError):
            cap.parts(500, 0, 30, 10)

    def test_rate_is_ratio_of_totals(self):
        # Per wave 100 seconds, including a fixed cost of 40 seconds.
        base, longer = [cap.scenario(2500, 1000, m) for m in (2, 4)]
        self.assertEqual(base["games_h"], 144)
        self.assertEqual(longer["full_wave_s"], 160)
        self.assertEqual(longer["games_h"], 180)
        self.assertEqual(longer["updates_h"], 90)

    def test_distinct_inodes(self):
        def st(device, size):
            return SimpleNamespace(st_dev=device, st_ino=2, st_size=size,
                                   st_blocks=8, st_nlink=2)
        one = ("wave", st(1, 35))
        sizes = cap.inventory([one, one, ("wave", st(2, 55))])
        self.assertEqual(sizes["files"], 2)
        self.assertEqual(sizes["logical_bytes"], 90)
        self.assertEqual(sizes["stat_blocks_bytes"], 8192)

    def test_refuses_wrong_pin_or_unlisted_path(self):
        for name in ("capacity.py", "../capacity.py"):
            with self.assertRaises(ValueError):
                cap.checked(Path(__file__).resolve().parent, name, "0" * 64)

    def test_nearest_rank(self):
        self.assertEqual(cap.spread(range(1, 26))["p95"], 24)
        self.assertEqual(cap.spread(range(1, 26))["max"], 25)

    @unittest.skipUnless((cap.LIBRARY / cap.SOURCE).is_file(), "offline archive unavailable")
    def test_metadata_and_clocks(self):
        report = cap.audit(cap.LIBRARY, True)
        seen = report["measured"]
        self.assertEqual(len(report["waves"]), 25)
        self.assertEqual((seen["games"], seen["steps"], seen["frames"]), (100, 50, 497550))
        self.assertAlmostEqual(seen["seconds"], 2489.492553, places=5)
        self.assertAlmostEqual(seen["play_s"]["union"], 553.137093, places=5)
        self.assertEqual(seen["slowest"]["index"], 18)
        self.assertEqual(report["storage"]["logical_bytes"], 63955732)
        base, four, eight = report["hypothetical"]["firstBindOnly"]
        self.assertAlmostEqual(base["games_h"], seen["games_h"])
        self.assertAlmostEqual(2 * base["full_wave_s"] - four["full_wave_s"],
                               seen["phases_s"]["firstBind"] / 25)
        self.assertEqual(eight["targets"][0]["waves"], 63)


if __name__ == "__main__":
    unittest.main()
