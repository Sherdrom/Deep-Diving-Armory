"""Check that only a complete paired release can be used for a speed comparison."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "prefix_delta")]
import compare
import phase_time


TEN = Path.home() / ("Library/Application Support/Deep-Diving-Armory/ResearchArchives/"
                     "resident-clock-20261215-en7d77d8f392be.zip")
PIN = "2b0eaa476dff8654678ea71634a9b62e4eb8d06b9efe8cd7eb13a211d5a96165"
TWENTY = TEN.with_name("resident-clock-20261215-en0aca3d333b42.zip")
TWENTY_PIN = "d5c33bf89e0c49bdb273a8827c1936cc187f554c7337d7b2785cde8273d26510"


class Measures(unittest.TestCase):
    def test_work_excludes_only_gaps(self):
        marks = []
        for i, p in enumerate(phase_time.PHASES):
            for j, edge in enumerate(("begin", "end")):
                ns = (10*i+j+1)*10**9
                marks.append(dict(phase=p, edge=edge, mono=ns, wall=ns+21))
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "times"

            def report(rows):
                f.write_text("".join(json.dumps(r)+"\n" for r in rows))
                return phase_time.totals(f)["wall"]

            r = report(marks)
            self.assertEqual((6, 51, 45), (r["workSeconds"], r["elapsedSeconds"], r["gapSeconds"]))
            with self.assertRaisesRegex(ValueError, "incomplete"):
                report(marks[:-1])
            with self.assertRaisesRegex(ValueError, "incomplete"):
                report(marks[:3]+marks[2:])
            with self.assertRaisesRegex(ValueError, "reversal"):
                report(marks[:-1]+[dict(marks[-1], wall=1)])

    @unittest.skipUnless(TEN.is_file(), "requires the pinned ten-pair clock archive")
    def test_ten_pairs(self):
        self.check_receipt(TEN, PIN, 10)

    @unittest.skipUnless(TWENTY.is_file(), "requires the pinned twenty-pair clock archive")
    def test_twenty_pairs(self):
        self.check_receipt(TWENTY, TWENTY_PIN, 20)

    def check_receipt(self, path, digest, cap):
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)
        with ZipFile(path) as z:
            a, clock, expected = [json.loads(z.read("evidence/"+s+".json"))
                                  for s in ("audit", "clock", "compare")]
            seq = [json.loads(line) for line in z.read("evidence/gate-abba.jsonl").splitlines()]
        self.assertEqual(compare.replay(seq), expected["replay"])
        with self.assertRaisesRegex(ValueError, "order"):
            compare.replay(list(reversed(seq[:2]))+seq[2:])
        with self.assertRaisesRegex(ValueError, "interpreter"):
            compare.replay([dict(seq[0], python="other")]+seq[1:])
        live = compare.summarize(a, clock)
        self.assertEqual(live, expected["live"])
        self.assertEqual(a["cap"], cap)
        self.assertEqual(len(live["sections"]), cap // 5)
        self.assertEqual(sum(s["frames"] for s in live["sections"]), a["rates"]["work"]["frames"])
        for delta in (dict(sourceStatus="STOP"), dict(deltaReceipts=2*cap-1)):
            with self.assertRaisesRegex(ValueError, "incomplete"):
                compare.summarize(dict(a, **delta), clock)
        with self.assertRaisesRegex(ValueError, "phase accounting"):
            compare.summarize(dict(a, pairs=a["pairs"][:-1]), clock)
        with self.assertRaisesRegex(ValueError, "clock binding"):
            compare.summarize(a, dict(clock, wall=dict(clock["wall"], workSeconds=1)))


if __name__ == "__main__":
    unittest.main()
