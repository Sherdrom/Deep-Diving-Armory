from collections import Counter
from contextlib import redirect_stdout
from pathlib import Path
import io
import json
import tempfile
import unittest
from zipfile import ZipFile

from patrol import clock, deviations


ROOT = Path(__file__).resolve().parents[1]


class MovementTests(unittest.TestCase):
    def test_departure_priority_and_censoring(self):
        def sample(tick, room, goal):
            return [tick, [dict(room=room, dest=goal, action="Patrol"),
                           dict(room=1, dest=0, action="Patrol")]]

        trace = [sample(0,1,2), sample(30,3,1), sample(180,1,2), sample(300,1,3),
                 sample(360,7,0), sample(510,1,2), sample(660,1,2)]
        events = list(deviations.departures(trace, {(1,2),(1,3),(3,1)}))
        self.assertEqual(events, [("divert",1),("arrive",2),("stay",1),("unlinked",1),("censored",2)])
        self.assertEqual(len(deviations.distribution(Counter(events))), 3)

    def test_profile_generation(self):
        with tempfile.TemporaryDirectory() as temp, redirect_stdout(io.StringIO()):
            deviations.generate(Path(temp))
            measured = (Path(temp)/"patrol-moves.json").read_bytes()
            self.assertEqual(measured, (ROOT/"models/patrol-moves.json").read_bytes())
            with self.assertRaises(FileExistsError):
                deviations.generate(Path(temp))
        profiles = json.loads(measured)
        for key,n,off,stalls in (("regular",77,1,6), ("slow",37,4,5)):
            data = profiles[key]
            self.assertEqual(len(data), n)
            self.assertEqual(sum(m["outcome"] == "divert" for m in data), off)
            self.assertEqual(data.count(dict(outcome="stay",steps=4)), stalls)

    def test_paired_native_map_walks(self):
        with ZipFile(ROOT/"archives/patrol-map-native.zip") as z:
            rows = list(map(json.loads, z.read("map-records.jsonl").splitlines()))
        pairs = {(row["seed"],row["arm"],row["worker"]%2):row for row in rows}
        self.assertEqual(len(rows),len(pairs))
        self.assertEqual(len(pairs),48)
        frames = 0
        for seed in range(18432,18448,2):
            for arm in ("patrol","station","clock"):
                original, edited = (pairs[seed,arm,i] for i in (0,1))
                self.assertEqual(original["fixture"],edited["fixture"])
                self.assertEqual(original["build"],edited["build"])
                self.assertNotEqual(original["layoutHash"],edited["layoutHash"])
                for row in (original,edited):
                    self.assertEqual(len(row["frames"]), row["at90"]["ticks"])
                    frames += len(row["frames"])
                    moves = {t:rooms[:-1] for t,*rooms in row["movement"]}
                    rooms = moves[0]
                    for t,frame in enumerate(row["frames"][29::30],1):
                        rooms = moves.get(t*30, rooms)
                        self.assertEqual(frame[::5],rooms)
        self.assertEqual(frames,79260)
        event = pairs[18438,"station",0]["frames"]
        self.assertEqual([v[5:] for v in event[202:204]], [[486,-220,-9,142,1],[153,-224,-17,142,1]])
        self.assertTrue(all(v[5]==153 for v in event[203:]))

    def test_recovery_comparisons_do_not_change_controls(self):
        for profile, single, duo in (("test",1798,2610),("stress",1444,2111)):
            baseline = None
            for version in ("recovery","no-penalty","clock"):
                path = ROOT/"results/patrol"/f"moves-{profile}-{version}.jsonl"
                rows = [json.loads(line) for line in path.read_text().splitlines()]
                groups, passed = clock.screen(rows)
                if version=="recovery":
                    self.assertFalse(passed)
                    self.assertEqual(groups["six",False]["full"],single)
                    self.assertEqual(groups["six",True]["full"],duo)
                controls = {tuple(r[k] for k in ("name","duo","radio","local")):
                            [sum(r["counts"][m::4]) for m in range(4)] for r in rows}
                if baseline is None: baseline = controls
                self.assertEqual(controls,baseline)

    def test_landing_height_and_quick_returns(self):
        with ZipFile(ROOT/"archives/patrol-map-native.zip") as z:
            rows = list(map(json.loads, z.read("landing.jsonl").splitlines()))
        self.assertEqual(len(rows),16)
        for landing, expected in ((False,(8,2,6,1)), (True,(10,9,1,6))):
            group = sorted((r for r in rows if r["land"]==landing),key=lambda r:r["seed"])
            self.assertEqual([r["seed"] for r in group],list(range(18704,18712)))
            entries = high = returns = complete = 0
            for row in group:
                self.assertEqual(len(row["frames"]),480)
                self.assertEqual([v[::5] for v in row["frames"][29::30]],row["checkpoints"])
                count = 0
                for i in range(len(row["ids"])):
                    path = [v[5*i:5*i+3] for v in row["frames"]]
                    entry = next((j for j,v in enumerate(path) if v[0] == 115),None)
                    if entry is not None:
                        entries += 1
                        returns += any(v[0]==158 for v in path[entry+1:entry+31])
                    count += any(room==115 and y>=360 for room,_,y in path)
                high += count
                complete += count==len(row["ids"])
            self.assertEqual((entries,high,returns,complete),expected)

    def test_landing_missions_remain_paired(self):
        with ZipFile(ROOT/"archives/patrol-map-native.zip") as z:
            rows = list(map(json.loads, z.read("mission.jsonl").splitlines()))
        paired = {(r["seed"], r["land"]): r for r in rows}
        self.assertEqual(len(rows),16)
        for seed in range(18432,18448,2):
            control, changed = (paired[seed,b] for b in (False,True))
            for key in ("fixture","layoutHash","build"):
                self.assertEqual(control[key],changed[key])
        for enabled, lost in ((False,[18442]), (True,[18440,18446])):
            self.assertEqual(sorted(r["seed"] for r in rows if r["land"]==enabled and not r["at90"]["win"]),lost)
        for row in rows:
            self.assertTrue(all(("landing=1" in receipt)==row["land"] for receipt in row["receipts"]))

    def test_ladder_reversals_are_not_all_patrol_decisions(self):
        with ZipFile(ROOT/"archives/patrol-map-native.zip") as z:
            rows = list(map(json.loads,z.read("modes.jsonl").splitlines()))
        self.assertEqual(len(rows),8)
        self.assertEqual({(r["worker"],r["land"]) for r in rows}, {(i,b) for i in range(4) for b in (False,True)})
        crossings = Counter()
        for row in rows:
            self.assertEqual(row["seed"],18446)
            self.assertEqual(len(row["frames"]),row["at90"]["ticks"])
            if row["at90"]["win"]:
                continue
            for i in (0,8):
                for prev,now in zip(row["frames"],row["frames"][1:]):
                    if {prev[i],now[i]}=={115,158}:
                        crossings[prev[i],prev[i+7]] += 1
        self.assertEqual(crossings,Counter({(158,1):336,(115,0):335}))
