"""Hand-written boundary cases, plus one explicitly pinned historical comparison."""
import copy
import io
from pathlib import Path
import sys
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit
import streams

REFERENCE = Path.home() / ("Library/Application Support/Deep-Diving-Armory/ResearchArchives/"
                           "resident-four-20261215-lw133b9a545cfa.zip")
REFERENCE_SHA = "8704c497fd9d7c8f1a42e04b0b20b46c0f8295e82b4f9e75bd7a4fdff692ef01"


def tape_steps(n):
    # A byte offset is not a character index. Last ack is outside the last gate.
    events = [[{"kind": "boot" if i == 0 else "ack"},
               {"game": "例" + str(i)}, {"kind": "round_end"}] for i in range(n)]
    runtime = [[{"ordinal": j + 1} for j in range(i+1)] for i in range(n)]
    pieces = {key: [b"".join(streams.canonical(r) for r in part) for part in seq]
              for key, seq in (("events", events), ("runtime", runtime))}
    tapes = {key: streams.Tape(io.BytesIO(b"".join(rows)), key) for key, rows in pieces.items()}
    for i in range(n):
        got, expected = {}, {}
        for key, tape in tapes.items():
            prior = b"".join(pieces[key][:i])
            chunk = pieces[key][i]
            expected[key] = dict(start=len(prior), end=len(prior+chunk),
                                 first=prior.count(b"\n"), rows=chunk.count(b"\n"))
            for _ in range(expected[key]["rows"]):
                tape.next()
            got[key] = tape.cut()
            if got[key]["before"]["sha256"] != streams.sha(prior):
                raise AssertionError("old prefix")
            if got[key]["end"]["sha256"] != streams.sha(prior+chunk):
                raise AssertionError("new prefix")
        yield got, {"delta": expected}
    for tape in tapes.values():
        tape.finish()


def gate():
    return dict(i=10, game="example-10", obs=dict(pid=41, nonce="n"),
                ev=dict(sha256="e", lines=32), rt=dict(sha256="r"),
                ack=dict(index=10, offer="ticket"),
                gate=dict(index=10, episode="example-10", pid=41, nonce="n", events="e", runtime="r"),
                offer="ticket", prefix=dict(index=10, pid=41, offer="ticket", freeze="f",
                                            events="e", runtime="r", total=32, beforeAck=True),
                frozen="f", decision=dict(index=10, job="example-10", offer="ticket"),
                record="d", release=dict(offer="ticket", record="d"))


