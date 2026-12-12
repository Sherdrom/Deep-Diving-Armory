import json
from unittest import TestCase
from zipfile import ZipFile

from patrol import dawn, duet


def sample(batch, index=0):
    with ZipFile(dawn.ARCHIVE) as z:
        with z.open(batch+".jsonl") as rows:
            for _ in range(index):
                next(rows)
            return json.loads(next(rows))["tracks"][0]


class OpeningTests(TestCase):
    def test_order_and_separation_of_development_starts(self):
        previous = set()
        for batch in ("timing", "gait"):
            cases = list(dawn.schedule(batch))
            self.assertEqual(len(cases), 36)
            self.assertEqual({seed for _, _, _, seed, _ in cases if seed < 22000},
                             {21900, 21903, 21909, 21912})
            fresh = {seed for _, _, _, seed, _ in cases if seed >= 22000}
            self.assertEqual(len(fresh), 8)
            self.assertFalse(previous & fresh)
            previous.update(fresh)
            for k in range(4):
                self.assertEqual(sum(seed in fresh and start == k and arm == "base"
                                     for _, _, start, seed, arm in cases), 2)
            self.assertEqual(sum(mode == "paired" and j%3 == 1 for _, j, _, _, mode in cases), 6)
        with self.assertRaisesRegex(ValueError, "decision blocks"):
            dawn.screen([])

    def test_short_trace_must_be_requested_and_receipts_must_be_in_range(self):
        t = sample("dawn")
        with self.assertRaisesRegex(ValueError, "length"):
            duet.frames_of(t)
        frames = duet.frames_of(t, ticks=60)
        t["messages"][-1][0] = 61
        with self.assertRaisesRegex(ValueError, "clock"):
            duet.receipts(t, frames)

    def test_staged_first_frame_is_quiet_and_timer_is_not_advanced(self):
        t = sample("timing")
        home = t["rooms"][0]
        duet.audit(t, home, home, choice=True, staged=True)
        with self.assertRaisesRegex(ValueError, "first assignment"):
            duet.audit(t, home, home, choice=True)
        t["movement"][2][3] += 1
        with self.assertRaisesRegex(ValueError, "Staged AI"):
            dawn.motion(t, staged=True)
        t["frames"][0][3] = home
        with self.assertRaisesRegex(ValueError, "initialization"):
            duet.audit(t, home, home, choice=True, staged=True)

    def test_native_write_sequence_and_final_readback(self):
        t = sample("dawn")
        changed = next(q for q in t["movement"] if q[2] == 3)
        changed[10] += 1
        with self.assertRaisesRegex(ValueError, "write chain"):
            dawn.motion(t)
        changed[10] -= 1
        t["frames"][4][15] += 2
        with self.assertRaisesRegex(ValueError, "frame disagree"):
            dawn.motion(t)
        t["movement"].pop(2)
        with self.assertRaisesRegex(ValueError, "update order"):
            dawn.motion(t)

    def test_restore_exact_native_delay_for_the_correct_pair(self):
        base = sample("timing")
        t = sample("timing", 2)
        after = dawn.release(base, None)["after"]
        self.assertEqual(dawn.release(t, after)["after"], after)
        with self.assertRaisesRegex(ValueError, "matching reference"):
            dawn.release(t, after[::-1])
        t["movement"][0][3] += 2
        with self.assertRaisesRegex(ValueError, "disagrees"):
            dawn.release(t, after)
        for bits in (-1, 0x3f800001, 0x7fc00000):
            with self.assertRaises(ValueError):
                dawn.delay(bits)

    def test_sort_order_and_speed_receipts(self):
        base = sample("gait")
        t = sample("gait", 1)
        after = dawn.gait(base, None)["after"]
        self.assertEqual(dawn.gait(t, after)["after"], after)
        with self.assertRaisesRegex(ValueError, "sort delay"):
            dawn.gait(t, None)
        t["limits"][1][2] += 3
        with self.assertRaisesRegex(ValueError, "timer drifted"):
            dawn.gait(t, after)
        t["limits"][1][2] -= 3
        t["limits"][1][7] += 1
        with self.assertRaisesRegex(ValueError, "movement result"):
            dawn.gait(t, after)
        t["limits"].pop()
        with self.assertRaisesRegex(ValueError, "speed sample"):
            dawn.gait(t, after)

    def test_replay_and_predeclared_gates(self):
        r = dawn.replay()
        self.assertEqual((r["dawn"]["stats"]["moving"], r["dawn"]["stats"]["inherited"]), (4, 84))
        self.assertFalse(r["timing"]["stats"]["useForScreening"])
        self.assertTrue(r["gait"]["stats"]["useForScreening"])
        for trial in ("timing", "gait"):
            self.assertEqual(r[trial]["stats"]["moving"], 0)
        new = r["gait"]["summary"]["new"]
        for mode, expected in (("paired", (0, 5, 2, 8)), ("both", (7, 6, 3, 5))):
            self.assertEqual(tuple(new[mode][k] for k in ("speed60", "first", "rooms", "delta")), expected)
        self.assertEqual(len(r["screen"]["cases"]), 16)
        result = r["screen"]
        self.assertEqual(result["repeats"]["position60"], 16)
        self.assertEqual(result["repeats"]["rooms"], 7)
        self.assertEqual(duet.prefix_totals(result["cases"], 12, 15),
                         dict(original=56, repeat=54, goal=55, exit=46))
        self.assertEqual(result["cases"][22212]["exit"]["handover"],
                         dict(atChange=125, atNewPath=121, firstOther=117))
        self.assertIsNone(result["cases"][22202]["exit"]["handover"]["atNewPath"])
        self.assertFalse(any(result["tests"][a]["expand"] for a in ("goal", "exit")))
