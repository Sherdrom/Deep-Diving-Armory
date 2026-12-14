"""Local tests. Set DDA_REPLAY_PAIRS=1 for the archived, read-only replay."""
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import propose as p


class Bounds(unittest.TestCase):
    def test_uneven_slots(self):
        s = dict(counts=[1, 3], draws=4, start=9, next=15, retired=[11, 13])
        used = dict(counters=[9, 10, 12, 14], remainingAuthorization=0, retired=[11, 13])
        zero = dict(forwards=0, updates=0, consumed=0)
        p.check_ledger(s, used, zero)
        p.check_ledger(dict(s, counts=[2, 2], next=13, retired=[]),
                       dict(used, counters=[9, 10, 11, 12], retired=[]), zero)
        for delta in [dict(next=14), dict(retired=[]), dict(counts=[3, 1]),
                      dict(counts=[-1, 5]), dict(draws=0)]:
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                p.check_ledger(dict(s, **delta), used, zero)
        for delta in [dict(counters=[9, 10, 12, 12]), dict(remainingAuthorization=1),
                      dict(retired=[13])]:
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                p.check_ledger(s, dict(used, **delta), zero)
        for field in zero:
            with self.subTest(field=field), self.assertRaises(ValueError):
                p.check_ledger(s, used, dict(zero, **{field: 1}))

    def test_draft_collision(self):
        review = dict(request=p.request(140, []), hops=[dict(update=dict(state="parent"))],
                      plan="example", permit="permit", code={})
        w = p.window(140, review, "parent", "model", 667, 20)
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp)
            registry = store / "probe129-reviews"
            registry.mkdir()
            (store / "probe129-approvals").mkdir()
            p.check_successor(store, w, review, False, store)
            locks = p.lock_names(w)
            self.assertEqual(len(locks), 6)
            for name in locks:
                with self.subTest(lock=name):
                    (store / name).touch()
                    with self.assertRaisesRegex(ValueError, "occupied"):
                        p.check_successor(store, w, review, False, store)
                    (store / name).unlink()
            for new in [review, dict(review, request=p.request(141, [])),
                        dict(review, hops=[dict(update=dict(state="other"))])]:
                record = registry / (p.key(new) + ".json")
                record.write_bytes(p.encode(new))
                with self.assertRaisesRegex(ValueError, "already reviewed"):
                    p.check_successor(store, w, review, False, store)
                record.unlink()


@unittest.skipUnless(os.environ.get("DDA_REPLAY_PAIRS") == "1", "requires local archives")
class ArchivedPairs(unittest.TestCase):
    # The expected next-window digests were recorded independently before each launch.
    def test_registered_successors(self):
        transitions = [
            ("136V-Em45S2sD", "da0342b174c34099a59ab34d7774d8c6a50cc9df4c4757eee9c6fb06d43dcf0c",
             "2f86172a5b96b89d5dc7787f53208bada5b42f57bac25c56957aafd8da4560aa"),
            ("137V-BxCLn1rp", "56c71f3c05f00712c6f2e9fae0af403900c9efe91856d3baf803ba5846cf1b9b",
             "cf5355f7ca72909b58bfa63c51358e8026c82a6550c91a8eb2cdc49275136b88"),
            ("138V-mlljkZ23", "2bf071c47f6deecfc4dce9853850086f215c852d02ebc176b2757379ab575356",
             "91f37e847164f5e22292cbdd243a1772d0b64e7da8a6ce6090e3f2bb54cb1ab7"),
            ("139V-W8TcVDr5", "4df37fc1c963ec2f3baebb2b7c95fe97cec665f835f73193b3f626408cb91832",
             "dd331bc52dcec8acf7be936ee5cb3ee5b3a2fffd8b6df6e7b7ff1eced1f18fa9"),
        ]
        for name, pin, expected in transitions:
            with self.subTest(source=name):
                src = p.resume.ARCH / ("finished-" + name + ".json")
                with self.assertRaisesRegex(ValueError, "finished pin"):
                    p.propose(src, "0" * 64, replay=True)
                out = p.propose(src, pin, replay=True)
                self.assertEqual(out["status"], "REPLAY_ONLY")
                self.assertNotIn("proposal", out)
                self.assertEqual(out["windowSHA"], expected)


if __name__ == "__main__":
    unittest.main()
