import json
from pathlib import Path
import unittest
from zipfile import ZipFile

from patrol.ladder import first_landing, movement, repeats


def frame(hull, climbing=0, grounded=0, active=0):
    row = [0] * 18
    row[0], row[7], row[13], row[16] = hull, climbing, grounded, active
    return row


class LadderTests(unittest.TestCase):
    def test_window_edges(self):
        # Crossings at frames 1 to 9, then frame 600 or 601.
        prefix = [158, 115] * 5
        self.assertFalse(repeats(prefix))
        self.assertTrue(repeats(prefix + [115] * 590 + [158]))
        self.assertFalse(repeats(prefix + [115] * 591 + [158]))
        self.assertTrue(repeats(prefix + [115] * 591 + [158, 115] * 6))

    def test_distinct_boundaries_and_unknown_hulls(self):
        self.assertFalse(repeats([158, 115, 158, 99] * 4))
        self.assertFalse(repeats([158, 0, 115, 0] * 10))
        self.assertTrue(repeats([158, 99] * 6))
        self.assertFalse(repeats([158, 99] * 6, (115, 158)))

    def test_do_not_pool_actors_or_separate_activations(self):
        frames = [frame(h, active=int(i != 3)) + frame(h)
                  for i, h in enumerate([158, 115] * 4)]
        row = dict(hunters=[1, 2], frames=frames)
        self.assertEqual(movement(row, targeted=True),
                         dict(repeat=False, longest=4, landings=["absent", "absent"]))
        frames.extend([frame(h) + frame(158) for h in (158, 115, 158)])
        self.assertTrue(movement(row, targeted=True)["repeat"])

    def test_first_ascent_censoring(self):
        crossing = [frame(158, climbing=1), frame(115)]
        self.assertEqual(first_landing([frame(158), frame(115)]), "absent")
        self.assertEqual(first_landing(crossing), "cutoff")
        self.assertEqual(first_landing(crossing + [frame(115, grounded=1)]), "ground")
        self.assertEqual(first_landing(crossing + crossing + [frame(115, grounded=1)]), "left")

    def test_paired_archive(self):
        archive = Path(__file__).resolve().parents[1] / "archives/patrol-ladder-native.zip"
        with ZipFile(archive) as z, z.open("finish.jsonl") as source:
            rows = [json.loads(line) for line in source]
        self.assertEqual(len(rows), 56)
        self.assertEqual(len({(r["worker"], r["seed"], r["land"]) for r in rows}), 56)
        for row in rows:
            self.assertEqual(len(row["frames"]), row["at90"]["ticks"])
            self.assertEqual("paged" in row["readCost"], row["seed"] == 18446)
            if not row["land"]:
                self.assertFalse(any(any(f[16::18]) for f in row["frames"]))
        focused = [r for r in rows if r["fixture"]["home"] == 158 and r["seed"] >= 18736]
        for enabled, expected in ((False, 3), (True, 0)):
            group = [r for r in focused if r["land"] == enabled]
            self.assertEqual(len(group), 8)
            self.assertEqual(sum(movement(r, targeted=True)["repeat"] for r in group), expected)

    def test_contact_intervention_never_takes_over_patrol(self):
        archive = Path(__file__).resolve().parents[1] / "archives/patrol-ladder-native.zip"
        with ZipFile(archive) as z, z.open("contact.jsonl") as source:
            rows = [json.loads(line) for line in source]
        self.assertEqual(len(rows), 56)
        self.assertEqual(len({(r["seed"], r["land"]) for r in rows}), 56)
        active = [(r["land"], f[i+5]) for r in rows for f in r["frames"]
                  for i in range(0, len(f), 18) if f[i+16]]
        self.assertTrue(active)
        self.assertTrue(all(enabled and action in (2, 3) for enabled, action in active))

    def test_timing_uses_full_fixed_steps(self):
        archive = Path(__file__).resolve().parents[1] / "archives/patrol-ladder-native.zip"
        with ZipFile(archive) as z, z.open("phases.jsonl") as source:
            rows = [json.loads(line) for line in source]
        self.assertEqual(len(rows), 8)
        for r in rows:
            self.assertAlmostEqual(sum(r["seconds"].values()), r["wall"])
            self.assertEqual(r["calls"]["advance"] * 30, len(r["frames"]))
            self.assertEqual(r["calls"]["state"], r["calls"]["advance"] + 1 + len(r["hunters"]))