class EnduranceChecks(unittest.TestCase):
    def test_prefix_work_two_digit(self):
        for n in (5, 10, 20):
            parts = list(tape_steps(n))
            for cuts, ticket in parts:
                self.assertTrue(audit.delta_check(cuts, ticket, True))
            work = audit.work([dict(cuts=x) for x, _ in parts])
            self.assertEqual(work["events"]["prefixRows"], 3*n*(n+1)//2)
            self.assertEqual(work["runtime"]["deltaRows"], n*(n+1)//2)
            self.assertEqual(work["both"]["repeatedRows"],
                             sum((i+4)*(n-i-1) for i in range(n)))
            if n == 20:
                self.assertEqual(parts[10][1]["delta"]["events"]["first"], 30)

    def test_wrong_delta_or_missing(self):
        cuts, ticket = list(tape_steps(11))[-1]
        self.assertFalse(audit.delta_check(cuts, {}, False))
        with self.assertRaisesRegex(ValueError, "missing delta"):
            audit.delta_check(cuts, {}, True)
        for name in ("events", "runtime"):
            for field in ("start", "end", "first", "rows"):
                changed = copy.deepcopy(ticket)
                changed["delta"][name][field] += 1
                with self.assertRaisesRegex(ValueError, "delta."+name+"."+field):
                    audit.delta_check(cuts, changed, True)
        with self.assertRaisesRegex(ValueError, "delta streams"):
            audit.delta_check(cuts, {"delta": {}}, True)

    def test_numeric_filenames(self):
        class Listing:
            @staticmethod
            def namelist():
                return [f"release{i}.json" for i in reversed(range(20))]
            infolist = namelist
        src = audit.Evidence(Listing())
        src.directory("", r"release[0-9]+\.json", [f"release{i}.json" for i in range(20)])
        src.names.add("release01.json")
        with self.assertRaisesRegex(ValueError, "numbered members"):
            src.directory("", r"release[0-9]+\.json", [f"release{i}.json" for i in range(20)])

    def test_old_ack_or_mutated_prefix(self):
        audit.gate_check(**gate())
        for obj, k, bad, reason in (("gate", "index", 1, "gate.index"),
                                    ("ack", "offer", "old", "ack.offer"),
                                    ("gate", "pid", 42, "gate.pid"),
                                    ("prefix", "runtime", "old", "prefix.runtime"),
                                    ("ev", "sha256", "changed", "gate.events"),
                                    ("release", "record", "old", "release.record"),
                                    ("prefix", "beforeAck", 1, "prefix.beforeAck")):
            case = gate()
            case[obj][k] = bad
            with self.assertRaisesRegex(ValueError, reason):
                audit.gate_check(**case)

    def test_clear_rendezvous(self):
        workers = dict(a=dict(ready=2, prefix="a"), b=dict(ready=4, prefix="b"))
        cases = [dict(gate=dict(own=meta, join=dict(at=4.1, workers=copy.deepcopy(workers))))
                 for meta in workers.values()]
        audit.join_check(cases)
        cases[0]["gate"]["join"]["workers"]["b"]["prefix"] = "a"
        with self.assertRaisesRegex(ValueError, "rendezvous"):
            audit.join_check(cases)

    def test_counters_and_signal(self):
        self.assertEqual(audit.counters(99, [3, 1]), (105, [99, 100, 101, 103], [102, 104]))
        self.assertEqual(audit.counters(105, [0, 1]), (107, [106], [105]))
        with self.assertRaisesRegex(ValueError, "unsafe counter"):
            audit.counters(2**53-1, [1, 0])
        audit.signal([0, 1], dict(updated=True, updates=1, status="PASS"))
        with self.assertRaisesRegex(ValueError, "NO_SIGNAL"):
            audit.signal([0, 0], dict(updated=True))
        with self.assertRaisesRegex(ValueError, "NO_UPDATE"):
            audit.signal([1, 0], dict(updated=False))

    def test_old_state(self):
        with self.assertRaisesRegex(ValueError, "child.previous"):
            audit.checkpoint(dict(previous="wrong"), dict(state="new", step=229), 100)

    def test_lost_or_live_references(self):
        rows = [dict(kind=k, round=i, alive=0, total=3)
                for i in range(20) for k in streams.COHORTS]
        streams.cohorts(rows, 19)
        with self.assertRaisesRegex(ValueError, "incomplete cohorts"):
            streams.cohorts(rows[:-1], 19)
        rows[0]["alive"] = 1
        with self.assertRaisesRegex(ValueError, "live cohort"):
            streams.cohorts(rows, 19)
        with self.assertRaisesRegex(ValueError, "weak references"):
            streams.released([], 6)

    def test_new_game_cannot_inherit_old_receipt_or_cache(self):
        def run(rows):
            raw = b"".join(streams.canonical(dict(episode="new", ordinal=i+1, frame=0,
                                                 channel=k, data=x))
                           for i, (k, x) in enumerate(rows))
            starts = streams.Tape(io.BytesIO(streams.canonical(rows[0][1])), "starts")
            streams.runtime_game(streams.Tape(io.BytesIO(raw), "runtime"), {"starts": starts},
                                 "new", [4, 5, 6], [], dict(episodeData=dict(requests=[]),
                                                           firstEndpoint=30, stats={}))
        start = [("starts", dict(episode="new", ids=[4, 5]))]
        with self.assertRaisesRegex(ValueError, "previous receipt"):
            run(start + [("enter", dict(seat="h0", call=1)),
                         ("before", dict(seat="h0", previous=dict(episode="old", seq=1)))])
        with self.assertRaisesRegex(ValueError, "without current game ticket"):
            run(start + [("execution", dict(seat="h0", seq=1, goal=41, legal=None))])

    def test_draw_domain_no_counter_mixup(self):
        domain, counter = "test/slot", 2**52 + 1
        u = (int(streams.sha(f"{domain}/110/{counter}".encode())[:13], 16)+0.5)/2**52
        ticket = dict(game="test", seat="h0", call=1, frame=23)
        sample = dict(counter=counter, draw=u, probabilities=[1.0], index=0, scores=[0.0])
        proposal = dict(ticket=ticket, sample=sample, mask=[True])
        expected = dict(sample, seat="h0", call=1, rows=[[0]*6])
        streams.proposal(proposal, expected, counter, 23, "test", domain)
        with self.assertRaisesRegex(ValueError, "draw domain"):
            streams.proposal(proposal, expected, counter, 23, "test", "other")
        with self.assertRaisesRegex(ValueError, "request.counter"):
            streams.proposal(proposal, expected, counter+1, 23, "test", domain)

    def test_clear_table_barrier(self):
        counts = dict.fromkeys(("session", "world", "entities", "characters", "clients",
                                "coroutines", "events", "guardSession", "subscribed",
                                "rosterRefs", "previous", "errors"), 0)
        table = dict(n=[0]*3, handles=[False]*4, bindings=[False]*3,
                     counters=[0]*9, labels=[False]*5)
        streams.cleared(dict(counts=counts, table=table))
        with self.assertRaisesRegex(ValueError, "active tables"):
            streams.cleared(dict(counts=dict(counts, previous=1), table=table))
        with self.assertRaisesRegex(ValueError, "bridge.counters"):
            streams.cleared(dict(counts=counts, table=dict(table, counters=[0, 1])))

    def test_stream_integrity(self):
        for raw, cause in [(b"{}", "truncated"), (b'{"x":0,"x":1}\n', "JSON"),
                           (b'{"x":1e999}\n', "JSON")]:
            with self.assertRaisesRegex(ValueError, cause):
                streams.Tape(io.BytesIO(raw), "test").next()

    def test_timing_overlap(self):
        pair = [dict(clock=dict(binding=0, stage=t, life_endpoint=t+5, retention=t+6,
                                round_end=10, ack=11)) for t in (1, 3)]
        spans = audit.phases(pair, 12)
        self.assertEqual((spans["playSolo"], spans["playBoth"], sum(spans.values())), (4, 3, 12))
        with self.assertRaisesRegex(ValueError, "overlapping"):
            audit.phases(pair, 10)
        pair[1]["clock"]["ack"] = 14
        self.assertEqual(sum(audit.phases(pair, 12).values()), 12)

    @unittest.skipUnless(REFERENCE.is_file(), "old pinned 4-per-slot evidence not present")
    def test_four_archive(self):
        with REFERENCE.open("rb") as f:
            self.assertEqual(audit.digest(f), REFERENCE_SHA)
            f.seek(0)
            with zipfile.ZipFile(f) as z:
                report = audit.report(audit.Evidence(z), 4, "long-wave/1", "PASS_PRIVATE_LONG_WAVE",
                                      "isolated-long-wave", 182.854643, 236.313961)
        self.assertEqual(report["receiptSHA256"],
                         "2cea7db6fe90a674d9b09c8915897ccabcaebe731d5f7d8ec952b402843bc55f")
        self.assertEqual((report["consumed"], report["retired"], report["switches"]), (163, 55, 6))
        self.assertEqual((report["cycles"]["frames"], report["cycles"]["valid"]), (41190, 158))
        self.assertEqual(report["head"]["step"], 223)
        self.assertEqual(report["deltaReceipts"], 0)
        self.assertEqual(report["work"]["both"]["prefixRows"], 342238)
        self.assertEqual(report["work"]["both"]["deltaRows"], 157635)
        self.assertEqual([p["work"]["both"]["prefixRows"] for p in report["pairs"]],
                         [21863, 57495, 105245, 157635])
        self.assertAlmostEqual(report["rates"]["work"]["gamesPerHour"], 157.50215, places=4)
        self.assertEqual(report["sharedPairs"], 4)


if __name__ == "__main__":
    unittest.main()
