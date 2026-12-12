from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
import gzip
import io
import json
from pathlib import Path
from threading import Event
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from patrol import clock
from patrol import itinerary_native as native


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "results/patrol"


class PatrolClockTests(unittest.TestCase):
    def test_only_matching_local_server(self):
        env = dict(BAROTRAUMA_MCP_SERVER_URL="http://127.0.0.1:29171", BAROTRAUMA_MCP_SERVER_PORT="29171")
        with patch.dict("os.environ", env, clear=True):
            self.assertEqual(native.isolated_port(), 29171)
        for url in ("http://example.org:29171", "http://127.0.0.1:29172", "http://127.0.0.1:29171/tools"):
            with patch.dict("os.environ", dict(env, BAROTRAUMA_MCP_SERVER_URL=url), clear=True):
                with self.assertRaises(ValueError):
                    native.isolated_port()

    def test_same_frame_equivalence_and_mismatch(self):
        log = {"ddaai raidstate 7 8": "DDARAID id=7 hull=10\nDDARAID id=8 hull=20"}
        for i in (7,8):
            log[f"ddaai {i}"] = f"id={i} N9 Patrol visible=0 cue=None radio=0 projectiles=0"
            log[f"ddaai duty {i}"] = f"role=hunter dest={i+10} route=6 received={i} sent=1"
            log[f"ddaai optics {i} {15-i}"] = "sight=False"
        server = Mock()
        server.command.side_effect = log.__getitem__
        remote = log.copy()
        first_ray = Event()

        def ordered_query(port, command):
            self.assertEqual(port, 29171)
            if command == "ddaai optics 7 8":
                first_ray.set()
            if command == "ddaai optics 8 7":
                self.assertTrue(first_ray.is_set())
                first_ray.clear()
            return remote[command]

        with ThreadPoolExecutor(max_workers=4) as pool, patch.object(native, "query", side_effect=ordered_query) as query:
            for index in (0,1):
                states, _, _ = native.snapshot(server, [7,8], pool, 29171, True, index)
                self.assertEqual([(r["room"],r["received"]) for r in states], [(10,7),(20,8)])
            self.assertEqual(query.call_count, 14)
            remote["ddaai optics 8 7"] = "sight=True"
            with self.assertRaisesRegex(RuntimeError, "mismatch"):
                native.snapshot(server, [7,8], pool, 29171, True, 2)

    def test_arrival_interrupt_and_short_tail(self):
        def trace(t,room,goal):
            return [t,[dict(room=room,dest=goal,action="Patrol"),dict(room=1,dest=0,action="Guard")]]
        row = dict(trace=[trace(0,1,2),trace(120,2,1),trace(150,2,0),trace(180,2,1),trace(210,2,1)])
        links = {(1,2),(2,1)}
        self.assertEqual(list(native.segments(row,links)), [(120,True,False),(30,False,False),(30,False,True)])
        self.assertEqual(native.travel(row,links), dict(observed=2,reached=1,within2s=1,censored=1))

    def test_frozen_clock_and_distinct_holdout(self):
        with redirect_stdout(io.StringIO()):
            original = clock.load(DATA/"itinerary-native.jsonl.gz", False)
            holdout = clock.load(DATA/"patrol-clock-validation.jsonl.gz", True)
        self.assertTrue({r["seed"] for r in original}.isdisjoint(r["seed"] for r in holdout))
        samples = clock.samples(original)
        self.assertEqual(samples,json.loads((ROOT/"models/patrol-durations.json").read_text()))
        validation = clock.evaluate(samples, clock.samples(holdout))
        self.assertEqual((validation["observed"],validation["within2s"]), (38,6))
        self.assertLess(validation["fittedError"],validation["fixedError"])
        self.assertEqual([clock.initial_contact(r) for r in holdout if r["offband"]], [True,False,True,False])

    def test_first_report_after_one_frame(self):
        with gzip.open(DATA/"patrol-startup.jsonl.gz") as evidence:
            rows = [json.loads(line) for line in evidence]
        with redirect_stdout(io.StringIO()):
            native.report(rows,probe=True)
        for row in rows:
            self.assertEqual(row["timing"]["verified"], 3)
            self.assertEqual([(a["sent"],b["received"]) for _,(a,b) in row["trace"]], [(0,0),(1,0),(1,1)])

    def test_ordered_reader_archive(self):
        with redirect_stdout(io.StringIO()):
            rows = clock.load(DATA/"patrol-ordered-check.jsonl.gz", True)
        self.assertEqual(sum(r["timing"]["verified"] for r in rows), 432)
        for row in rows:
            timing = row["timing"]
            self.assertTrue(timing["parallel"])
            self.assertEqual(timing["verified"], len(row["trace"]))
            self.assertGreater(min(timing["serialCheck"], timing["read"]), 0)

    def test_disconnected_room_replay(self):
        with ZipFile(ROOT/"archives/patrol-clock-native.zip") as archive:
            def rows(name):
                return [json.loads(line) for line in archive.read(name+".jsonl").splitlines()]

            trials = [r for r in rows("records") if "movement" in r]
            self.assertEqual(len(trials), 48)
            graph = {name: native.adjacent(name) for name in {r["fixture"]["layout"] for r in trials}}
            stranded = []
            for row in trials:
                connected = {a for a, _ in graph[row["fixture"]["layout"]]}
                for i in range(len(row["hunters"])):
                    for t, *rooms in row["movement"]:
                        if rooms[i] not in connected:
                            stranded.append((row["seed"], row["arm"], i, t, rooms[i]))
                            break
            self.assertEqual(stranded, [(18438, "clock", 0, 240, 153)])
            for name, expected in (("room", 48), ("no-route", 0)):
                candidate = next(r for r in rows(name) if r["policy"] == "clockfollow")
                self.assertEqual({a["room"] for _, (a, _) in candidate["trace"]}, {153})
                first, second = candidate["trace"][-1][1]
                self.assertEqual(int(native.fields(first["duty"])["plans"]), expected)
                self.assertGreater(int(native.fields(second["duty"])["plans"]), 0)
            for name, exits in (("shipping", [None]*4), ("shipping-linked", [120,60,120,120])):
                trials = rows(name)
                self.assertEqual([r["seed"] for r in trials], list(range(18600, 18604)))
                observed = []
                for r in trials:
                    self.assertEqual((r["build"], r["policy"]), (native.SHIPPING, "adaptive"))
                    self.assertEqual("linkedXml" in r, name == "shipping-linked")
                    self.assertEqual(r["trace"][-1][0], 720)
                    observed.append(next((t for t, (a, _) in r["trace"] if a["room"] != 153), None))
                self.assertEqual(observed, exits)

    def test_transfer_pairs_and_silent_control(self):
        rows = [json.loads(line) for line in (DATA/"patrol-clock-transfer.jsonl").read_text().splitlines()]
        for local, expected in ((True,2823),(False,2779)):
            groups, passed = clock.screen(rows,local)
            self.assertTrue(passed)
            self.assertEqual(groups["six",True]["full"],expected)
            self.assertEqual(groups["six",False]["full"],1846)
        for invalid in (rows[:-1], rows+[rows[0]]):
            with self.assertRaises(ValueError):
                clock.screen(invalid)
        for row in rows:
            row["counts"] = [0,sum(row["counts"])] + [0]*30
        self.assertFalse(clock.screen(rows)[1])
